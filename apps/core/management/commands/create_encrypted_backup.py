"""Create, upload, and verify one manual encrypted EcoTrace backup."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import (
    BackupError,
    BackupProviderError,
    CHUNK_SIZE,
    DEFAULT_MAX_BACKUP_ARTIFACT_BYTES,
    build_bundle,
    encrypt_file,
    make_r2_client,
    new_backup_key,
    preflight_pg_tools,
    run_pg_dump,
    snapshot_media,
    upload_encrypted_backup,
    validate_encryption_key,
    validate_pg_dump_archive,
    verify_uploaded_backup,
)
from apps.core.backup_configuration import safe_backup_failure_diagnostic


def _configuration(name: str) -> str:
    value = getattr(settings, name, None) or os.environ.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise ImproperlyConfigured("Backup configuration is incomplete.")
    return value.strip()


def _run_stage(stage: str, action):
    """Convert operational failures to fixed, non-sensitive diagnostics."""
    try:
        return action()
    except BackupProviderError as error:
        raise CommandError(safe_backup_failure_diagnostic(error.stage, error)) from None
    except (BackupError, ImproperlyConfigured, OSError) as error:
        raise CommandError(safe_backup_failure_diagnostic(stage, error)) from None
    except Exception as error:
        raise CommandError(safe_backup_failure_diagnostic(stage, error)) from None


class Command(BaseCommand):
    help = "Create, encrypt, upload, and verify one complete EcoTrace backup."

    def add_arguments(self, parser):
        parser.add_argument("--revision", required=True, help="Deployed Git revision (7-64 lowercase hex characters).")
        parser.add_argument("--pg-dump", default="pg_dump")
        parser.add_argument("--pg-restore", default="pg_restore")
        parser.add_argument("--max-media-objects", type=int, default=10_000)
        parser.add_argument("--max-media-bytes", type=int, default=512 * 1024 * 1024)
        parser.add_argument("--max-database-bytes", type=int, default=512 * 1024 * 1024)
        parser.add_argument("--max-artifact-bytes", type=int, default=DEFAULT_MAX_BACKUP_ARTIFACT_BYTES)

    def handle(self, *args, **options):
        revision = options["revision"]
        if not re.fullmatch(r"[0-9a-f]{7,64}", revision):
            raise CommandError("--revision must contain 7 to 64 lowercase hexadecimal characters.")
        if any(options[name] < 1 for name in (
            "max_media_objects", "max_media_bytes", "max_database_bytes", "max_artifact_bytes",
        )):
            raise CommandError("Backup limits must be positive.")

        def configure_clients():
            source = make_r2_client(
                endpoint_url=_configuration("MEDIA_BACKUP_R2_ENDPOINT_URL"),
                access_key_id=_configuration("MEDIA_BACKUP_R2_ACCESS_KEY_ID"),
                secret_access_key=_configuration("MEDIA_BACKUP_R2_SECRET_ACCESS_KEY"),
                region_name=_configuration("MEDIA_BACKUP_R2_REGION"),
            )
            destination = make_r2_client(
                endpoint_url=_configuration("BACKUP_R2_ENDPOINT_URL"),
                access_key_id=_configuration("BACKUP_R2_ACCESS_KEY_ID"),
                secret_access_key=_configuration("BACKUP_R2_SECRET_ACCESS_KEY"),
                region_name=_configuration("BACKUP_R2_REGION"),
            )
            return source, destination

        source_client, destination_client = _run_stage("configuration", configure_clients)
        source_bucket = _run_stage("configuration", lambda: _configuration("MEDIA_BACKUP_R2_BUCKET_NAME"))
        destination_bucket = _run_stage("configuration", lambda: _configuration("BACKUP_R2_BUCKET_NAME"))
        if source_bucket == destination_bucket:
            raise CommandError("Backup failed: stage=configuration category=configuration code=CONFIGURATION_INVALID.")
        encryption_key = _run_stage("configuration", lambda: _configuration("BACKUP_ENCRYPTION_KEY"))
        _run_stage("encryption_key", lambda: validate_encryption_key(encryption_key))
        database_url = _run_stage("configuration", lambda: _configuration("BACKUP_DATABASE_URL"))
        created_at = datetime.now(UTC)
        backup_key = new_backup_key(created_at=created_at)

        try:
            with tempfile.TemporaryDirectory(prefix="ecotrace-backup-") as directory:
                workspace = Path(directory)
                database = workspace / "database.dump"
                media = workspace / "media.tar"
                bundle = workspace / "bundle.tar"
                encrypted = workspace / "bundle.tar.enc"
                _run_stage("postgres_tools", lambda: preflight_pg_tools(
                    pg_dump=options["pg_dump"], pg_restore=options["pg_restore"],
                ))
                _run_stage("neon_pg_dump", lambda: run_pg_dump(
                    database_url, database, pg_dump=options["pg_dump"],
                ))
                _run_stage("pg_restore_validation", lambda: validate_pg_dump_archive(
                    database, pg_restore=options["pg_restore"],
                ))
                _run_stage("neon_pg_dump", lambda: _check_database_size(
                    database, options["max_database_bytes"],
                ))
                media_objects = _run_stage("source_media", lambda: snapshot_media(
                    source_client,
                    source_bucket,
                    media,
                    max_objects=options["max_media_objects"],
                    max_bytes=options["max_media_bytes"],
                ))
                _run_stage("bundle_creation", lambda: _check_bundle_size(
                    database, media, options["max_artifact_bytes"],
                ))
                _run_stage("bundle_creation", lambda: build_bundle(
                    database=database,
                    media=media,
                    media_objects=media_objects,
                    revision=revision,
                    created_at=created_at,
                    destination=bundle,
                ))
                _run_stage("encryption", lambda: encrypt_file(bundle, encrypted, encryption_key))
                _run_stage("encryption", lambda: _check_encrypted_size(
                    encrypted, options["max_artifact_bytes"],
                ))
                _run_stage("destination_upload", lambda: upload_encrypted_backup(
                    destination_client, destination_bucket, backup_key, encrypted,
                ))
                manifest = _run_stage("remote_verification", lambda: verify_uploaded_backup(
                    destination_client,
                    destination_bucket,
                    backup_key,
                    encrypted,
                    encryption_key,
                    workspace / "verification",
                    max_bytes=options["max_artifact_bytes"],
                ))
        except OSError as error:
            raise CommandError(safe_backup_failure_diagnostic("workspace", error)) from None

        self.stdout.write(self.style.SUCCESS(
            f"Encrypted backup verified: {backup_key} ({manifest['media']['object_count']} media objects)."
        ))


def _check_database_size(database: Path, maximum: int) -> None:
    if database.stat().st_size > maximum:
        raise BackupError("Database backup byte limit was exceeded.")


def _check_bundle_size(database: Path, media: Path, maximum: int) -> None:
    if database.stat().st_size + media.stat().st_size > maximum - CHUNK_SIZE:
        raise BackupError("Backup bundle would exceed the configured artifact size limit.")


def _check_encrypted_size(encrypted: Path, maximum: int) -> None:
    if encrypted.stat().st_size > maximum:
        raise BackupError("Encrypted backup exceeds the configured artifact size limit.")
