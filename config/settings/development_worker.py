"""Linux Compose-worker settings with a deliberately narrow local contract."""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *


def _required(name: str) -> str:
    value = os.environ.get(name, '').strip()
    if not value or value.startswith('<'):
        raise ImproperlyConfigured(f'{name} must be set for the local worker.')
    return value


SECRET_KEY = _required('DJANGO_SECRET_KEY')

POSTGRES_HOST = _required('ECOTRACE_POSTGRES_HOST')
REDIS_HOST = _required('ECOTRACE_REDIS_HOST')
if POSTGRES_HOST != 'postgres' or REDIS_HOST != 'redis':
    raise ImproperlyConfigured(
        'development_worker requires Compose service hosts postgres and redis.'
    )

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': _required('ECOTRACE_POSTGRES_DB'),
        'USER': _required('ECOTRACE_POSTGRES_USER'),
        'PASSWORD': _required('ECOTRACE_POSTGRES_PASSWORD'),
        'HOST': POSTGRES_HOST,
        'PORT': 5432,
    }
}

DEBUG = False
ALLOWED_HOSTS = ['localhost', '127.0.0.1']
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'
PRIVATE_MEDIA_ROOT = MEDIA_ROOT / 'private-postgres'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': PRIVATE_MEDIA_ROOT},
    },
}

CELERY_BROKER_URL = 'redis://redis:6379/0'
CELERY_RESULT_BACKEND = 'redis://redis:6379/1'
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_EAGER_PROPAGATES = True
