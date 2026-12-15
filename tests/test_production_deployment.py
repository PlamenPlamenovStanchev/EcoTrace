"""Focused production deployment-contract tests using synthetic settings inputs."""

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import certifi
import pytest
from django.core.exceptions import ImproperlyConfigured


PRODUCTION_ENVIRONMENT_KEYS = (
    'SECRET_KEY',
    'ALLOWED_HOSTS',
    'CSRF_TRUSTED_ORIGINS',
    'DATABASE_URL',
    'GOOGLE_OAUTH_ENABLED',
    'GOOGLE_OAUTH_CLIENT_ID',
    'GOOGLE_OAUTH_CLIENT_SECRET',
    'R2_ENABLED',
    'R2_ENDPOINT_URL',
    'R2_BUCKET_NAME',
    'R2_ACCESS_KEY_ID',
    'R2_SECRET_ACCESS_KEY',
    'R2_REGION',
    'CELERY_PROCESSING_DISPATCH_ENABLED',
    'CELERY_BROKER_URL',
)

STANDARD_STATICFILES_BACKEND = 'django.contrib.staticfiles.storage.StaticFilesStorage'
STRICT_DATABASE_OPTIONS = {
    'sslmode': 'verify-full',
    'sslrootcert': 'system',
    'channel_binding': 'require',
}
STRICT_DATABASE_URL = (
    'postgresql://user:password@db.example.test/ecotrace?'
    'sslmode=verify-full&sslrootcert=system&channel_binding=require'
)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHILD_PLATFORM_ENVIRONMENT_KEYS = ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP')

PROFILE_PROBE = """
import importlib
import json
import os
import sys
from pathlib import Path

module_name = os.environ['ECOTRACE_SETTINGS_PROFILE']
base = importlib.import_module('config.settings.base')
base.BASE_DIR = Path(os.environ['ECOTRACE_SETTINGS_ROOT'])
base.INSTALLED_APPS = list(base.INSTALLED_APPS)
if module_name == 'config.settings.testing_google_oauth':
    sys.modules.pop('config.settings.testing', None)
settings = importlib.import_module(module_name)
print(json.dumps({
    'staticfiles_backend': settings.STORAGES['staticfiles']['BACKEND'],
    'database_engine': settings.DATABASES['default']['ENGINE'],
    'google_oauth_enabled': settings.GOOGLE_OAUTH_ENABLED,
    'celery_task_always_eager': settings.CELERY_TASK_ALWAYS_EAGER,
    'celery_broker_url': settings.CELERY_BROKER_URL,
    'celery_processing_dispatch_enabled': settings.CELERY_PROCESSING_DISPATCH_ENABLED,
}, sort_keys=True))
"""


def _production_values(**overrides):
    values = {
        'SECRET_KEY': 'synthetic-production-secret',
        'ALLOWED_HOSTS': 'app.example.test',
        'CSRF_TRUSTED_ORIGINS': 'https://app.example.test',
        'DATABASE_URL': STRICT_DATABASE_URL,
        'GOOGLE_OAUTH_ENABLED': 'False',
    }
    values.update(overrides)
    return values


def _load_production_settings(monkeypatch, **overrides):
    for key in PRODUCTION_ENVIRONMENT_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in _production_values(**overrides).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delitem(sys.modules, 'config.settings.production', raising=False)
    return importlib.import_module('config.settings.production')


def _write_synthetic_profile_files(profile_root, module_name):
    profile_root.mkdir()
    if module_name == 'config.settings.development':
        (profile_root / '.env').write_text(
            'SECRET_KEY=synthetic-development-secret\nDEBUG=True\n',
            encoding='utf-8',
        )
    elif module_name == 'config.settings.development_postgres':
        infrastructure_directory = profile_root / '.local'
        infrastructure_directory.mkdir()
        (infrastructure_directory / 'compose.dev.env').write_text(
            '\n'.join(
                (
                    'DJANGO_SECRET_KEY=synthetic-postgres-secret',
                    'ECOTRACE_POSTGRES_DB=ecotrace_test',
                    'ECOTRACE_POSTGRES_USER=ecotrace_test',
                    'ECOTRACE_POSTGRES_PASSWORD=synthetic-postgres-password',
                    'ECOTRACE_POSTGRES_HOST=127.0.0.1',
                    'ECOTRACE_REDIS_HOST=127.0.0.1',
                )
            ),
            encoding='utf-8',
        )


