"""Verify isolated restored-media and database references without printing keys."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import BackupError, verify_materialized_media


def _local_restore_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"postgres", "postgresql"}
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.path.lstrip("/") != "ecotrace_restore"
    ):
        raise CommandError("RESTORE_DATABASE_URL must target local ecotrace_restore.")
    return value


class Command(BaseCommand):
    help = "Verify a local restore workspace against a loopback-only disposable database."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", type=Path, required=True)

    def handle(self, *args, **options):
        try:
            manifest, media_count, media_bytes = verify_materialized_media(options["workspace"])
            database_url = _local_restore_url(os.environ.get("RESTORE_DATABASE_URL", ""))
            import psycopg
            with psycopg.connect(database_url, connect_timeout=5) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT key FROM (
                            SELECT original_key AS key FROM media_assets_observationimage
                            UNION
                            SELECT optimized_key AS key FROM media_assets_observationimage WHERE optimized_key IS NOT NULL
                            UNION
                            SELECT thumbnail_key AS key FROM media_assets_observationimage WHERE thumbnail_key IS NOT NULL
                        ) image_keys
                        """
                    )
                    references = {row[0] for row in cursor}
        except CommandError:
            raise
        except Exception:
            raise CommandError("Isolated restore verification failed.") from None

        manifest_keys = {item["key"] for item in manifest["media"]["objects"]}
        missing = references - manifest_keys
        if missing:
            raise CommandError("Isolated restore verification failed: database media references are missing.")
        self.stdout.write(self.style.SUCCESS(
            "Isolated restore verified: "
            f"media_objects={media_count} media_bytes={media_bytes} "
            f"database_references={len(references)} unreferenced_media={len(manifest_keys - references)}."
        ))
