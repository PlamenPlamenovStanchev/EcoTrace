import importlib
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured


WORKER_ENVIRONMENT = {
    'DJANGO_SECRET_KEY': 'test-secret',
    'ECOTRACE_POSTGRES_DB': 'ecotrace_dev',
    'ECOTRACE_POSTGRES_USER': 'ecotrace_dev',
    'ECOTRACE_POSTGRES_PASSWORD': 'test-password',
    'ECOTRACE_POSTGRES_HOST': 'postgres',
    'ECOTRACE_REDIS_HOST': 'redis',
}


def _load_worker_settings(monkeypatch, values):
    for key in WORKER_ENVIRONMENT:
        monkeypatch.delenv(key, raising=False)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delitem(sys.modules, 'config.settings.development_worker', raising=False)
    return importlib.import_module('config.settings.development_worker')


def test_celery_uses_secure_testing_configuration(settings):
    from config.celery import app

    assert app.conf.task_serializer == 'json'
    assert app.conf.result_serializer == 'json'
    assert app.conf.accept_content == ['json']
    assert app.conf.enable_utc is True
    assert app.conf.task_always_eager is True
    assert app.conf.broker_url == 'memory://'


def test_smoke_task_is_registered_and_executes_eagerly():
    from apps.core.tasks import celery_smoke_task
    from config.celery import app

    assert celery_smoke_task.name in app.tasks
    assert celery_smoke_task.apply_async().get(timeout=1) == {
        'status': 'ok',
        'task': 'celery-smoke',
    }


def test_media_processing_task_is_registered_and_centrally_routed():
    from apps.media_assets.tasks import process_image_task
    from config.celery import app

    assert process_image_task.name in app.tasks
    assert app.conf.task_routes[process_image_task.name]['queue'] == 'ecotrace'


def test_default_development_keeps_redis_optional():
    source = Path('config/settings/development.py').read_text()

    assert "CELERY_BROKER_URL = 'memory://'" in source
    assert "CELERY_TASK_ALWAYS_EAGER = False" in source


@pytest.mark.parametrize(
    ('key', 'value'),
    (
        ('ECOTRACE_POSTGRES_HOST', 'external.example'),
        ('ECOTRACE_REDIS_HOST', 'external.example'),
    ),
)
def test_worker_profile_requires_compose_service_hosts(monkeypatch, key, value):
    invalid = {**WORKER_ENVIRONMENT, key: value}

    with pytest.raises(ImproperlyConfigured, match='Compose service hosts'):
        _load_worker_settings(monkeypatch, invalid)


def test_worker_profile_uses_compose_hosts_and_shared_private_root(monkeypatch):
    settings = _load_worker_settings(monkeypatch, WORKER_ENVIRONMENT)

    assert settings.DATABASES['default']['HOST'] == 'postgres'
    assert settings.CELERY_BROKER_URL == 'redis://redis:6379/0'
    assert settings.CELERY_RESULT_BACKEND == 'redis://redis:6379/1'
    assert settings.PRIVATE_MEDIA_ROOT.name == 'private-postgres'