def _load_profile_in_subprocess(tmp_path, module_name):
    profile_root = tmp_path / module_name.rsplit('.', maxsplit=1)[-1]
    _write_synthetic_profile_files(profile_root, module_name)
    environment = {
        'PYTHONPATH': str(PROJECT_ROOT),
        'PYTHONDONTWRITEBYTECODE': '1',
        'PYTHONNOUSERSITE': '1',
        'ECOTRACE_SETTINGS_PROFILE': module_name,
        'ECOTRACE_SETTINGS_ROOT': str(profile_root),
    }
    for key in CHILD_PLATFORM_ENVIRONMENT_KEYS:
        value = os.environ.get(key)
        if value is not None:
            environment[key] = value

    completed = subprocess.run(
        [sys.executable, '-c', PROFILE_PROBE],
        cwd=profile_root,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f'Settings probe failed for {module_name} with exit code {completed.returncode}.'
        )
    return json.loads(completed.stdout)


def test_production_requires_secret_hosts_database_and_csrf_origins(monkeypatch):
    for override, message in (
        ({'SECRET_KEY': ''}, 'SECRET_KEY'),
        ({'ALLOWED_HOSTS': '*'}, 'ALLOWED_HOSTS'),
        ({'DATABASE_URL': 'sqlite:///not-production.sqlite3'}, 'PostgreSQL'),
        ({'CSRF_TRUSTED_ORIGINS': ''}, 'CSRF_TRUSTED_ORIGINS'),
        ({'CSRF_TRUSTED_ORIGINS': 'http://app.example.test'}, 'HTTPS origins'),
    ):
        with monkeypatch.context() as isolated_environment:
            with pytest.raises(ImproperlyConfigured, match=message):
                _load_production_settings(isolated_environment, **override)


def test_production_enables_secure_transport_and_cookie_policy(monkeypatch):
    settings = _load_production_settings(monkeypatch)
    from config.settings import base

    assert settings.DEBUG is False
    assert settings.MIDDLEWARE[:2] == [
        'django.middleware.security.SecurityMiddleware',
        'whitenoise.middleware.WhiteNoiseMiddleware',
    ]
    assert settings.MIDDLEWARE.count('whitenoise.middleware.WhiteNoiseMiddleware') == 1
    assert 'whitenoise.middleware.WhiteNoiseMiddleware' not in base.MIDDLEWARE
    assert settings.DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql'
    assert {
        name: settings.DATABASES['default']['OPTIONS'][name]
        for name in ('sslmode', 'channel_binding')
    } == {
        'sslmode': STRICT_DATABASE_OPTIONS['sslmode'],
        'channel_binding': STRICT_DATABASE_OPTIONS['channel_binding'],
    }
    assert settings.DATABASES['default']['OPTIONS']['sslrootcert'] == certifi.where()
    assert Path(certifi.where()).is_file()
    assert settings.SESSION_COOKIE_SECURE is True
    assert settings.CSRF_COOKIE_SECURE is True
    assert settings.SESSION_COOKIE_SAMESITE == 'Lax'
    assert settings.CSRF_COOKIE_SAMESITE == 'Lax'
    assert settings.SECURE_SSL_REDIRECT is True
    assert settings.SECURE_PROXY_SSL_HEADER == ('HTTP_X_FORWARDED_PROTO', 'https')
    assert settings.SECURE_HSTS_SECONDS == 31536000
    assert settings.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
    assert settings.SECURE_HSTS_PRELOAD is False


