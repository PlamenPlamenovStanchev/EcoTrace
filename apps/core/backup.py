"""Manual-first, fail-closed backup and isolated restore primitives.

This module is intentionally not part of request handling.  Its R2 clients are
separate from the application's private-media facade because backup inventory
requires list permission while the runtime facade deliberately does not.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tarfile
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

from apps.media_assets.storage import validate_private_media_key


CHUNK_SIZE = 1024 * 1024
ENCRYPTED_MAGIC = b"ECOTRACE-BACKUP-V1\0"
BACKUP_NAMESPACE = "ecotrace-backups/"
MANIFEST_VERSION = 1
_BACKUP_KEY = re.compile(
    r"^ecotrace-backups/(\d{4}-\d{2}-\d{2}T\d{6}Z)-[0-9a-f]{7,64}\.tar\.enc$"
)


class BackupError(RuntimeError):
    """A safe operational failure; provider details must stay out of logs."""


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


def parse_direct_neon_backup_url(value: str) -> dict[str, str]:
    parsed = urlsplit(value)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname or "-pooler" in parsed.hostname:
        raise ImproperlyConfigured("BACKUP_DATABASE_URL must use a direct Neon PostgreSQL endpoint.")
    query = dict(part.split("=", 1) for part in parsed.query.split("&") if "=" in part)
    if query.get("sslmode") != "verify-full" or not parsed.username or not parsed.password or not parsed.path.strip("/"):
        raise ImproperlyConfigured("BACKUP_DATABASE_URL requires credentials and sslmode=verify-full.")
    return {"host": parsed.hostname, "port": str(parsed.port or 5432), "database": unquote(parsed.path.lstrip("/")), "user": unquote(parsed.username), "password": unquote(parsed.password)}


def run_pg_dump(database_url: str, destination: Path, *, pg_dump: str = "pg_dump", pg_restore: str = "pg_restore") -> None:
    """Create and locally validate a custom archive without placing a URL in argv."""
    connection = parse_direct_neon_backup_url(database_url)
    environment = {"PGHOST": connection["host"], "PGPORT": connection["port"], "PGDATABASE": connection["database"], "PGUSER": connection["user"], "PGPASSWORD": connection["password"], "PGSSLMODE": "verify-full"}
    safe_environment = {**os.environ, **environment}
    try:
        dumped = subprocess.run([pg_dump, "--format=custom", "--no-owner", "--no-privileges", "--file", str(destination)], env=safe_environment, capture_output=True, text=False, timeout=1800, check=False)
        if dumped.returncode != 0 or not destination.is_file() or not destination.stat().st_size:
            raise BackupError("pg_dump did not produce a usable backup archive.")
        inspected = subprocess.run([pg_restore, "--list", str(destination)], env=safe_environment, capture_output=True, text=False, timeout=120, check=False)
        if inspected.returncode != 0:
            raise BackupError("pg_restore could not validate the database archive.")
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError("PostgreSQL backup tooling did not complete.") from error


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
    return boto3.client("s3", endpoint_url=endpoint_url, aws_access_key_id=access_key_id, aws_secret_access_key=secret_access_key, region_name=region_name, config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}, s3={"addressing_style": "path"}))


def snapshot_media(client, bucket: str, destination: Path) -> list[dict]:
    """Stream a paginated, validated R2 media snapshot into a tar archive."""
    records: list[dict] = []
    seen: set[str] = set()
    try:
        paginator = client.get_paginator("list_objects_v2")
        with tarfile.open(destination, "w") as archive:
            for page in paginator.paginate(Bucket=bucket, Prefix="observations/"):
                for entry in page.get("Contents", []):
                    key = validate_private_media_key(entry.get("Key"))
                    if key in seen:
                        raise BackupError("Media backup inventory contains duplicate keys.")
                    seen.add(key)
                    response = client.get_object(Bucket=bucket, Key=key)
                    body = response.get("Body")
                    if body is None:
                        raise BackupError("Media backup object response was incomplete.")
                    try:
                        digest, size = hashlib.sha256(), 0
                        temporary = destination.parent / (hashlib.sha256(key.encode()).hexdigest() + ".object")
                        with temporary.open("xb") as output:
                            for chunk in iter(lambda: body.read(CHUNK_SIZE), b""):
                                digest.update(chunk); size += len(chunk); output.write(chunk)
                        if entry.get("Size") is not None and size != entry["Size"]:
                            raise BackupError("Media object changed during snapshot.")
                        info = tarfile.TarInfo(key); info.size = size; info.mtime = int(datetime.now(UTC).timestamp())
                        with temporary.open("rb") as payload: archive.addfile(info, payload)
                        temporary.unlink(missing_ok=True)
                        records.append({"key": key, "bytes": size, "sha256": digest.hexdigest(), "content_type": response.get("ContentType", "")})
                    finally:
                        body.close()
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Media backup operation failed.") from error
    return records


@dataclass(frozen=True)
class RetentionObject:
    key: str
    created_at: datetime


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
