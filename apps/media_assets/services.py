"""Transactional persistence for validated observation-image uploads."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.observations.models import Observation

from .models import ObservationImage, StorageCleanupTask
from .storage import (
    PrivateMediaCollisionError,
    PrivateMediaKeyError,
    PrivateMediaStorageError,
    observation_image_keys,
    private_media_storage,
    validate_private_media_key,
)
from .validators import ValidatedImage


logger = logging.getLogger(__name__)
MAX_IMAGES_PER_OBSERVATION = 5
MAX_STORAGE_COLLISION_RETRIES = 3
MAX_CLEANUP_ATTEMPTS = 5
CLEANUP_INITIAL_RETRY_SECONDS = 60
CLEANUP_MAX_RETRY_SECONDS = 3600
CLEANUP_CLAIM_SECONDS = 300
RESERVATION_RECOVERY_GRACE_SECONDS = 300
PROCESSING_REDISPATCH_LIMIT = 20


class ObservationImageUploadError(Exception):
    """Safe base error for failures that should not expose backend details."""


class ObservationImageUploadNotAllowed(ObservationImageUploadError):
    pass


class ObservationImageLimitReached(ObservationImageUploadError):
    pass


class ObservationImageStorageFailure(ObservationImageUploadError):
    pass


class ObservationImageDeletionNotAllowed(Exception):
    pass


def _publish_image_processing(image_id, *, publisher=None):
    """Publish an identifier-only processing task without changing image state."""
    if not settings.CELERY_PROCESSING_DISPATCH_ENABLED:
        return False
    if publisher is None:
        from .tasks import process_image_task

        publisher = process_image_task.delay
    try:
        publisher(image_id)
    except Exception:
        logger.warning('Image-processing publication failed; image remains pending.', exc_info=True)
        return False
    return True


def dispatch_image_processing_on_commit(image_id, *, using='default', publisher=None):
    """Publish only after the image transaction commits successfully."""
    if not settings.CELERY_PROCESSING_DISPATCH_ENABLED:
        return
    transaction.on_commit(
        lambda: _publish_image_processing(image_id, publisher=publisher),
        using=using,
    )


def redispatch_pending_image_processing(*, limit=PROCESSING_REDISPATCH_LIMIT, using='default', publisher=None):
    """Boundedly republish unchanged PENDING rows after broker unavailability."""
    if limit < 1 or not settings.CELERY_PROCESSING_DISPATCH_ENABLED:
        return {'dispatched': 0, 'failed': 0}
    with transaction.atomic(using=using):
        image_ids = list(
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(processing_status=ObservationImage.ProcessingStatus.PENDING)
            .order_by('pk')
            .values_list('pk', flat=True)[:limit]
        )
    summary = {'dispatched': 0, 'failed': 0}
    for image_id in image_ids:
        if _publish_image_processing(image_id, publisher=publisher):
            summary['dispatched'] += 1
        else:
            summary['failed'] += 1
    return summary


def _cleanup_saved_object(storage, key: str) -> None:
    try:
        storage.delete(key)
    except Exception:
        # T04 will reconcile any remaining orphan. Do not mask the persistence
        # failure or risk deleting objects outside this operation's exact key.
        logger.warning('Private-media compensation could not delete a newly saved object.')


def create_observation_image(*, observation_id, owner, uploaded_file, validated_image: ValidatedImage):
    """Store and persist one image under a durable, service-owned transaction.

    ``durable=True`` makes this the outermost transaction boundary: callers
    must not wrap it in another atomic block that could later roll back a row
    after this service returns. Storage is not transactional, so a failed row
    insertion is compensated by deleting only the exact newly saved key.
    """
    storage = private_media_storage()
    saved_key = None
    database_row_saved = False
    try:
        with transaction.atomic(durable=True):
            observation = Observation.objects.select_for_update().filter(
                pk=observation_id,
                owner=owner,
                status=Observation.Status.DRAFT,
            ).first()
            if observation is None:
                raise ObservationImageUploadNotAllowed()

            if ObservationImage.objects.filter(observation=observation).count() >= MAX_IMAGES_PER_OBSERVATION:
                raise ObservationImageLimitReached()

            for attempt in range(MAX_STORAGE_COLLISION_RETRIES):
                keys = observation_image_keys(observation.pk, validated_image.content_type)
                # Retired keys remain reserved by the durable cleanup outbox.
                # UUID collisions are extraordinarily unlikely, but this also
                # prevents a future backend from silently reusing one.
                if StorageCleanupTask.objects.filter(storage_key=keys.original).exists():
                    continue
                try:
                    saved_key = storage.save(keys.original, uploaded_file)
                    break
                except PrivateMediaCollisionError:
                    if attempt == MAX_STORAGE_COLLISION_RETRIES - 1:
                        raise ObservationImageStorageFailure() from None

            if saved_key is None:
                raise ObservationImageStorageFailure()
            if storage.size(saved_key) != validated_image.size:
                _cleanup_saved_object(storage, saved_key)
                saved_key = None
                raise ObservationImageStorageFailure()

            image = ObservationImage(
                observation=observation,
                original_key=saved_key,
                content_type=validated_image.content_type,
                size=validated_image.size,
                processing_status=ObservationImage.ProcessingStatus.PENDING,
            )
            image.full_clean()
            image.save()
            database_row_saved = True
            return image
    except ObservationImageUploadError:
        raise
    except (
        ImproperlyConfigured,
        PrivateMediaKeyError,
        PrivateMediaStorageError,
        OSError,
        ValidationError,
        IntegrityError,
        DatabaseError,
    ) as error:
        if saved_key is not None and not database_row_saved:
            _cleanup_saved_object(storage, saved_key)
        elif saved_key is not None:
            # A commit failure can be ambiguous for a remote database. Keep
            # the exact object for T04 reconciliation instead of risking the
            # removal of evidence referenced by a committed row.
            logger.warning('Private-media object retained after uncertain database outcome.')
        raise ObservationImageStorageFailure() from error


def delete_observation_image(*, observation_id, image_id, owner, using='default'):
    """Delete an owner Draft image and atomically schedule its object cleanup."""
    try:
        with transaction.atomic(using=using, durable=True):
            observation = Observation.objects.using(using).select_for_update().filter(
                pk=observation_id,
                owner=owner,
                status=Observation.Status.DRAFT,
            ).first()
            if observation is None:
                raise ObservationImageDeletionNotAllowed()
            image = ObservationImage.objects.using(using).filter(
                pk=image_id,
                observation=observation,
            ).first()
            if image is None:
                raise ObservationImageDeletionNotAllowed()
            image.delete(using=using)
    except PrivateMediaKeyError as error:
        # The signal has rolled the metadata transaction back. Map malformed
        # legacy metadata to the same safe owner-facing rejection as a record
        # that is unavailable for deletion, without exposing its key.
        raise ObservationImageDeletionNotAllowed() from error


def _references_storage_key(storage_key, *, using):
    return ObservationImage.objects.using(using).filter(
        Q(original_key=storage_key)
        | Q(optimized_key=storage_key)
        | Q(thumbnail_key=storage_key)
    ).exists()


def _recover_expired_reservation(*, task_id, using, now, dry_run):
    """Convert one demonstrably abandoned reservation into ordinary cleanup.

    The lock order is image first, followed by every reservation for that
    image/token in storage-key order.  Deleted images have no row to lock, so
    their remaining durable reservation evidence is locked directly.
    """
    with transaction.atomic(using=using):
        candidate = StorageCleanupTask.objects.using(using).filter(pk=task_id).first()
        if candidate is None or candidate.status != StorageCleanupTask.Status.RESERVED:
            return 'deferred'

        image = None
        if candidate.reservation_image_id is not None:
            image = (
                ObservationImage.objects.using(using)
                .select_for_update()
                .filter(pk=candidate.reservation_image_id)
                .first()
            )

        reservations = list(
            StorageCleanupTask.objects.using(using)
            .select_for_update()
            .filter(
                reservation_image_id=candidate.reservation_image_id,
                reservation_token=candidate.reservation_token,
                status=StorageCleanupTask.Status.RESERVED,
            )
            .order_by('storage_key')
        )
        task = next((item for item in reservations if item.pk == task_id), None)
        if task is None:
            return 'deferred'

        recovery_cutoff = now - timedelta(seconds=RESERVATION_RECOVERY_GRACE_SECONDS)
        if task.reservation_expires_at is None or task.reservation_expires_at > recovery_cutoff:
            return 'deferred'

        if (
            image is not None
            and image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
            and image.processing_token == task.reservation_token
            and image.processing_lease_expires_at is not None
            and image.processing_lease_expires_at > now
        ):
            return 'protected'

        # Recheck every image key while the relevant image/reservations remain
        # locked. Cleanup itself repeats this guard immediately before delete.
        if _references_storage_key(task.storage_key, using=using):
            return 'protected'

        if dry_run:
            return 'recovered'

        task.status = StorageCleanupTask.Status.PENDING
        task.reservation_token = None
        task.reservation_expires_at = None
        task.reservation_image_id = None
        task.next_attempt_at = now
        task.claimed_at = None
        task.safe_error = 'reservation_expired'
        task.save(
            using=using,
            update_fields=(
                'status',
                'reservation_token',
                'reservation_expires_at',
                'reservation_image_id',
                'next_attempt_at',
                'claimed_at',
                'safe_error',
                'updated_at',
            ),
        )
        return 'recovered'


def recover_expired_processing_reservations(*, limit=20, using='default', dry_run=False, now=None):
    """Make safely abandoned derivative reservations eligible for cleanup.

    This function is deliberately database-only. It never calls storage; the
    normal cleanup processor remains responsible for deletion and repeats its
    live-reference guard. A stale worker can still write after its lease, so
    reconciliation remains the explicit detection path for late objects.
    """
    if limit < 1:
        return {'recovered': 0, 'protected': 0, 'deferred': 0}
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=RESERVATION_RECOVERY_GRACE_SECONDS)
    candidate_ids = list(
        StorageCleanupTask.objects.using(using)
        .filter(
            status=StorageCleanupTask.Status.RESERVED,
            reservation_expires_at__lte=cutoff,
        )
        .order_by('reservation_image_id', 'reservation_token', 'storage_key', 'pk')
        .values_list('pk', flat=True)[:limit]
    )
    summary = {'recovered': 0, 'protected': 0, 'deferred': 0}
    for task_id in candidate_ids:
        outcome = _recover_expired_reservation(
            task_id=task_id,
            using=using,
            now=now,
            dry_run=dry_run,
        )
        summary[outcome] += 1
    return summary


def _retry_delay(attempt_count):
    return min(
        CLEANUP_INITIAL_RETRY_SECONDS * (2 ** max(0, attempt_count - 1)),
        CLEANUP_MAX_RETRY_SECONDS,
    )


def _claim_cleanup_task(*, using, now):
    with transaction.atomic(using=using):
        task = (
            StorageCleanupTask.objects.using(using)
            .select_for_update()
            .filter(
                status__in=(
                    StorageCleanupTask.Status.PENDING,
                    StorageCleanupTask.Status.PROCESSING,
                ),
                next_attempt_at__lte=now,
            )
            .order_by('next_attempt_at', 'pk')
            .first()
        )
        if task is None:
            return None
        task.status = StorageCleanupTask.Status.PROCESSING
        task.attempt_count += 1
        task.claimed_at = now
        task.next_attempt_at = now + timedelta(seconds=CLEANUP_CLAIM_SECONDS)
        task.safe_error = ''
        task.save(
            using=using,
            update_fields=(
                'status', 'attempt_count', 'claimed_at', 'next_attempt_at',
                'safe_error', 'updated_at',
            ),
        )
        return task


def _mark_cleanup_task(*, task_id, using, status, now, error_code='', next_attempt_at=None):
    updates = {
        'status': status,
        'safe_error': error_code,
        'claimed_at': None,
        'updated_at': now,
    }
    if status == StorageCleanupTask.Status.COMPLETED:
        updates['completed_at'] = now
        updates['next_attempt_at'] = now
    elif next_attempt_at is not None:
        updates['next_attempt_at'] = next_attempt_at
    StorageCleanupTask.objects.using(using).filter(pk=task_id).update(**updates)


def process_storage_cleanup(*, limit=20, using='default', dry_run=False, now=None):
    """Process a bounded batch of durable cleanup tasks.

    This is designed for one operator/worker at a time. PostgreSQL row locks
    serialize claims; SQLite requires the current single-processor assumption.
    """
    connection = transaction.get_connection(using)
    if not dry_run and (connection.in_atomic_block or not connection.get_autocommit()):
        raise RuntimeError(
            'Storage cleanup must run after the scheduling transaction commits.'
        )
    now = now or timezone.now()
    summary = {'completed': 0, 'deferred': 0, 'failed': 0, 'blocked': 0}
    if dry_run:
        eligible = StorageCleanupTask.objects.using(using).filter(
            status__in=(StorageCleanupTask.Status.PENDING, StorageCleanupTask.Status.PROCESSING),
            next_attempt_at__lte=now,
        ).count()
        summary['deferred'] = min(eligible, limit)
        return summary

    storage = private_media_storage()
    for _ in range(limit):
        task = _claim_cleanup_task(using=using, now=now)
        if task is None:
            break
        try:
            storage_key = validate_private_media_key(task.storage_key)
        except PrivateMediaKeyError:
            _mark_cleanup_task(
                task_id=task.pk, using=using, status=StorageCleanupTask.Status.BLOCKED,
                now=now, error_code='invalid_key',
            )
            summary['blocked'] += 1
            continue

        if _references_storage_key(storage_key, using=using):
            _mark_cleanup_task(
                task_id=task.pk, using=using, status=StorageCleanupTask.Status.BLOCKED,
                now=now, error_code='live_reference',
            )
            summary['blocked'] += 1
            continue

        try:
            # Missing objects are successful cleanup: delete() is idempotent.
            storage.delete(storage_key)
        except (ImproperlyConfigured, OSError, PrivateMediaStorageError):
            if task.attempt_count >= MAX_CLEANUP_ATTEMPTS:
                status = StorageCleanupTask.Status.FAILED
                next_attempt_at = None
                summary['failed'] += 1
            else:
                status = StorageCleanupTask.Status.PENDING
                next_attempt_at = now + timedelta(
                    seconds=_retry_delay(task.attempt_count)
                )
                summary['deferred'] += 1
            _mark_cleanup_task(
                task_id=task.pk, using=using, status=status, now=now,
                error_code='storage_unavailable', next_attempt_at=next_attempt_at,
            )
            continue

        _mark_cleanup_task(
            task_id=task.pk, using=using, status=StorageCleanupTask.Status.COMPLETED,
            now=now,
        )
        summary['completed'] += 1
    return summary


def reconcile_private_media(*, limit=100, using='default'):
    """Read-only bounded storage/reference reconciliation summary."""
    summary = {
        'stored': 0,
        'referenced': 0,
        'unreferenced': 0,
        'scheduled': 0,
        'late_write_candidates': 0,
        'malformed': 0,
        'missing_references': 0,
        'unavailable': False,
    }
    storage = private_media_storage()
    try:
        stored_keys = list(storage.iter_keys(limit=limit))
    except (ImproperlyConfigured, OSError, NotImplementedError):
        summary['unavailable'] = True
        return summary

    summary['stored'] = len(stored_keys)
    for key in stored_keys:
        try:
            storage_key = validate_private_media_key(key)
        except PrivateMediaKeyError:
            summary['malformed'] += 1
            continue
        referenced = _references_storage_key(storage_key, using=using)
        if referenced:
            summary['referenced'] += 1
        else:
            summary['unreferenced'] += 1
        cleanup_tasks = StorageCleanupTask.objects.using(using).filter(storage_key=storage_key)
        if cleanup_tasks.exists():
            summary['scheduled'] += 1
        if not referenced and cleanup_tasks.filter(
            status=StorageCleanupTask.Status.COMPLETED
        ).exists():
            # A stale writer can create an object after a missing-object cleanup
            # completed. Reconciliation reports the bounded candidate; it does
            # not make destructive storage decisions on its own.
            summary['late_write_candidates'] += 1

    checked = 0
    images = ObservationImage.objects.using(using).order_by('pk').iterator()
    for image in images:
        for key in (image.original_key, image.optimized_key, image.thumbnail_key):
            if not key:
                continue
            checked += 1
            if checked > limit:
                return summary
            try:
                if not storage.exists(key):
                    summary['missing_references'] += 1
            except (ImproperlyConfigured, OSError, PrivateMediaKeyError):
                summary['unavailable'] = True
                return summary
    return summary
