from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from apps.media_assets import claims
from apps.media_assets.claims import (
    claim_image_processing_reservations,
    publish_image_processing_reservations,
)
from apps.media_assets.models import ObservationImage, StorageCleanupTask
from apps.media_assets.storage import observation_image_keys


pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_image(observation):
    keys = observation_image_keys(observation.pk, 'image/png')
    return ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type='image/png',
        size=1,
    )


def create_claim(observation):
    image = make_image(observation)
    claim = claim_image_processing_reservations(image.pk, now=NOW)
    assert claim is not None
    return image, claim


def publish(claim):
    return publish_image_processing_reservations(
        claim.image_id,
        token=claim.token,
        optimized_key=claim.optimized_key,
        thumbnail_key=claim.thumbnail_key,
        now=NOW,
    )


def test_ready_publication_updates_image_and_consumes_only_own_reservations(observation):
    image, claim = create_claim(observation)
    original_key = image.original_key
    unrelated_token = uuid4()
    unrelated = StorageCleanupTask.objects.create(
        storage_key=claims._attempt_key(
            observation_image_keys(
                observation.pk, 'image/png', image_id=image.original_key.split('/')[2]
            ).thumbnail,
            unrelated_token,
        ),
        status=StorageCleanupTask.Status.RESERVED,
        reservation_token=unrelated_token,
        reservation_expires_at=NOW + timedelta(hours=1),
        reservation_image_id=image.pk,
    )

    assert publish(claim) is True

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.READY
    assert image.original_key == original_key
    assert image.optimized_key == claim.optimized_key
    assert image.thumbnail_key == claim.thumbnail_key
    assert image.processing_token is None
    assert image.processing_lease_expires_at is None
    assert not StorageCleanupTask.objects.filter(reservation_token=claim.token).exists()
    assert StorageCleanupTask.objects.filter(pk=unrelated.pk).exists()


def test_publication_rollback_restores_image_and_reservations(observation, monkeypatch):
    image, claim = create_claim(observation)
    consume = claims._consume_reservations

    def delete_then_fail(reservations):
        consume(reservations)
        raise RuntimeError('synthetic publication failure')

    monkeypatch.setattr(claims, '_consume_reservations', delete_then_fail)

    with pytest.raises(RuntimeError):
        publish(claim)

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.optimized_key is None
    assert image.thumbnail_key is None
    assert image.processing_token == claim.token
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 2


def test_foreign_token_and_keys_are_rejected_without_mutation(observation):
    image, claim = create_claim(observation)
    foreign_token = uuid4()
    base = observation_image_keys(
        observation.pk, 'image/png', image_id=image.original_key.split('/')[2]
    )

    assert publish_image_processing_reservations(
        image.pk,
        token=foreign_token,
        optimized_key=claims._attempt_key(base.optimized, foreign_token),
        thumbnail_key=claims._attempt_key(base.thumbnail, foreign_token),
        now=NOW,
    ) is None

    image.refresh_from_db()
    assert image.processing_token == claim.token
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 2


def test_expired_lease_is_rejected_without_mutation(observation):
    image, claim = create_claim(observation)
    expired = NOW - timedelta(seconds=1)
    ObservationImage.objects.filter(pk=image.pk).update(processing_lease_expires_at=expired)
    StorageCleanupTask.objects.filter(reservation_token=claim.token).update(
        reservation_expires_at=expired
    )

    assert publish(claim) is None
    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.processing_token == claim.token
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 2


def test_missing_reservation_is_rejected_without_mutation(observation):
    image, claim = create_claim(observation)
    StorageCleanupTask.objects.filter(
        reservation_token=claim.token, storage_key=claim.thumbnail_key
    ).delete()

    assert publish(claim) is None
    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PROCESSING
    assert image.optimized_key is None
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 1


def test_deleted_image_is_a_safe_noop(observation):
    image, claim = create_claim(observation)
    image.delete()

    assert publish(claim) is None
    assert not ObservationImage.objects.filter(pk=claim.image_id).exists()
    assert StorageCleanupTask.objects.filter(reservation_token=claim.token).count() == 2


def test_repeated_publication_does_not_mutate_ready_image(observation):
    image, claim = create_claim(observation)

    assert publish(claim) is True
    image.refresh_from_db()
    published_keys = (image.optimized_key, image.thumbnail_key)
    assert publish(claim) is None
    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.READY
    assert (image.optimized_key, image.thumbnail_key) == published_keys
