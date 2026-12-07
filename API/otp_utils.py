import hmac
import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache

OTP_LENGTH = 6
OTP_TTL_SECONDS = 300
RESEND_COOLDOWN_SECONDS = 60
MAX_OTP_ATTEMPTS = 5

REGISTRATION_OTP_PREFIX = "registration_otp"
REGISTRATION_DATA_PREFIX = "registration_data"
RESET_OTP_PREFIX = "reset_otp"
RESEND_COOLDOWN_PREFIX = "otp_resend_cooldown"
ATTEMPTS_PREFIX = "otp_attempts"


# ==============================
# OTP GENERATION AND HASHING
# ==============================

def generate_otp():
    return "".join(
        secrets.choice("0123456789")
        for _ in range(OTP_LENGTH)
    )


def _hash_otp(otp, email):
    message = f"{email.lower()}:{otp}".encode()
    return hmac.new(
        settings.SECRET_KEY.encode(),
        message,
        hashlib.sha256,
    ).hexdigest()


def _cache_key(prefix, email):
    return f"{prefix}:{email.lower()}"


# ==============================
# REGISTRATION OTP
# ==============================

def store_registration_otp(email, otp, registration_data):
    cache.set(
        _cache_key(REGISTRATION_OTP_PREFIX, email),
        _hash_otp(otp, email),
        timeout=OTP_TTL_SECONDS,
    )
    cache.set(
        _cache_key(REGISTRATION_DATA_PREFIX, email),
        registration_data,
        timeout=OTP_TTL_SECONDS,
    )
    cache.set(
        _cache_key(RESEND_COOLDOWN_PREFIX, email),
        True,
        timeout=RESEND_COOLDOWN_SECONDS,
    )
    cache.delete(_cache_key(ATTEMPTS_PREFIX, email))


def get_registration_data(email):
    return cache.get(_cache_key(REGISTRATION_DATA_PREFIX, email))


def verify_registration_otp(email, otp):
    return _verify_otp(REGISTRATION_OTP_PREFIX, email, otp)


def clear_registration_otp(email):
    cache.delete(_cache_key(REGISTRATION_OTP_PREFIX, email))
    cache.delete(_cache_key(REGISTRATION_DATA_PREFIX, email))
    cache.delete(_cache_key(ATTEMPTS_PREFIX, email))


# ==============================
# PASSWORD RESET OTP
# ==============================

def store_reset_otp(email, otp):
    cache.set(
        _cache_key(RESET_OTP_PREFIX, email),
        _hash_otp(otp, email),
        timeout=OTP_TTL_SECONDS,
    )
    cache.set(
        _cache_key(RESEND_COOLDOWN_PREFIX, email),
        True,
        timeout=RESEND_COOLDOWN_SECONDS,
    )
    cache.delete(_cache_key(ATTEMPTS_PREFIX, email))


def verify_reset_otp(email, otp):
    return _verify_otp(RESET_OTP_PREFIX, email, otp)


def clear_reset_otp(email):
    cache.delete(_cache_key(RESET_OTP_PREFIX, email))
    cache.delete(_cache_key(ATTEMPTS_PREFIX, email))


# ==============================
# RESEND COOLDOWN
# ==============================

def can_resend_otp(email):
    return cache.get(_cache_key(RESEND_COOLDOWN_PREFIX, email)) is None


def start_resend_cooldown(email):
    cache.set(
        _cache_key(RESEND_COOLDOWN_PREFIX, email),
        True,
        timeout=RESEND_COOLDOWN_SECONDS,
    )


# ==============================
# SHARED VERIFICATION LOGIC
# ==============================

def _verify_otp(prefix, email, otp):
    attempts_key = _cache_key(ATTEMPTS_PREFIX, email)
    attempts = cache.get(attempts_key, 0)

    if attempts >= MAX_OTP_ATTEMPTS:
        return False, "Maximum OTP attempts exceeded. Please request a new OTP."

    stored_hash = cache.get(_cache_key(prefix, email))

    if stored_hash is None:
        return False, "OTP has expired. Please request a new one."

    if not hmac.compare_digest(stored_hash, _hash_otp(otp, email)):
        cache.set(
            attempts_key,
            attempts + 1,
            timeout=OTP_TTL_SECONDS,
        )
        return False, "Invalid OTP."

    return True, None
