from django.contrib import admin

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
    AuditLog,
)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "country", "created_at")
    search_fields = ("user__username", "user__email")


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "billing_interval", "storage_limit_mb", "is_active")
    list_filter = ("billing_interval", "is_active")


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "status", "start_date", "end_date")
    list_filter = ("status",)
    search_fields = ("user__username", "user__email")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("user", "subscription", "amount", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("user__username", "user__email")


@admin.register(BackupSource)
class BackupSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "source_path", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "user__username")


@admin.register(BackupPolicy)
class BackupPolicyAdmin(admin.ModelAdmin):
    list_display = ("source", "frequency", "is_active", "last_run_at")
    list_filter = ("frequency", "is_active")


@admin.register(BackupJob)
class BackupJobAdmin(admin.ModelAdmin):
    list_display = ("source", "status", "started_at", "completed_at")
    list_filter = ("status",)


@admin.register(BackupFile)
class BackupFileAdmin(admin.ModelAdmin):
    list_display = ("file_name", "job", "file_size", "created_at")
    search_fields = ("file_name", "file_key")


@admin.register(FileVersion)
class FileVersionAdmin(admin.ModelAdmin):
    list_display = ("backup_file", "version_number", "file_size", "created_at")


@admin.register(StorageUsage)
class StorageUsageAdmin(admin.ModelAdmin):
    list_display = ("user", "used_storage_mb", "updated_at")


@admin.register(RestoreJob)
class RestoreJobAdmin(admin.ModelAdmin):
    list_display = ("user", "backup_file", "status", "requested_at", "completed_at")
    list_filter = ("status",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("user", "action", "created_at")
    search_fields = ("action", "description")
