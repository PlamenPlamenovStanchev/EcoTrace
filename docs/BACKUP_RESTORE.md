# Backup and isolated restore

This provides a manual encrypted-backup execution command. It is not a scheduled backup service and has not accessed Neon, R2, or any secret in this repository review.

## Architecture and contracts

Use a dedicated, direct Neon backup connection in `BACKUP_DATABASE_URL`; it must use `sslmode=verify-full`, system trust roots, required channel binding, and must not be a `-pooler` endpoint. The command passes only dedicated libpq values to `pg_dump`, including `PGSSLMODE=verify-full`, `PGSSLROOTCERT=system`, and `PGCHANNELBINDING=require`. Run `pg_dump --format=custom`, then `pg_restore --list` to validate the archive. Production Neon is PostgreSQL 18: backup execution now preflights both tools and rejects versions below 18. Local PostgreSQL 14.13 tools are therefore unsuitable for production backup execution.

Use separate R2 credentials, never the application token:

- `MEDIA_BACKUP_R2_ENDPOINT_URL`, `MEDIA_BACKUP_R2_BUCKET_NAME`, `MEDIA_BACKUP_R2_ACCESS_KEY_ID`, `MEDIA_BACKUP_R2_SECRET_ACCESS_KEY`, `MEDIA_BACKUP_R2_REGION=auto`: source media, Object Read only.
- `BACKUP_R2_ENDPOINT_URL`, `BACKUP_R2_BUCKET_NAME=ecotrace-backup`, `BACKUP_R2_ACCESS_KEY_ID`, `BACKUP_R2_SECRET_ACCESS_KEY`, `BACKUP_R2_REGION=auto`: dedicated backup bucket, Object Read/Write only inside the `ecotrace-backups/` object namespace; no delete permission is needed for this command.
- `BACKUP_RETENTION_R2_ENDPOINT_URL`, `BACKUP_RETENTION_R2_BUCKET_NAME`, `BACKUP_RETENTION_R2_ACCESS_KEY_ID`, `BACKUP_RETENTION_R2_SECRET_ACCESS_KEY`: a separate bucket-scoped Read/List/Delete credential used only by the retention workflow step after restore acceptance.
- `BACKUP_ENCRYPTION_KEY`: separately managed, URL-safe base64 encoding of exactly 32 random bytes. It is not stored with an artifact or R2 credential.

The backup bundle contains `database.dump`, `media.tar`, and `manifest.json`; the manifest records UTC timestamp, Git revision, object metadata, counts, sizes, and SHA-256 values. The complete bundle is authenticated and encrypted with AES-256-GCM before upload. A collision-resistant UTC/hex identifier is used for the destination key; existing backup objects are never overwritten. Temporary plaintext data is created in a private temporary directory and removed when the command exits.

Media inventory uses the S3-compatible R2 API with pagination, validates every key against the existing `observations/...` contract, streams each object in bounded chunks, and records content metadata. Default command bounds are 10,000 objects, 512 MiB media, 512 MiB database dump, and a 1 GiB encrypted artifact. AES-GCM itself streams in 1 MiB chunks, but bundle/encryption/download-back/decryption/extraction coexist temporarily; the aggregate limits keep peak local disk use conservative for a GitHub runner. Exceedance fails before bundle/encryption/upload allocation. It never modifies source objects. Concurrent uploads/deletions can still make database and media snapshots non-atomic: run in a maintenance window or record the snapshot boundary and reconcile in-flight uploads afterward. Do not claim an atomic database/R2 snapshot.

## Safe manual runbook

