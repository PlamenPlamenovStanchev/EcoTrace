from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.services import process_storage_cleanup, reconcile_private_media
from apps.media_assets.storage import observation_image_keys, private_media_storage


pytestmark = pytest.mark.django_db(transaction=True)


def key(observation):
    return observation_image_keys(observation.pk, 'image/png').original


def reserved(observation, **overrides):
    values = {'storage_key': key(observation), 'status': StorageCleanupTask.Status.RESERVED,
              'reservation_token': uuid4(), 'reservation_expires_at': timezone.now() + timedelta(hours=1),
              'reservation_image_id': observation.pk}
    values.update(overrides)
    return StorageCleanupTask.objects.create(**values)


def test_ordinary_cleanup_remains_valid(observation):
    assert StorageCleanupTask.objects.create(storage_key=key(observation)).status == StorageCleanupTask.Status.PENDING


def test_complete_reserved_record_persists(observation):
    assert reserved(observation).status == StorageCleanupTask.Status.RESERVED


@pytest.mark.parametrize('field', ['reservation_token', 'reservation_expires_at', 'reservation_image_id'])
def test_incomplete_reservation_violates_database_constraint(observation, field):
    values = {'storage_key': key(observation), 'status': 'reserved', 'reservation_token': uuid4(), 'reservation_expires_at': timezone.now(), 'reservation_image_id': observation.pk}
    values[field] = None
    candidate = StorageCleanupTask(**values)
    with pytest.raises(ValidationError):
        candidate.full_clean()
    with transaction.atomic(), pytest.raises(IntegrityError):
        StorageCleanupTask.objects.bulk_create([candidate])
    assert StorageCleanupTask.objects.filter(storage_key=key(observation)).count() == 0


def test_ordinary_cleanup_cannot_carry_reservation_metadata(observation):
    candidate = StorageCleanupTask(storage_key=key(observation), reservation_token=uuid4())
    with pytest.raises(ValidationError):
        candidate.full_clean()
    with transaction.atomic(), pytest.raises(IntegrityError):
        StorageCleanupTask.objects.bulk_create([candidate])


def test_unique_storage_key_preserved(observation):
    original = reserved(observation)
    duplicate = StorageCleanupTask(storage_key=original.storage_key)
    with transaction.atomic(), pytest.raises(IntegrityError):
        StorageCleanupTask.objects.bulk_create([duplicate])
    assert StorageCleanupTask.objects.filter(storage_key=original.storage_key).count() == 1
    original.refresh_from_db()
    assert original.status == StorageCleanupTask.Status.RESERVED


@pytest.mark.parametrize('expired', [False, True])
def test_reserved_records_are_excluded_from_cleanup(observation, expired):
    task = reserved(observation, reservation_expires_at=timezone.now() - timedelta(hours=1) if expired else timezone.now() + timedelta(hours=1))
    private_media_storage().save(task.storage_key, ContentFile(b'x'))
    assert process_storage_cleanup(limit=1)['completed'] == 0
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.RESERVED
    assert private_media_storage().exists(task.storage_key)


def test_dry_run_and_reconciliation_do_not_mutate_reservation(observation):
    task = reserved(observation)
    private_media_storage().save(task.storage_key, ContentFile(b'x'))
    process_storage_cleanup(limit=1, dry_run=True)
    reconcile_private_media(limit=10)
    task.refresh_from_db()
    assert task.status == StorageCleanupTask.Status.RESERVED
    assert private_media_storage().exists(task.storage_key)


def test_reservation_survives_image_deletion(observation):
    keys = observation_image_keys(observation.pk, 'image/png')
    image = ObservationImage.objects.create(observation=observation, original_key=keys.original, content_type='image/png', size=1)
    task = StorageCleanupTask.objects.create(storage_key=keys.optimized, status='reserved', reservation_token=uuid4(), reservation_expires_at=timezone.now(), reservation_image_id=image.pk)
    image.delete()
    assert StorageCleanupTask.objects.filter(pk=task.pk).exists()


def test_ordinary_scheduling_cannot_overwrite_reservation(observation):
    task = reserved(observation)
    same, created = StorageCleanupTask.objects.get_or_create(storage_key=task.storage_key)
    assert created is False
    assert same.status == StorageCleanupTask.Status.RESERVED


def test_reserved_key_is_not_claimed_by_cleanup(observation):
    task = reserved(observation)
    assert process_storage_cleanup(limit=1, dry_run=True)['deferred'] == 0
    task.refresh_from_db()
    assert task.attempt_count == 0


def test_ordinary_cleanup_still_deletes_orphan(observation):
    storage_key = key(observation)
    private_media_storage().save(storage_key, ContentFile(b'x'))
    StorageCleanupTask.objects.create(storage_key=storage_key)
    assert process_storage_cleanup(limit=1)['completed'] == 1
    assert not private_media_storage().exists(storage_key)
