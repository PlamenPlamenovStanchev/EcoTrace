from hashlib import sha256
from io import BytesIO

import pytest
from celery.exceptions import Retry
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image, PngImagePlugin, TiffImagePlugin

from apps.media_assets.claims import PROCESSING_LEASE_SECONDS
from apps.media_assets.models import ObservationImage
from apps.media_assets.processing import process_observation_image
from apps.media_assets.storage import observation_image_keys, private_media_storage
from apps.media_assets.tasks import process_image_task
from apps.observations.models import Observation


def save_source(observation, payload, content_type):
    keys = observation_image_keys(observation.pk, content_type)
    private_media_storage().save(keys.original, ContentFile(payload))
    return ObservationImage.objects.create(
        observation=observation,
        original_key=keys.original,
        content_type=content_type,
        size=len(payload),
    )


def image_payload(image_format, *, size=(80, 40), **save_kwargs):
    image = Image.new('RGB', size, (20, 40, 60))
    output = BytesIO()
    image.save(output, format=image_format, **save_kwargs)
    return output.getvalue()


def derivative_bytes(image, key):
    with private_media_storage().open(key) as source:
        return source.read()


def jpeg_metadata_kwargs():
    exif = Image.Exif()
    exif[270] = 'private-description'
    exif[34853] = {
        1: 'N',
        2: tuple(TiffImagePlugin.IFDRational(value, 1) for value in (1, 2, 3)),
    }
    return {'exif': exif.tobytes(), 'comment': b'private-comment'}


def png_metadata_kwargs():
    info = PngImagePlugin.PngInfo()
    info.add_text('Comment', 'private-comment')
    info.add_itxt('XML:com.adobe.xmp', 'private-xmp')
    return {'pnginfo': info}


def webp_metadata_kwargs():
    exif = Image.Exif()
    exif[270] = 'private-description'
    return {
        'exif': exif.tobytes(),
        'xmp': b'<x:xmpmeta>private-xmp</x:xmpmeta>',
    }


def add_iptc_caption(jpeg_payload):
    """Attach a valid Photoshop APP13/IPTC caption to a JPEG fixture."""
    caption = b'IPTC-private-caption'
    iptc = b'\x1c\x02\x78' + len(caption).to_bytes(2, 'big') + caption
    resource = (
        b'8BIM\x04\x04\x00\x00'
        + len(iptc).to_bytes(4, 'big')
        + iptc
        + (b'\x00' if len(iptc) % 2 else b'')
    )
    app13 = b'Photoshop 3.0\x00' + resource
    segment = b'\xff\xed' + (len(app13) + 2).to_bytes(2, 'big') + app13
    return jpeg_payload[:2] + segment + jpeg_payload[2:]


@pytest.mark.django_db
def test_processing_applies_exif_orientation_and_preserves_original_digest(observation):
    exif = Image.Exif()
    exif[274] = 6  # Rotate 90 degrees clockwise before thumbnailing.
    original = image_payload('JPEG', size=(30, 60), exif=exif.tobytes())
    record = save_source(observation, original, 'image/jpeg')

    assert process_observation_image(record.pk) == 'ready'

    record.refresh_from_db()
    assert sha256(derivative_bytes(record, record.original_key)).digest() == sha256(original).digest()
    for key in (record.optimized_key, record.thumbnail_key):
        with Image.open(BytesIO(derivative_bytes(record, key))) as derivative:
            assert derivative.size == (60, 30)
            assert 274 not in derivative.getexif()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ('content_type', 'image_format', 'metadata_factory', 'forbidden_markers'),
    (
        (
            'image/jpeg',
            'JPEG',
            jpeg_metadata_kwargs,
            (b'private-description', b'IPTC-private-caption'),
        ),
        (
            'image/png',
            'PNG',
            png_metadata_kwargs,
            (b'private-comment', b'private-xmp'),
        ),
        (
            'image/webp',
            'WEBP',
            webp_metadata_kwargs,
            (b'private-xmp',),
        ),
    ),
)
def test_derivatives_do_not_copy_supported_metadata(
    observation, content_type, image_format, metadata_factory, forbidden_markers
):
    original = image_payload(image_format, **metadata_factory())
    if image_format == 'JPEG':
        original = add_iptc_caption(original)
    assert all(marker in original for marker in forbidden_markers)
    record = save_source(observation, original, content_type)

    assert process_observation_image(record.pk) == 'ready'

    record.refresh_from_db()
    for key in (record.optimized_key, record.thumbnail_key):
        payload = derivative_bytes(record, key)
        with Image.open(BytesIO(payload)) as derivative:
            assert not derivative.getexif()
            assert not derivative.info.get('xmp')
            assert not derivative.info.get('comment')
            assert not derivative.info.get('iptc')
        assert all(marker not in payload for marker in forbidden_markers)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ('source_size', 'optimized_size', 'thumbnail_size'),
    (((3000, 1000), (2048, 683), (400, 133)), ((80, 40), (80, 40), (80, 40))),
)
def test_derivative_bounds_preserve_aspect_ratio_without_upscaling(
    observation, source_size, optimized_size, thumbnail_size
):
    record = save_source(observation, image_payload('PNG', size=source_size), 'image/png')

    assert process_observation_image(record.pk) == 'ready'

    record.refresh_from_db()
    for key, expected_size in (
        (record.optimized_key, optimized_size),
        (record.thumbnail_key, thumbnail_size),
    ):
        with Image.open(BytesIO(derivative_bytes(record, key))) as derivative:
            assert derivative.size == expected_size


@pytest.mark.django_db
def test_transient_storage_retry_is_bounded_and_leaves_claim_recovery_safe(monkeypatch):
    from apps.media_assets import tasks

    calls = 0

    def transient_failure(image_id):
        nonlocal calls
        calls += 1
        raise OSError('temporary storage unavailable')

    monkeypatch.setattr(tasks, 'process_observation_image', transient_failure)
    with pytest.raises(Retry) as retry:
        process_image_task.apply(args=(123,), throw=True)
    assert retry.value.when == PROCESSING_LEASE_SECONDS + 1
    assert process_image_task.retry_jitter is False

    # Celery re-raises the underlying transient error once retry budget is
    # exhausted; D3 retains the active reservation evidence for recovery.
    with pytest.raises(OSError, match='temporary storage unavailable'):
        process_image_task.apply(args=(123,), retries=3, throw=True)
    assert calls == 2


@pytest.mark.django_db
def test_ready_derivative_keys_have_no_public_url_or_public_detail_exposure(client, observation):
    original = image_payload('PNG')
    record = save_source(observation, original, 'image/png')
    assert process_observation_image(record.pk) == 'ready'
    record.refresh_from_db()
    observation.status = Observation.Status.VERIFIED
    observation.save(update_fields={'status'})

    response = client.get(reverse('observations:public-detail', kwargs={'pk': observation.pk}))
    content = response.content.decode()

    assert response.status_code == 200
    assert record.original_key not in content
    assert record.optimized_key not in content
    assert record.thumbnail_key not in content
    with pytest.raises(ValueError):
        private_media_storage().backend.url(record.optimized_key)
