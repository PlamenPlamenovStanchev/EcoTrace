from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from apps.media_assets.models import ObservationImage
from apps.media_assets.services import (
    dispatch_image_processing_on_commit,
    redispatch_pending_image_processing,
)
from apps.media_assets.storage import observation_image_keys, private_media_storage


pytestmark = pytest.mark.django_db(transaction=True)


def png_payload():
    output = BytesIO()
    Image.new('RGB', (12, 8), 'green').save(output, format='PNG')
    return output.getvalue()


def pending_image(observation):
    payload = png_payload()
    keys = observation_image_keys(observation.pk, 'image/png')
    private_media_storage().save(keys.original, ContentFile(payload))
    return ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type='image/png',
        size=len(payload),
    )


@override_settings(CELERY_PROCESSING_DISPATCH_ENABLED=True)
def test_dispatch_publishes_only_after_commit(observation):
    image = pending_image(observation)
    published = []

    with transaction.atomic():
        dispatch_image_processing_on_commit(image.pk, publisher=published.append)
        assert published == []

    assert published == [image.pk]


@override_settings(CELERY_PROCESSING_DISPATCH_ENABLED=True)
def test_dispatch_does_not_publish_after_rollback(observation):
    image = pending_image(observation)
    published = []

    with transaction.atomic():
        dispatch_image_processing_on_commit(image.pk, publisher=published.append)
        transaction.set_rollback(True)

    assert published == []


@override_settings(CELERY_PROCESSING_DISPATCH_ENABLED=True)
def test_broker_failure_preserves_pending_image_and_redispatches_boundedly(observation):
    image = pending_image(observation)

    def unavailable(_image_id):
        raise OSError('broker unavailable')

    with transaction.atomic():
        dispatch_image_processing_on_commit(image.pk, publisher=unavailable)

    image.refresh_from_db()
    assert image.processing_status == ObservationImage.ProcessingStatus.PENDING
    published = []
    assert redispatch_pending_image_processing(limit=1, publisher=published.append) == {
        'dispatched': 1,
        'failed': 0,
    }
    assert published == [image.pk]
    assert redispatch_pending_image_processing(limit=1, publisher=published.append)['dispatched'] == 1


def test_default_broker_free_profile_does_not_dispatch(observation):
    image = pending_image(observation)
    published = []

    dispatch_image_processing_on_commit(image.pk, publisher=published.append)

    assert published == []


def test_upload_view_schedules_dispatch_after_success(client, owner, observation, monkeypatch):
    from apps.observations import views

    published = []
    monkeypatch.setattr(views, 'dispatch_image_processing_on_commit', lambda image_id: published.append(image_id))
    upload = SimpleUploadedFile('test.png', png_payload(), content_type='image/png')
    client.force_login(owner)

    response = client.post(
        reverse('observations:image-upload', kwargs={'pk': observation.pk}),
        {'image': upload},
    )

    assert response.status_code == 302
    assert published == [ObservationImage.objects.get(observation=observation).pk]


def test_owner_ready_gallery_streams_private_derivatives_and_refreshes_only_processing(client, owner, observation):
    image = pending_image(observation)
    keys = observation_image_keys(observation.pk, 'image/png', image_id=image.original_key.split('/')[2])
    derivative_payload = png_payload()
    private_media_storage().save(keys.optimized, ContentFile(derivative_payload))
    private_media_storage().save(keys.thumbnail, ContentFile(derivative_payload))
    image.optimized_key = keys.optimized
    image.thumbnail_key = keys.thumbnail
    image.processing_status = ObservationImage.ProcessingStatus.READY
    image.save(update_fields=('optimized_key', 'thumbnail_key', 'processing_status'))
    client.force_login(owner)

    response = client.get(reverse('observations:detail', kwargs={'pk': observation.pk}))
    optimized_url = reverse(
        'observations:image-derivative',
        kwargs={'pk': observation.pk, 'image_pk': image.pk, 'variant': 'optimized'},
    )
    derivative = client.get(optimized_url)

    assert optimized_url in response.content.decode()
    assert image.optimized_key not in response.content.decode()
    assert 'setTimeout' not in response.content.decode()
    assert derivative.status_code == 200
    assert b''.join(derivative.streaming_content) == derivative_payload


def test_processing_gallery_refresh_and_foreign_derivative_access_denied(client, owner, expert, observation):
    image = pending_image(observation)
    owner_url = reverse(
        'observations:image-derivative',
        kwargs={'pk': observation.pk, 'image_pk': image.pk, 'variant': 'optimized'},
    )
    client.force_login(owner)
    assert 'setTimeout' in client.get(reverse('observations:detail', kwargs={'pk': observation.pk})).content.decode()

    client.force_login(expert)
    assert client.get(owner_url).status_code == 404
