"""Safe infrastructure-only Celery tasks for the core application."""

from celery import shared_task


@shared_task(name='ecotrace.core.smoke', ignore_result=False)
def celery_smoke_task():
    """Return deterministic infrastructure evidence without touching business data."""
    return {'status': 'ok', 'task': 'celery-smoke'}
