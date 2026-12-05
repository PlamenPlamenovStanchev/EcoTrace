"""Celery application configured exclusively from Django ``CELERY_*`` settings."""

import os

from celery import Celery


os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')

app = Celery('ecotrace')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
