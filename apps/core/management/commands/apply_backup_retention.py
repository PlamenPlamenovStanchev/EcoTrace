"""Plan or explicitly apply the manual EcoTrace backup retention policy."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import (
    BackupError,
    BackupProviderError,
    DEFAULT_MAX_BACKUP_ARTIFACT_BYTES,
    delete_retention_candidates,
    list_backup_inventory,
    make_r2_client,
    plan_retention,
    parse_backup_key,
    verify_remote_backup,
)
from apps.core.backup_configuration import safe_backup_failure_diagnostic


def _configuration(name: str) -> str:
    value = getattr(settings, name, None) or os.environ.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise ImproperlyConfigured("Retention configuration is incomplete.")
    return value.strip()


def _run_stage(stage: str, action):
    """Report a fixed retention stage without exposing provider details."""
    try:
        return action()
    except BackupProviderError as error:
        raise CommandError(safe_backup_failure_diagnostic(error.stage, error)) from None
    except Exception as error:
        raise CommandError(safe_backup_failure_diagnostic(stage, error)) from None


class Command(BaseCommand):
    help = "Plan backup retention by default; delete only with --delete after newest-artifact verification."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Explicitly authorize deletion candidates.")
        parser.add_argument("--expected-newest", help="Required with --delete; must be the just-verified backup key.")
        parser.add_argument("--max-inventory-objects", type=int, default=10_000)
        parser.add_argument("--max-artifact-bytes", type=int, default=DEFAULT_MAX_BACKUP_ARTIFACT_BYTES)

    def handle(self, *args, **options):
        def validate_options():
            if options["max_inventory_objects"] < 1 or options["max_artifact_bytes"] < 1:
                raise BackupError("Retention limits must be positive.")
            if options["delete"] and not options["expected_newest"]:
                raise BackupError("Missing expected newest artifact.")

        _run_stage("retention_configuration", validate_options)
        if options["delete"]:
            _run_stage("retention_expected_newest", lambda: _validate_expected_newest(options["expected_newest"]))

        def create_client():
            return make_r2_client(
                endpoint_url=_configuration("BACKUP_R2_ENDPOINT_URL"),
                access_key_id=_configuration("BACKUP_R2_ACCESS_KEY_ID"),
                secret_access_key=_configuration("BACKUP_R2_SECRET_ACCESS_KEY"),
                region_name=_configuration("BACKUP_R2_REGION"),
            )

        client = _run_stage("retention_r2_client", create_client)
        bucket = _run_stage("retention_configuration", lambda: _configuration("BACKUP_R2_BUCKET_NAME"))
        inventory = _run_stage("retention_inventory", lambda: list_backup_inventory(
            client, bucket, max_objects=options["max_inventory_objects"],
        ))
        plan = _run_stage("retention_planning", lambda: plan_retention(inventory))
        if not options["delete"]:
            self.stdout.write(
                f"Retention dry run: protect {len(plan.retained)} objects; "
                f"would delete {len(plan.deletion_candidates)} objects."
            )
            return

        _run_stage("retention_newest_match", lambda: _match_expected_newest(
            plan.newest.key, options["expected_newest"],
        ))
        encryption_key = _run_stage("retention_configuration", lambda: _configuration("BACKUP_ENCRYPTION_KEY"))
        _run_stage("retention_verification", lambda: _verify_newest(
            client, bucket, plan.newest.key, encryption_key, options["max_artifact_bytes"],
        ))
        fresh_inventory = _run_stage("retention_consistency", lambda: list_backup_inventory(
            client, bucket, max_objects=options["max_inventory_objects"],
        ))
        _run_stage("retention_consistency", lambda: _assert_inventory_unchanged(inventory, fresh_inventory))
        deleted = _run_stage("retention_deletion", lambda: delete_retention_candidates(
            client, bucket, plan.deletion_candidates,
        ))
        self.stdout.write(self.style.SUCCESS(
            f"Retention applied: protected {len(plan.retained)} objects; deleted {len(deleted)} objects."
        ))


def _validate_expected_newest(key: str) -> None:
    if parse_backup_key(key) is None:
        raise BackupError("Expected backup key is invalid.")


def _match_expected_newest(newest: str, expected: str) -> None:
    if newest != expected:
        raise BackupError("Expected backup is not newest.")


def _verify_newest(client, bucket: str, key: str, encryption_key: str, maximum: int) -> None:
    with tempfile.TemporaryDirectory(prefix="ecotrace-retention-verify-") as directory:
        verify_remote_backup(
            client,
            bucket,
            key,
            encryption_key,
            Path(directory) / "verification",
            max_bytes=maximum,
        )


def _assert_inventory_unchanged(before, after) -> None:
    if [(item.key, item.size) for item in after] != [(item.key, item.size) for item in before]:
        raise BackupError("Backup inventory changed during retention verification.")
