"""Manual-first, fail-closed backup and isolated restore primitives.

This module is intentionally not part of request handling.  Its R2 clients are
separate from the application's private-media facade because backup inventory
requires list permission while the runtime facade deliberately does not.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import tarfile
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

from apps.media_assets.storage import validate_private_media_key


CHUNK_SIZE = 1024 * 1024
DEFAULT_MAX_BACKUP_ARTIFACT_BYTES = 1024 * 1024 * 1024
ENCRYPTED_MAGIC = b"ECOTRACE-BACKUP-V1\0"
BACKUP_NAMESPACE = "ecotrace-backups/"
MANIFEST_VERSION = 1
_BACKUP_KEY = re.compile(
    r"^ecotrace-backups/(\d{4}-\d{2}-\d{2}T\d{6}Z)-[0-9a-f]{7,64}\.tar\.enc$"
)


class BackupError(RuntimeError):
    """A safe operational failure; provider details must stay out of logs."""


class BackupProviderError(BackupError):
    """A provider failure reduced to a fixed operation and allowlisted code."""

    def __init__(self, stage: str, provider_code: str, message: str = "Backup provider operation failed."):
        super().__init__(message)
        self.stage = stage
        self.provider_code = provider_code


_SAFE_R2_ERROR_CODES = frozenset({
    "AccessDenied", "NoSuchBucket", "SignatureDoesNotMatch", "InvalidAccessKeyId",
    "InvalidRequest", "BadDigest", "PreconditionFailed",
})
_SAFE_R2_HTTP_STATUSES = frozenset({400, 403, 404, 409, 411, 412})


def safe_r2_provider_code(error: Exception) -> str:
    """Extract only a small, non-sensitive R2 error classification."""
    response = getattr(error, "response", None)
    if not isinstance(response, dict):
        return "UNKNOWN"
    code = str(response.get("Error", {}).get("Code", ""))
    if code in _SAFE_R2_ERROR_CODES:
        return code
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    if status in _SAFE_R2_HTTP_STATUSES:
        return f"HTTP_{status}"
    return "UNKNOWN"


def chained_safe_r2_provider_code(error: Exception) -> str | None:
    """Find a provider response in an exception chain without exposing it."""
    current = error
    for _ in range(4):
        if isinstance(getattr(current, "response", None), dict):
            return safe_r2_provider_code(current)
        current = current.__cause__ or current.__context__
        if current is None:
            return None
    return None


def _safe_r2_provider_code(error: Exception) -> str:
    """Backward-compatible internal alias for existing upload helpers."""
    return safe_r2_provider_code(error)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _encryption_key(value: str) -> bytes:
    try:
        key = base64.urlsafe_b64decode(value.encode("ascii"))
    except (UnicodeEncodeError, ValueError) as error:
        raise ImproperlyConfigured("BACKUP_ENCRYPTION_KEY is not valid base64.") from error
    if len(key) != 32:
        raise ImproperlyConfigured("BACKUP_ENCRYPTION_KEY must decode to exactly 32 bytes.")
    return key


def encrypt_file(source: Path, destination: Path, encoded_key: str) -> None:
    """Write an AES-256-GCM encrypted file, bounded to one input chunk."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    nonce = os.urandom(12)
    cipher = Cipher(algorithms.AES(_encryption_key(encoded_key)), modes.GCM(nonce))
    encryptor = cipher.encryptor()
    with source.open("rb") as input_file, destination.open("xb") as output_file:
        output_file.write(ENCRYPTED_MAGIC + nonce)
        for chunk in iter(lambda: input_file.read(CHUNK_SIZE), b""):
            output_file.write(encryptor.update(chunk))
        output_file.write(encryptor.finalize())
        output_file.write(encryptor.tag)