@pytest.mark.parametrize(
    ('database_url', 'message'),
    [
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-full&sslrootcert=system',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-full&channel_binding=require',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslrootcert=system&channel_binding=require',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=require&sslrootcert=system&channel_binding=require',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-ca&sslrootcert=system&channel_binding=require',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-full&sslrootcert=system&channel_binding=prefer',
            'strict TLS verification',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-full&sslmode=require&sslrootcert=system&'
            'channel_binding=require',
            'one strict TLS value per setting',
        ),
        (
            'postgresql://user:password@db.example.test/ecotrace?'
            'sslmode=verify-full&sslrootcert=custom-ca&channel_binding=require',
            'strict TLS verification',
        ),
    ],
)
def test_production_rejects_missing_weaker_or_conflicting_database_tls(
    monkeypatch,
    database_url,
    message,
):
    with pytest.raises(ImproperlyConfigured, match=message):
        _load_production_settings(monkeypatch, DATABASE_URL=database_url)


@pytest.mark.parametrize(
    'ca_bundle_kind',
    ('missing', 'directory'),
)
def test_production_rejects_missing_or_unreadable_certifi_ca_bundle(
    monkeypatch,
    tmp_path,
    ca_bundle_kind,
):
    ca_bundle = tmp_path / 'missing-ca.pem'
    if ca_bundle_kind == 'directory':
        ca_bundle = tmp_path
    monkeypatch.setattr(certifi, 'where', lambda: str(ca_bundle))

    with pytest.raises(ImproperlyConfigured, match='trusted CA bundle'):
        _load_production_settings(monkeypatch)


def test_production_uses_fail_closed_private_storage_and_vite_safe_static_storage(monkeypatch):
    settings = _load_production_settings(monkeypatch)

    assert settings.STORAGES['private_media']['BACKEND'] == (
        'apps.media_assets.storage.UnavailablePrivateMediaStorage'
    )
    assert settings.STORAGES['staticfiles']['BACKEND'] == (
        'apps.core.storage.EcoTraceStaticFilesStorage'
    )
    assert settings.CELERY_PROCESSING_DISPATCH_ENABLED is False
    assert settings.CELERY_BROKER_URL == 'disabled://'
    assert settings.CELERY_TASK_ALWAYS_EAGER is False
    assert settings.CELERY_RESULT_BACKEND is None


def test_production_enables_only_verified_upstash_broker_configuration(monkeypatch):
    settings = _load_production_settings(
        monkeypatch,
        CELERY_PROCESSING_DISPATCH_ENABLED='True',
        CELERY_BROKER_URL=(
            'rediss://:synthetic-token@regional-broker.upstash.io:6379/0'
        ),
    )

    assert settings.CELERY_PROCESSING_DISPATCH_ENABLED is True
    assert settings.CELERY_BROKER_URL.startswith('rediss://')
    assert settings.CELERY_TASK_ALWAYS_EAGER is False
    assert settings.CELERY_RESULT_BACKEND is None


def test_production_enables_private_r2_storage_only_with_complete_valid_configuration(monkeypatch):
    settings = _load_production_settings(
        monkeypatch,
        R2_ENABLED='True',
        R2_ENDPOINT_URL='https://account-id.r2.cloudflarestorage.com',
        R2_BUCKET_NAME='ecotrace-private-media',
        R2_ACCESS_KEY_ID='synthetic-access-key',
        R2_SECRET_ACCESS_KEY='synthetic-secret-key',
        R2_REGION='auto',
    )

    assert settings.STORAGES['private_media'] == {
        'BACKEND': 'apps.media_assets.storage.R2PrivateMediaStorage',
        'OPTIONS': {
            'endpoint_url': 'https://account-id.r2.cloudflarestorage.com',
            'bucket_name': 'ecotrace-private-media',
            'access_key_id': 'synthetic-access-key',
            'secret_access_key': 'synthetic-secret-key',
            'region_name': 'auto',
        },
    }


