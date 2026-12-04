"""Private observation-media storage boundary.

This module deliberately deals in storage keys and Django's ``Storage`` API,
never local filesystem paths or public URLs. A later R2 backend only needs to
be configured as the ``private_media`` storage alias.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import BinaryIO
from uuid import UUID, uuid4

from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import (
    FileSystemStorage,
    InvalidStorageError,
    Storage,
    storages,
)


PRIVATE_MEDIA_STORAGE_ALIAS = "private_media"
PRIVATE_MEDIA_PREFIX = "observations"

CONTENT_TYPE_EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
ALLOWED_IMAGE_EXTENSIONS = frozenset(CONTENT_TYPE_EXTENSIONS.values())

_KEY_PATTERN = re.compile(
    r"^observations/([1-9][0-9]*)/([0-9a-f]{32})/"
    r"(original|optimized|thumbnail)(?:_[A-Za-z0-9]{1,32})?\.(jpg|png|webp)$"
)


class PrivateMediaKeyError(ValueError):
    """Raised when a caller supplies a key outside the private-media contract."""


class PrivateMediaCollisionError(RuntimeError):
    """Raised before an existing object could be overwritten."""


class PrivateMediaStorageError(RuntimeError):
    """Raised when a storage backend returns a key outside the requested object."""


@dataclass(frozen=True)
class ObservationImageKeys:
    """The three related keys sharing one server-generated image identifier."""

    image_id: str
    original: str
    optimized: str
    thumbnail: str


def extension_for_content_type(content_type: str) -> str:
    """Map a previously trusted image content type to its canonical extension.

    Upload validation must establish the trusted content type in T02; this
    metadata mapping alone is not image-content validation.
    """
    try:
        return CONTENT_TYPE_EXTENSIONS[content_type]
    except KeyError as error:
        raise PrivateMediaKeyError("Unsupported private-media content type.") from error


def _normalise_image_id(image_id: UUID | str | None) -> str:
    if image_id is None:
        return uuid4().hex
    try:
        return UUID(str(image_id)).hex
    except (TypeError, ValueError, AttributeError) as error:
        raise PrivateMediaKeyError("Image identifier must be a UUID.") from error


def observation_image_keys(
    observation_id: int,
    content_type: str,
    *,
    image_id: UUID | str | None = None,
) -> ObservationImageKeys:
    """Create deterministic, namespace-separated keys for one image.

    The UUID prevents practical collisions. A persistence service must retry
    with a new UUID if a collision is reported, and preserve the exact key that
    ``save`` returns rather than assuming a backend kept its requested name.
    """
    if (
        isinstance(observation_id, bool)
        or not isinstance(observation_id, int)
        or observation_id < 1
    ):
        raise PrivateMediaKeyError("Observation identifier must be a positive integer.")

    identifier = _normalise_image_id(image_id)
    extension = extension_for_content_type(content_type)
    base = f"{PRIVATE_MEDIA_PREFIX}/{observation_id}/{identifier}"
    return ObservationImageKeys(
        image_id=identifier,
        original=f"{base}/original.{extension}",
        optimized=f"{base}/optimized.{extension}",
        thumbnail=f"{base}/thumbnail.{extension}",
    )


def validate_private_media_key(key: str) -> str:
    """Return a canonical key or reject unsafe/unrecognised object names."""
    if not isinstance(key, str) or not key or len(key) > 512:
        raise PrivateMediaKeyError(
            "Private-media key must be a non-empty string up to 512 characters."
        )
    if "\\" in key or any(
        ord(character) < 32 or ord(character) == 127 for character in key
    ):
        raise PrivateMediaKeyError("Private-media key contains an unsafe path character.")
    if key.startswith("/") or re.match(r"^[A-Za-z]:", key) or ".." in key.split("/"):
        raise PrivateMediaKeyError("Private-media key must not be an absolute or traversal path.")
    if not _KEY_PATTERN.fullmatch(key):
        raise PrivateMediaKeyError("Private-media key is outside the approved observation namespace.")
    return key


def _key_identity(key: str) -> tuple[str, str, str, str]:
    match = _KEY_PATTERN.fullmatch(key)
    assert match is not None
    return match.group(1), match.group(2), match.group(3), match.group(4)


class UnavailablePrivateMediaStorage(Storage):
    """Safe production placeholder until the approved private R2 backend exists."""

    message = "Private media storage is not configured for this environment."

    def _unavailable(self):
        raise ImproperlyConfigured(self.message)

    def _open(self, name, mode="rb"):
        self._unavailable()

    def _save(self, name, content):
        self._unavailable()

    def exists(self, name):
        self._unavailable()

    def delete(self, name):
        self._unavailable()

    def size(self, name):
        self._unavailable()

    def url(self, name):
        self._unavailable()


class PrivateFileSystemStorage(FileSystemStorage):
    """Local private storage with public URL generation disabled."""

    def url(self, name):
        raise ValueError("Private media is not available through storage URLs.")


class PrivateMediaStorage:
    """Small validated facade around Django's named private-media storage."""

    @property
    def backend(self) -> Storage:
        try:
            return storages[PRIVATE_MEDIA_STORAGE_ALIAS]
        except (InvalidStorageError, KeyError) as error:
            raise ImproperlyConfigured(
                f"Missing {PRIVATE_MEDIA_STORAGE_ALIAS!r} storage configuration."
            ) from error

    def save(self, key: str, content) -> str:
        requested_key = validate_private_media_key(key)
        if self.backend.exists(requested_key):
            raise PrivateMediaCollisionError("Private-media object key already exists.")

        saved_key = validate_private_media_key(
            self.backend.save(requested_key, content, max_length=512)
        )
        if _key_identity(saved_key) != _key_identity(requested_key):
            raise PrivateMediaStorageError(
                "Storage backend returned a key for a different private-media object."
            )
        return saved_key

    def open(self, key: str) -> BinaryIO:
        return self.backend.open(validate_private_media_key(key), mode="rb")

    def exists(self, key: str) -> bool:
        return self.backend.exists(validate_private_media_key(key))

    def delete(self, key: str) -> None:
        safe_key = validate_private_media_key(key)
        if self.backend.exists(safe_key):
            self.backend.delete(safe_key)

    def size(self, key: str) -> int:
        return self.backend.size(validate_private_media_key(key))

    def iter_keys(self, *, prefix: str = PRIVATE_MEDIA_PREFIX, limit: int = 100):
        """Yield at most ``limit`` object names without relying on ``path()``.

        The local backend uses Django's optional ``listdir`` API. A future R2
        adapter must provide an equivalent bounded listing implementation.
        """
        if limit < 1:
            return
        listdir = getattr(self.backend, 'listdir', None)
        if listdir is None:
            raise NotImplementedError('Private storage does not support object inventory.')

        yielded = 0
        pending = [prefix.rstrip('/')]
        while pending and yielded < limit:
            current = pending.pop()
            directories, files = listdir(current)
            for filename in files:
                yield f'{current}/{filename}' if current else filename
                yielded += 1
                if yielded >= limit:
                    return
            pending.extend(f'{current}/{directory}' if current else directory for directory in directories)


def private_media_storage() -> PrivateMediaStorage:
    """Obtain a facade at call time so tests honour effective settings."""
    return PrivateMediaStorage()
