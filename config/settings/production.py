from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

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

# Keep the shared base list unchanged: WhiteNoise only serves the collected
# production static tree and belongs directly after Django's security layer.
MIDDLEWARE = [
    MIDDLEWARE[0],
    'whitenoise.middleware.WhiteNoiseMiddleware',
    *MIDDLEWARE[1:],
]

_STRICT_DATABASE_TLS_OPTIONS = {
    'sslmode': 'verify-full',
    'sslrootcert': 'system',
    'channel_binding': 'require',
}


def _trusted_ca_bundle() -> str:
    """Return certifi's packaged CA bundle after a readable-file check."""
    try:
        import certifi

        ca_bundle = Path(certifi.where())
        with ca_bundle.open('rb') as bundle_file:
            if not bundle_file.read(1):
                raise OSError('CA bundle is empty.')
    except (ImportError, OSError, TypeError, ValueError) as error:
        raise ImproperlyConfigured(
            'Production trusted CA bundle is unavailable.'
        ) from error
    return str(ca_bundle)


def _production_database_config():
    """Parse and fail closed on the database TLS contract.

    django-environ maps URL query parameters into Django's database OPTIONS.
    Validate the raw query too, because its parser otherwise retains only the
    first duplicate value and would hide a conflicting TLS parameter.
    """
    database_url = env.str('DATABASE_URL')
    query_options = {}
    for name, value in parse_qsl(
        urlsplit(database_url).query,
        keep_blank_values=True,
    ):
        normalized_name = name.lower()
        if normalized_name in _STRICT_DATABASE_TLS_OPTIONS:
            if normalized_name in query_options:
                raise ImproperlyConfigured(
                    'Production DATABASE_URL must contain one strict TLS value per setting.'
                )
            query_options[normalized_name] = value

    database_config = environ.Env.db_url_config(database_url)
    if database_config.get('ENGINE') != 'django.db.backends.postgresql':
        raise ImproperlyConfigured('Production requires PostgreSQL.')

    if query_options != _STRICT_DATABASE_TLS_OPTIONS:
        raise ImproperlyConfigured(
            'Production DATABASE_URL must enforce strict TLS verification.'
        )

    effective_options = database_config.get('OPTIONS', {})
    if any(
        effective_options.get(name) != value
        for name, value in _STRICT_DATABASE_TLS_OPTIONS.items()
    ):
        raise ImproperlyConfigured(
            'Production DATABASE_URL TLS options are not effective as required.'
        )
    effective_options['sslrootcert'] = _trusted_ca_bundle()
    return database_config


DATABASES = {
    'default': _production_database_config(),
}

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

# An enabled feature still requires explicit runtime configuration before any
# external call can be made.  Defaults keep the production application fully
# independent of OpenRouter and a local ChromaDB installation.
INTELLIGENCE_ENABLED = env.bool('INTELLIGENCE_ENABLED', default=False)
INTELLIGENCE_KNOWLEDGE_BASE_PATH = env.path(
    'INTELLIGENCE_KNOWLEDGE_BASE_PATH',
    default=BASE_DIR / 'var' / 'intelligence' / 'knowledge-base',
)
INTELLIGENCE_OPENROUTER_MODEL = env.str('INTELLIGENCE_OPENROUTER_MODEL', default='').strip()
INTELLIGENCE_OPENROUTER_TIMEOUT_SECONDS = env.int(
    'INTELLIGENCE_OPENROUTER_TIMEOUT_SECONDS', default=10
)
INTELLIGENCE_OPENROUTER_MAX_TOKENS = env.int('INTELLIGENCE_OPENROUTER_MAX_TOKENS', default=400)
INTELLIGENCE_MAX_STEPS = env.int('INTELLIGENCE_MAX_STEPS', default=12)
INTELLIGENCE_MAX_TOOL_CALLS = env.int('INTELLIGENCE_MAX_TOOL_CALLS', default=8)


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
