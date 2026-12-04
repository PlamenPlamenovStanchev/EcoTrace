from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.utils import timezone
from PIL import Image

from apps.media_assets import services
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.services import process_storage_cleanup, reconcile_private_media
from apps.media_assets.storage import observation_image_keys, private_media_storage


# Destructive cleanup must run with autocommit enabled, as it would after a
# committed outbox transaction.  TransactionTestCase semantics provide that.
pytestmark = pytest.mark.django_db(transaction=True)


def png_payload():
    payload = BytesIO()
    Image.new('RGB', (12, 8), 'green').save(payload, format='PNG')
    return payload.getvalue()


def orphan_key(observation):
    key = observation_image_keys(observation.pk, 'image/png').original
    private_media_storage().save(key, ContentFile(png_payload()))
    return key


def task_for(key, **overrides):
    defaults = {'storage_key': key, 'next_attempt_at': timezone.now()}
    defaults.update(overrides)
    return StorageCleanupTask.objects.create(**defaults)


def test_cleanup_deletes_orphan_and_is_idempotent(observation):
    key = orphan_key(observation)
    task = task_for(key)

    summary = process_storage_cleanup(limit=1)

    task.refresh_from_db()
    assert summary['completed'] == 1
    assert task.status == StorageCleanupTask.Status.COMPLETED
    assert not private_media_storage().exists(key)
    assert process_storage_cleanup(limit=1)['completed'] == 0


def test_cleanup_missing_object_is_successful_and_live_references_are_blocked(observation):
    missing_key = observation_image_keys(observation.pk, 'image/png').original
    missing = task_for(missing_key)
    assert process_storage_cleanup(limit=1)['completed'] == 1
    missing.refresh_from_db()
    assert missing.status == StorageCleanupTask.Status.COMPLETED

    keys = observation_image_keys(observation.pk, 'image/png')
    live = ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type='image/png',
        size=1,
    )
    protected = task_for(keys.original)
    summary = process_storage_cleanup(limit=1)
    protected.refresh_from_db()
    assert summary['blocked'] == 1
    assert protected.status == StorageCleanupTask.Status.BLOCKED
    assert ObservationImage.objects.filter(pk=live.pk).exists()


@pytest.mark.parametrize('key_field', ['original_key', 'optimized_key', 'thumbnail_key'])
def test_cleanup_blocks_references_in_every_image_key_column(observation, key_field):
    keys = observation_image_keys(observation.pk, 'image/png')
    target_key = getattr(keys, key_field.replace('_key', ''))
    values = {
        'observation': observation,
        'original_key': keys.original,
        'content_type': 'image/png',
        'size': 1,
    }
    if key_field != 'original_key':
        values[key_field] = target_key
    ObservationImage.objects.create(**values)
    task = task_for(target_key)

    summary = process_storage_cleanup(limit=1)

    task.refresh_from_db()
    assert summary['blocked'] == 1
    assert task.status == StorageCleanupTask.Status.BLOCKED
    assert task.safe_error == 'live_reference'


def test_cleanup_retries_storage_failure_then_terminal_failure(monkeypatch, observation):
    key = orphan_key(observation)
    task = task_for(key)

    class FailedStorage:
        def delete(self, storage_key):
            raise OSError('failure')

    monkeypatch.setattr(services, 'private_media_storage', lambda: FailedStorage())
    summary = process_storage_cleanup(limit=1)
    task.refresh_from_db()
    assert summary['deferred'] == 1
    assert task.status == StorageCleanupTask.Status.PENDING
    assert task.attempt_count == 1

    task.attempt_count = services.MAX_CLEANUP_ATTEMPTS - 1
    task.next_attempt_at = timezone.now()
    task.save(update_fields={'attempt_count', 'next_attempt_at'})
    summary = process_storage_cleanup(limit=1)
    task.refresh_from_db()
    assert summary['failed'] == 1
    assert task.status == StorageCleanupTask.Status.FAILED


def test_stale_processing_task_recovers_but_recent_claim_does_not(observation):
    stale_key = observation_image_keys(observation.pk, 'image/png').original
    stale = task_for(
        stale_key,
        status=StorageCleanupTask.Status.PROCESSING,
        next_attempt_at=timezone.now() - timedelta(seconds=1),
    )
    recent_key = observation_image_keys(observation.pk, 'image/png').original
    recent = task_for(
        recent_key,
        status=StorageCleanupTask.Status.PROCESSING,
        next_attempt_at=timezone.now() + timedelta(seconds=60),
    )

    summary = process_storage_cleanup(limit=2)

    stale.refresh_from_db()
    recent.refresh_from_db()
    assert summary['completed'] == 1
    assert stale.status == StorageCleanupTask.Status.COMPLETED
    assert recent.status == StorageCleanupTask.Status.PROCESSING


@pytest.mark.django_db(transaction=True)
def test_cleanup_rejects_application_atomic_block(observation):
    key = orphan_key(observation)
    task_for(key)

    with transaction.atomic(), pytest.raises(RuntimeError, match='after the scheduling transaction'):
        process_storage_cleanup(limit=1)

    assert private_media_storage().exists(key)


def test_cleanup_retries_after_storage_delete_when_completion_write_fails(monkeypatch, observation):
    key = orphan_key(observation)
    task = task_for(key)
    original_mark = services._mark_cleanup_task

    def fail_completion(**kwargs):
        if kwargs['status'] == StorageCleanupTask.Status.COMPLETED:
            raise DatabaseError('status write failed')
        return original_mark(**kwargs)

    monkeypatch.setattr(services, '_mark_cleanup_task', fail_completion)
    with pytest.raises(DatabaseError, match='status write failed'):
        process_storage_cleanup(limit=1)

    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.PROCESSING
    assert not private_media_storage().exists(key)

    # A later claim treats the now-missing object as a successful idempotent
    # cleanup instead of losing the durable task after the partial failure.
    monkeypatch.setattr(services, '_mark_cleanup_task', original_mark)
    task.next_attempt_at = timezone.now() - timedelta(seconds=1)
    task.save(update_fields={'next_attempt_at'})
    assert process_storage_cleanup(limit=1)['completed'] == 1
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.COMPLETED


def test_cleanup_dry_run_and_reconciliation_are_read_only(observation, capsys):
    key = orphan_key(observation)
    task_for(key)

    summary = process_storage_cleanup(limit=1, dry_run=True)
    assert summary['deferred'] == 1
    assert private_media_storage().exists(key)
    assert StorageCleanupTask.objects.get(storage_key=key).status == StorageCleanupTask.Status.PENDING

    report = reconcile_private_media(limit=10)
    assert report['unreferenced'] == 1
    assert report['scheduled'] == 1
    assert private_media_storage().exists(key)

    call_command('process_storage_cleanup', '--dry-run', '--limit', '1')
    assert private_media_storage().exists(key)
