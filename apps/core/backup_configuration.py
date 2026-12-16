"""Non-secret environment requirements for backup workflow preflight."""

from __future__ import annotations

from collections.abc import Mapping

from django.core.exceptions import ImproperlyConfigured

from apps.core.backup import BackupError, BackupProviderError, chained_safe_r2_provider_code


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
    "retention_configuration": "RETENTION_CONFIGURATION_INVALID",
    "retention_expected_newest": "RETENTION_EXPECTED_NEWEST_INVALID",
    "retention_r2_client": "RETENTION_R2_CLIENT_FAILED",
    "retention_inventory": "RETENTION_INVENTORY_FAILED",
    "retention_planning": "RETENTION_PLANNING_FAILED",
    "retention_newest_match": "RETENTION_NEWEST_MISMATCH",
    "retention_verification": "RETENTION_VERIFICATION_FAILED",
    "retention_consistency": "RETENTION_CONSISTENCY_FAILED",
    "retention_deletion": "RETENTION_DELETION_FAILED",
}


def safe_backup_failure_diagnostic(stage: str, error: Exception) -> str:
    """Render an allowlisted failure diagnostic without error details or values."""
    try:
        code = BACKUP_STAGE_CODES[stage]
    except KeyError as exc:
        raise ValueError("Unknown backup diagnostic stage.") from exc
    provider_code = (
        error.provider_code if isinstance(error, BackupProviderError)
        else chained_safe_r2_provider_code(error)
    )
    category = (
        "configuration" if isinstance(error, ImproperlyConfigured)
        else "provider" if provider_code is not None
        else "operational" if isinstance(error, BackupError)
        else "local_io" if isinstance(error, OSError)
        else "unexpected"
    )
    provider_suffix = f" provider_code={provider_code}" if provider_code is not None else ""
    return f"Backup failed: stage={stage} category={category} code={code}{provider_suffix}."
