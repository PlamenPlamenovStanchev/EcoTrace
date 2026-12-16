import ssl

import pytest
from celery import Celery
from django.core.exceptions import ImproperlyConfigured
from kombu import Connection

from config.settings.celery_production import (
    DISABLED_BROKER_URL,
    configure_production_celery,
)


class FakeEnvironment:
    def __init__(self, *, enabled=False, broker_url=''):
        self.enabled = enabled
        self.broker_url = broker_url

    def bool(self, key, default=False):
        assert key == 'CELERY_PROCESSING_DISPATCH_ENABLED'
        return self.enabled

    def str(self, key, default=''):
        assert key == 'CELERY_BROKER_URL'
        return self.broker_url


def test_disabled_production_dispatch_has_no_broker_fallback_or_eager_execution():
    settings = {}

    configure_production_celery(settings, FakeEnvironment())

    assert settings['CELERY_PROCESSING_DISPATCH_ENABLED'] is False
    assert settings['CELERY_BROKER_URL'] == DISABLED_BROKER_URL
    assert settings['CELERY_BROKER_USE_SSL'] is None
    assert settings['CELERY_TASK_ALWAYS_EAGER'] is False
    assert settings['CELERY_RESULT_BACKEND'] is None


def test_enabled_production_dispatch_uses_verified_upstash_tls_and_resource_limits():
    settings = {}

    configure_production_celery(
        settings,
        FakeEnvironment(
            enabled=True,
            broker_url='rediss://:synthetic-token@regional-broker.upstash.io:6379/0',
        ),
    )

    assert settings['CELERY_PROCESSING_DISPATCH_ENABLED'] is True
    assert settings['CELERY_BROKER_URL'].startswith('rediss://')
    assert settings['CELERY_BROKER_URL'].endswith(
        'ssl_cert_reqs=required&ssl_check_hostname=true'
    )
    assert settings['CELERY_BROKER_USE_SSL'] == {
        'ssl_cert_reqs': ssl.CERT_REQUIRED,
        'ssl_check_hostname': True,
    }
    assert settings['CELERY_BROKER_POOL_LIMIT'] == 1
    assert settings['CELERY_BROKER_TRANSPORT_OPTIONS'] == {
        'visibility_timeout': 300,
        'polling_interval': 10,
    }
    assert settings['CELERY_WORKER_PREFETCH_MULTIPLIER'] == 1
    assert settings['CELERY_WORKER_ENABLE_REMOTE_CONTROL'] is False
    assert settings['CELERY_RESULT_BACKEND'] is None

    connection = Connection(
        settings['CELERY_BROKER_URL'],
        ssl=settings['CELERY_BROKER_USE_SSL'],
        transport_options=settings['CELERY_BROKER_TRANSPORT_OPTIONS'],
    )
    assert connection.ssl == settings['CELERY_BROKER_USE_SSL']
    assert connection.transport.brpop_timeout == 10


def test_canonical_broker_url_secures_celery_read_write_and_clone_connections():
    settings = {}
    configure_production_celery(
        settings,
        FakeEnvironment(
            enabled=True,
            broker_url='rediss://:synthetic-token@regional-broker.upstash.io:6379/0',
        ),
    )
    app = Celery('production-celery-tls-probe', set_as_current=False)
    app.conf.update(
        broker_url=settings['CELERY_BROKER_URL'],
        # Reproduce the worker warning's unsafe input: Kombu receives a
        # rediss URL after the Celery SSL mapping has been lost.  The canonical
        # URL itself must still construct a secure mapping on every path.
        broker_use_ssl=False,
    )

    read_connection = app.connection_for_read()
    write_connection = app.connection_for_write()
    cloned_connection = read_connection.clone()

    for connection in (read_connection, write_connection, cloned_connection):
        assert connection.ssl == {
            'ssl_cert_reqs': ssl.CERT_REQUIRED,
            'ssl_check_hostname': True,
        }


@pytest.mark.parametrize(
    'broker_url',
    (
        '',
        'redis://:synthetic-token@regional-broker.upstash.io:6379/0',
        'rediss://regional-broker.upstash.io:6379/0',
        'rediss://:synthetic-token@localhost:6379/0',
        'rediss://:synthetic-token@regional-broker.upstash.io:6379/1',
        'rediss://:synthetic-token@regional-broker.upstash.io:6379/0?ssl_cert_reqs=none',
        'rediss://:synthetic-token@regional-broker.upstash.io:6379/0?ssl_check_hostname=false',
    ),
)
def test_enabled_production_dispatch_rejects_insecure_or_malformed_broker_urls(broker_url):
    with pytest.raises(ImproperlyConfigured):
        configure_production_celery(
            {},
            FakeEnvironment(enabled=True, broker_url=broker_url),
        )
