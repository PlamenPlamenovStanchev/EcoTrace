from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image

from apps.media_assets import claims, processing
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.processing import process_observation_image
from apps.media_assets.storage import (
    PrivateMediaStorage,
    observation_image_keys,
    private_media_storage,
)


pytestmark = pytest.mark.django_db(transaction=True)


def image_bytes():
    image = Image.new('RGB', (80, 40), (20, 40, 60))
    output = BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


def make_image(observation):
    storage = private_media_storage()
    keys = observation_image_keys(observation.pk, 'image/png')
    original = image_bytes()
    storage.save(keys.original, ContentFile(original))
    image = ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type='image/png',
        size=len(original),
    )
    return image, original


def test_integrated_processing_publishes_reserved_attempt_derivatives(observation):
    image, original = make_image(observation)
    storage = private_media_storage()

    assert process_observation_image(image.pk) == 'ready'

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.READY
    assert image.processing_token is None
    assert image.processing_lease_expires_at is None
    assert image.optimized_key and storage.exists(image.optimized_key)
    assert image.thumbnail_key and storage.exists(image.thumbnail_key)
    assert StorageCleanupTask.objects.filter(reservation_image_id=image.pk).count() == 0
    with storage.open(image.original_key) as source:
        assert source.read() == original


def test_duplicate_delivery_does_not_mutate_published_derivatives(observation):
    image, _ = make_image(observation)

    assert process_observation_image(image.pk) == 'ready'
    image.refresh_from_db()
    published_keys = (image.optimized_key, image.thumbnail_key)
    assert process_observation_image(image.pk) == 'ready'
    image.refresh_from_db()
    assert (image.optimized_key, image.thumbnail_key) == published_keys
    assert StorageCleanupTask.objects.filter(reservation_image_id=image.pk).count() == 0


def test_second_derivative_write_failure_preserves_durable_evidence(observation, monkeypatch):
    image, original = make_image(observation)
    storage = private_media_storage()
    save = PrivateMediaStorage.save
    derivative_writes = 0

    def fail_second_derivative(self, key, content):
        nonlocal derivative_writes
        if key != image.original_key:
            derivative_writes += 1
            if derivative_writes == 2:
                raise OSError('synthetic storage failure')
        return save(self, key, content)

    monkeypatch.setattr(PrivateMediaStorage, 'save', fail_second_derivative)

    with pytest.raises(OSError, match='synthetic storage failure'):
        process_observation_image(image.pk)

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.processing_token is not None
    reservations = list(StorageCleanupTask.objects.filter(reservation_image_id=image.pk))
    assert len(reservations) == 2
    assert all(task.status == StorageCleanupTask.Status.RESERVED for task in reservations)
    assert any(storage.exists(task.storage_key) for task in reservations)
    with storage.open(image.original_key) as source:
        assert source.read() == original


def test_ambiguous_publication_failure_preserves_written_derivatives(observation, monkeypatch):
    image, _ = make_image(observation)
    storage = private_media_storage()

    def fail_publication(*args, **kwargs):
        raise RuntimeError('synthetic ambiguous database outcome')

    monkeypatch.setattr(processing, 'publish_image_processing_reservations', fail_publication)

    with pytest.raises(RuntimeError):
        process_observation_image(image.pk)

    image.refresh_from_db()
    reservations = list(StorageCleanupTask.objects.filter(reservation_image_id=image.pk))
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert len(reservations) == 2
    assert all(storage.exists(task.storage_key) for task in reservations)


def test_expired_ownership_prevents_writes_and_publication(observation, monkeypatch):
    image, _ = make_image(observation)
    claim_image = processing.claim_image_processing_reservations

    def claim_then_expire(*args, **kwargs):
        claim = claim_image(*args, **kwargs)
        ObservationImage.objects.filter(pk=claim.image_id).update(
            processing_lease_expires_at=timezone.now() - timedelta(seconds=1)
        )
        StorageCleanupTask.objects.filter(reservation_token=claim.token).update(
            reservation_expires_at=timezone.now() - timedelta(seconds=1)
        )
        return claim

    monkeypatch.setattr(processing, 'claim_image_processing_reservations', claim_then_expire)

    assert process_observation_image(image.pk) == 'busy'

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.optimized_key is None
    assert image.thumbnail_key is None
    assert StorageCleanupTask.objects.filter(reservation_image_id=image.pk).count() == 2


def test_foreign_reservations_are_preserved_during_publication(observation):
    image, _ = make_image(observation)
    foreign_token = uuid4()
    base = observation_image_keys(
        observation.pk, 'image/png', image_id=image.original_key.split('/')[2]
    )
    foreign = StorageCleanupTask.objects.create(
        storage_key=claims._attempt_key(base.optimized, foreign_token),
        status=StorageCleanupTask.Status.RESERVED,
        reservation_token=foreign_token,
        reservation_expires_at=timezone.now() + timedelta(minutes=5),
        reservation_image_id=image.pk,
    )

    assert process_observation_image(image.pk) == 'ready'

    foreign.refresh_from_db()
    assert foreign.status == StorageCleanupTask.Status.RESERVED
    assert StorageCleanupTask.objects.filter(pk=foreign.pk).exists()
