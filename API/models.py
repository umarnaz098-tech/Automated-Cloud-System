from django.db import models
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible

import os
import uuid

from storages.backends.s3 import S3Storage


ProfilePictureStorageBackend = (
    FileSystemStorage if settings.DEBUG else S3Storage
)


@deconstructible
class ProfilePictureStorage(ProfilePictureStorageBackend):

    if not settings.DEBUG:

        def get_available_name(self, name, max_length=None):
            # UUID keys avoid S3 HEAD checks when choosing an available name.
            return name


def profile_picture_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()

    if len(extension) > 10 or (extension and not extension[1:].isalnum()):
        extension = ""

    return f"profile_pictures/{uuid.uuid4().hex}{extension}"


# ==============================
# PROFILE MODEL
# ==============================

class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile"
    )
    phone = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=100, blank=True)
    profession = models.CharField(max_length=100, blank=True)
    bio = models.TextField(blank=True)
    profile_picture = models.ImageField(
        upload_to=profile_picture_upload_to,
        storage=ProfilePictureStorage(),
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.user.username


# ==============================
# SUBSCRIPTION PLAN MODEL
# ==============================

class SubscriptionPlan(models.Model):

    class BillingInterval(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        YEARLY = "yearly", "Yearly"

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )
    billing_interval = models.CharField(
        max_length=10,
        choices=BillingInterval.choices
    )
    storage_limit_mb = models.PositiveIntegerField()
    max_backup_sources = models.PositiveIntegerField(default=1)
    stripe_price_id = models.CharField(
        max_length=255,
        blank=True
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# ==============================
# SUBSCRIPTION MODEL
# ==============================

class Subscription(models.Model):

    class Status(models.TextChoices):
        INCOMPLETE = "incomplete", "Incomplete"
        ACTIVE = "active", "Active"
        CANCELED = "canceled", "Canceled"
        PAST_DUE = "past_due", "Past Due"
        EXPIRED = "expired", "Expired"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions"
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions"
    )
    stripe_customer_id = models.CharField(
        max_length=255,
        blank=True
    )
    stripe_subscription_id = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INCOMPLETE
    )
    start_date = models.DateTimeField(
        null=True,
        blank=True
    )
    end_date = models.DateTimeField(
        null=True,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.plan.name}"


# ==============================
# PAYMENT MODEL
# ==============================

class Payment(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payments"
    )
    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments"
    )
    stripe_payment_intent_id = models.CharField(
        max_length=255,
        blank=True
    )
    stripe_checkout_session_id = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    confirmation_email_queued = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.status}"


# ==============================
# BACKUP SOURCE MODEL
# ==============================

class BackupSource(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="backup_sources"
    )
    name = models.CharField(max_length=255)
    source_path = models.CharField(max_length=1000)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.name}"


# ==============================
# BACKUP POLICY MODEL
# ==============================

class BackupPolicy(models.Model):

    class Frequency(models.TextChoices):
        HOURLY = "hourly", "Hourly"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    source = models.ForeignKey(
        BackupSource,
        on_delete=models.CASCADE,
        related_name="policies"
    )
    frequency = models.CharField(
        max_length=10,
        choices=Frequency.choices
    )
    scheduled_time = models.TimeField(
        null=True,
        blank=True
    )
    is_active = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(
        null=True,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.source.name} - {self.frequency}"


# ==============================
# BACKUP JOB MODEL
# ==============================

class BackupJob(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    source = models.ForeignKey(
        BackupSource,
        on_delete=models.CASCADE,
        related_name="jobs"
    )
    policy = models.ForeignKey(
        BackupPolicy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="jobs"
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING
    )
    started_at = models.DateTimeField(
        null=True,
        blank=True
    )
    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.source.name} - {self.status}"


# ==============================
# BACKUP FILE MODEL
# ==============================

class BackupFile(models.Model):
    job = models.ForeignKey(
        BackupJob,
        on_delete=models.CASCADE,
        related_name="backup_files"
    )
    file_name = models.CharField(max_length=255)
    file_key = models.CharField(
        max_length=500,
        unique=True
    )
    file_size = models.PositiveBigIntegerField()
    content_type = models.CharField(
        max_length=100,
        blank=True
    )
    file_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file_name


# ==============================
# FILE VERSION MODEL
# ==============================

class FileVersion(models.Model):
    backup_file = models.ForeignKey(
        BackupFile,
        on_delete=models.CASCADE,
        related_name="versions"
    )
    version_number = models.PositiveIntegerField()
    file_key = models.CharField(max_length=500)
    file_size = models.PositiveBigIntegerField()
    file_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_number"]
        unique_together = ("backup_file", "version_number")

    def __str__(self):
        return f"{self.backup_file.file_name} - v{self.version_number}"


# ==============================
# STORAGE USAGE MODEL
# ==============================

class StorageUsage(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="storage_usage"
    )
    used_storage_mb = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} - {self.used_storage_mb} MB"


# ==============================
# RESTORE JOB MODEL
# ==============================

class RestoreJob(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="restore_jobs"
    )
    backup_file = models.ForeignKey(
        BackupFile,
        on_delete=models.CASCADE,
        related_name="restore_jobs"
    )
    file_version = models.ForeignKey(
        FileVersion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="restore_jobs"
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING
    )
    error_message = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def __str__(self):
        return f"{self.user.username} - {self.backup_file.file_name} - {self.status}"


# ==============================
# AUDIT LOG MODEL
# ==============================

class AuditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs"
    )
    action = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.action} - {self.created_at:%Y-%m-%d %H:%M}"
