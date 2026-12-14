"""Validate an encrypted backup artifact offline before any restore action."""

from pathlib import Path
import tempfile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import BackupError, decrypt_file, validate_bundle


class Command(BaseCommand):
    help = "Authenticate, decrypt, and validate an EcoTrace backup artifact without restoring it."

    def add_arguments(self, parser):
        parser.add_argument("artifact", type=Path)

    def handle(self, *args, **options):
        artifact = options["artifact"]
        key = getattr(settings, "BACKUP_ENCRYPTION_KEY", None) or __import__("os").environ.get("BACKUP_ENCRYPTION_KEY")
        if not artifact.is_file() or not key:
            raise CommandError("A readable artifact and BACKUP_ENCRYPTION_KEY are required.")
        try:
            with tempfile.TemporaryDirectory(prefix="ecotrace-backup-verify-") as directory:
                workspace = Path(directory)
                decrypted = workspace / "bundle.tar"
                decrypt_file(artifact, decrypted, key)
                manifest = validate_bundle(decrypted, workspace / "contents")
        except BackupError as error:
            raise CommandError("Backup verification failed.") from error
        self.stdout.write(self.style.SUCCESS(f"Backup verified: {manifest['created_at']} ({manifest['media']['object_count']} media objects)."))
