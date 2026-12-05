"""Private, metadata-free derivative generation for observation images."""

from __future__ import annotations

from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError

from .claims import (
    claim_image_processing_reservations,
    fail_image_processing_claim,
    processing_reservation_is_writable,
    publish_image_processing_reservations,
)
from .models import ObservationImage
from .storage import private_media_storage


MAX_PIXELS = 25_000_000
OPTIMIZED_MAX = (2048, 2048)
THUMBNAIL_MAX = (400, 400)


class ImageProcessingError(Exception):
    """A safe permanent processing failure."""


def _derivative(image, maximum):
    resized = image.copy()
    resized.thumbnail(maximum, Image.Resampling.LANCZOS)
    if resized.mode not in {'RGB', 'RGBA'}:
        resized = resized.convert('RGBA' if 'transparency' in resized.info else 'RGB')

    # ``Image.copy()`` retains ``info`` (including JPEG comments and EXIF).
    # Paste into a fresh image so encoders receive pixels only.
    derivative = Image.new(resized.mode, resized.size)
    derivative.paste(resized)
    return derivative


def _encode(image, content_type):
    output = BytesIO()
    if content_type == 'image/png':
        image.save(output, format='PNG', optimize=True)
    elif content_type == 'image/webp':
        image.save(output, format='WEBP', quality=85, method=4)
    else:
        if image.mode == 'RGBA':
            image = image.convert('RGB')
        image.save(output, format='JPEG', quality=85, optimize=True, progressive=True)
    output.seek(0)
    return output


def process_observation_image(image_id, *, using='default'):
    """Process one authoritative image row; returns a safe outcome label.

    The database claim is short. Expensive decode/storage work happens outside
    it; finalization is conditional so a deletion or duplicate delivery cannot
    resurrect metadata or overwrite a READY row.
    """
    claim = claim_image_processing_reservations(image_id, using=using)
    if claim is None:
        if ObservationImage.objects.using(using).filter(
            pk=image_id,
            processing_status=ObservationImage.ProcessingStatus.READY,
        ).exists():
            return 'ready'
        return 'busy'
    image = ObservationImage.objects.using(using).filter(
        pk=image_id, processing_token=claim.token
    ).first()
    if image is None:
        return 'missing'
    original_key, content_type = image.original_key, image.content_type

    storage = private_media_storage()
    try:
        with storage.open(original_key) as source:
            raw = source.read()
        if len(raw) > 10 * 1024 * 1024:
            raise ImageProcessingError()
        with Image.open(BytesIO(raw)) as decoded:
            decoded.verify()
        with Image.open(BytesIO(raw)) as decoded:
            if decoded.width * decoded.height > MAX_PIXELS:
                raise ImageProcessingError()
            image = ImageOps.exif_transpose(decoded)
            optimized = _encode(_derivative(image, OPTIMIZED_MAX), content_type)
            thumbnail = _encode(_derivative(image, THUMBNAIL_MAX), content_type)
        if not processing_reservation_is_writable(
            image_id, token=claim.token, storage_key=claim.optimized_key, using=using
        ):
            return 'busy'
        saved_optimized = storage.save(claim.optimized_key, optimized)
        if saved_optimized != claim.optimized_key:
            raise ImageProcessingError()
        if not processing_reservation_is_writable(
            image_id, token=claim.token, storage_key=claim.thumbnail_key, using=using
        ):
            return 'busy'
        saved_thumbnail = storage.save(claim.thumbnail_key, thumbnail)
        if saved_thumbnail != claim.thumbnail_key:
            raise ImageProcessingError()
    except (UnidentifiedImageError, Image.DecompressionBombError, ImageProcessingError, ValueError):
        if fail_image_processing_claim(
            image_id, token=claim.token, error_code='invalid_image', using=using
        ):
            return 'failed'
        return 'busy'
    except OSError:
        # The task adapter retries transient storage failures only after this
        # claim's lease window. Keep reservations intact so a later attempt
        # can safely reclaim with new attempt-specific keys.
        raise

    # Do not delete either object if publication returns an uncertain outcome.
    # Both reserved keys remain durable reconciliation evidence for D3.
    if not publish_image_processing_reservations(
        image_id,
        token=claim.token,
        optimized_key=saved_optimized,
        thumbnail_key=saved_thumbnail,
        using=using,
    ):
        return 'busy'
    return 'ready'
