from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.media_assets import services
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.storage import observation_image_keys, private_media_storage
from apps.media_assets.tasks import CLEANUP_BATCH_LIMIT, process_media_cleanup_task


pytestmark = pytest.mark.django_db(transaction=True)


def cleanup_task(key):
    return StorageCleanupTask.objects.create(storage_key=key, next_attempt_at=timezone.now())


def image_for(observation, **overrides):
    keys = observation_image_keys(observation.pk, 'image/png')
    values = {
        'observation': observation,
        'original_key': keys.original,
        'content_type': 'image/png',
        'size': 1,
    }
    values.update(overrides)
    return ObservationImage.objects.create(**values), keys


def test_cleanup_task_is_registered_and_centrally_routed():
    from config.celery import app

    assert process_media_cleanup_task.name in app.tasks
    assert app.conf.task_routes[process_media_cleanup_task.name] == {'queue': 'ecotrace'}


def test_cleanup_task_processes_only_its_bounded_batch(observation):
    for _ in range(CLEANUP_BATCH_LIMIT + 1):
        cleanup_task(observation_image_keys(observation.pk, 'image/png').original)

    summary = process_media_cleanup_task.run()

    assert summary['cleanup']['completed'] == CLEANUP_BATCH_LIMIT
    assert StorageCleanupTask.objects.filter(status=StorageCleanupTask.Status.PENDING).count() == 1


def test_cleanup_task_protects_active_reservation(observation):
    token = uuid4()
    image, keys = image_for(
        observation,
        processing_status=ObservationImage.ProcessingStatus.PROCESSING,
        processing_token=token,
        processing_lease_expires_at=timezone.now() + timedelta(minutes=1),
    )
    private_media_storage().save(keys.optimized, ContentFile(b'pending-derivative'))
    reservation = StorageCleanupTask.objects.create(
        storage_key=keys.optimized,
        status=StorageCleanupTask.Status.RESERVED,
        reservation_image_id=image.pk,
        reservation_token=token,
        reservation_expires_at=timezone.now() - timedelta(
            seconds=services.RESERVATION_RECOVERY_GRACE_SECONDS + 1
        ),
    )

    summary = process_media_cleanup_task.run()

    reservation.refresh_from_db()
    assert summary['recovery']['protected'] == 1
    assert reservation.status == StorageCleanupTask.Status.RESERVED
    assert private_media_storage().exists(keys.optimized)


def test_cleanup_task_recovers_expired_reservation_then_uses_existing_cleanup(observation):
    image, keys = image_for(observation)
    private_media_storage().save(keys.optimized, ContentFile(b'orphaned-derivative'))
    reservation = StorageCleanupTask.objects.create(
        storage_key=keys.optimized,
        status=StorageCleanupTask.Status.RESERVED,
        reservation_image_id=image.pk,
        reservation_token=uuid4(),
        reservation_expires_at=timezone.now() - timedelta(
            seconds=services.RESERVATION_RECOVERY_GRACE_SECONDS + 1
        ),
    )

    summary = process_media_cleanup_task.run()

    reservation.refresh_from_db()
    assert summary['recovery']['recovered'] == 1
    assert summary['cleanup']['completed'] == 1
    assert reservation.status == StorageCleanupTask.Status.COMPLETED
    assert not private_media_storage().exists(keys.optimized)


def test_duplicate_cleanup_task_execution_is_idempotent(observation):
    key = observation_image_keys(observation.pk, 'image/png').original
    private_media_storage().save(key, ContentFile(b'orphaned-original'))
    task = cleanup_task(key)

    first = process_media_cleanup_task.run()
    second = process_media_cleanup_task.run()

    task.refresh_from_db()
    assert first['cleanup']['completed'] == 1
    assert second['cleanup']['completed'] == 0
    assert task.status == StorageCleanupTask.Status.COMPLETED
    assert not private_media_storage().exists(key)


def test_cleanup_task_retains_existing_retry_behavior_for_storage_failure(monkeypatch, observation):
    task = cleanup_task(observation_image_keys(observation.pk, 'image/png').original)

    class FailedStorage:
        def delete(self, _key):
            raise OSError('synthetic unavailable storage')

    monkeypatch.setattr(services, 'private_media_storage', lambda: FailedStorage())
    summary = process_media_cleanup_task.run()

    task.refresh_from_db()
    assert summary['cleanup']['deferred'] == 1
    assert task.status == StorageCleanupTask.Status.PENDING
    assert task.attempt_count == 1


def test_cleanup_task_preserves_referenced_object(observation):
    image, keys = image_for(observation)
    private_media_storage().save(keys.original, ContentFile(b'original-evidence'))
    task = cleanup_task(keys.original)

    summary = process_media_cleanup_task.run()

    task.refresh_from_db()
    assert summary['cleanup']['blocked'] == 1
    assert task.status == StorageCleanupTask.Status.BLOCKED
    assert ObservationImage.objects.filter(pk=image.pk).exists()
    assert private_media_storage().exists(keys.original)
