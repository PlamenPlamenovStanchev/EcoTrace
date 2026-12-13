"""Isolated settings for the local Playwright Chromium smoke suite."""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .base import *


E2E_ROOT = (BASE_DIR / '.e2e').resolve()
if E2E_ROOT.parent != BASE_DIR.resolve():
    raise ImproperlyConfigured('The E2E runtime directory must be project-owned.')

E2E_DATABASE_PATH = (E2E_ROOT / 'database.sqlite3').resolve()
if E2E_DATABASE_PATH.parent != E2E_ROOT:
    raise ImproperlyConfigured('The E2E database path must stay inside the E2E runtime directory.')

SECRET_KEY = 'ecotrace-e2e-only-not-for-production'
DEBUG = True
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver']

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': E2E_DATABASE_PATH,
    },
}

MEDIA_ROOT = E2E_ROOT / 'media'
MEDIA_URL = '/media/'
PRIVATE_MEDIA_ROOT = MEDIA_ROOT / 'private'
STATIC_ROOT = E2E_ROOT / 'staticfiles'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': PRIVATE_MEDIA_ROOT},
    },
}

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
    },
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'ecotrace-e2e',
    },
}

# The E2E server never loads .env or provider configuration. Keep all optional
# integrations local and inert even when a developer has them configured.
GOOGLE_OAUTH_ENABLED = False
CELERY_BROKER_URL = 'memory://'
CELERY_RESULT_BACKEND = 'cache+memory://'
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
