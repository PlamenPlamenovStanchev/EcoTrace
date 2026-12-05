from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from django.db import IntegrityError

from apps.media_assets import claims
from apps.media_assets.claims import claim_image_processing_reservations
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.storage import (
    PrivateMediaStorage,
    observation_image_keys,
    private_media_storage,
)


pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_image(observation, *, status=ObservationImage.ProcessingStatus.PENDING, token=None, lease=None):
    keys = observation_image_keys(observation.pk, 'image/png')
    return ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type='image/png',
        size=1,
        processing_status=status,
        processing_token=token,
        processing_lease_expires_at=lease,
    )


def create_reservation(*, storage_key, image, token, expires_at):
    return StorageCleanupTask.objects.create(
        storage_key=storage_key,
        status=StorageCleanupTask.Status.RESERVED,
        reservation_token=token,
        reservation_expires_at=expires_at,
        reservation_image_id=image.pk,
    )


def stored_files(root):
    if not root.exists():
        return ()
    return tuple(
        sorted(path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file())
    )


def test_successful_claim_creates_two_matching_reservations(observation):
    image = make_image(observation)

    claim = claim_image_processing_reservations(image.pk, now=NOW)

    assert claim is not None
    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.processing_token == claim.token
    assert image.processing_lease_expires_at == claim.lease_expires_at
    reservations = list(StorageCleanupTask.objects.order_by('storage_key'))
    assert [task.storage_key for task in reservations] == sorted(
        (claim.optimized_key, claim.thumbnail_key)
    )
    assert all(task.status == StorageCleanupTask.Status.RESERVED for task in reservations)
    assert all(task.reservation_token == claim.token for task in reservations)
    assert all(task.reservation_image_id == image.pk for task in reservations)
    assert all(task.reservation_expires_at == claim.lease_expires_at for task in reservations)


def test_second_reservation_failure_rolls_back_claim_and_first_reservation(observation, monkeypatch):
    image = make_image(observation)
    token = UUID('33333333-3333-3333-3333-333333333333')
    monkeypatch.setattr(claims, 'uuid4', lambda: token)
    base = observation_image_keys(observation.pk, 'image/png', image_id=image.original_key.split('/')[2])
    existing = create_reservation(
        storage_key=claims._attempt_key(base.thumbnail, token),
        image=image,
        token=uuid4(),
        expires_at=NOW + timedelta(hours=1),
    )
    # This isolates the insertion boundary: a concurrent creator can win after
    # the ordinary preflight check, so the database uniqueness constraint must
    # still roll back the claim and first reservation.
    monkeypatch.setattr(claims, '_reservation_keys_exist', lambda **kwargs: False)

    with pytest.raises(IntegrityError):
        claim_image_processing_reservations(image.pk, now=NOW)

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PENDING
    assert image.processing_token is None
    assert image.processing_lease_expires_at is None
    assert list(StorageCleanupTask.objects.values_list('pk', flat=True)) == [existing.pk]


def test_ready_image_cannot_be_claimed(observation):
    image = make_image(observation, status=ObservationImage.ProcessingStatus.READY)

    assert claim_image_processing_reservations(image.pk, now=NOW) is None
    assert StorageCleanupTask.objects.count() == 0


def test_active_processing_image_cannot_be_reclaimed(observation):
    token = uuid4()
    image = make_image(
        observation,
        status=ObservationImage.ProcessingStatus.PROCESSING,
        token=token,
        lease=NOW + timedelta(seconds=1),
    )

    assert claim_image_processing_reservations(image.pk, now=NOW) is None
    image.refresh_from_db()
    assert image.processing_token == token
    assert StorageCleanupTask.objects.count() == 0


def test_expired_tokenized_claim_uses_new_keys_and_preserves_old_reservations(observation):
    old_token = UUID('11111111-1111-1111-1111-111111111111')
    image = make_image(
        observation,
        status=ObservationImage.ProcessingStatus.PROCESSING,
        token=old_token,
        lease=NOW - timedelta(seconds=1),
    )
    base = observation_image_keys(observation.pk, 'image/png', image_id=image.original_key.split('/')[2])
    old_keys = (
        claims._attempt_key(base.optimized, old_token),
        claims._attempt_key(base.thumbnail, old_token),
    )
    for storage_key in old_keys:
        create_reservation(
            storage_key=storage_key,
            image=image,
            token=old_token,
            expires_at=NOW - timedelta(seconds=1),
        )

    claim = claim_image_processing_reservations(image.pk, now=NOW)

    assert claim is not None
    assert claim.token != old_token
    assert {claim.optimized_key, claim.thumbnail_key}.isdisjoint(old_keys)
    assert StorageCleanupTask.objects.filter(reservation_token=old_token).count() == 2
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 2


def test_legacy_tokenless_processing_image_is_rejected_conservatively(observation):
    image = make_image(
        observation,
        status=ObservationImage.ProcessingStatus.PROCESSING,
        lease=NOW - timedelta(seconds=1),
    )

    assert claim_image_processing_reservations(image.pk, now=NOW) is None
    image.refresh_from_db()
    assert image.processing_token is None
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert StorageCleanupTask.objects.count() == 0


def test_reservation_collision_preserves_existing_evidence_and_rolls_back_claim(observation, monkeypatch):
    image = make_image(observation)
    token = UUID('22222222-2222-2222-2222-222222222222')
    monkeypatch.setattr(claims, 'uuid4', lambda: token)
    base = observation_image_keys(observation.pk, 'image/png', image_id=image.original_key.split('/')[2])
    collision_key = claims._attempt_key(base.optimized, token)
    original_task = create_reservation(
        storage_key=collision_key,
        image=image,
        token=uuid4(),
        expires_at=NOW + timedelta(hours=1),
    )

    assert claim_image_processing_reservations(image.pk, now=NOW) is None
    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PENDING
    assert image.processing_token is None
    assert list(StorageCleanupTask.objects.values_list('pk', flat=True)) == [original_task.pk]
    original_task.refresh_from_db()
    assert original_task.status == StorageCleanupTask.Status.RESERVED


def test_claim_service_performs_no_storage_writes_or_deletions(
    observation, isolated_private_media_storage, monkeypatch
):
    image = make_image(observation)
    storage = private_media_storage()
    root = isolated_private_media_storage
    before = stored_files(root)
    operations = []
    save = PrivateMediaStorage.save
    delete = PrivateMediaStorage.delete

    def spy_save(self, *args, **kwargs):
        operations.append('save')
        return save(self, *args, **kwargs)

    def spy_delete(self, *args, **kwargs):
        operations.append('delete')
        return delete(self, *args, **kwargs)

    monkeypatch.setattr(PrivateMediaStorage, 'save', spy_save)
    monkeypatch.setattr(PrivateMediaStorage, 'delete', spy_delete)

    claim = claim_image_processing_reservations(image.pk, now=NOW)

    assert claim is not None
    assert operations == []
    assert not storage.exists(claim.optimized_key)
    assert not storage.exists(claim.thumbnail_key)
    assert stored_files(root) == before
