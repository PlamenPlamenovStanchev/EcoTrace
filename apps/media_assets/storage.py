"""Private observation-media storage boundary.

This module deliberately deals in storage keys and Django's ``Storage`` API,
never local filesystem paths or public URLs. Local and R2 backends sit behind
the same ``private_media`` storage alias.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import BinaryIO
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import File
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


class PrivateMediaStorageError(OSError):
    """Raised when a storage backend returns a key outside the requested object."""


class PrivateMediaRemoteError(PrivateMediaStorageError):
    """Raised for an R2 failure without disclosing provider diagnostics."""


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
    """Safe production placeholder when private R2 is explicitly disabled."""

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


class R2PrivateMediaStorage(Storage):
    """Private, S3-compatible object storage for the validated media namespace.

    The backend deliberately supports only the individual-object operations used
    by the facade.  It never creates public or pre-signed URLs and does not
    expose bucket inventory through Django's optional ``listdir`` API.
    """

    _MISSING_CODES = frozenset({'404', 'NoSuchKey', 'NotFound', 'NoSuchBucket'})
    _COLLISION_CODES = frozenset({'412', 'PreconditionFailed'})

    def __init__(
        self,
        *,
        endpoint_url=None,
        bucket_name=None,
        access_key_id=None,
        secret_access_key=None,
        region_name='auto',
        client=None,
        **kwargs,
    ):
        super().__init__()
        self.endpoint_url = endpoint_url
        self.bucket_name = bucket_name
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.region_name = region_name
        self._client = client
        self._validate_configuration()

    def _validate_configuration(self):
        if not all(
            isinstance(value, str) and value.strip()
            for value in (
                self.endpoint_url,
                self.bucket_name,
                self.access_key_id,
                self.secret_access_key,
                self.region_name,
            )
        ):
            raise ImproperlyConfigured('Private R2 storage requires complete configuration.')
        endpoint = urlsplit(self.endpoint_url)
        try:
            port = endpoint.port
        except ValueError as error:
            raise ImproperlyConfigured('Private R2 storage requires an HTTPS endpoint origin.') from error
        if (
            endpoint.scheme != 'https'
            or not endpoint.hostname
            or port is not None and not 1 <= port <= 65535
            or endpoint.path not in ('', '/')
            or endpoint.query
            or endpoint.fragment
            or endpoint.username
            or endpoint.password
        ):
            raise ImproperlyConfigured('Private R2 storage requires an HTTPS endpoint origin.')
        if self.region_name != 'auto':
            raise ImproperlyConfigured('Private R2 storage requires the R2 auto region.')

    @property
    def client(self):
        if self._client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as error:
                raise ImproperlyConfigured(
                    'Private R2 storage requires the boto3 runtime dependency.'
                ) from error
            self._client = boto3.client(
                service_name='s3',
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region_name,
                config=Config(
                    signature_version='s3v4',
                    connect_timeout=5,
                    read_timeout=30,
                    retries={'max_attempts': 3, 'mode': 'standard'},
                    s3={'addressing_style': 'path'},
                ),
            )
        return self._client

    @classmethod
    def _is_missing(cls, error):
        response = getattr(error, 'response', None)
        if not isinstance(response, dict):
            return False
        code = response.get('Error', {}).get('Code')
        return str(code) in cls._MISSING_CODES

    @classmethod
    def _is_collision(cls, error):
        response = getattr(error, 'response', None)
        if not isinstance(response, dict):
            return False
        code = response.get('Error', {}).get('Code')
        return str(code) in cls._COLLISION_CODES

    @staticmethod
    def _safe_content_type(name):
        extension = name.rsplit('.', maxsplit=1)[-1]
        return {
            'jpg': 'image/jpeg',
            'png': 'image/png',
            'webp': 'image/webp',
        }[extension]

    @staticmethod
    def _validate_name(name):
        return validate_private_media_key(name)

    def _save(self, name, content):
        name = self._validate_name(name)
        try:
            self.client.put_object(
                Bucket=self.bucket_name,
                Key=name,
                Body=content,
                ContentType=self._safe_content_type(name),
                IfNoneMatch='*',
            )
        except Exception as error:
            if self._is_collision(error):
                raise PrivateMediaCollisionError('Private-media object key already exists.') from None
            if self._is_missing(error):
                raise PrivateMediaRemoteError('Private media bucket is unavailable.') from None
            raise PrivateMediaRemoteError('Private media storage request failed.') from None
        return name

    def _open(self, name, mode='rb'):
        if mode != 'rb':
            raise ValueError('Private media supports binary reads only.')
        name = self._validate_name(name)
        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=name)
        except Exception as error:
            if self._is_missing(error):
                raise FileNotFoundError(name) from None
            raise PrivateMediaRemoteError('Private media storage request failed.') from None
        body = response.get('Body')
        if body is None:
            raise PrivateMediaRemoteError('Private media storage response was incomplete.')
        # Upload validation and model constraints cap original images at 10 MiB.
        # Reject a replaced/oversized remote object before callers can read it.
        content_length = response.get('ContentLength')
        if content_length is not None and content_length > 10 * 1024 * 1024:
            try:
                body.close()
            finally:
                raise PrivateMediaRemoteError('Private media object exceeds the allowed size.')
        return File(body, name=name)

    def exists(self, name):
        name = self._validate_name(name)
        try:
            self.client.head_object(Bucket=self.bucket_name, Key=name)
        except Exception as error:
            if self._is_missing(error):
                return False
            raise PrivateMediaRemoteError('Private media storage request failed.') from None
        return True

    def delete(self, name):
        name = self._validate_name(name)
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=name)
        except Exception:
            raise PrivateMediaRemoteError('Private media storage request failed.') from None

    def size(self, name):
        name = self._validate_name(name)
        try:
            response = self.client.head_object(Bucket=self.bucket_name, Key=name)
        except Exception as error:
            if self._is_missing(error):
                raise FileNotFoundError(name) from None
            raise PrivateMediaRemoteError('Private media storage request failed.') from None
        try:
            return int(response['ContentLength'])
        except (KeyError, TypeError, ValueError):
            raise PrivateMediaRemoteError('Private media storage response was incomplete.') from None

    def get_modified_time(self, name):
        name = self._validate_name(name)
        try:
            response = self.client.head_object(Bucket=self.bucket_name, Key=name)
            return response['LastModified']
        except Exception as error:
            if self._is_missing(error):
                raise FileNotFoundError(name) from None
            raise PrivateMediaRemoteError('Private media storage request failed.') from None

    def url(self, name):
        self._validate_name(name)
        raise ValueError('Private media is not available through storage URLs.')

    def listdir(self, path):
        raise NotImplementedError('Private R2 storage does not support object inventory.')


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

        The local backend uses Django's optional ``listdir`` API. R2 deliberately
        does not expose inventory, so reconciliation reports storage unavailable.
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
