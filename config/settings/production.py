import environ
from django.core.exceptions import ImproperlyConfigured

from .base import *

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

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True