1. Use `ecotrace-media` as the private source bucket and `ecotrace-backup` as the private destination bucket. Create separate, bucket-scoped read-only source and restricted backup credentials. Do not expose public URLs.
2. Install a `pg_dump`/`pg_restore` client compatible with the Neon server (the local developer machine currently has v14 only; verify it is not older than Neon before use).
3. In an isolated operator environment, set only the dedicated backup variables from a secret manager: `BACKUP_DATABASE_URL`, `BACKUP_ENCRYPTION_KEY`, the four `MEDIA_BACKUP_R2_*` source values, and the four `BACKUP_R2_*` destination values. Do not provide `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS`, or `CSRF_TRUSTED_ORIGINS`; backup commands use `config.settings.backup`, whose default Django connection is in-memory SQLite. Set `MEDIA_BACKUP_R2_REGION=auto` and `BACKUP_R2_REGION=auto`.
4. Confirm the source and destination bucket names differ, the source policy is read-only, the destination policy is restricted to the `ecotrace-backups/` object namespace, and the encryption key is stored independently of both R2 credential sets.
5. Run the command with the deployed revision, a compatible `pg_dump`/`pg_restore`, and conservative limits:

   ```powershell
   .\.venv\Scripts\python.exe manage.py create_encrypted_backup --settings=config.settings.backup --revision=<deployed-commit>
   ```

   The command runs `pg_restore --list`, downloads and checks every source object, creates only an encrypted upload, downloads that object again, checks its encrypted SHA-256, decrypts it locally, and validates its complete manifest/bundle before reporting success. It does not delete any backup.
6. Independently download the reported encrypted object through the operator's approved private path, then run:

   ```powershell
   .\.venv\Scripts\python.exe manage.py verify_backup <encrypted-artifact> --settings=config.settings.backup
   ```

7. Restore only after verification, into a newly created disposable PostgreSQL database and a separate local directory or isolated R2 target. Require two operators to compare source/target names before invoking `pg_restore`; never pass `--clean --create` against production.

The implementation deliberately rejects absolute paths, traversal, links, special tar members, duplicate members, incomplete manifests, and checksum/authentication failures. A restoration command must require explicit operator confirmation before it is added to an approved runbook.

## Retention and workflow

Retention is deterministic UTC policy: retain the union of the newest 7 calendar-day, 5 ISO-week, and 12 calendar-month representatives, without duplicate objects. Timestamp ties are ordered by key. The newest recognised object is always retained.

`apply_backup_retention` is dry-run by default. It paginates only the dedicated `ecotrace-backups/` namespace and rejects malformed, duplicate, incomplete, or unexpected listing entries; it never deletes an unrecognised key. Apply deletion only after a successful manual backup and with explicit authorization:

```powershell
.\.venv\Scripts\python.exe manage.py apply_backup_retention --settings=config.settings.backup
.\.venv\Scripts\python.exe manage.py apply_backup_retention --settings=config.settings.backup --delete --expected-newest=<same-run-verified-key>
```

Before `--delete`, the command downloads, authenticates, decrypts, and validates the newest backup within the 1 GiB artifact limit. It then takes a fresh inventory; a changed inventory or object size aborts deletion. Each deletion is freshly size-checked and limited to a recognised candidate. A provider failure stops the operation and reports failure; already deleted older candidates are not recreated, while retained and newest backups are never targets. No broad bucket deletion is allowed.

## GitHub Actions manual automation

`.github/workflows/backup.yml` is manual-only (`workflow_dispatch`), runs in the protected `production-backup` environment, has read-only repository permissions, immutable action pins, a 45-minute timeout, and non-cancelling `production-backup` concurrency. It installs PostgreSQL 18 client tools from PostgreSQL's signed APT repository, then invokes the existing encrypted backup command. It does not upload plaintext artifacts to GitHub.

Create the protected environment and restrict approval to backup operators. The create/verify workflow requires only the dedicated backup secrets: `BACKUP_DATABASE_URL`, `BACKUP_ENCRYPTION_KEY`, the four `MEDIA_BACKUP_R2_*` source values, and the four `BACKUP_R2_*` upload/read values. It deliberately does not accept web `SECRET_KEY`, application `DATABASE_URL`, `ALLOWED_HOSTS`, or `CSRF_TRUSTED_ORIGINS`. Retention remains disabled; only after restore acceptance add the separate four `BACKUP_RETENTION_R2_*` read/list/delete values. Source R2 credentials are read-only; upload credentials are read/write only within the `ecotrace-backups/` object namespace in `ecotrace-backup`; retention credentials are separately scoped to that namespace. Do not expose this environment to pull requests.