def decrypt_file(source: Path, destination: Path, encoded_key: str) -> None:
    """Authenticate before making decrypted output available to callers."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    size = source.stat().st_size
    header_size = len(ENCRYPTED_MAGIC) + 12
    if size <= header_size + 16:
        raise BackupError("Backup artifact is truncated.")
    with source.open("rb") as input_file:
        if input_file.read(len(ENCRYPTED_MAGIC)) != ENCRYPTED_MAGIC:
            raise BackupError("Backup artifact format is not recognised.")
        nonce = input_file.read(12)
        input_file.seek(-16, os.SEEK_END)
        tag = input_file.read(16)
        input_file.seek(header_size)
        remaining = size - header_size - 16
        decryptor = Cipher(algorithms.AES(_encryption_key(encoded_key)), modes.GCM(nonce, tag)).decryptor()
        temporary = destination.with_suffix(destination.suffix + ".partial")
        try:
            with temporary.open("xb") as output_file:
                while remaining:
                    chunk = input_file.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise BackupError("Backup artifact is truncated.")
                    remaining -= len(chunk)
                    output_file.write(decryptor.update(chunk))
                output_file.write(decryptor.finalize())
            temporary.replace(destination)
        except InvalidTag as error:
            temporary.unlink(missing_ok=True)
            raise BackupError("Backup artifact authentication failed.") from error
        except Exception:
            temporary.unlink(missing_ok=True)
            raise


def validate_member_name(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if not name or "\\" in name or path.is_absolute() or ".." in path.parts or path == ".":
        raise BackupError("Backup archive contains an unsafe member path.")
    return path


def validate_tar_archive(path: Path, *, expected: set[str] | None = None) -> set[str]:
    """Reject traversal, links, special files, and duplicate names before extraction."""
    names: set[str] = set()
    try:
        with tarfile.open(path, "r") as archive:
            for member in archive:
                validate_member_name(member.name)
                if not member.isfile() or member.name in names:
                    raise BackupError("Backup archive contains unsafe or duplicate members.")
                names.add(member.name)
    except (tarfile.TarError, OSError) as error:
        raise BackupError("Backup archive cannot be read.") from error
    if expected is not None and names != expected:
        raise BackupError("Backup archive has an incomplete or unexpected layout.")
    return names


def build_manifest(*, database: Path, media: Path, media_objects: list[dict], revision: str, created_at: datetime) -> dict:
    if created_at.tzinfo is None:
        raise ValueError("created_at must be timezone-aware.")
    return {
        "version": MANIFEST_VERSION,
        "created_at": created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_revision": revision,
        "database": {"name": "database.dump", "bytes": database.stat().st_size, "sha256": sha256_file(database)},
        "media": {"name": "media.tar", "objects": media_objects, "object_count": len(media_objects), "bytes": media.stat().st_size, "sha256": sha256_file(media)},
    }


def validate_manifest(manifest: dict) -> None:
    if not isinstance(manifest, dict) or manifest.get("version") != MANIFEST_VERSION:
        raise BackupError("Backup manifest version is unsupported.")
    for section in ("database", "media"):
        item = manifest.get(section)
        if not isinstance(item, dict) or not isinstance(item.get("bytes"), int) or item["bytes"] < 0:
            raise BackupError("Backup manifest is incomplete.")
        if not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))):
            raise BackupError("Backup manifest has an invalid checksum.")
    objects = manifest["media"].get("objects")
    if not isinstance(objects, list) or manifest["media"].get("object_count") != len(objects):
        raise BackupError("Backup media manifest is incomplete.")
    seen = set()
    for item in objects:
        if not isinstance(item, dict) or validate_private_media_key(item.get("key")) in seen:
            raise BackupError("Backup media manifest contains invalid keys.")
        seen.add(item["key"])
        if not isinstance(item.get("bytes"), int) or item["bytes"] < 0 or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))):
            raise BackupError("Backup media manifest is incomplete.")


def validate_bundle(bundle: Path, workspace: Path) -> dict:
    validate_tar_archive(bundle, expected={"database.dump", "media.tar", "manifest.json"})
    workspace.mkdir(parents=True, exist_ok=False)
    with tarfile.open(bundle, "r") as archive:
        archive.extractall(workspace, filter="data")
    try:
        manifest = json.loads((workspace / "manifest.json").read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BackupError("Backup manifest cannot be read.") from error
    validate_manifest(manifest)
    for member, details in (("database.dump", manifest["database"]), ("media.tar", manifest["media"])):
        candidate = workspace / member
        if candidate.stat().st_size != details["bytes"] or sha256_file(candidate) != details["sha256"]:
            raise BackupError("Backup integrity verification failed.")
    validate_tar_archive(workspace / "media.tar", expected={item["key"] for item in manifest["media"]["objects"]})
    return manifest


def materialize_verified_restore(artifact: Path, encoded_key: str, destination: Path) -> dict:
    """Decrypt, validate, and atomically materialize an isolated restore workspace."""
    if not artifact.is_file() or destination.exists() or not destination.parent.is_dir():
        raise BackupError("Restore workspace is not safe to create.")
    temporary = Path(tempfile.mkdtemp(prefix="ecotrace-restore-", dir=destination.parent))
    try:
        bundle = temporary / "bundle.tar"
        decrypt_file(artifact, bundle, encoded_key)
        contents = temporary / "validated"
        manifest = validate_bundle(bundle, contents)
        media_root = temporary / "media"
        media_root.mkdir()
        media_archive = contents / "media.tar"
        expected = {item["key"] for item in manifest["media"]["objects"]}
        validate_tar_archive(media_archive, expected=expected)
        with tarfile.open(media_archive, "r") as archive:
            archive.extractall(media_root, filter="data")
        shutil.copy2(contents / "database.dump", temporary / "database.dump")
        shutil.copy2(contents / "manifest.json", temporary / "manifest.json")
        shutil.rmtree(contents)
        bundle.unlink()
        temporary.replace(destination)
        return manifest
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def verify_materialized_media(workspace: Path) -> tuple[dict, int, int]:
    """Recheck every locally materialized media object without reporting keys."""
    try:
        manifest = json.loads((workspace / "manifest.json").read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BackupError("Restore manifest cannot be read.") from error
    validate_manifest(manifest)
    media_root = workspace / "media"
    if not media_root.is_dir():
        raise BackupError("Restore media directory is missing.")
    total_bytes = 0
    for item in manifest["media"]["objects"]:
        key = validate_private_media_key(item["key"])
        candidate = media_root / PurePosixPath(key)
        if not candidate.is_file() or candidate.stat().st_size != item["bytes"]:
            raise BackupError("Restore media verification failed.")
        if sha256_file(candidate) != item["sha256"]:
            raise BackupError("Restore media verification failed.")
        total_bytes += item["bytes"]
    return manifest, len(manifest["media"]["objects"]), total_bytes


def new_backup_key(*, created_at: datetime, identifier: str | None = None) -> str:
    """Create a collision-resistant, retention-recognised backup object key."""
    if created_at.tzinfo is None:
        raise ValueError("created_at must be timezone-aware.")
    identifier = identifier or secrets.token_hex(16)
    if not re.fullmatch(r"[0-9a-f]{7,64}", identifier):
        raise ValueError("Backup identifier must contain 7 to 64 lowercase hexadecimal characters.")
    timestamp = created_at.astimezone(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    return f"{BACKUP_NAMESPACE}{timestamp}-{identifier}.tar.enc"


def build_bundle(*, database: Path, media: Path, media_objects: list[dict], revision: str,
                 created_at: datetime, destination: Path) -> dict:
    """Create the plaintext bundle locally; callers must encrypt it before upload."""
    manifest = build_manifest(
        database=database,
        media=media,
        media_objects=media_objects,
        revision=revision,
        created_at=created_at,
    )
    validate_manifest(manifest)
    try:
        with tarfile.open(destination, "x") as archive:
            archive.add(database, arcname="database.dump")
            archive.add(media, arcname="media.tar")
            payload = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(payload)
            info.mtime = int(created_at.timestamp())
            archive.addfile(info, io.BytesIO(payload))
    except (OSError, tarfile.TarError) as error:
        raise BackupError("Backup bundle could not be created.") from error
    return manifest


def parse_direct_neon_backup_url(value: str) -> dict[str, str]:
    parsed = urlsplit(value)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname or "-pooler" in parsed.hostname:
        raise ImproperlyConfigured("BACKUP_DATABASE_URL must use a direct Neon PostgreSQL endpoint.")
    query = {}
    for name, option in parse_qsl(parsed.query, keep_blank_values=True):
        normalized = name.lower()
        if normalized in query:
            raise ImproperlyConfigured("BACKUP_DATABASE_URL contains duplicate TLS options.")
        query[normalized] = option
    if (
        query.get("sslmode") != "verify-full"
        or query.get("sslrootcert", "system") != "system"
        or query.get("channel_binding", "require") != "require"
        or not parsed.username
        or not parsed.password
        or not parsed.path.strip("/")
    ):
        raise ImproperlyConfigured("BACKUP_DATABASE_URL requires credentials and sslmode=verify-full.")
    return {"host": parsed.hostname, "port": str(parsed.port or 5432), "database": unquote(parsed.path.lstrip("/")), "user": unquote(parsed.username), "password": unquote(parsed.password)}


def preflight_pg_tools(*, pg_dump: str = "pg_dump", pg_restore: str = "pg_restore",
                       minimum_major: int = 18) -> None:
    """Require client tools new enough for the production PostgreSQL server."""
    versions = {}
    try:
        for name, executable in (("pg_dump", pg_dump), ("pg_restore", pg_restore)):
            result = subprocess.run(
                [executable, "--version"], capture_output=True, text=True,
                timeout=15, check=False,
            )
            match = re.search(r"PostgreSQL\)?\s+(\d+)(?:\.\d+)?", result.stdout)
            if result.returncode or match is None:
                raise BackupError("PostgreSQL backup tools could not be version-checked.")
            versions[name] = int(match.group(1))
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError("PostgreSQL backup tools could not be version-checked.") from error
    if min(versions.values()) < minimum_major:
        raise BackupError("PostgreSQL backup tools are not compatible with production.")


def run_pg_dump(database_url: str, destination: Path, *, pg_dump: str = "pg_dump") -> None:
    """Create a custom archive without placing a URL in argv."""
    connection = parse_direct_neon_backup_url(database_url)
    environment = {
        "PGHOST": connection["host"],
        "PGPORT": connection["port"],
        "PGDATABASE": connection["database"],
        "PGUSER": connection["user"],
        "PGPASSWORD": connection["password"],
        "PGSSLMODE": "verify-full",
        "PGSSLROOTCERT": "system",
        "PGCHANNELBINDING": "require",
    }
    # Keep unrelated application and object-storage credentials out of the
    # pg_dump process.  libpq receives only its dedicated connection values.
    inherited = {
        name: os.environ[name]
        for name in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG")
        if name in os.environ
    }
    safe_environment = {**inherited, **environment}
    try:
        dumped = subprocess.run([pg_dump, "--format=custom", "--no-owner", "--no-privileges", "--file", str(destination)], env=safe_environment, capture_output=True, text=False, timeout=1800, check=False)
        if dumped.returncode != 0 or not destination.is_file() or not destination.stat().st_size:
            raise BackupError("pg_dump did not produce a usable backup archive.")
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError("PostgreSQL backup tooling did not complete.") from error


def validate_pg_dump_archive(destination: Path, *, pg_restore: str = "pg_restore") -> None:
    """Validate a locally created custom archive without database credentials."""
    inherited = {
        name: os.environ[name]
        for name in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG")
        if name in os.environ
    }
    try:
        inspected = subprocess.run(
            [pg_restore, "--list", str(destination)],
            env=inherited,
            capture_output=True,
            text=False,
            timeout=120,
            check=False,
        )
        if inspected.returncode != 0:
            raise BackupError("pg_restore could not validate the database archive.")
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError("PostgreSQL archive validation did not complete.") from error


def validate_encryption_key(encoded_key: str) -> None:
    """Check the backup key format without exposing key material."""
    _encryption_key(encoded_key)


def make_r2_client(*, endpoint_url: str, access_key_id: str, secret_access_key: str, region_name: str = "auto"):
    """Build the separate, TLS-only backup client; callers choose least privilege."""
    parsed = urlsplit(endpoint_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.username or parsed.password or region_name != "auto":
        raise ImproperlyConfigured("Backup R2 endpoint must be an HTTPS Cloudflare R2 origin with auto region.")
    try:
        import boto3
        from botocore.config import Config
    except ImportError as error:
        raise ImproperlyConfigured("Backup R2 access requires boto3.") from error
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name=region_name,
        config=Config(
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": "path"},
            # R2 does not support optional PutObject checksum-algorithm
            # headers. Integrity is enforced by local SHA-256 and AES-GCM.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def snapshot_media(client, bucket: str, destination: Path, *, max_objects: int = 10_000,
                   max_bytes: int = 2 * 1024 * 1024 * 1024) -> list[dict]:
    """Stream a paginated, validated R2 media snapshot into a tar archive."""
    records: list[dict] = []
    seen: set[str] = set()
    total_bytes = 0
    if max_objects < 1 or max_bytes < 1:
        raise ValueError("Media backup limits must be positive.")
    try:
        paginator = client.get_paginator("list_objects_v2")
        with tarfile.open(destination, "w") as archive:
            for page in paginator.paginate(Bucket=bucket, Prefix="observations/"):
                for entry in page.get("Contents", []):
                    key = validate_private_media_key(entry.get("Key"))
                    if key in seen:
                        raise BackupError("Media backup inventory contains duplicate keys.")
                    seen.add(key)
                    if len(seen) > max_objects:
                        raise BackupError("Media backup object limit was exceeded.")
                    response = client.get_object(Bucket=bucket, Key=key)
                    body = response.get("Body")
                    if body is None:
                        raise BackupError("Media backup object response was incomplete.")
                    try:
                        digest, size = hashlib.sha256(), 0
                        temporary = destination.parent / (hashlib.sha256(key.encode()).hexdigest() + ".object")
                        with temporary.open("xb") as output:
                            for chunk in iter(lambda: body.read(CHUNK_SIZE), b""):
                                size += len(chunk)
                                if total_bytes + size > max_bytes:
                                    raise BackupError("Media backup byte limit was exceeded.")
                                digest.update(chunk)
                                output.write(chunk)
                        if entry.get("Size") is not None and size != entry["Size"]:
                            raise BackupError("Media object changed during snapshot.")
                        info = tarfile.TarInfo(key); info.size = size; info.mtime = int(datetime.now(UTC).timestamp())
                        with temporary.open("rb") as payload: archive.addfile(info, payload)
                        temporary.unlink(missing_ok=True)
                        total_bytes += size
                        records.append({"key": key, "bytes": size, "sha256": digest.hexdigest(), "content_type": response.get("ContentType", "")})
                    finally:
                        body.close()
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Media backup operation failed.") from error
    return records


def _is_missing_object(error: Exception) -> bool:
    response = getattr(error, "response", None)
    return isinstance(response, dict) and str(response.get("Error", {}).get("Code")) in {
        "404", "NoSuchKey", "NotFound",
    }


def _is_collision(error: Exception) -> bool:
    response = getattr(error, "response", None)
    return isinstance(response, dict) and str(response.get("Error", {}).get("Code")) in {
        "409", "412", "PreconditionFailed",
    }


def upload_encrypted_backup(client, bucket: str, key: str, artifact: Path) -> None:
    """Upload one encrypted artifact without replacing a pre-existing key."""
    if parse_backup_key(key) is None or not artifact.is_file() or not artifact.stat().st_size:
        raise BackupError("Backup artifact is not valid for upload.")
    with artifact.open("rb") as candidate:
        if candidate.read(len(ENCRYPTED_MAGIC)) != ENCRYPTED_MAGIC:
            raise BackupError("Refusing to upload a non-encrypted backup artifact.")
    try:
        try:
            client.head_object(Bucket=bucket, Key=key)
        except Exception as error:
            if not _is_missing_object(error):
                raise BackupProviderError("destination_head", _safe_r2_provider_code(error)) from None
        else:
            raise BackupError("Backup identifier already exists.")
        with artifact.open("rb") as payload:
            payload.seek(0)
            client.put_object(
                Bucket=bucket,
                Key=key,
                Body=payload,
                ContentType="application/octet-stream",
                ContentLength=artifact.stat().st_size,
                IfNoneMatch="*",
            )
    except BackupError:
        raise
    except Exception as error:
        if _is_collision(error):
            raise BackupProviderError(
                "destination_put", "PreconditionFailed", "Backup identifier already exists.",
            ) from None
        raise BackupProviderError("destination_put", _safe_r2_provider_code(error)) from None


def download_backup(client, bucket: str, key: str, destination: Path, *, max_bytes: int | None = None) -> None:
    """Download one backup object into a new local path for verification."""
    if parse_backup_key(key) is None:
        raise BackupError("Backup object key is invalid.")
    try:
        response = client.get_object(Bucket=bucket, Key=key)
        body = response.get("Body")
        if body is None:
            raise BackupError("Backup object response was incomplete.")
        try:
            expected_size = response.get("ContentLength")
            if not isinstance(expected_size, int) or expected_size < 1:
                raise BackupError("Backup object response was incomplete.")
            if max_bytes is not None and expected_size > max_bytes:
                raise BackupError("Backup artifact exceeds the configured size limit.")
            written = 0
            with destination.open("xb") as output:
                for chunk in iter(lambda: body.read(CHUNK_SIZE), b""):
                    written += len(chunk)
                    if max_bytes is not None and written > max_bytes:
                        raise BackupError("Backup artifact exceeds the configured size limit.")
                    output.write(chunk)
            if written != expected_size:
                raise BackupError("Backup download was incomplete.")
        finally:
            body.close()
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Encrypted backup download failed.") from error


def verify_uploaded_backup(client, bucket: str, key: str, artifact: Path, encoded_key: str,
                           workspace: Path, *, max_bytes: int | None = None) -> dict:
    """Download, authenticate, and validate the just-uploaded encrypted artifact."""
    workspace.mkdir(parents=True, exist_ok=False)
    downloaded = workspace / "uploaded.tar.enc"
    decrypted = workspace / "bundle.tar"
    download_backup(client, bucket, key, downloaded, max_bytes=max_bytes)
    if sha256_file(downloaded) != sha256_file(artifact):
        raise BackupError("Uploaded backup integrity verification failed.")
    decrypt_file(downloaded, decrypted, encoded_key)
    return validate_bundle(decrypted, workspace / "contents")


def verify_remote_backup(client, bucket: str, key: str, encoded_key: str, workspace: Path,
                         *, max_bytes: int = DEFAULT_MAX_BACKUP_ARTIFACT_BYTES) -> dict:
    """Authenticate and validate a remote artifact before retention can delete anything."""
    workspace.mkdir(parents=True, exist_ok=False)
    downloaded = workspace / "backup.tar.enc"
    decrypted = workspace / "bundle.tar"
    download_backup(client, bucket, key, downloaded, max_bytes=max_bytes)
    decrypt_file(downloaded, decrypted, encoded_key)
    return validate_bundle(decrypted, workspace / "contents")


@dataclass(frozen=True)
class RetentionObject:
    key: str
    created_at: datetime
    size: int | None = None


@dataclass(frozen=True)
class RetentionPlan:
    newest: RetentionObject
    retained: frozenset[str]
    deletion_candidates: tuple[RetentionObject, ...]


def parse_backup_key(key: str) -> RetentionObject | None:
    match = _BACKUP_KEY.fullmatch(key)
    if not match:
        return None
    return RetentionObject(key, datetime.strptime(match.group(1), "%Y-%m-%dT%H%M%SZ").replace(tzinfo=UTC))


def retention_candidates(keys: list[str]) -> set[str]:
    """Keep 7 daily, 5 ISO-weekly, and 12 monthly snapshots; return deletion candidates."""
    objects = sorted((item for key in keys if (item := parse_backup_key(key))), key=lambda item: item.created_at, reverse=True)
    retained: set[str] = set()
    for limit, grouping in ((7, lambda d: d.date()), (5, lambda d: d.isocalendar()[:2]), (12, lambda d: (d.year, d.month))):
        groups = set()
        for item in objects:
            group = grouping(item.created_at)
            if group not in groups and len(groups) < limit:
                retained.add(item.key)
                groups.add(group)
    return {item.key for item in objects if item.key not in retained}


def list_backup_inventory(client, bucket: str, *, max_objects: int = 10_000) -> list[RetentionObject]:
    """Strictly inventory only recognised backup artifacts through all pages."""
    if max_objects < 1:
        raise ValueError("Backup inventory limit must be positive.")
    token = None
    tokens = set()
    objects: list[RetentionObject] = []
    seen = set()
    try:
        while True:
            request = {"Bucket": bucket, "Prefix": BACKUP_NAMESPACE}
            if token is not None:
                request["ContinuationToken"] = token
            page = client.list_objects_v2(**request)
            if not isinstance(page, dict) or not isinstance(page.get("Contents", []), list):
                raise BackupError("Backup inventory response was incomplete.")
            for entry in page["Contents"]:
                if not isinstance(entry, dict):
                    raise BackupError("Backup inventory contains an invalid object.")
                item = parse_backup_key(entry.get("Key"))
                size = entry.get("Size")
                if item is None or not isinstance(size, int) or size < 1 or item.key in seen:
                    raise BackupError("Backup inventory contains an unrecognised object.")
                seen.add(item.key)
                objects.append(RetentionObject(item.key, item.created_at, size))
                if len(objects) > max_objects:
                    raise BackupError("Backup inventory object limit was exceeded.")
            truncated = page.get("IsTruncated")
            next_token = page.get("NextContinuationToken")
            if truncated is False:
                if next_token is not None:
                    raise BackupError("Backup inventory pagination was inconsistent.")
                break
            if truncated is not True or not isinstance(next_token, str) or not next_token or next_token in tokens:
                raise BackupError("Backup inventory pagination was incomplete.")
            tokens.add(next_token)
            token = next_token
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Backup inventory could not be listed.") from error
    return sorted(objects, key=lambda item: (item.created_at, item.key), reverse=True)


def plan_retention(objects: list[RetentionObject]) -> RetentionPlan:
    """Select the deterministic daily/weekly/monthly union and protect newest."""
    if not objects:
        raise BackupError("Backup inventory is empty.")
    ordered = sorted(objects, key=lambda item: (item.created_at, item.key), reverse=True)
    if len({item.key for item in ordered}) != len(ordered):
        raise BackupError("Backup inventory contains duplicate keys.")
    retained = {ordered[0].key}
    for limit, grouping in (
        (7, lambda item: item.created_at.date()),
        (5, lambda item: item.created_at.isocalendar()[:2]),
        (12, lambda item: (item.created_at.year, item.created_at.month)),
    ):
        groups = set()
        for item in ordered:
            group = grouping(item)
            if group not in groups and len(groups) < limit:
                groups.add(group)
                retained.add(item.key)
    return RetentionPlan(
        newest=ordered[0],
        retained=frozenset(retained),
        deletion_candidates=tuple(item for item in ordered if item.key not in retained),
    )


def delete_retention_candidates(client, bucket: str, candidates: tuple[RetentionObject, ...]) -> tuple[str, ...]:
    """Delete only freshly size-checked, recognised retention candidates."""
    deleted = []
    try:
        for item in candidates:
            if parse_backup_key(item.key) is None or item.size is None:
                raise BackupError("Refusing to delete an unrecognised backup object.")
            current = client.head_object(Bucket=bucket, Key=item.key)
            if not isinstance(current, dict) or current.get("ContentLength") != item.size:
                raise BackupError("Backup inventory changed before deletion.")
            client.delete_object(Bucket=bucket, Key=item.key)
            deleted.append(item.key)
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Backup retention deletion failed after a partial result.") from error
    return tuple(deleted)
