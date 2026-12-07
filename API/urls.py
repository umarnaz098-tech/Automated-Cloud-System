from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    AuthViewSet,
    ProfileViewSet,
    SubscriptionPlanViewSet,
    SubscriptionViewSet,
    PaymentViewSet,
    StripeWebhookView,
    BackupSourceViewSet,
    BackupPolicyViewSet,
    BackupJobViewSet,
    BackupFileViewSet,
    RestoreJobViewSet,
    StorageUsageViewSet,
    AdminUserViewSet,
    AdminPaymentViewSet,
    AdminSubscriptionPlanViewSet,
)

router = DefaultRouter()

# Authentication APIs
router.register(
    "auth",
    AuthViewSet,
    basename="auth",
)

# User Profile API
router.register(
    "profiles",
    ProfileViewSet,
    basename="profiles",
)

# Subscription Plans API
router.register(
    "plans",
    SubscriptionPlanViewSet,
    basename="subscription-plans",
)

# User Subscriptions API
router.register(
    "subscriptions",
    SubscriptionViewSet,
    basename="subscriptions",
)

# Payment History API
router.register(
    "payments",
    PaymentViewSet,
    basename="payments",
)

# Backup Source APIs
router.register(
    "backup-sources",
    BackupSourceViewSet,
    basename="backup-sources",
)

# Backup Policy APIs
router.register(
    "backup-policies",
    BackupPolicyViewSet,
    basename="backup-policies",
)

# Backup Job APIs
router.register(
    "backup-jobs",
    BackupJobViewSet,
    basename="backup-jobs",
)

# Backup File APIs
router.register(
    "backup-files",
    BackupFileViewSet,
    basename="backup-files",
)

# Restore Job APIs
router.register(
    "restore-jobs",
    RestoreJobViewSet,
    basename="restore-jobs",
)

# Storage Usage API
router.register(
    "storage-usage",
    StorageUsageViewSet,
    basename="storage-usage",
)

# Admin: User Management API (staff only)
router.register(
    "admin/users",
    AdminUserViewSet,
    basename="admin-users",
)

# Admin: All Payments API (staff only)
router.register(
    "admin/payments",
    AdminPaymentViewSet,
    basename="admin-payments",
)

# Admin: Subscription Plan Management API (staff only)
router.register(
    "admin/plans",
    AdminSubscriptionPlanViewSet,
    basename="admin-plans",
)

urlpatterns = [

    # Stripe Webhook
    path(
        "stripe/webhook/",
        StripeWebhookView.as_view(),
        name="stripe-webhook",
    ),

    # All Router APIs
    path("", include(router.urls)),

]
