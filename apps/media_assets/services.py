"""Transactional persistence for validated observation-image uploads."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured, ValidationError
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
        if _references_storage_key(storage_key, using=using):
            summary['referenced'] += 1
        else:
            summary['unreferenced'] += 1
        if StorageCleanupTask.objects.using(using).filter(storage_key=storage_key).exists():
            summary['scheduled'] += 1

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
