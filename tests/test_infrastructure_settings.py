import importlib
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import storages
from django.db import connection


POSTGRES_PROFILE_ENVIRONMENT_KEYS = (
    'DJANGO_SECRET_KEY',
    'ECOTRACE_POSTGRES_DB',
    'ECOTRACE_POSTGRES_USER',
    'ECOTRACE_POSTGRES_PASSWORD',
    'ECOTRACE_POSTGRES_HOST',
    'ECOTRACE_POSTGRES_HOST_PORT',
    'ECOTRACE_REDIS_HOST',
    'ECOTRACE_REDIS_HOST_PORT',
    'DATABASE_URL',
)


def _valid_postgres_values():
    return {
        'DJANGO_SECRET_KEY': 'test-secret',
        'ECOTRACE_POSTGRES_DB': 'ecotrace_dev',
        'ECOTRACE_POSTGRES_USER': 'ecotrace_dev',
        'ECOTRACE_POSTGRES_PASSWORD': 'test-password',
        'ECOTRACE_POSTGRES_HOST': '127.0.0.1',
        'ECOTRACE_POSTGRES_HOST_PORT': '5433',
        'ECOTRACE_REDIS_HOST': '127.0.0.1',
        'ECOTRACE_REDIS_HOST_PORT': '6380',
    }


def _load_postgres_settings(monkeypatch, tmp_path, values):
    """Import the profile against a synthetic, fully controlled environment."""
    env_file = tmp_path / '.local' / 'compose.dev.env'
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text('\n'.join(f'{key}={value}' for key, value in values.items()))
    for key in POSTGRES_PROFILE_ENVIRONMENT_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(
        'config.settings.base.BASE_DIR', tmp_path,
    )
    monkeypatch.delitem(
        sys.modules,
        'config.settings.development_postgres',
        raising=False,
    )
    return importlib.import_module('config.settings.development_postgres')


def test_default_development_settings_keep_sqlite():
    source = Path('config/settings/development.py').read_text()

    assert "'ENGINE': 'django.db.backends.sqlite3'" in source


def test_testing_settings_keep_isolated_in_memory_sqlite():
    declared_settings = Path('config/settings/testing.py').read_text()
    effective_name = connection.settings_dict['NAME']

    assert "'ENGINE': 'django.db.backends.sqlite3'" in declared_settings
    assert "'NAME': ':memory:'" in declared_settings
    assert connection.settings_dict['ENGINE'] == 'django.db.backends.sqlite3'
    assert _is_sqlite_in_memory_name(effective_name)


def _is_sqlite_in_memory_name(name):
    if name == ':memory:':
        return True

    parsed = urlparse(name)
    query = parse_qs(parsed.query)
    return parsed.scheme == 'file' and query.get('mode') == ['memory']


def test_postgres_profile_requires_explicit_local_contract(monkeypatch, tmp_path):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    with pytest.raises(ImproperlyConfigured, match='DJANGO_SECRET_KEY'):
        _load_postgres_settings(monkeypatch, tmp_path, {})


def test_postgres_profile_rejects_non_loopback_host(monkeypatch, tmp_path):
    values = {
        'DJANGO_SECRET_KEY': 'test-secret',
        'ECOTRACE_POSTGRES_DB': 'ecotrace_dev',
        'ECOTRACE_POSTGRES_USER': 'ecotrace_dev',
        'ECOTRACE_POSTGRES_PASSWORD': 'test-password',
        'ECOTRACE_POSTGRES_HOST': 'neon.example',
    }
    with pytest.raises(ImproperlyConfigured, match='loopback'):
        _load_postgres_settings(monkeypatch, tmp_path, values)


def test_rejected_profile_does_not_contaminate_valid_profile(monkeypatch, tmp_path):
    invalid = {**_valid_postgres_values(), 'ECOTRACE_POSTGRES_HOST': 'neon.example'}
    valid = {**invalid, 'ECOTRACE_POSTGRES_HOST': '127.0.0.1'}

    with monkeypatch.context() as invalid_environment:
        with pytest.raises(ImproperlyConfigured, match='loopback'):
            _load_postgres_settings(invalid_environment, tmp_path / 'invalid', invalid)

    with monkeypatch.context() as valid_environment:
        settings = _load_postgres_settings(valid_environment, tmp_path / 'valid', valid)

    assert settings.DATABASES['default']['HOST'] == '127.0.0.1'


def test_synthetic_profile_environment_is_restored(monkeypatch, tmp_path):
    before = {key: os.environ.get(key) for key in POSTGRES_PROFILE_ENVIRONMENT_KEYS}

    with monkeypatch.context() as isolated_environment:
        _load_postgres_settings(
            isolated_environment,
            tmp_path,
            _valid_postgres_values(),
        )

    assert {key: os.environ.get(key) for key in POSTGRES_PROFILE_ENVIRONMENT_KEYS} == before


def test_postgres_profile_uses_separate_private_media_root(monkeypatch, tmp_path):
    settings = _load_postgres_settings(monkeypatch, tmp_path, _valid_postgres_values())

    assert settings.DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql'
    assert settings.PRIVATE_MEDIA_ROOT.name == 'private-postgres'
    assert settings.PRIVATE_MEDIA_ROOT != (settings.MEDIA_ROOT / 'private')
    assert 'DATABASE_URL' not in settings.__dict__
    assert settings.CELERY_BROKER_URL == 'redis://127.0.0.1:6380/0'
    assert settings.CELERY_RESULT_BACKEND == 'redis://127.0.0.1:6380/1'


def test_private_media_storage_never_generates_public_urls(settings, isolated_private_media_storage):
    with pytest.raises(ValueError, match='not available'):
        storages['private_media'].url('observations/1/00000000000000000000000000000000/original.jpg')
