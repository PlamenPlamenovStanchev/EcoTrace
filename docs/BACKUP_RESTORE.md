# Backup and isolated restore

This is a verified offline backup primitive foundation. The focused tests passed (3). It is not an active production backup service: no backup orchestrator, provider backup/upload, retention execution, or isolated restore execution has been implemented or verified, and it has not accessed Neon, R2, or any secret.

## Architecture and contracts

Use a dedicated, direct Neon backup connection in `BACKUP_DATABASE_URL`; it must use `sslmode=verify-full` and must not be a `-pooler` endpoint. Run `pg_dump --format=custom`, then `pg_restore --list` to validate the archive. PostgreSQL custom archives are designed for `pg_restore`; use a client version at least as new as the Neon server.

Use separate R2 credentials, never the application token:

- `MEDIA_BACKUP_R2_ENDPOINT_URL`, `MEDIA_BACKUP_R2_BUCKET_NAME`, `MEDIA_BACKUP_R2_ACCESS_KEY_ID`, `MEDIA_BACKUP_R2_SECRET_ACCESS_KEY`, `MEDIA_BACKUP_R2_REGION=auto`: source media, Object Read only.
- `BACKUP_R2_ENDPOINT_URL`, `BACKUP_R2_BUCKET_NAME=ecotrace-backups`, `BACKUP_R2_ACCESS_KEY_ID`, `BACKUP_R2_SECRET_ACCESS_KEY`, `BACKUP_R2_REGION=auto`: dedicated backup bucket, Object Read/Write/Delete only inside `ecotrace-backups/`.
- `BACKUP_ENCRYPTION_KEY`: separately managed, URL-safe base64 encoding of exactly 32 random bytes. It is not stored with an artifact or R2 credential.

The backup bundle contains `database.dump`, `media.tar`, and `manifest.json`; the manifest records UTC timestamp, Git revision, object metadata, counts, sizes, and SHA-256 values. The complete bundle is authenticated and encrypted with AES-256-GCM before upload. Temporary data is created in a private temporary directory and removed when the command exits.

Media inventory uses the S3-compatible R2 API with pagination, validates every key against the existing `observations/...` contract, streams each object in bounded chunks, and records content metadata. It never modifies source objects. Concurrent uploads/deletions can still make database and media snapshots non-atomic; record the maintenance window and reconcile any in-flight uploads.

## Safe manual runbook

1. Create `ecotrace-backups` as a private R2 bucket. Create separate, bucket-scoped read-only source and restricted backup credentials. Do not expose public URLs.
2. Install a `pg_dump`/`pg_restore` client compatible with the Neon server (the local developer machine currently has v14 only; verify it is not older than Neon before use).
3. In an isolated operator environment, set the variables above from a secret manager. Do not put them in `.env`, GitHub logs, or command arguments.
4. First run `python manage.py verify_backup <encrypted-artifact> --settings=config.settings.production` after a synthetic backup. It decrypts into a temporary directory, authenticates the artifact, checks SHA-256 values, validates archive paths, and performs no restore.
5. Restore only after verification, into a newly created disposable PostgreSQL database and a separate local directory or isolated R2 target. Require two operators to compare source/target names before invoking `pg_restore`; never pass `--clean --create` against production.

The implementation deliberately rejects absolute paths, traversal, links, special tar members, duplicate members, incomplete manifests, and checksum/authentication failures. A restoration command must require explicit operator confirmation before it is added to an approved runbook.

## Retention and workflow

Retention is deterministic: retain the newest 7 daily, 5 ISO-weekly, and 12 monthly recognized `ecotrace-backups/<UTC>-<revision>.tar.enc` artifacts. It must run dry-run by default, only list/delete recognized namespace keys, and only prune after the new encrypted artifact has been uploaded, downloaded/verified, and explicitly confirmed. No broad bucket deletion is allowed.

`.github/workflows/backup.yml` is **preflight-only**: manual `workflow_dispatch`, secret-presence validation, read-only repository permission, immutable action pins, a 45-minute timeout and non-cancelling backup concurrency. It does not create, encrypt, upload, prune, or restore a backup. The desired schedule is 03:00 Europe/Sofia, but GitHub cron is UTC and DST does not move it. Scheduling remains inactive until owner approval and a successful isolated restore rehearsal. The workflow must never upload an unencrypted archive to GitHub.

Monitor backup bucket storage/operation costs and encrypted-artifact size. After the assessment, retain only required artifacts, revoke backup credentials, remove the GitHub Environment secrets, and delete the dedicated bucket according to the owner-approved retention/decommissioning plan.
