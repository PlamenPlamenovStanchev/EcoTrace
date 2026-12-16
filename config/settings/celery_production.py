"""Fail-closed production Celery broker configuration."""

from __future__ import annotations

import ssl
from urllib.parse import urlencode, urlsplit, urlunsplit

from django.core.exceptions import ImproperlyConfigured


DISABLED_BROKER_URL = 'disabled://'
UPSTASH_HOST_SUFFIX = '.upstash.io'


def _validated_upstash_broker_url(value: str) -> str:
    """Accept only an authenticated, query-free Upstash TLS broker URL."""
    broker_url = value.strip()
    if not broker_url:
        raise ImproperlyConfigured(
            'Enabled production Celery requires CELERY_BROKER_URL.'
        )
    parsed = urlsplit(broker_url)
    try:
        port = parsed.port
    except ValueError as error:
        raise ImproperlyConfigured('CELERY_BROKER_URL has an invalid port.') from error
    if (
        parsed.scheme != 'rediss'
        or not parsed.hostname
        or not parsed.hostname.endswith(UPSTASH_HOST_SUFFIX)
        or not parsed.password
        or port is None
        or not 1 <= port <= 65535
        or parsed.path not in ('', '/', '/0')
        or parsed.query
        or parsed.fragment
    ):
        raise ImproperlyConfigured(
            'CELERY_BROKER_URL must be an authenticated, query-free Upstash rediss URL.'
        )
    # Kombu 5.7 parses SSL query parameters into its Connection.ssl mapping.
    # This remains intact when Celery creates read/write connections and their
    # clones.  The operator-provided value must remain query-free so it cannot
    # weaken this internally constructed policy.
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path or '/0',
            urlencode(
                {
                    'ssl_cert_reqs': 'required',
                    'ssl_check_hostname': 'true',
                }
            ),
            '',
        )
    )


def configure_production_celery(settings, env) -> None:
    """Configure Celery without a broker fallback or a result backend.

    Redis transport accepts broker SSL options separately from its URL. Keeping
    verification policy out of the URL prevents connection-string query options
    from weakening certificate or hostname validation.
    """
    enabled = env.bool('CELERY_PROCESSING_DISPATCH_ENABLED', default=False)
    settings.update(
        {
            'CELERY_PROCESSING_DISPATCH_ENABLED': enabled,
            'CELERY_TASK_ALWAYS_EAGER': False,
            'CELERY_RESULT_BACKEND': None,
            'CELERY_BROKER_POOL_LIMIT': 1,
            'CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP': True,
            'CELERY_BROKER_CONNECTION_MAX_RETRIES': 3,
            # Kombu's Redis transport otherwise reissues an empty-queue BRPOP
            # every second.  Redis wakes BRPOP immediately for a new task, so
            # this limits idle command consumption without delaying normal
            # dispatch.  Its 10-second timeout keeps stale-connection recovery
            # close to Kombu's 51-second default health-detection window.
            'CELERY_BROKER_TRANSPORT_OPTIONS': {
                'visibility_timeout': 300,
                'polling_interval': 10,
            },
            'CELERY_WORKER_PREFETCH_MULTIPLIER': 1,
            'CELERY_WORKER_ENABLE_REMOTE_CONTROL': False,
            'CELERY_WORKER_SEND_TASK_EVENTS': False,
            'CELERY_TASK_SEND_SENT_EVENT': False,
        }
    )
    if not enabled:
        settings.update(
            {
                'CELERY_BROKER_URL': DISABLED_BROKER_URL,
                'CELERY_BROKER_USE_SSL': None,
            }
        )
        return

    settings.update(
        {
            'CELERY_BROKER_URL': _validated_upstash_broker_url(
                env.str('CELERY_BROKER_URL', default='')
            ),
            # redis-py builds an SSLContext from the platform trust store when
            # no CA path is supplied. Kombu passes both options to redis-py.
            'CELERY_BROKER_USE_SSL': {
                'ssl_cert_reqs': ssl.CERT_REQUIRED,
                'ssl_check_hostname': True,
            },
        }
    )
