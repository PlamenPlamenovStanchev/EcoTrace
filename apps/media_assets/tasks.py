"""Celery adapters for media processing; payloads contain identifiers only."""

from celery import shared_task

from .claims import PROCESSING_LEASE_SECONDS
from .processing import process_observation_image
from .services import (
    process_storage_cleanup,
    recover_expired_processing_reservations,
)


CLEANUP_BATCH_LIMIT = 20


@shared_task(
    name='ecotrace.media.process_image',
    ignore_result=True,
    autoretry_for=(OSError,),
    retry_backoff=PROCESSING_LEASE_SECONDS + 1,
    retry_backoff_max=300,
    retry_jitter=False,
    retry_kwargs={'max_retries': 3},
)
def process_image_task(image_id):
    return process_observation_image(image_id)


@shared_task(name='ecotrace.media.cleanup', ignore_result=True)
def process_media_cleanup_task():
    """Run one bounded recovery/cleanup pass through the established services.

    The services retain ownership claims, reference checks, retry accounting,
    and durable reservation rules; this task deliberately adds none of its own.
    """
    return {
        'recovery': recover_expired_processing_reservations(limit=CLEANUP_BATCH_LIMIT),
        'cleanup': process_storage_cleanup(limit=CLEANUP_BATCH_LIMIT),
    }
