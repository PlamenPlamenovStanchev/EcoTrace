"""Non-secret environment requirements for backup workflow preflight."""

from __future__ import annotations

from collections.abc import Mapping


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
