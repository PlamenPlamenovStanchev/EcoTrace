"""Materialize a verified backup only for an isolated recovery rehearsal."""

import os
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import BackupError, materialize_verified_restore


class Command(BaseCommand):
    help = "Authenticate and materialize one backup into a new local restore workspace."

    def add_arguments(self, parser):
        parser.add_argument("artifact", type=Path)
        parser.add_argument("--workspace", type=Path, required=True)
        parser.add_argument("--confirm-materialize", action="store_true")

    def handle(self, *args, **options):
        if not options["confirm_materialize"]:
            raise CommandError("--confirm-materialize is required.")
        key = getattr(settings, "BACKUP_ENCRYPTION_KEY", None) or os.environ.get("BACKUP_ENCRYPTION_KEY")
        if not key:
            raise CommandError("BACKUP_ENCRYPTION_KEY is required.")
        try:
            manifest = materialize_verified_restore(options["artifact"], key, options["workspace"])
        except (BackupError, ImproperlyConfigured, OSError):
            raise CommandError("Backup restore workspace preparation failed.") from None
        self.stdout.write(self.style.SUCCESS(
            f"Restore workspace prepared: {manifest['media']['object_count']} media objects."
        ))
