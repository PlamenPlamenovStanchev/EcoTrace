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
    DEFAULT_MAX_BACKUP_ARTIFACT_BYTES,
    delete_retention_candidates,
    list_backup_inventory,
    make_r2_client,
    plan_retention,
    verify_remote_backup,
)


def _configuration(name: str) -> str:
    value = getattr(settings, name, None) or os.environ.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise CommandError(f"{name} is required.")
    return value.strip()


class Command(BaseCommand):
    help = "Plan backup retention by default; delete only with --delete after newest-artifact verification."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Explicitly authorize deletion candidates.")
        parser.add_argument("--expected-newest", help="Required with --delete; must be the just-verified backup key.")
        parser.add_argument("--max-inventory-objects", type=int, default=10_000)
        parser.add_argument("--max-artifact-bytes", type=int, default=DEFAULT_MAX_BACKUP_ARTIFACT_BYTES)

    def handle(self, *args, **options):
        if options["max_inventory_objects"] < 1 or options["max_artifact_bytes"] < 1:
            raise CommandError("Retention limits must be positive.")
        if options["delete"] and not options["expected_newest"]:
            raise CommandError("--delete requires --expected-newest from this workflow execution.")
        try:
            client = make_r2_client(
                endpoint_url=_configuration("BACKUP_R2_ENDPOINT_URL"),
                access_key_id=_configuration("BACKUP_R2_ACCESS_KEY_ID"),
                secret_access_key=_configuration("BACKUP_R2_SECRET_ACCESS_KEY"),
                region_name=_configuration("BACKUP_R2_REGION"),
            )
        except ImproperlyConfigured as error:
            raise CommandError("Backup configuration is invalid.") from error
        bucket = _configuration("BACKUP_R2_BUCKET_NAME")
        try:
            inventory = list_backup_inventory(client, bucket, max_objects=options["max_inventory_objects"])
            plan = plan_retention(inventory)
            if not options["delete"]:
                self.stdout.write(
                    f"Retention dry run: protect {len(plan.retained)} objects; "
                    f"would delete {len(plan.deletion_candidates)} objects."
                )
                for item in plan.deletion_candidates:
                    self.stdout.write(f"Would delete: {item.key}")
                return

            if plan.newest.key != options["expected_newest"]:
                raise BackupError("The expected newly verified backup is not the newest inventory object.")

            encryption_key = _configuration("BACKUP_ENCRYPTION_KEY")
            with tempfile.TemporaryDirectory(prefix="ecotrace-retention-verify-") as directory:
                verify_remote_backup(
                    client,
                    bucket,
                    plan.newest.key,
                    encryption_key,
                    Path(directory),
                    max_bytes=options["max_artifact_bytes"],
                )
            fresh_inventory = list_backup_inventory(client, bucket, max_objects=options["max_inventory_objects"])
            if [(item.key, item.size) for item in fresh_inventory] != [(item.key, item.size) for item in inventory]:
                raise BackupError("Backup inventory changed during retention verification.")
            deleted = delete_retention_candidates(client, bucket, plan.deletion_candidates)
        except (BackupError, OSError) as error:
            raise CommandError("Backup retention was not applied.") from error
        self.stdout.write(self.style.SUCCESS(
            f"Retention applied: protected {len(plan.retained)} objects; deleted {len(deleted)} objects."
        ))
