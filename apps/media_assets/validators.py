"""Validation of uploaded image bytes before private storage."""

from __future__ import annotations

import warnings
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .models import MAX_IMAGE_SIZE_BYTES


MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_DIMENSION = 10_000
FORMAT_CONTENT_TYPES = {
    'JPEG': 'image/jpeg',
    'PNG': 'image/png',
    'WEBP': 'image/webp',
}


@dataclass(frozen=True)
class ValidatedImage:
    content_type: str
    size: int
    width: int
    height: int


def _file_size(uploaded_file) -> int:
    try:
        uploaded_file.seek(0, 2)
        size = uploaded_file.tell()
        uploaded_file.seek(0)
    except (AttributeError, OSError):
        raise ValidationError('The uploaded image could not be read.', code='unreadable')
    return size


def _validate_dimensions(image) -> None:
    width, height = image.size
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise ValidationError(
            f'Image width and height must not exceed {MAX_IMAGE_DIMENSION:,} pixels.',
            code='dimensions',
        )
    if width * height > MAX_IMAGE_PIXELS:
        raise ValidationError(
            f'Image must not exceed {MAX_IMAGE_PIXELS:,} pixels.', code='pixels'
        )


def validate_uploaded_image(uploaded_file) -> ValidatedImage:
    """Decode and validate one static JPEG, PNG, or WebP upload.

    The supplied filename and transport MIME declaration are intentionally not
    consulted. The file object is reset before returning for storage.
    """
    size = _file_size(uploaded_file)
    if size < 1:
        raise ValidationError('Choose a non-empty image file.', code='empty')
    if size > MAX_IMAGE_SIZE_BYTES:
        raise ValidationError(
            f'Image files must be {MAX_IMAGE_SIZE_BYTES // (1024 * 1024)} MiB or smaller.',
            code='size',
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(uploaded_file) as image:
                content_type = FORMAT_CONTENT_TYPES.get(image.format)
                if content_type is None:
                    raise ValidationError(
                        'Upload a JPEG, PNG, or WebP image.', code='format'
                    )
                _validate_dimensions(image)
                if getattr(image, 'n_frames', 1) != 1:
                    raise ValidationError(
                        'Animated or multi-frame images are not supported.', code='animated'
                    )
                image.verify()

            uploaded_file.seek(0)
            with Image.open(uploaded_file) as decoded_image:
                if decoded_image.format not in FORMAT_CONTENT_TYPES:
                    raise ValidationError(
                        'Upload a JPEG, PNG, or WebP image.', code='format'
                    )
                _validate_dimensions(decoded_image)
                if getattr(decoded_image, 'n_frames', 1) != 1:
                    raise ValidationError(
                        'Animated or multi-frame images are not supported.', code='animated'
                    )
                decoded_image.load()
    except ValidationError:
        raise
    except (
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ) as error:
        raise ValidationError(
            'The uploaded file is not a valid, supported image.', code='invalid_image'
        ) from error
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError):
            pass

    return ValidatedImage(
        content_type=content_type,
        size=size,
        width=decoded_image.width,
        height=decoded_image.height,
    )
