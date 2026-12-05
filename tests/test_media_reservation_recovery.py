from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile

from apps.media_assets import services
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.services import (
    process_storage_cleanup,
    reconcile_private_media,
    recover_expired_processing_reservations,
)
from apps.media_assets.storage import observation_image_keys, private_media_storage


pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_image(observation, **overrides):
    keys = observation_image_keys(observation.pk, 'image/png')
    values = {
        'observation': observation,
        'original_key': keys.original,
        'content_type': 'image/png',
        'size': 1,
    }
    values.update(overrides)
    return ObservationImage.objects.create(**values)


def reserve(*, storage_key, image_id, token, expires_at):
    return StorageCleanupTask.objects.create(
        storage_key=storage_key,
        status=StorageCleanupTask.Status.RESERVED,
        reservation_image_id=image_id,
        reservation_token=token,
        reservation_expires_at=expires_at,
    )


def expired_at():
    return NOW - timedelta(seconds=services.RESERVATION_RECOVERY_GRACE_SECONDS + 1)


def test_active_claim_reservation_is_never_recovered(observation):
    token = uuid4()
    image = make_image(
        observation,
        processing_status=ObservationImage.ProcessingStatus.PROCESSING,
        processing_token=token,
        processing_lease_expires_at=NOW + timedelta(minutes=1),
    )
    key = observation_image_keys(observation.pk, 'image/png').optimized
    task = reserve(storage_key=key, image_id=image.pk, token=token, expires_at=expired_at())

    assert recover_expired_processing_reservations(now=NOW) == {
        'recovered': 0, 'protected': 1, 'deferred': 0,
    }
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.RESERVED


def test_expired_unreferenced_reservation_becomes_pending_cleanup(observation):
    image = make_image(observation)
    key = observation_image_keys(observation.pk, 'image/png').optimized
    task = reserve(storage_key=key, image_id=image.pk, token=uuid4(), expires_at=expired_at())

    assert recover_expired_processing_reservations(now=NOW)['recovered'] == 1

    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.PENDING
    assert task.reservation_token is None
    assert task.reservation_expires_at is None
    assert task.reservation_image_id is None
    assert task.next_attempt_at == NOW


def test_grace_period_defers_recently_expired_reservation(observation):
    image = make_image(observation)
    key = observation_image_keys(observation.pk, 'image/png').optimized
    task = reserve(
        storage_key=key,
        image_id=image.pk,
        token=uuid4(),
        expires_at=NOW - timedelta(seconds=services.RESERVATION_RECOVERY_GRACE_SECONDS - 1),
    )

    assert recover_expired_processing_reservations(now=NOW)['deferred'] == 0
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.RESERVED


def test_recovery_preserves_referenced_published_derivative(observation):
    keys = observation_image_keys(observation.pk, 'image/png')
    token = uuid4()
    image = make_image(
        observation,
        optimized_key=keys.optimized,
        processing_status=ObservationImage.ProcessingStatus.READY,
    )
    task = reserve(storage_key=keys.optimized, image_id=image.pk, token=token, expires_at=expired_at())

    assert recover_expired_processing_reservations(now=NOW)['protected'] == 1
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.RESERVED


def test_deleted_image_reservation_preserves_evidence_as_pending_cleanup(observation):
    image = make_image(observation)
    key = observation_image_keys(observation.pk, 'image/png').optimized
    task = reserve(storage_key=key, image_id=image.pk, token=uuid4(), expires_at=expired_at())
    image.delete()

    assert recover_expired_processing_reservations(now=NOW)['recovered'] == 1
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.PENDING
    assert task.reservation_image_id is None


def test_foreign_expired_token_recovers_while_current_claim_stays_reserved(observation):
    current_token = uuid4()
    foreign_token = uuid4()
    image = make_image(
        observation,
        processing_status=ObservationImage.ProcessingStatus.PROCESSING,
        processing_token=current_token,
        processing_lease_expires_at=NOW + timedelta(minutes=1),
    )
    keys = observation_image_keys(observation.pk, 'image/png')
    current = reserve(
        storage_key=keys.optimized,
        image_id=image.pk,
        token=current_token,
        expires_at=NOW + timedelta(minutes=1),
    )
    foreign = reserve(
        storage_key=keys.thumbnail,
        image_id=image.pk,
        token=foreign_token,
        expires_at=expired_at(),
    )

    assert recover_expired_processing_reservations(now=NOW)['recovered'] == 1
    current.refresh_from_db()
    foreign.refresh_from_db()
    assert current.status == StorageCleanupTask.Status.RESERVED
    assert foreign.status == StorageCleanupTask.Status.PENDING


def test_recovery_is_idempotent_and_dry_run_is_non_mutating(observation):
    image = make_image(observation)
    first_key = observation_image_keys(observation.pk, 'image/png').optimized
    second_key = observation_image_keys(observation.pk, 'image/png').thumbnail
    first = reserve(storage_key=first_key, image_id=image.pk, token=uuid4(), expires_at=expired_at())
    second = reserve(storage_key=second_key, image_id=image.pk, token=uuid4(), expires_at=expired_at())

    assert recover_expired_processing_reservations(now=NOW, dry_run=True)['recovered'] == 2
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == second.status == StorageCleanupTask.Status.RESERVED
    assert recover_expired_processing_reservations(now=NOW)['recovered'] == 2
    assert recover_expired_processing_reservations(now=NOW)['recovered'] == 0


def test_recovered_cleanup_retries_after_storage_delete_failure(observation, monkeypatch):
    image = make_image(observation)
    key = observation_image_keys(observation.pk, 'image/png').optimized
    task = reserve(storage_key=key, image_id=image.pk, token=uuid4(), expires_at=expired_at())
    private_media_storage().save(key, ContentFile(b'x'))
    recover_expired_processing_reservations(now=NOW)

    class FailedStorage:
        def delete(self, storage_key):
            raise OSError('synthetic cleanup failure')

    monkeypatch.setattr(services, 'private_media_storage', lambda: FailedStorage())
    assert process_storage_cleanup(limit=1, now=NOW)['deferred'] == 1
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.PENDING
    assert task.reservation_token is None


def test_reconciliation_reports_late_write_after_completed_cleanup(observation):
    image = make_image(observation)
    key = observation_image_keys(observation.pk, 'image/png').optimized
    reserve(storage_key=key, image_id=image.pk, token=uuid4(), expires_at=expired_at())
    recover_expired_processing_reservations(now=NOW)
    assert process_storage_cleanup(limit=1, now=NOW)['completed'] == 1

    # A stale worker can still write after cleanup's missing-object completion.
    private_media_storage().save(key, ContentFile(b'late'))
    report = reconcile_private_media(limit=10)

    assert report['unreferenced'] == 1
    assert report['late_write_candidates'] == 1
