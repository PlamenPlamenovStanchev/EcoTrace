import logging
from io import StringIO

from django.core.servers.basehttp import WSGIRequestHandler

from apps.core.logging import (
    GOOGLE_OAUTH_CALLBACK_PATH,
    OAuthCallbackQueryRedactionFilter,
)


def _access_log_record(path):
    record = logging.LogRecord(
        'django.server',
        logging.INFO,
        __file__,
        0,
        '"%s" %s %s',
        (f'GET {path} HTTP/1.1', '302', '123'),
        None,
    )
    return record


def test_oauth_callback_access_log_redacts_synthetic_sensitive_query_values():
    record = _access_log_record(
        f'{GOOGLE_OAUTH_CALLBACK_PATH}?code=synthetic-code&state=synthetic-state&token=synthetic-token'
    )

    assert OAuthCallbackQueryRedactionFilter().filter(record) is True
    assert record.getMessage() == f'"GET {GOOGLE_OAUTH_CALLBACK_PATH} HTTP/1.1" 302 123'
    assert 'synthetic-' not in record.getMessage()


def test_oauth_callback_access_log_keeps_method_route_and_status_diagnostics():
    record = _access_log_record(f'{GOOGLE_OAUTH_CALLBACK_PATH}?error=access_denied')

    OAuthCallbackQueryRedactionFilter().filter(record)

    assert record.args == (
        f'GET {GOOGLE_OAUTH_CALLBACK_PATH} HTTP/1.1',
        '302',
        '123',
    )


def test_non_callback_access_logs_are_unchanged():
    record = _access_log_record('/accounts/login/?next=%2Fdashboard%2F')

    OAuthCallbackQueryRedactionFilter().filter(record)

    assert record.getMessage() == '"GET /accounts/login/?next=%2Fdashboard%2F HTTP/1.1" 302 123'


def test_django_development_server_redacts_callback_query_from_emitted_access_log(monkeypatch):
    server_logger = logging.getLogger('django.server')
    server_handler = next(
        handler
        for handler in server_logger.handlers
        if any(isinstance(log_filter, OAuthCallbackQueryRedactionFilter) for log_filter in handler.filters)
    )
    output = StringIO()
    monkeypatch.setattr(server_handler, 'stream', output)

    request_handler = object.__new__(WSGIRequestHandler)
    request_handler.request = object()
    request_handler.log_date_time_string = lambda: '12/Dec/2026 12:00:00'
    request_handler.log_message(
        '"%s" %s %s',
        f'GET {GOOGLE_OAUTH_CALLBACK_PATH}?code=synthetic-code&state=synthetic-state HTTP/1.1',
        '302',
        '123',
    )

    emitted = output.getvalue()
    assert GOOGLE_OAUTH_CALLBACK_PATH in emitted
    assert ' 302 ' in emitted
    assert '?' not in emitted
    assert 'synthetic-code' not in emitted
    assert 'synthetic-state' not in emitted
