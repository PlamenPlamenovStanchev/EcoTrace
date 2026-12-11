import environ
from django.core.exceptions import ImproperlyConfigured

from .base import *
from .oauth import configure_google_oauth

env = environ.Env()

SECRET_KEY = env.str('SECRET_KEY')

if not SECRET_KEY.strip():
    raise ImproperlyConfigured(
        'SECRET_KEY must not be empty.'
    )

DEBUG = False

ALLOWED_HOSTS = [
    host.strip()
    for host in env.list('ALLOWED_HOSTS')
    if host.strip()
]

if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        'Production requires explicit ALLOWED_HOSTS.'
    )

DATABASES = {
    'default': env.db('DATABASE_URL'),
}

if (
    DATABASES['default']['ENGINE']
    != 'django.db.backends.postgresql'
):
    raise ImproperlyConfigured(
        'Production requires PostgreSQL.'
    )

CSRF_TRUSTED_ORIGINS = env.list(
    'CSRF_TRUSTED_ORIGINS',
    default=[],
)

configure_google_oauth(globals(), env)

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# R2 integration must replace only this alias with an approved S3-compatible,
# private backend. It intentionally has no local fallback in production.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.UnavailablePrivateMediaStorage',
    },
}
