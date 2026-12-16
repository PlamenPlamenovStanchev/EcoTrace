"""Non-secret environment requirements for backup workflow preflight."""

from __future__ import annotations

from collections.abc import Mapping

from django.core.exceptions import ImproperlyConfigured

from apps.core.backup import BackupError, BackupProviderError


BACKUP_EXECUTION_VARIABLES = (
    "BACKUP_DATABASE_URL",
    "BACKUP_ENCRYPTION_KEY",
    "MEDIA_BACKUP_R2_ENDPOINT_URL",
    "MEDIA_BACKUP_R2_BUCKET_NAME",
    "MEDIA_BACKUP_R2_ACCESS_KEY_ID",
    "MEDIA_BACKUP_R2_SECRET_ACCESS_KEY",
    "BACKUP_R2_ENDPOINT_URL",
    "BACKUP_R2_BUCKET_NAME",
    "BACKUP_R2_ACCESS_KEY_ID",
    "BACKUP_R2_SECRET_ACCESS_KEY",
)


def missing_backup_execution_variables(environment: Mapping[str, str]) -> tuple[str, ...]:
    """Return missing names only; values must never reach workflow logs."""
    return tuple(name for name in BACKUP_EXECUTION_VARIABLES if not environment.get(name, "").strip())


BACKUP_STAGE_CODES = {
    "configuration": "CONFIGURATION_INVALID",
    "encryption_key": "ENCRYPTION_KEY_INVALID",
    "postgres_tools": "POSTGRES_TOOLS_FAILED",
    "neon_pg_dump": "NEON_DUMP_FAILED",
    "pg_restore_validation": "POSTGRES_ARCHIVE_INVALID",
    "source_media": "SOURCE_MEDIA_FAILED",
    "bundle_creation": "BUNDLE_CREATION_FAILED",
    "encryption": "ENCRYPTION_FAILED",
    "destination_upload": "DESTINATION_UPLOAD_FAILED",
    "destination_head": "DESTINATION_HEAD_FAILED",
    "destination_put": "DESTINATION_PUT_FAILED",
    "remote_verification": "REMOTE_VERIFICATION_FAILED",
    "workspace": "WORKSPACE_FAILED",
}


def safe_backup_failure_diagnostic(stage: str, error: Exception) -> str:
    """Render an allowlisted failure diagnostic without error details or values."""
    try:
        code = BACKUP_STAGE_CODES[stage]
    except KeyError as exc:
        raise ValueError("Unknown backup diagnostic stage.") from exc
    category = (
        "configuration" if isinstance(error, ImproperlyConfigured)
        else "provider" if isinstance(error, BackupProviderError)
        else "operational" if isinstance(error, BackupError)
        else "local_io" if isinstance(error, OSError)
        else "unexpected"
    )
    provider_code = f" provider_code={error.provider_code}" if isinstance(error, BackupProviderError) else ""
    return f"Backup failed: stage={stage} category={category} code={code}{provider_code}."
