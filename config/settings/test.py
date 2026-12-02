import os

os.environ.setdefault(
    "DJANGO_SECRET_KEY",
    "test-only-secret-not-for-production-12345678901234567890",
)

from .base import *

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]