On failure, the workflow reports only `stage`, `category`, and a fixed code (for example, `stage=neon_pg_dump category=operational code=NEON_DUMP_FAILED`). Destination failures are separated as `destination_head` / `DESTINATION_HEAD_FAILED` and `destination_put` / `DESTINATION_PUT_FAILED`; their optional `provider_code` is allowlisted to `AccessDenied`, `NoSuchBucket`, `SignatureDoesNotMatch`, `InvalidAccessKeyId`, `InvalidRequest`, `BadDigest`, `PreconditionFailed`, selected HTTP status codes, or `UNKNOWN`. It never reports subprocess stderr, provider responses, URLs, credentials, or object keys. Use the stage/code to request operator-side provider diagnostics without copying secrets into Actions logs.

The pinned boto3/botocore client uses SigV4, path-style R2 addressing, explicit `ContentLength`, and a stream positioned at zero. Optional SDK request/response checksum behavior is set to `when_required`: R2 does not support optional `PutObject` checksum-algorithm headers, while this workflow still enforces SHA-256 download-back comparison and AES-GCM authentication.

Run Actions → **Manual encrypted backup**, type `BACKUP`, and approve the protected environment. The workflow records the newly created verified backup key only as an in-run output. Retention deletion remains disabled even when the input says `DELETE`: enable the protected-environment variable `BACKUP_RETENTION_DELETE_ENABLED=true` only after an owner accepts an isolated restore rehearsal. With both that variable and `DELETE`, retention receives `--expected-newest` set to the exact artifact from the same workflow run and refuses deletion if inventory has changed or that artifact is not newest.

Desired daily execution is approximately 03:00 Europe/Sofia. GitHub Actions cron uses UTC and does not track DST, so no `schedule:` trigger is present. After owner acceptance, choose either 01:00 UTC for EEST or 00:00 UTC for EET and change it manually at DST boundaries, or accept a one-hour seasonal shift. Never enable scheduling before an isolated restore has succeeded.

External concurrency remains possible if an operator runs the management commands outside Actions or a second credential holder bypasses the workflow. The retention command re-lists inventory and size-checks candidates, but R2 has no cross-client transaction; limit production operations to the protected workflow and a declared maintenance window.

## Isolated recovery rehearsal

1. Create a disposable PostgreSQL 18 database and a separate private R2 restore bucket. Confirm both targets are not production in a two-person check.
2. Retrieve one encrypted artifact using a temporary backup-bucket read credential; never use a public URL or place credentials in command arguments.
3. Run `python manage.py verify_backup <encrypted-artifact> --settings=config.settings.backup` with `BACKUP_ENCRYPTION_KEY` supplied through the secure operator environment. Stop on any authentication, manifest, checksum, or archive-layout failure.
4. In a private temporary directory, decrypt only after verification, extract only the validated bundle, and use PostgreSQL 18 `pg_restore` against the disposable database. Do not use `--clean` or `--create` against any production connection.
5. Restore `media.tar` only to the isolated bucket/prefix with a separately scoped restore credential. Compare manifest object count, each key, byte count, and SHA-256 with the restored media; query the disposable database for image references and reconcile missing/excess keys.
6. Record the artifact key, tool versions, target names, manifest totals, and pass/fail result without recording credentials. Destroy disposable data and revoke temporary restore credentials according to the owner retention plan.

## Capacity and cost guardrail

The policy retains at most 24 distinct artifacts (`7 + 5 + 12`; overlaps reduce this). With the enforced 1 GiB encrypted-artifact ceiling, the theoretical retained maximum is 24 GiB, so the current 10 GB-month R2 Standard free storage allowance is exceeded once retained average artifacts exceed roughly 427 MiB. Each backup also reads source media, writes one destination object, and retention lists/heads/deletes objects; measure Class A/B operations before enabling a schedule. Check current provider terms before activation: [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/).

Monitor backup bucket storage/operation costs and encrypted-artifact size. After the assessment, retain only required artifacts, revoke backup credentials, remove the GitHub Environment secrets, and delete the dedicated bucket according to the owner-approved retention/decommissioning plan.
