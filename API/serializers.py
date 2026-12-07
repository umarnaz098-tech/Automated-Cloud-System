from django.contrib.auth.models import User
from django.db import transaction
from rest_framework import serializers

from .models import (
    Profile,
    SubscriptionPlan,
    Subscription,
    Payment,
    BackupSource,
    BackupPolicy,
    BackupJob,
    BackupFile,
    FileVersion,
    StorageUsage,
    RestoreJob,
)


# ==============================================================
# AUTHENTICATION SERIALIZERS
# ==============================================================

class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        min_length=8
    )

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError(
                "Username already exists."
            )
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "Email already registered."
            )
        return value.lower()


class VerifyOTPSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(
        max_length=6,
        min_length=6
    )


class ResendOTPSerializer(serializers.Serializer):
    email = serializers.EmailField()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()


class VerifyResetOTPSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(
        max_length=6,
        min_length=6
    )


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(
        max_length=6,
        min_length=6
    )
    new_password = serializers.CharField(
        write_only=True,
        min_length=8
    )


# ==============================================================
# USER SERIALIZER
# ==============================================================

class UserSerializer(serializers.ModelSerializer):

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
        ]
        read_only_fields = fields


class AccountStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


# ==============================================================
# ADMIN USER SERIALIZER
# ==============================================================

class AdminUserSerializer(serializers.ModelSerializer):

    subscription_status = serializers.SerializerMethodField()
    total_paid = serializers.SerializerMethodField()
    backup_sources_count = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "is_active",
            "is_staff",
            "date_joined",
            "last_login",
            "subscription_status",
            "total_paid",
            "backup_sources_count",
        ]
        read_only_fields = [
            "id",
            "username",
            "email",
            "is_staff",
            "date_joined",
            "last_login",
            "subscription_status",
            "total_paid",
            "backup_sources_count",
        ]

    def get_subscription_status(self, obj):
        latest = obj.subscriptions.order_by("-created_at").first()
        return latest.status if latest else None

    def get_total_paid(self, obj):
        total = sum(
            payment.amount
            for payment in obj.payments.all()
            if payment.status == Payment.Status.SUCCESS
        )
        return total

    def get_backup_sources_count(self, obj):
        return obj.backup_sources.count()


# ==============================================================
# PROFILE SERIALIZER
# ==============================================================

class ProfileSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )
    username = serializers.CharField(
        source="user.username",
        max_length=150,
        required=False,
        validators=User._meta.get_field("username").validators,
    )

    class Meta:
        model = Profile
        fields = [
            "id",
            "user",
            "username",
            "phone",
            "country",
            "profession",
            "bio",
            "profile_picture",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "created_at",
        ]

    def validate_username(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Username cannot be empty.")

        users = User.objects.filter(username__iexact=value)
        if self.instance:
            users = users.exclude(pk=self.instance.user_id)
        if users.exists():
            raise serializers.ValidationError("Username already exists.")
        return value

    def update(self, instance, validated_data):
        user_data = validated_data.pop("user", {})
        username = user_data.get("username")

        with transaction.atomic():
            if username is not None and username != instance.user.username:
                instance.user.username = username
                instance.user.save(update_fields=["username"])
            return super().update(instance, validated_data)


# ==============================================================
# SUBSCRIPTION PLAN SERIALIZER
# ==============================================================

class SubscriptionPlanSerializer(serializers.ModelSerializer):

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id",
            "name",
            "description",
            "price",
            "billing_interval",
            "storage_limit_mb",
            "max_backup_sources",
            "is_active",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
        ]


# ==============================================================
# SUBSCRIPTION SERIALIZER
# ==============================================================

class SubscriptionSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )
    plan = SubscriptionPlanSerializer(read_only=True)

    class Meta:
        model = Subscription
        fields = "__all__"
        read_only_fields = [
            "id",
            "user",
            "status",
            "stripe_customer_id",
            "stripe_subscription_id",
            "start_date",
            "end_date",
            "created_at",
        ]


# ==============================================================
# PAYMENT SERIALIZER
# ==============================================================

class PaymentSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )

    class Meta:
        model = Payment
        fields = "__all__"
        read_only_fields = [
            "id",
            "user",
            "subscription",
            "stripe_payment_intent_id",
            "stripe_checkout_session_id",
            "status",
            "created_at",
        ]


# ==============================================================
# SUBSCRIPTION CHECKOUT SERIALIZER
# ==============================================================

class SubscriptionCheckoutSerializer(serializers.Serializer):

    plan_id = serializers.IntegerField()

    def validate_plan_id(self, value):
        if not SubscriptionPlan.objects.filter(
            id=value,
            is_active=True
        ).exists():
            raise serializers.ValidationError(
                "Subscription plan not found."
            )
        return value


# ==============================================================
# BACKUP SOURCE SERIALIZER
# ==============================================================

class BackupSourceSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )

    class Meta:
        model = BackupSource
        fields = [
            "id",
            "user",
            "name",
            "source_path",
            "is_active",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "created_at",
        ]


# ==============================================================
# BACKUP POLICY SERIALIZER
# ==============================================================

class BackupPolicySerializer(serializers.ModelSerializer):

    class Meta:
        model = BackupPolicy
        fields = [
            "id",
            "source",
            "frequency",
            "scheduled_time",
            "is_active",
            "last_run_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "last_run_at",
            "created_at",
        ]

    def validate_source(self, value):
        request = self.context.get("request")
        if request and value.user_id != request.user.id:
            raise serializers.ValidationError(
                "Backup source not found."
            )
        return value


# ==============================================================
# FILE VERSION SERIALIZER
# ==============================================================

class FileVersionSerializer(serializers.ModelSerializer):

    class Meta:
        model = FileVersion
        fields = [
            "id",
            "backup_file",
            "version_number",
            "file_key",
            "file_size",
            "file_hash",
            "created_at",
        ]
        read_only_fields = fields


# ==============================================================
# BACKUP FILE SERIALIZER
# ==============================================================

class BackupFileSerializer(serializers.ModelSerializer):

    versions = FileVersionSerializer(many=True, read_only=True)

    class Meta:
        model = BackupFile
        fields = [
            "id",
            "job",
            "file_name",
            "file_key",
            "file_size",
            "content_type",
            "file_hash",
            "versions",
            "created_at",
        ]
        read_only_fields = fields


# ==============================================================
# BACKUP JOB SERIALIZER
# ==============================================================

class BackupJobSerializer(serializers.ModelSerializer):

    backup_files = BackupFileSerializer(many=True, read_only=True)

    class Meta:
        model = BackupJob
        fields = [
            "id",
            "source",
            "policy",
            "status",
            "started_at",
            "completed_at",
            "error_message",
            "backup_files",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "started_at",
            "completed_at",
            "error_message",
            "backup_files",
            "created_at",
        ]

    def validate_source(self, value):
        request = self.context.get("request")
        if request and value.user_id != request.user.id:
            raise serializers.ValidationError(
                "Backup source not found."
            )
        return value


# ==============================================================
# STORAGE USAGE SERIALIZER
# ==============================================================

class StorageUsageSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )

    class Meta:
        model = StorageUsage
        fields = [
            "id",
            "user",
            "used_storage_mb",
            "updated_at",
        ]
        read_only_fields = fields


# ==============================================================
# RESTORE JOB SERIALIZER
# ==============================================================

class RestoreJobSerializer(serializers.ModelSerializer):

    user = serializers.SlugRelatedField(
        read_only=True,
        slug_field="username"
    )

    class Meta:
        model = RestoreJob
        fields = [
            "id",
            "user",
            "backup_file",
            "file_version",
            "status",
            "error_message",
            "requested_at",
            "completed_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "status",
            "error_message",
            "requested_at",
            "completed_at",
        ]

    def validate_backup_file(self, value):
        request = self.context.get("request")
        if request and value.job.source.user_id != request.user.id:
            raise serializers.ValidationError(
                "Backup file not found."
            )
        return value
