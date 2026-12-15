#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def _default_settings_module(arguments, environment):
    """Use manifest storage for Heroku's build-time collectstatic command."""
    if (
        len(arguments) > 1
        and arguments[1] == 'collectstatic'
        and environment.get('STACK') == 'heroku-24'
    ):
        return 'config.settings.production'
    return 'config.settings.development'


def main():
    """Run administrative tasks."""
    os.environ.setdefault(
        'DJANGO_SETTINGS_MODULE',
        _default_settings_module(sys.argv, os.environ),
    )
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
