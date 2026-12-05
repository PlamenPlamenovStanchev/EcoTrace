from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from PIL import Image

from apps.media_assets.models import ObservationImage
from apps.media_assets.processing import process_observation_image
from apps.media_assets.storage import observation_image_keys, private_media_storage


def _image_bytes(image_format, size=(80, 40), mode='RGB'):
    image = Image.new(mode, size, (20, 40, 60, 128) if mode == 'RGBA' else (20, 40, 60))
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


@pytest.mark.parametrize(
    ('content_type', 'image_format'),
    (('image/jpeg', 'JPEG'), ('image/png', 'PNG'), ('image/webp', 'WEBP')),
)
def test_processing_preserves_original_and_publishes_private_derivatives(
    db, observation, content_type, image_format
):
    storage = private_media_storage()
    keys = observation_image_keys(observation.pk, content_type)
    original = _image_bytes(image_format)
    storage.save(keys.original, ContentFile(original))
    record = ObservationImage.objects.create(
        observation=observation, original_key=keys.original,
        content_type=content_type, size=len(original),
    )

    assert process_observation_image(record.pk) == 'ready'
    record.refresh_from_db()
    assert record.processing_status == ObservationImage.ProcessingStatus.READY
    with storage.open(record.original_key) as source:
        assert source.read() == original
    for key in (record.optimized_key, record.thumbnail_key):
        with storage.open(key) as source:
            with Image.open(source) as derivative:
                derivative.verify()


def test_invalid_content_fails_with_safe_status(db, observation):
    storage = private_media_storage()
    keys = observation_image_keys(observation.pk, 'image/jpeg')
    storage.save(keys.original, ContentFile(b'not-an-image'))
    record = ObservationImage.objects.create(
        observation=observation, original_key=keys.original,
        content_type='image/jpeg', size=12,
    )

    assert process_observation_image(record.pk) == 'failed'
    record.refresh_from_db()
    assert record.processing_status == ObservationImage.ProcessingStatus.FAILED
    assert record.safe_error == 'invalid_image'
