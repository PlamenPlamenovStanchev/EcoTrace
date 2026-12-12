import importlib
import os
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured


OAUTH_ENVIRONMENT_KEYS = (
    'GOOGLE_OAUTH_ENABLED',
    'GOOGLE_OAUTH_CLIENT_ID',
    'GOOGLE_OAUTH_CLIENT_SECRET',
)

SETTINGS_IMPORT_ENVIRONMENT_KEYS = (
    'SECRET_KEY',
    'DJANGO_SECRET_KEY',
    *OAUTH_ENVIRONMENT_KEYS,
    'ECOTRACE_POSTGRES_DB',
    'ECOTRACE_POSTGRES_USER',
    'ECOTRACE_POSTGRES_PASSWORD',
    'ECOTRACE_POSTGRES_HOST',
    'ECOTRACE_POSTGRES_HOST_PORT',
    'ECOTRACE_REDIS_HOST',
    'ECOTRACE_REDIS_HOST_PORT',
)

POSTGRES_ENVIRONMENT = {
    'DJANGO_SECRET_KEY': 'test-secret',
    'ECOTRACE_POSTGRES_DB': 'ecotrace_test',
    'ECOTRACE_POSTGRES_USER': 'ecotrace_test',
    'ECOTRACE_POSTGRES_PASSWORD': 'test-password',
    'ECOTRACE_POSTGRES_HOST': '127.0.0.1',
    'ECOTRACE_REDIS_HOST': '127.0.0.1',
}


def _load_settings_module(monkeypatch, tmp_path, module_name, env_file_values, extra_values=None):
    (tmp_path / '.env').write_text(
        '\n'.join(f'{key}={value}' for key, value in env_file_values.items()),
    )
    for key in SETTINGS_IMPORT_ENVIRONMENT_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in (extra_values or {}).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr('config.settings.base.BASE_DIR', tmp_path)
    monkeypatch.setattr(
        'config.settings.base.INSTALLED_APPS',
        list(importlib.import_module('config.settings.base').INSTALLED_APPS),
    )
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    try:
        return importlib.import_module(module_name)
    finally:
        # django-environ reads the synthetic file into os.environ. Remove
        # those values immediately; monkeypatch restores prior process state
        # at test teardown and removes the imported module cache.
        for key in SETTINGS_IMPORT_ENVIRONMENT_KEYS:
            monkeypatch.delenv(key, raising=False)


def _load_postgres_settings(monkeypatch, tmp_path, oauth_values):
    infrastructure_file = tmp_path / '.local' / 'compose.dev.env'
    infrastructure_file.parent.mkdir(parents=True)
    infrastructure_file.write_text(
        '\n'.join(f'{key}={value}' for key, value in POSTGRES_ENVIRONMENT.items()),
    )
    for key in POSTGRES_ENVIRONMENT:
        monkeypatch.delenv(key, raising=False)
    return _load_settings_module(
        monkeypatch,
        tmp_path,
        'config.settings.development_postgres',
        oauth_values,
    )


def test_development_settings_enable_google_from_isolated_environment(monkeypatch, tmp_path):
    settings = _load_settings_module(
        monkeypatch,
        tmp_path,
        'config.settings.development',
        {
            'SECRET_KEY': 'test-secret',
            'GOOGLE_OAUTH_ENABLED': 'True',
            'GOOGLE_OAUTH_CLIENT_ID': 'test-client-id',
            'GOOGLE_OAUTH_CLIENT_SECRET': 'test-client-secret',
        },
    )

    assert settings.GOOGLE_OAUTH_ENABLED is True
    assert 'allauth.socialaccount.providers.google' in settings.INSTALLED_APPS
    assert settings.SOCIALACCOUNT_PROVIDERS['google']['APP']['client_id'] == 'test-client-id'


def test_development_postgres_enables_google_from_isolated_root_environment(monkeypatch, tmp_path):
    settings = _load_postgres_settings(
        monkeypatch,
        tmp_path,
        {
            'GOOGLE_OAUTH_ENABLED': 'True',
            'GOOGLE_OAUTH_CLIENT_ID': 'test-client-id',
            'GOOGLE_OAUTH_CLIENT_SECRET': 'test-client-secret',
        },
    )

    assert settings.GOOGLE_OAUTH_ENABLED is True
    assert 'allauth.socialaccount.providers.google' in settings.INSTALLED_APPS
    assert settings.SOCIALACCOUNT_PROVIDERS['google']['OAUTH_PKCE_ENABLED'] is True


def test_development_postgres_rejects_enabled_google_without_complete_credentials(monkeypatch, tmp_path):
    with pytest.raises(ImproperlyConfigured, match='client ID or client secret is missing'):
        _load_postgres_settings(monkeypatch, tmp_path, {'GOOGLE_OAUTH_ENABLED': 'True'})


def test_default_testing_settings_ignore_oauth_environment_values(monkeypatch, tmp_path):
    settings = _load_settings_module(
        monkeypatch,
        tmp_path,
        'config.settings.testing',
        {},
        {
            'GOOGLE_OAUTH_ENABLED': 'True',
            'GOOGLE_OAUTH_CLIENT_ID': 'test-client-id',
            'GOOGLE_OAUTH_CLIENT_SECRET': 'test-client-secret',
        },
    )

    assert settings.GOOGLE_OAUTH_ENABLED is False
    assert 'allauth.socialaccount.providers.google' not in settings.INSTALLED_APPS


def test_synthetic_settings_import_removes_environment_values_immediately(monkeypatch, tmp_path):
    _load_settings_module(
        monkeypatch,
        tmp_path,
        'config.settings.development',
        {
            'SECRET_KEY': 'test-secret',
            'GOOGLE_OAUTH_ENABLED': 'True',
            'GOOGLE_OAUTH_CLIENT_ID': 'test-client-id',
            'GOOGLE_OAUTH_CLIENT_SECRET': 'test-client-secret',
        },
    )

    assert all(key not in os.environ for key in SETTINGS_IMPORT_ENVIRONMENT_KEYS)
