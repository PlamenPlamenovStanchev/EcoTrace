"""Short, durable ownership claims for future image-processing attempts.

This module deliberately stops at database state.  It does not perform
storage I/O or dispatch work; a later integration stage will consume the
claim and its reservations after the transaction has committed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from django.db import transaction
from django.utils import timezone

from .models import ObservationImage, StorageCleanupTask
from .storage import observation_image_keys, validate_private_media_key


PROCESSING_LEASE_SECONDS = 120


@dataclass(frozen=True)
class ProcessingReservationClaim:
    """The database-only information a later processing stage needs."""

    image_id: int
    token: UUID
    lease_expires_at: datetime
    optimized_key: str
    thumbnail_key: str


def _attempt_key(key: str, token: UUID) -> str:
    """Make an attempt-specific derivative key without changing its namespace."""
    stem, separator, extension = key.rpartition('.')
    if not separator:
        raise ValueError('Canonical derivative key has no extension.')
    return validate_private_media_key(f'{stem}_{token.hex}.{extension}')


def _create_reservation(*, storage_key, image_id, token, expires_at, using):
    """Create one durable, non-destructive derivative reservation."""
    return StorageCleanupTask.objects.using(using).create(
        storage_key=storage_key,
        status=StorageCleanupTask.Status.RESERVED,
        reservation_token=token,
        reservation_expires_at=expires_at,
        reservation_image_id=image_id,
    )


def _reservation_keys_exist(*, storage_keys, using) -> bool:
    """Lock any pre-existing keys before deciding whether to reserve them."""
    return (
        StorageCleanupTask.objects.using(using)
        .select_for_update()
        .filter(storage_key__in=tuple(sorted(storage_keys)))
        .exists()
    )


def claim_image_processing_reservations(image_id, *, using='default', now=None):
    """Atomically claim an eligible image and reserve two derivative keys.

    ``None`` means that the image is missing or cannot safely be claimed.  In
    particular, READY images, active claims, and legacy tokenless PROCESSING
    rows are deliberately non-reclaimable.  Database errors, including a
    reservation collision that races this transaction, propagate after the
    transaction rolls back so callers cannot mistake them for an ownership
    claim.
    """
    now = now or timezone.now()
    token = uuid4()
    expires_at = now + timedelta(seconds=PROCESSING_LEASE_SECONDS)

    with transaction.atomic(using=using):
        # Lock ordering starts with the image. Existing possible reservation
        # rows are then locked in sorted storage-key order before insertion.
        image = (
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(pk=image_id)
            .first()
        )
        if image is None or image.processing_status == ObservationImage.ProcessingStatus.READY:
            return None

        if image.processing_status == ObservationImage.ProcessingStatus.PROCESSING:
            if (
                image.processing_token is None
                or image.processing_lease_expires_at is None
                or image.processing_lease_expires_at > now
            ):
                return None
        elif image.processing_status != ObservationImage.ProcessingStatus.PENDING:
            return None

        try:
            original_identifier = UUID(image.original_key.split('/')[2])
            base_keys = observation_image_keys(
                image.observation_id,
                image.content_type,
                image_id=original_identifier,
            )
        except (IndexError, ValueError):
            # Corrupt legacy metadata must not become a new processing claim.
            return None

        optimized_key = _attempt_key(base_keys.optimized, token)
        thumbnail_key = _attempt_key(base_keys.thumbnail, token)
        reservation_keys = tuple(sorted((optimized_key, thumbnail_key)))

        if _reservation_keys_exist(storage_keys=reservation_keys, using=using):
            return None

        _create_reservation(
            storage_key=optimized_key,
            image_id=image.pk,
            token=token,
            expires_at=expires_at,
            using=using,
        )
        _create_reservation(
            storage_key=thumbnail_key,
            image_id=image.pk,
            token=token,
            expires_at=expires_at,
            using=using,
        )

        image.processing_status = ObservationImage.ProcessingStatus.PROCESSING
        image.processing_token = token
        image.processing_lease_expires_at = expires_at
        image.safe_error = ''
        image.save(
            using=using,
            update_fields=(
                'processing_status',
                'processing_token',
                'processing_lease_expires_at',
                'safe_error',
                'updated_at',
            ),
        )

    return ProcessingReservationClaim(
        image_id=image.pk,
        token=token,
        lease_expires_at=expires_at,
        optimized_key=optimized_key,
        thumbnail_key=thumbnail_key,
    )


def _consume_reservations(reservations):
    """Remove only reservations which have been atomically published."""
    for reservation in reservations:
        reservation.delete()


def _expected_attempt_keys(image, token):
    """Derive the only two derivative keys a claim may use."""
    original_identifier = UUID(image.original_key.split('/')[2])
    base_keys = observation_image_keys(
        image.observation_id,
        image.content_type,
        image_id=original_identifier,
    )
    return tuple(sorted((
        _attempt_key(base_keys.optimized, token),
        _attempt_key(base_keys.thumbnail, token),
    )))


def processing_reservation_is_writable(image_id, *, token, storage_key, using='default', now=None):
    """Confirm that an active claim still owns a reserved derivative key.

    The lock ends before external storage I/O by design.  Publication repeats
    the same ownership checks, while attempt-specific keys prevent a stale
    writer from overwriting a newer attempt.
    """
    now = now or timezone.now()
    if not isinstance(token, UUID):
        return False
    try:
        storage_key = validate_private_media_key(storage_key)
    except (TypeError, ValueError):
        return False

    with transaction.atomic(using=using):
        image = (
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(pk=image_id)
            .first()
        )
        if (
            image is None
            or image.processing_status != ObservationImage.ProcessingStatus.PROCESSING
            or image.processing_token != token
            or image.processing_lease_expires_at is None
            or image.processing_lease_expires_at <= now
        ):
            return False
        try:
            expected_keys = _expected_attempt_keys(image, token)
        except (IndexError, ValueError):
            return False
        if storage_key not in expected_keys:
            return False
        reservations = list(
            StorageCleanupTask.objects.using(using)
            .select_for_update()
            .filter(reservation_image_id=image.pk, reservation_token=token)
            .order_by('storage_key')
        )
        return (
            len(reservations) == 2
            and tuple(reservation.storage_key for reservation in reservations) == expected_keys
            and all(reservation.status == StorageCleanupTask.Status.RESERVED for reservation in reservations)
            and all(reservation.reservation_expires_at == image.processing_lease_expires_at for reservation in reservations)
            and all(reservation.reservation_expires_at > now for reservation in reservations)
        )


def fail_image_processing_claim(image_id, *, token, error_code, using='default', now=None):
    """Safely record a definitive processing failure without retiring evidence."""
    now = now or timezone.now()
    with transaction.atomic(using=using):
        image = (
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(pk=image_id)
            .first()
        )
        if (
            image is None
            or image.processing_status != ObservationImage.ProcessingStatus.PROCESSING
            or image.processing_token != token
            or image.processing_lease_expires_at is None
            or image.processing_lease_expires_at <= now
        ):
            return False
        image.processing_status = ObservationImage.ProcessingStatus.FAILED
        image.safe_error = error_code
        image.processing_token = None
        image.processing_lease_expires_at = None
        image.save(
            using=using,
            update_fields=(
                'processing_status',
                'safe_error',
                'processing_token',
                'processing_lease_expires_at',
                'updated_at',
            ),
        )
    return True


def publish_image_processing_reservations(
    image_id,
    *,
    token,
    optimized_key,
    thumbnail_key,
    using='default',
    now=None,
):
    """Atomically publish an already-written pair of reserved derivatives.

    This database-only operation intentionally does not inspect, delete, or
    otherwise mutate storage.  ``None`` means the caller no longer owns a
    publishable claim; exceptions roll back the database transaction and are
    left to a later integration layer to classify conservatively.
    """
    now = now or timezone.now()
    if not isinstance(token, UUID):
        return None
    try:
        supplied_keys = tuple(sorted((
            validate_private_media_key(optimized_key),
            validate_private_media_key(thumbnail_key),
        )))
    except (TypeError, ValueError):
        return None
    if supplied_keys[0] == supplied_keys[1]:
        return None

    with transaction.atomic(using=using):
        # The shared lock order is image first, then reservation rows by key.
        image = (
            ObservationImage.objects.using(using)
            .select_for_update()
            .filter(pk=image_id)
            .first()
        )
        if (
            image is None
            or image.processing_status != ObservationImage.ProcessingStatus.PROCESSING
            or image.processing_token != token
            or image.processing_lease_expires_at is None
            or image.processing_lease_expires_at <= now
        ):
            return None

        try:
            expected_keys = _expected_attempt_keys(image, token)
        except (IndexError, ValueError):
            return None
        if supplied_keys != expected_keys:
            return None

        reservations = list(
            StorageCleanupTask.objects.using(using)
            .select_for_update()
            .filter(
                reservation_image_id=image.pk,
                reservation_token=token,
            )
            .order_by('storage_key')
        )
        if (
            len(reservations) != 2
            or tuple(reservation.storage_key for reservation in reservations) != expected_keys
            or any(reservation.status != StorageCleanupTask.Status.RESERVED for reservation in reservations)
            or any(reservation.reservation_expires_at != image.processing_lease_expires_at for reservation in reservations)
            or any(reservation.reservation_expires_at <= now for reservation in reservations)
        ):
            return None

        image.optimized_key = optimized_key
        image.thumbnail_key = thumbnail_key
        image.processing_status = ObservationImage.ProcessingStatus.READY
        image.processing_token = None
        image.processing_lease_expires_at = None
        image.safe_error = ''
        image.save(
            using=using,
            update_fields=(
                'optimized_key',
                'thumbnail_key',
                'processing_status',
                'processing_token',
                'processing_lease_expires_at',
                'safe_error',
                'updated_at',
            ),
        )
        _consume_reservations(reservations)

    return True
