from datetime import datetime, timedelta

import stripe
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from .models import (
    Profile,
    SubscriptionPlan,
    Subscription,
    Payment,
    BackupSource,
    BackupPolicy,
    BackupJob,
    BackupFile,
    RestoreJob,
    StorageUsage,
    AuditLog,
)
from .serializers import (
    RegisterSerializer,
    VerifyOTPSerializer,
    ResendOTPSerializer,
    LoginSerializer,
    LogoutSerializer,
    ForgotPasswordSerializer,
    VerifyResetOTPSerializer,
    ResetPasswordSerializer,
    UserSerializer,
    AdminUserSerializer,
    ProfileSerializer,
    SubscriptionPlanSerializer,
    SubscriptionSerializer,
    PaymentSerializer,
    SubscriptionCheckoutSerializer,
    BackupSourceSerializer,
    BackupPolicySerializer,
    BackupJobSerializer,
    BackupFileSerializer,
    RestoreJobSerializer,
    StorageUsageSerializer,
)
from . import otp_utils
from .tasks import (
    send_email_task,
    send_welcome_email_task,
    send_password_reset_confirmation_task,
    send_login_notification_task,
    send_subscription_notification_task,
    send_payment_success_email_task,
    scan_backup_source_task,
    restore_backup_task,
)

stripe.api_key = settings.STRIPE_SECRET_KEY


# ==============================================================
# AUTHENTICATION VIEWSET
# ==============================================================

