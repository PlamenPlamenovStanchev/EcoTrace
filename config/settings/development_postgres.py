"""Explicit local PostgreSQL integration settings.

This profile reads local infrastructure values from ``.local/compose.dev.env``
and optional application settings from the root ``.env``. It never reads
``DATABASE_URL`` and only accepts a loopback host, preventing an accidental
connection to Neon or another remote/production database.
"""

import environ
from django.core.exceptions import ImproperlyConfigured

from .base import *
from .oauth import configure_google_oauth


LOCAL_INFRA_ENV_FILE = BASE_DIR / '.local' / 'compose.dev.env'
env = environ.Env()
environ.Env.read_env(LOCAL_INFRA_ENV_FILE)
environ.Env.read_env(BASE_DIR / '.env')

configure_google_oauth(globals(), env)


def _required(name: str) -> str:
    value = env.str(name, default='').strip()
    if not value or value.startswith('<'):
        raise ImproperlyConfigured(f'{name} must be set in {LOCAL_INFRA_ENV_FILE}.')
    return value


SECRET_KEY = _required('DJANGO_SECRET_KEY')

POSTGRES_HOST = _required('ECOTRACE_POSTGRES_HOST')
if POSTGRES_HOST not in {'127.0.0.1', 'localhost'}:
    raise ImproperlyConfigured(
        'development_postgres only permits a loopback ECOTRACE_POSTGRES_HOST.'
    )

POSTGRES_PORT = env.int('ECOTRACE_POSTGRES_HOST_PORT', default=5433)
if not 1 <= POSTGRES_PORT <= 65535:
    raise ImproperlyConfigured('ECOTRACE_POSTGRES_HOST_PORT must be a valid TCP port.')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': _required('ECOTRACE_POSTGRES_DB'),
        'USER': _required('ECOTRACE_POSTGRES_USER'),
        'PASSWORD': _required('ECOTRACE_POSTGRES_PASSWORD'),
        'HOST': POSTGRES_HOST,
        'PORT': POSTGRES_PORT,
    }
}

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

DEBUG = True
ALLOWED_HOSTS = ['localhost', '127.0.0.1']

MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'
# This maps to /app/media/private-postgres for the future Linux worker.
PRIVATE_MEDIA_ROOT = MEDIA_ROOT / 'private-postgres'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
        'OPTIONS': {'location': PRIVATE_MEDIA_ROOT},
    },
}

REDIS_HOST = _required('ECOTRACE_REDIS_HOST')
if REDIS_HOST not in {'127.0.0.1', 'localhost'}:
    raise ImproperlyConfigured(
        'development_postgres only permits a loopback ECOTRACE_REDIS_HOST.'
    )
REDIS_PORT = env.int('ECOTRACE_REDIS_HOST_PORT', default=6380)
if not 1 <= REDIS_PORT <= 65535:
    raise ImproperlyConfigured('ECOTRACE_REDIS_HOST_PORT must be a valid TCP port.')

CELERY_BROKER_URL = f'redis://{REDIS_HOST}:{REDIS_PORT}/0'
CELERY_RESULT_BACKEND = f'redis://{REDIS_HOST}:{REDIS_PORT}/1'
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_PROCESSING_DISPATCH_ENABLED = True
