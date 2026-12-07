import os
import hashlib
from datetime import timedelta

import boto3
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F
from django.utils import timezone


# ==========================================
# COMMON EMAIL FUNCTION
# ==========================================

def send_project_email(subject, message, recipient):

    recipient = recipient.strip().lower()

    sent_count = send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
        fail_silently=False,
    )

    if sent_count != 1:
        raise RuntimeError("Email backend did not send the message.")

    return sent_count


# ==========================================
# SEND OTP EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_email_task(subject, message, recipient):

    return send_project_email(
        subject,
        message,
        recipient,
    )


# ==========================================
# ACCOUNT CREATED EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_welcome_email_task(name, email):

    subject = "Welcome to Automated Cloud Backup System"

    message = f"""
Hello {name},

Congratulations!

Your email has been successfully verified.
Your Automated Cloud Backup System account has been created successfully.

You can now log in to your account and connect your first backup source.

Thank you for choosing Automated Cloud Backup System!

Automated Cloud Backup System Team
"""

    return send_project_email(
        subject,
        message,
        email,
    )


# ==========================================
# PASSWORD RESET CONFIRMATION EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_password_reset_confirmation_task(name, email):

    subject = "Password Reset Successful - Automated Cloud Backup System"

    message = f"""
Hello {name},

Your Automated Cloud Backup System account password
has been reset successfully.

You can now log in using your new password.

If you did not make this change,
please contact us immediately.

Thank you,
Automated Cloud Backup System Team
"""

    return send_project_email(
        subject,
        message,
        email,
    )


# ==========================================
# LOGIN NOTIFICATION EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_login_notification_task(name, email):

    subject = "New Login - Automated Cloud Backup System"

    message = f"""
Hello {name},

A login to your Automated Cloud Backup System account
was recently detected.

If this was you, no action is required.

If you did not log in,
please reset your password immediately.

Thank you,
Automated Cloud Backup System Team
"""

    return send_project_email(
        subject,
        message,
        email,
    )


# ==========================================
# SUBSCRIPTION CONFIRMATION EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_subscription_notification_task(name, email, plan_name):

    subject = "Subscription Activated - Automated Cloud Backup System"

    message = f"""
Hello {name},

Congratulations!

Your Automated Cloud Backup System subscription
has been activated successfully.

Subscription Plan: {plan_name}

You can now use your subscription benefits,
including automated backups, scheduling and file restoration.

Thank you for choosing Automated Cloud Backup System!

Automated Cloud Backup System Team
"""

    return send_project_email(
        subject,
        message,
        email,
    )


# ==========================================
# PAYMENT SUCCESS EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_payment_success_email_task(
    name,
    email,
    plan_name,
    amount,
    currency,
    billing_interval,
):
    subject = "Payment Successful - Automated Cloud Backup System"

    message = f"""
Hello {name},

Your payment was successful and your subscription is active.

Plan: {plan_name}
Amount paid: {currency} {amount}
Billing interval: {billing_interval}

Thank you for choosing Automated Cloud Backup System.

Automated Cloud Backup System Team
"""

    return send_project_email(subject, message, email)


# ==========================================
# BACKUP SUCCESS EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_backup_success_email_task(name, email, source_name, file_count):

    subject = "Backup Completed - Automated Cloud Backup System"

    message = f"""
Hello {name},

Your scheduled backup for "{source_name}" has completed successfully.

Files backed up: {file_count}

Thank you for using Automated Cloud Backup System.

Automated Cloud Backup System Team
"""

    return send_project_email(subject, message, email)


# ==========================================
# BACKUP FAILURE EMAIL
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_backup_failure_email_task(name, email, source_name, error_message):

    subject = "Backup Failed - Automated Cloud Backup System"

    message = f"""
Hello {name},

Your scheduled backup for "{source_name}" could not be completed.

Reason: {error_message}

Please check your backup source and try again. If the problem continues,
contact support.

Automated Cloud Backup System Team
"""

    return send_project_email(subject, message, email)


# ==========================================
# S3 CLIENT HELPER
# ==========================================

def _s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
    )


