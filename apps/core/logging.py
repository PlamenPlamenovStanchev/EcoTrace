"""Logging safeguards for application-controlled HTTP access logs."""

import logging
from urllib.parse import urlsplit


GOOGLE_OAUTH_CALLBACK_PATH = '/accounts/google/login/callback/'


class OAuthCallbackQueryRedactionFilter(logging.Filter):
    """Suppress the query string from Django's Google OAuth callback access log.

    Django's development server supplies the complete HTTP request line as the
    first ``django.server`` log argument. The callback query contains OAuth
    state and authorization-code values, so retain the method, route, protocol,
    and status while replacing that target with its query-free path.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not isinstance(record.args, tuple) or not record.args:
            return True

        request_line = record.args[0]
        if not isinstance(request_line, str):
            return True

        parts = request_line.split(' ', maxsplit=2)
        if len(parts) != 3:
            return True

        method, target, protocol = parts
        if urlsplit(target).path != GOOGLE_OAUTH_CALLBACK_PATH:
            return True

        arguments = list(record.args)
        arguments[0] = f'{method} {GOOGLE_OAUTH_CALLBACK_PATH} {protocol}'
        record.args = tuple(arguments)

        return True