class AuthViewSet(viewsets.ViewSet):
    permission_classes = [permissions.AllowAny]

    # ----------------------------------------
    # REGISTER
    # ----------------------------------------
    @action(detail=False, methods=["post"])
    def register(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if not otp_utils.can_resend_otp(data["email"]):
            return Response(
                {"detail": "Please wait before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        otp = otp_utils.generate_otp()
        otp_utils.store_registration_otp(
            data["email"],
            otp,
            {
                "username": data["username"],
                "email": data["email"],
                "password": make_password(data["password"]),
            },
        )

        send_email_task.delay(
            "Verify your email - Automated Cloud Backup System",
            f"Your verification code is {otp}. It expires in 5 minutes.",
            data["email"],
        )

        return Response(
            {"detail": "OTP sent to your email."},
            status=status.HTTP_200_OK,
        )

    # ----------------------------------------
    # VERIFY OTP
    # ----------------------------------------
    @action(detail=False, methods=["post"], url_path="verify-otp")
    def verify_otp(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]

        is_valid, error = otp_utils.verify_registration_otp(email, otp)
        if not is_valid:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)

        registration_data = otp_utils.get_registration_data(email)
        if registration_data is None:
            return Response(
                {"detail": "Registration session has expired. Please register again."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.create(
            username=registration_data["username"],
            email=registration_data["email"],
            password=registration_data["password"],
        )
        Profile.objects.create(user=user)
        StorageUsage.objects.create(user=user)

        otp_utils.clear_registration_otp(email)

        send_welcome_email_task.delay(user.username, user.email)

        tokens = RefreshToken.for_user(user)

        return Response(
            {
                "detail": "Account verified successfully.",
                "refresh": str(tokens),
                "access": str(tokens.access_token),
                "user": UserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )

    # ----------------------------------------
    # RESEND OTP
    # ----------------------------------------
    @action(detail=False, methods=["post"], url_path="resend-otp")
    def resend_otp(self, request):
        serializer = ResendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        registration_data = otp_utils.get_registration_data(email)
        if registration_data is None:
            return Response(
                {"detail": "No pending registration found for this email."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not otp_utils.can_resend_otp(email):
            return Response(
                {"detail": "Please wait before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        otp = otp_utils.generate_otp()
        otp_utils.store_registration_otp(email, otp, registration_data)

        send_email_task.delay(
            "Verify your email - Automated Cloud Backup System",
            f"Your verification code is {otp}. It expires in 5 minutes.",
            email,
        )

        return Response({"detail": "OTP resent to your email."})

    # ----------------------------------------
    # LOGIN
    # ----------------------------------------
    @action(detail=False, methods=["post"])
    def login(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        password = serializer.validated_data["password"]

        user = User.objects.filter(email__iexact=email).first()
        if user is None or not user.check_password(password):
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_active:
            return Response(
                {"detail": "This account has been deactivated."},
                status=status.HTTP_403_FORBIDDEN,
            )

        send_login_notification_task.delay(user.username, user.email)

        tokens = RefreshToken.for_user(user)

        return Response(
            {
                "refresh": str(tokens),
                "access": str(tokens.access_token),
                "user": UserSerializer(user).data,
            }
        )

    # ----------------------------------------
    # LOGOUT
    # ----------------------------------------
    @action(detail=False, methods=["post"])
    def logout(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or expired refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"detail": "Logged out successfully."})

    # ----------------------------------------
    # FORGOT PASSWORD
    # ----------------------------------------
    @action(detail=False, methods=["post"], url_path="forgot-password")
    def forgot_password(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        if not User.objects.filter(email__iexact=email).exists():
            return Response(
                {"detail": "If this email is registered, an OTP has been sent."}
            )

        if not otp_utils.can_resend_otp(email):
            return Response(
                {"detail": "Please wait before requesting another OTP."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        otp = otp_utils.generate_otp()
        otp_utils.store_reset_otp(email, otp)

        send_email_task.delay(
            "Password Reset OTP - Automated Cloud Backup System",
            f"Your password reset code is {otp}. It expires in 5 minutes.",
            email,
        )

        return Response(
            {"detail": "If this email is registered, an OTP has been sent."}
        )

    # ----------------------------------------
    # VERIFY RESET OTP
    # ----------------------------------------
    @action(detail=False, methods=["post"], url_path="verify-reset-otp")
    def verify_reset_otp(self, request):
        serializer = VerifyResetOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]

        is_valid, error = otp_utils.verify_reset_otp(email, otp)
        if not is_valid:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"detail": "OTP verified. You may now reset your password."})

    # ----------------------------------------
    # RESET PASSWORD
    # ----------------------------------------
    @action(detail=False, methods=["post"], url_path="reset-password")
    def reset_password(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]
        new_password = serializer.validated_data["new_password"]

        is_valid, error = otp_utils.verify_reset_otp(email, otp)
        if not is_valid:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)

        user = get_object_or_404(User, email__iexact=email)
        user.set_password(new_password)
        user.save(update_fields=["password"])

        otp_utils.clear_reset_otp(email)

        send_password_reset_confirmation_task.delay(user.username, user.email)

        return Response({"detail": "Password has been reset successfully."})


# ==============================================================
# PROFILE VIEWSET
# ==============================================================

class ProfileViewSet(viewsets.ModelViewSet):
    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return Profile.objects.filter(user=self.request.user)

    @action(detail=False, methods=["get", "patch"])
    def me(self, request):
        profile, _ = Profile.objects.get_or_create(user=request.user)

        if request.method == "PATCH":
            serializer = self.get_serializer(
                profile, data=request.data, partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)

        return Response(self.get_serializer(profile).data)


# ==============================================================
# SUBSCRIPTION PLAN VIEWSET
# ==============================================================

class SubscriptionPlanViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = SubscriptionPlan.objects.filter(is_active=True)
    serializer_class = SubscriptionPlanSerializer
    permission_classes = [permissions.AllowAny]


# ==============================================================
# SUBSCRIPTION VIEWSET
# ==============================================================

class SubscriptionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SubscriptionSerializer

    def get_queryset(self):
        return Subscription.objects.filter(
            user=self.request.user
        ).select_related("plan")

    @action(detail=False, methods=["post"])
    def checkout(self, request):
        serializer = SubscriptionCheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = get_object_or_404(
            SubscriptionPlan,
            id=serializer.validated_data["plan_id"],
            is_active=True,
        )

        if not plan.stripe_price_id:
            return Response(
                {"detail": "This plan is not available for checkout yet. Please contact support."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            checkout_session = stripe.checkout.Session.create(
                mode="subscription",
                line_items=[{"price": plan.stripe_price_id, "quantity": 1}],
                success_url=settings.STRIPE_SUCCESS_URL
                + "?session_id={CHECKOUT_SESSION_ID}",
                cancel_url=settings.STRIPE_CANCEL_URL,
                client_reference_id=str(request.user.id),
                metadata={"plan_id": plan.id, "user_id": request.user.id},
            )
        except stripe.error.StripeError as exc:
            return Response(
                {"detail": f"Could not start checkout: {exc.user_message or str(exc)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        Subscription.objects.get_or_create(
            user=request.user,
            plan=plan,
            defaults={"status": Subscription.Status.INCOMPLETE},
        )

        return Response({"checkout_url": checkout_session.url})

    @action(detail=False, methods=["get"])
    def verify_session(self, request):
        """Confirm a checkout session right after redirect, in case the
        Stripe webhook hasn't reached this server yet (e.g. local dev)."""
        session_id = request.query_params.get("session_id")
        if not session_id:
            return Response({"detail": "session_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            session = stripe.checkout.Session.retrieve(session_id)
        except stripe.error.StripeError as exc:
            return Response(
                {"detail": exc.user_message or str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if session.client_reference_id != str(request.user.id):
            raise PermissionDenied("This checkout session does not belong to you.")

        if session.payment_status != "paid":
            return Response({"status": session.payment_status or "unpaid"})

        payment = complete_checkout_session(session)
        return Response(
            {
                "status": "paid",
                "plan": payment.subscription.plan.name if payment else None,
                "amount": payment.amount if payment else None,
            }
        )


# ==============================================================
# PAYMENT VIEWSET
# ==============================================================

class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        return Payment.objects.filter(user=self.request.user)


# ==============================================================
# STRIPE WEBHOOK VIEW
# ==============================================================

def complete_checkout_session(session):
    """Activate the subscription, record the payment and queue the
    confirmation email for a paid checkout session. Safe to call more than
    once for the same session (e.g. from both the webhook and the
    frontend's post-redirect verification call)."""
    metadata = session.metadata.to_dict() if session.metadata else {}
    user_id = metadata.get("user_id")
    plan_id = metadata.get("plan_id")

    if not user_id or not plan_id:
        return None

    user = User.objects.filter(id=user_id).first()
    plan = SubscriptionPlan.objects.filter(id=plan_id).first()
    if not user or not plan:
        return None

    subscription, _ = Subscription.objects.get_or_create(
        user=user, plan=plan
    )
    subscription.status = Subscription.Status.ACTIVE
    subscription.stripe_customer_id = session.customer or ""
    subscription.stripe_subscription_id = session.subscription or ""
    subscription.save()

    payment, created = Payment.objects.get_or_create(
        stripe_checkout_session_id=session.id,
        defaults={
            "user": user,
            "subscription": subscription,
            "amount": (session.amount_total or 0) / 100,
            "status": Payment.Status.SUCCESS,
        },
    )

    if created or not payment.confirmation_email_queued:
        payment.confirmation_email_queued = True
        payment.save(update_fields=["confirmation_email_queued"])

        send_payment_success_email_task.delay(
            user.username,
            user.email,
            plan.name,
            payment.amount,
            (session.currency or "usd").upper(),
            plan.billing_interval,
        )
        send_subscription_notification_task.delay(
            user.username, user.email, plan.name
        )

    return payment


class StripeWebhookView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        payload = request.body
        sig_header = request.META.get("HTTP_STRIPE_SIGNATURE")

        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
            )
        except (ValueError, stripe.error.SignatureVerificationError):
            return Response(status=status.HTTP_400_BAD_REQUEST)

        if event.type == "checkout.session.completed":
            session = event.data.object
            complete_checkout_session(session)

        return Response(status=status.HTTP_200_OK)


# ==============================================================
# STORAGE USAGE VIEWSET
# ==============================================================

class StorageUsageViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StorageUsageSerializer
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        return StorageUsage.objects.filter(user=self.request.user)

    @action(detail=False, methods=["get"])
    def me(self, request):
        usage, _ = StorageUsage.objects.get_or_create(user=request.user)
        return Response(self.get_serializer(usage).data)


# ==============================================================
# BACKUP SOURCE VIEWSET
# ==============================================================

class BackupSourceViewSet(viewsets.ModelViewSet):
    serializer_class = BackupSourceSerializer

    def get_queryset(self):
        return BackupSource.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
        AuditLog.objects.create(
            user=self.request.user,
            action="backup_source_created",
            description=f"Backup source '{serializer.instance.name}' created.",
        )


# ==============================================================
# BACKUP POLICY VIEWSET
# ==============================================================

class BackupPolicyViewSet(viewsets.ModelViewSet):
    serializer_class = BackupPolicySerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def get_queryset(self):
        return BackupPolicy.objects.filter(source__user=self.request.user)


# ==============================================================
# BACKUP JOB VIEWSET
# ==============================================================

class BackupJobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = BackupJobSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def get_queryset(self):
        return BackupJob.objects.filter(
            source__user=self.request.user
        ).select_related("source", "policy")

    @action(detail=False, methods=["post"], url_path="run")
    def run(self, request):
        source_id = request.data.get("source")
        source = get_object_or_404(
            BackupSource, id=source_id, user=request.user
        )

        job = BackupJob.objects.create(source=source)
        scan_backup_source_task.delay(job.id)

        return Response(
            BackupJobSerializer(job, context=self.get_serializer_context()).data,
            status=status.HTTP_202_ACCEPTED,
        )


# ==============================================================
# BACKUP FILE VIEWSET
# ==============================================================

class BackupFileViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = BackupFileSerializer

    def get_queryset(self):
        return BackupFile.objects.filter(
            job__source__user=self.request.user
        ).select_related("job", "job__source")


# ==============================================================
# RESTORE JOB VIEWSET
# ==============================================================

class RestoreJobViewSet(viewsets.ModelViewSet):
    serializer_class = RestoreJobSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def get_queryset(self):
        return RestoreJob.objects.filter(
            user=self.request.user
        ).select_related("backup_file", "file_version")

    def perform_create(self, serializer):
        restore_job = serializer.save(user=self.request.user)

        destination_path = (
            f"{settings.MEDIA_ROOT}/restores/"
            f"{self.request.user.id}/{restore_job.backup_file.file_name}"
        )

        restore_backup_task.delay(restore_job.id, destination_path)


# ==============================================================
# ADMIN USER VIEWSET (staff only)
# ==============================================================

class AdminUserViewSet(viewsets.ModelViewSet):
    serializer_class = AdminUserSerializer
    permission_classes = [permissions.IsAdminUser]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return User.objects.order_by("-date_joined")

    def perform_update(self, serializer):
        if serializer.instance.is_staff:
            raise PermissionDenied(
                "Admin accounts cannot be enabled or disabled from here."
            )

        user = serializer.save()
        AuditLog.objects.create(
            user=self.request.user,
            action="admin_user_status_changed",
            description=(
                f"Admin '{self.request.user.username}' set account "
                f"'{user.username}' active={user.is_active}."
            ),
        )

    def perform_destroy(self, instance):
        if instance.is_staff and instance.id != self.request.user.id:
            raise PermissionDenied(
                "Other admin accounts cannot be deleted. An admin may only delete their own account."
            )

        username = instance.username
        instance.delete()
        AuditLog.objects.create(
            user=self.request.user,
            action="admin_user_deleted",
            description=f"Admin '{self.request.user.username}' deleted account '{username}'.",
        )

    @action(detail=False, methods=["get"])
    def stats(self, request):
        user_counts = User.objects.aggregate(
            total_users=Count("id"),
            active_users=Count("id", filter=Q(is_active=True)),
            disabled_users=Count("id", filter=Q(is_active=False)),
        )

        payment_totals = Payment.objects.filter(
            status=Payment.Status.SUCCESS
        ).aggregate(
            total_revenue=Sum("amount"),
            total_payments=Count("id"),
        )

        active_subscriptions = Subscription.objects.filter(
            status=Subscription.Status.ACTIVE
        ).count()

        return Response(
            {
                **user_counts,
                "total_revenue": payment_totals["total_revenue"] or 0,
                "total_payments": payment_totals["total_payments"] or 0,
                "active_subscriptions": active_subscriptions,
            }
        )

    @action(detail=False, methods=["get"])
    def analytics(self, request):
        now = timezone.now()
        last_24h = now - timedelta(hours=24)

        new_users_24h = User.objects.filter(date_joined__gte=last_24h).count()

        plans_activated_24h = [
            {"plan": row["subscription__plan__name"] or "Unknown", "count": row["count"]}
            for row in (
                Payment.objects.filter(
                    status=Payment.Status.SUCCESS, created_at__gte=last_24h
                )
                .values("subscription__plan__name")
                .annotate(count=Count("id"))
                .order_by("-count")
            )
        ]

        # Last 6 calendar months, oldest first.
        month_starts = []
        year, month = now.year, now.month
        for _ in range(6):
            month_starts.append((year, month))
            month -= 1
            if month == 0:
                month = 12
                year -= 1
        month_starts.reverse()

        earliest = timezone.make_aware(datetime(month_starts[0][0], month_starts[0][1], 1))

        user_rows = {
            row["month"].strftime("%Y-%m"): row["new_users"]
            for row in (
                User.objects.filter(date_joined__gte=earliest)
                .annotate(month=TruncMonth("date_joined"))
                .values("month")
                .annotate(new_users=Count("id"))
            )
        }
        revenue_rows = {
            row["month"].strftime("%Y-%m"): float(row["revenue"] or 0)
            for row in (
                Payment.objects.filter(
                    status=Payment.Status.SUCCESS, created_at__gte=earliest
                )
                .annotate(month=TruncMonth("created_at"))
                .values("month")
                .annotate(revenue=Sum("amount"))
            )
        }

        total_users_before = User.objects.filter(date_joined__lt=earliest).count()
        monthly_user_growth = []
        running_total = total_users_before
        for y, m in month_starts:
            key = f"{y:04d}-{m:02d}"
            new_users = user_rows.get(key, 0)
            running_total += new_users
            monthly_user_growth.append(
                {"month": key, "new_users": new_users, "total_users": running_total}
            )

        monthly_revenue = [
            {"month": f"{y:04d}-{m:02d}", "revenue": revenue_rows.get(f"{y:04d}-{m:02d}", 0)}
            for y, m in month_starts
        ]

        return Response(
            {
                "new_users_24h": new_users_24h,
                "plans_activated_24h": plans_activated_24h,
                "monthly_user_growth": monthly_user_growth,
                "monthly_revenue": monthly_revenue,
            }
        )


# ==============================================================
# ADMIN PAYMENT VIEWSET (staff only - all users' payments)
# ==============================================================

class AdminPaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = Payment.objects.select_related(
        "user", "subscription", "subscription__plan"
    ).order_by("-created_at")


# ==============================================================
# ADMIN SUBSCRIPTION PLAN VIEWSET (staff only - create/edit plans)
# ==============================================================

class AdminSubscriptionPlanViewSet(viewsets.ModelViewSet):
    serializer_class = SubscriptionPlanSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = SubscriptionPlan.objects.all().order_by("price")