def _hash_file(file_path):
    hasher = hashlib.sha256()
    with open(file_path, "rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


# ==========================================
# RUN SCHEDULED BACKUP TASK (Celery Beat)
# ==========================================

@shared_task
def run_scheduled_backup_task():
    from .models import BackupPolicy, BackupJob

    now = timezone.now()

    due_policies = BackupPolicy.objects.filter(
        is_active=True,
        source__is_active=True,
    )

    frequency_intervals = {
        BackupPolicy.Frequency.HOURLY: timedelta(hours=1),
        BackupPolicy.Frequency.DAILY: timedelta(days=1),
        BackupPolicy.Frequency.WEEKLY: timedelta(weeks=1),
    }

    dispatched = 0

    for policy in due_policies:
        interval = frequency_intervals[policy.frequency]

        if policy.last_run_at and (now - policy.last_run_at) < interval:
            continue

        job = BackupJob.objects.create(
            source=policy.source,
            policy=policy,
        )
        policy.last_run_at = now
        policy.save(update_fields=["last_run_at"])

        scan_backup_source_task.delay(job.id)
        dispatched += 1

    return dispatched


# ==========================================
# SCAN BACKUP SOURCE TASK
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def scan_backup_source_task(job_id):
    from .models import BackupJob, BackupFile, FileVersion

    job = BackupJob.objects.select_related("source", "source__user").get(id=job_id)
    job.status = BackupJob.Status.RUNNING
    job.started_at = timezone.now()
    job.save(update_fields=["status", "started_at"])

    try:
        new_or_changed = []

        for root, _dirs, files in os.walk(job.source.source_path):
            for filename in files:
                full_path = os.path.join(root, filename)
                file_hash = _hash_file(full_path)

                latest = (
                    BackupFile.objects.filter(
                        job__source=job.source,
                        file_name=filename,
                    )
                    .order_by("-created_at")
                    .first()
                )

                if latest and latest.file_hash == file_hash:
                    continue

                new_or_changed.append((full_path, filename, file_hash))

        for full_path, filename, file_hash in new_or_changed:
            create_incremental_backup_task(job.id, full_path, filename, file_hash)

        job.status = BackupJob.Status.SUCCESS
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "completed_at"])

        send_backup_success_email_task.delay(
            job.source.user.get_full_name() or job.source.user.username,
            job.source.user.email,
            job.source.name,
            len(new_or_changed),
        )

    except Exception as exc:
        job.status = BackupJob.Status.FAILED
        job.error_message = str(exc)
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at"])

        send_backup_failure_email_task.delay(
            job.source.user.get_full_name() or job.source.user.username,
            job.source.user.email,
            job.source.name,
            str(exc),
        )
        raise

    return len(new_or_changed)


# ==========================================
# CREATE INCREMENTAL BACKUP
# ==========================================

def create_incremental_backup_task(job_id, full_path, filename, file_hash):
    from .models import BackupJob, BackupFile, FileVersion, StorageUsage

    job = BackupJob.objects.get(id=job_id)
    file_size = os.path.getsize(full_path)

    backup_file = BackupFile.objects.filter(
        job__source=job.source,
        file_name=filename,
    ).order_by("-created_at").first()

    version_number = 1
    if backup_file:
        version_number = backup_file.versions.count() + 1

    file_key = (
        f"{settings.BACKUP_STORAGE_PREFIX}/"
        f"{job.source.user_id}/{job.source.id}/{filename}.v{version_number}"
    )

    new_backup_file = BackupFile.objects.create(
        job=job,
        file_name=filename,
        file_key=file_key,
        file_size=file_size,
        content_type="",
        file_hash=file_hash,
    )

    FileVersion.objects.create(
        backup_file=new_backup_file,
        version_number=version_number,
        file_key=file_key,
        file_size=file_size,
        file_hash=file_hash,
    )

    size_mb = max(1, file_size // (1024 * 1024))
    StorageUsage.objects.filter(user=job.source.user).update(
        used_storage_mb=F("used_storage_mb") + size_mb
    )

    upload_backup_to_s3_task.delay(new_backup_file.id, full_path)

    return new_backup_file.id


# ==========================================
# UPLOAD BACKUP TO S3
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def upload_backup_to_s3_task(backup_file_id, full_path):
    from .models import BackupFile

    backup_file = BackupFile.objects.get(id=backup_file_id)

    client = _s3_client()
    client.upload_file(
        full_path,
        settings.AWS_STORAGE_BUCKET_NAME,
        backup_file.file_key,
    )

    verify_backup_task.delay(backup_file_id)

    return backup_file.file_key


# ==========================================
# VERIFY BACKUP TASK
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def verify_backup_task(backup_file_id):
    from .models import BackupFile

    backup_file = BackupFile.objects.get(id=backup_file_id)

    client = _s3_client()
    response = client.head_object(
        Bucket=settings.AWS_STORAGE_BUCKET_NAME,
        Key=backup_file.file_key,
    )

    return response["ContentLength"] == backup_file.file_size


# ==========================================
# RESTORE BACKUP TASK
# ==========================================

@shared_task(
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def restore_backup_task(restore_job_id, destination_path):
    from .models import RestoreJob

    restore_job = RestoreJob.objects.select_related(
        "backup_file", "user",
    ).get(id=restore_job_id)

    restore_job.status = RestoreJob.Status.RUNNING
    restore_job.save(update_fields=["status"])

    try:
        file_key = (
            restore_job.file_version.file_key
            if restore_job.file_version
            else restore_job.backup_file.file_key
        )

        client = _s3_client()
        os.makedirs(os.path.dirname(destination_path), exist_ok=True)
        client.download_file(
            settings.AWS_STORAGE_BUCKET_NAME,
            file_key,
            destination_path,
        )

        restore_job.status = RestoreJob.Status.SUCCESS
        restore_job.completed_at = timezone.now()
        restore_job.save(update_fields=["status", "completed_at"])

    except Exception as exc:
        restore_job.status = RestoreJob.Status.FAILED
        restore_job.error_message = str(exc)
        restore_job.completed_at = timezone.now()
        restore_job.save(update_fields=["status", "error_message", "completed_at"])
        raise

    return destination_path