@pytest.mark.parametrize(
    'overrides, message',
    [
        ({'R2_ENABLED': 'True'}, 'complete R2 configuration'),
        (
            {
                'R2_ENABLED': 'True',
                'R2_ENDPOINT_URL': 'http://account-id.r2.cloudflarestorage.com',
                'R2_BUCKET_NAME': 'ecotrace-private-media',
                'R2_ACCESS_KEY_ID': 'synthetic-access-key',
                'R2_SECRET_ACCESS_KEY': 'synthetic-secret-key',
                'R2_REGION': 'auto',
            },
            'HTTPS origin',
        ),
        (
            {
                'R2_ENABLED': 'True',
                'R2_ENDPOINT_URL': 'https://account-id.r2.cloudflarestorage.com',
                'R2_BUCKET_NAME': 'ecotrace-private-media',
                'R2_ACCESS_KEY_ID': 'synthetic-access-key',
                'R2_SECRET_ACCESS_KEY': 'synthetic-secret-key',
                'R2_REGION': 'us-east-1',
            },
            'R2_REGION',
        ),
    ],
)
def test_production_rejects_invalid_enabled_r2_configuration(monkeypatch, overrides, message):
    with pytest.raises(ImproperlyConfigured, match=message):
        _load_production_settings(monkeypatch, **overrides)


def test_vite_static_assets_keep_their_build_hashes():
    from apps.core.storage import EcoTraceStaticFilesStorage

    storage = object.__new__(EcoTraceStaticFilesStorage)

    assert storage.hashed_name('frontend/manifest.json') == 'frontend/manifest.json'
    assert (
        storage.hashed_name('frontend/assets/main-rXAM7syc.js')
        == 'frontend/assets/main-rXAM7syc.js'
    )


def test_non_production_profiles_retain_effective_static_storage_and_isolation(
    tmp_path,
):
    environment_before = dict(os.environ)
    development = _load_profile_in_subprocess(
        tmp_path,
        'config.settings.development',
    )
    development_postgres = _load_profile_in_subprocess(
        tmp_path,
        'config.settings.development_postgres',
    )
    testing = _load_profile_in_subprocess(tmp_path, 'config.settings.testing')
    testing_google_oauth = _load_profile_in_subprocess(
        tmp_path,
        'config.settings.testing_google_oauth',
    )
    e2e = _load_profile_in_subprocess(tmp_path, 'config.settings.e2e')

    for settings in (
        development,
        development_postgres,
        testing,
        testing_google_oauth,
        e2e,
    ):
        assert settings['staticfiles_backend'] == STANDARD_STATICFILES_BACKEND
        assert settings['staticfiles_backend'] != (
            'apps.core.storage.EcoTraceStaticFilesStorage'
        )

    assert development['database_engine'] == 'django.db.backends.sqlite3'
    assert development['celery_broker_url'] == 'memory://'
    assert development['celery_processing_dispatch_enabled'] is False
    assert development_postgres['database_engine'] == 'django.db.backends.postgresql'
    assert development_postgres['celery_broker_url'].startswith('redis://127.0.0.1:')
    assert development_postgres['celery_processing_dispatch_enabled'] is True
    assert testing['database_engine'] == 'django.db.backends.sqlite3'
    assert testing['celery_broker_url'] == 'memory://'
    assert testing['celery_task_always_eager'] is True
    assert testing_google_oauth['google_oauth_enabled'] is True
    assert e2e['google_oauth_enabled'] is False
    assert e2e['celery_broker_url'] == 'memory://'
    assert e2e['celery_task_always_eager'] is True
    assert os.environ == environment_before


def test_procfile_and_wsgi_contract_are_explicitly_production_only():
    procfile = Path('Procfile').read_text(encoding='utf-8')
    wsgi_source = Path('config/wsgi.py').read_text(encoding='utf-8')
    celery_source = Path('config/celery.py').read_text(encoding='utf-8')

    assert 'web: DJANGO_SETTINGS_MODULE=config.settings.production gunicorn' in procfile
    assert '--bind 0.0.0.0:${PORT}' in procfile
    assert 'worker: DJANGO_SETTINGS_MODULE=config.settings.production celery -A config worker' in procfile
    assert '--queues=ecotrace' in procfile
    assert 'release: DJANGO_SETTINGS_MODULE=config.settings.production python manage.py migrate --noinput' in procfile
    assert "setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')" in wsgi_source
    assert "setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')" in celery_source
