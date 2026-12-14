from urllib.parse import urlsplit

import environ
from django.core.exceptions import ImproperlyConfigured

from .base import *
from .celery_production import configure_production_celery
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

if not CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured(
        'Production requires explicit CSRF_TRUSTED_ORIGINS.'
    )

for origin in CSRF_TRUSTED_ORIGINS:
    parsed_origin = urlsplit(origin)
    try:
        port = parsed_origin.port
    except ValueError as error:
        raise ImproperlyConfigured(
            'Production CSRF_TRUSTED_ORIGINS must contain explicit HTTPS origins.'
        ) from error
    if (
        parsed_origin.scheme != 'https'
        or not parsed_origin.hostname
        or port is not None and not 1 <= port <= 65535
        or parsed_origin.path not in ('', '/')
        or parsed_origin.query
        or parsed_origin.fragment
        or parsed_origin.username
        or parsed_origin.password
        or '*' in parsed_origin.netloc
    ):
        raise ImproperlyConfigured(
            'Production CSRF_TRUSTED_ORIGINS must contain explicit HTTPS origins.'
        )

configure_google_oauth(globals(), env)
configure_production_celery(globals(), env)

R2_ENABLED = env.bool('R2_ENABLED', default=False)


def _r2_storage_options():
    required = {
        'endpoint_url': env.str('R2_ENDPOINT_URL', default='').strip(),
        'bucket_name': env.str('R2_BUCKET_NAME', default='').strip(),
        'access_key_id': env.str('R2_ACCESS_KEY_ID', default='').strip(),
        'secret_access_key': env.str('R2_SECRET_ACCESS_KEY', default='').strip(),
        'region_name': env.str('R2_REGION', default='').strip(),
    }
    if not all(required.values()):
        raise ImproperlyConfigured('Enabled R2 storage requires complete R2 configuration.')
    endpoint = urlsplit(required['endpoint_url'])
    try:
        port = endpoint.port
    except ValueError as error:
        raise ImproperlyConfigured('R2_ENDPOINT_URL must be an HTTPS origin without credentials.') from error
    if (
        endpoint.scheme != 'https'
        or not endpoint.hostname
        or port is not None and not 1 <= port <= 65535
        or endpoint.path not in ('', '/')
        or endpoint.query
        or endpoint.fragment
        or endpoint.username
        or endpoint.password
    ):
        raise ImproperlyConfigured('R2_ENDPOINT_URL must be an HTTPS origin without credentials.')
    if required['region_name'] != 'auto':
        raise ImproperlyConfigured('R2_REGION must be auto for Cloudflare R2.')
    return required

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'

# Heroku terminates TLS at its trusted routing layer and supplies this header.
# Do not reuse this setting behind an arbitrary proxy that does not remove
# client-provided X-Forwarded-Proto headers before forwarding requests.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
SECURE_REFERRER_POLICY = 'same-origin'

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'apps.core.storage.EcoTraceStaticFilesStorage',
    },
    'private_media': (
        {
            'BACKEND': 'apps.media_assets.storage.R2PrivateMediaStorage',
            'OPTIONS': _r2_storage_options(),
        }
        if R2_ENABLED
        else {
            'BACKEND': 'apps.media_assets.storage.UnavailablePrivateMediaStorage',
        }
    ),
}
