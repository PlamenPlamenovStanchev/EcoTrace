"""Minimal settings for offline backup management commands.

This module deliberately does not import ``production`` and never reads
``DATABASE_URL``.  Backup commands do not use Django ORM; an in-memory
database prevents an accidental application-database connection if a future
import touches Django's default connection.
"""

from .base import *


SECRET_KEY = "ecotrace-backup-settings-only-not-for-web-use"
DEBUG = False
ALLOWED_HOSTS = []

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    },
}

# Backup commands call the R2 S3 client directly with dedicated credentials.
R2_ENABLED = False
CELERY_PROCESSING_DISPATCH_ENABLED = False
