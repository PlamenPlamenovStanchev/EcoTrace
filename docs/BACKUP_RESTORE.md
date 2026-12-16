# Backup and isolated restore

This provides encrypted backup execution and a protected daily GitHub Actions schedule. This repository review has not accessed Neon, R2, or any secret.

## Owner-verified evidence

The owner verified one production encrypted backup at workflow revision `d9f8502c9f4658b55068e3a75c4933c5b096d9c8`: artifact size `747567` bytes. The owner also verified an isolated PostgreSQL 18.7 restore with exit code 0, 3 media objects totaling 616947 bytes, 3 database references, and 0 unreferenced media. The disposable container/plaintext workspace was removed, the encrypted artifact was preserved, and replaced R2 backup tokens were revoked.

## Architecture and contracts

Use a dedicated, direct Neon backup connection in `BACKUP_DATABASE_URL`; it must use `sslmode=verify-full`, system trust roots, required channel binding, and must not be a `-pooler` endpoint. The command passes only dedicated libpq values to `pg_dump`, including `PGSSLMODE=verify-full`, `PGSSLROOTCERT=system`, and `PGCHANNELBINDING=require`. Run `pg_dump --format=custom`, then `pg_restore --list` to validate the archive. Production Neon is PostgreSQL 18: backup execution now preflights both tools and rejects versions below 18. Local PostgreSQL 14.13 tools are therefore unsuitable for production backup execution.

Use separate R2 credentials, never the application token:

- `MEDIA_BACKUP_R2_*`: current source token must be bucket-scoped to `ecotrace-media` with Object Read (list/get) only.
- `BACKUP_R2_*`: current upload token must be bucket-scoped to `ecotrace-backups` with Object Read/Write (head/get/put) only; no delete permission is needed.
- `BACKUP_RETENTION_R2_*`: separate bucket-scoped token with Object Read/List/Delete for `ecotrace-backups`, injected only into the retention step. R2 tokens are bucket-scoped; the application additionally restricts backup objects to the `ecotrace-backups/` key namespace.
- `BACKUP_ENCRYPTION_KEY`: separately managed, URL-safe base64 encoding of exactly 32 random bytes. It is not stored with an artifact or R2 credential.

The backup bundle contains `database.dump`, `media.tar`, and `manifest.json`; the manifest records UTC timestamp, Git revision, object metadata, counts, sizes, and SHA-256 values. The complete bundle is authenticated and encrypted with AES-256-GCM before upload. A collision-resistant UTC/hex identifier is used for the destination key; existing backup objects are never overwritten. Temporary plaintext data is created in a private temporary directory and removed when the command exits.

Media inventory uses the S3-compatible R2 API with pagination, validates every key against the existing `observations/...` contract, streams each object in bounded chunks, and records content metadata. Default command bounds are 10,000 objects, 512 MiB media, 512 MiB database dump, and a 1 GiB encrypted artifact. AES-GCM itself streams in 1 MiB chunks, but bundle/encryption/download-back/decryption/extraction coexist temporarily; the aggregate limits keep peak local disk use conservative for a GitHub runner. Exceedance fails before bundle/encryption/upload allocation. It never modifies source objects. Concurrent uploads/deletions can still make database and media snapshots non-atomic: run in a maintenance window or record the snapshot boundary and reconcile in-flight uploads afterward. Do not claim an atomic database/R2 snapshot.

## Safe manual runbook

1. Use `ecotrace-media` as the private source bucket and `ecotrace-backups` as the private destination bucket. Create separate, bucket-scoped read-only source and restricted backup credentials. Do not expose public URLs.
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

For the owner’s non-destructive retention credential check, use an isolated terminal with only the four `BACKUP_RETENTION_R2_*` values supplied from the approved secret manager and map them to the command names without printing values: `BACKUP_R2_ENDPOINT_URL`, `BACKUP_R2_BUCKET_NAME`, `BACKUP_R2_ACCESS_KEY_ID`, `BACKUP_R2_SECRET_ACCESS_KEY`, plus `BACKUP_R2_REGION=auto`. Then run only:

```powershell
.\.venv\Scripts\python.exe manage.py apply_backup_retention --settings=config.settings.backup
```

Expected output is aggregate-only: `Retention dry run: protect <n> objects; would delete <n> objects.` Do not add `--delete`, `--expected-newest`, or `BACKUP_RETENTION_DELETE_ENABLED` for this check.

Failures report only fixed `stage`, `category`, and code. Retention stages are `retention_configuration`, `retention_expected_newest`, `retention_r2_client`, `retention_inventory`, `retention_planning`, `retention_newest_match`, `retention_verification`, `retention_consistency`, and `retention_deletion`; provider-derived classifications remain allowlisted and never include an R2 response, object key, URL, or credential.

Before `--delete`, the command downloads, authenticates, decrypts, and validates the newest backup within the 1 GiB artifact limit. It then takes a fresh inventory; a changed inventory or object size aborts deletion. Each deletion is freshly size-checked and limited to a recognised candidate. A provider failure stops the operation and reports failure; already deleted older candidates are not recreated, while retained and newest backups are never targets. No broad bucket deletion is allowed.

## GitHub Actions backup automation

`.github/workflows/backup.yml` runs manually with explicit `BACKUP` confirmation or daily at `03:00 Europe/Sofia` using `cron: '0 3 * * *'` and GitHub Actions `timezone: 'Europe/Sofia'`. It runs only from `main`, in the protected `production-backup` environment, with read-only repository permissions, immutable action pins, a 45-minute timeout, and non-cancelling `production-backup` concurrency. It installs PostgreSQL 18 client tools from PostgreSQL's signed APT repository, then invokes the existing encrypted backup command. It does not upload plaintext artifacts to GitHub.

Create the protected environment and restrict approval to backup operators. The create/verify workflow requires only the dedicated backup secrets: `BACKUP_DATABASE_URL`, `BACKUP_ENCRYPTION_KEY`, the four `MEDIA_BACKUP_R2_*` source values, and the four `BACKUP_R2_*` upload/read values. It deliberately does not accept web `SECRET_KEY`, application `DATABASE_URL`, `ALLOWED_HOSTS`, or `CSRF_TRUSTED_ORIGINS`. Retention remains disabled; only after restore acceptance add the separate four `BACKUP_RETENTION_R2_*` read/list/delete values. Source R2 credentials are read-only; upload credentials are read/write only within the `ecotrace-backups/` object namespace in the `ecotrace-backups` bucket; retention credentials are separately scoped to that namespace. Do not expose this environment to pull requests.

On failure, the workflow reports only `stage`, `category`, and a fixed code (for example, `stage=neon_pg_dump category=operational code=NEON_DUMP_FAILED`). Destination failures are separated as `destination_head` / `DESTINATION_HEAD_FAILED` and `destination_put` / `DESTINATION_PUT_FAILED`; their optional `provider_code` is allowlisted to `AccessDenied`, `NoSuchBucket`, `SignatureDoesNotMatch`, `InvalidAccessKeyId`, `InvalidRequest`, `BadDigest`, `PreconditionFailed`, selected HTTP status codes, or `UNKNOWN`. It never reports subprocess stderr, provider responses, URLs, credentials, or object keys. Use the stage/code to request operator-side provider diagnostics without copying secrets into Actions logs.

The pinned boto3/botocore client uses SigV4, path-style R2 addressing, explicit `ContentLength`, and a stream positioned at zero. Optional SDK request/response checksum behavior is set to `when_required`: R2 does not support optional `PutObject` checksum-algorithm headers, while this workflow still enforces SHA-256 download-back comparison and AES-GCM authentication.

The workflow records the newly created verified backup key only as an in-run output and refuses retention if that artifact is not newest or inventory changes.

For manual execution, type `BACKUP` and approve the protected environment. For scheduled execution, no dispatch input is read. Both modes run retention only when `BACKUP_RETENTION_DELETE_ENABLED=true`, backup succeeded, and the same-run `backup_key` is non-empty; retention receives that exact key as `--expected-newest`. Manual retention additionally requires `DELETE`. If the variable is absent or any other value, the retention step is skipped and has no credentials.

To authorize retention after this accepted rehearsal, add these four **production-backup Environment secrets** with the separate retention token: `BACKUP_RETENTION_R2_ENDPOINT_URL`, `BACKUP_RETENTION_R2_BUCKET_NAME`, `BACKUP_RETENTION_R2_ACCESS_KEY_ID`, and `BACKUP_RETENTION_R2_SECRET_ACCESS_KEY`. Use the `ecotrace-backups` bucket and set no repository-level copies. Keep `BACKUP_RETENTION_DELETE_ENABLED` absent or `false` until deletion is expressly accepted; set it to exact lowercase `true` only when deletion is authorized.

GitHub timezone-aware scheduling follows `Europe/Sofia`, including DST. Scheduled workflows run from the default branch; the workflow additionally requires `refs/heads/main`. The protected Environment remains mandatory: scheduled runs wait for approval before secrets become available, so daily backup is scheduled but remains owner-approved rather than unattended.

External concurrency remains possible if an operator runs the management commands outside Actions or a second credential holder bypasses the workflow. The retention command re-lists inventory and size-checks candidates, but R2 has no cross-client transaction; limit production operations to the protected workflow and a declared maintenance window.

## Isolated recovery rehearsal

This rehearsal never contacts Neon or R2 after the owner privately retrieves one encrypted artifact. It uses a PostgreSQL 18 container bound only to `127.0.0.1`; it is not a production restore procedure.

Run the following PowerShell commands from the repository. Obtain the encrypted artifact through an approved private operator path first; do not place credentials in the shell history or command line.

```powershell
$root = Join-Path $env:LOCALAPPDATA ("EcoTraceRestore-" + [guid]::NewGuid().ToString("N"))
$workspace = Join-Path $root "workspace"
$artifact = Read-Host "Full path to the encrypted backup artifact"
New-Item -ItemType Directory -Path $root | Out-Null

$keySecure = Read-Host "BACKUP_ENCRYPTION_KEY" -AsSecureString
$keyBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($keySecure)
try { $env:BACKUP_ENCRYPTION_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyBstr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyBstr) }

.\.venv\Scripts\python.exe manage.py prepare_backup_restore $artifact --workspace $workspace --confirm-materialize --settings=config.settings.backup
```

`prepare_backup_restore` decrypts, authenticates, validates the complete bundle and media manifest before extracting anything into the new workspace. It produces `database.dump`, `manifest.json`, and `media/`; it refuses an existing workspace. Its output reports only aggregate media count.

Create the disposable local PostgreSQL 18 database. The temporary env file is not tracked and contains no production credential; remove it immediately after container creation.

```powershell
$pgEnv = Join-Path $root "postgres.env"
$pgSecure = Read-Host "Disposable local PostgreSQL password" -AsSecureString
$pgBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($pgSecure)
try { $pgPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pgBstr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pgBstr) }
[IO.File]::WriteAllText($pgEnv, "POSTGRES_PASSWORD=$pgPassword`nPOSTGRES_DB=ecotrace_restore`n")
docker run --detach --rm --name ecotrace-restore-pg --env-file $pgEnv --publish 127.0.0.1:55432:5432 postgres:18
Remove-Item -LiteralPath $pgEnv -Force
docker exec ecotrace-restore-pg pg_isready -U postgres -d ecotrace_restore
docker cp (Join-Path $workspace "database.dump") ecotrace-restore-pg:/restore.dump
docker exec ecotrace-restore-pg pg_restore --exit-on-error --username=postgres --no-owner --no-privileges --role=postgres --dbname=ecotrace_restore /restore.dump
```

The container exposes no public interface: its port is loopback-only. `pg_restore` runs inside PostgreSQL 18, uses no production connection, stops at the first error, and does not restore ownership or ACLs.

Verify local media SHA-256/size/count and every restored database image reference without printing keys or personal data:

```powershell
$escapedPassword = [uri]::EscapeDataString($pgPassword)
$env:RESTORE_DATABASE_URL = "postgresql://postgres:$escapedPassword@127.0.0.1:55432/ecotrace_restore"
.\.venv\Scripts\python.exe manage.py verify_restored_backup --workspace $workspace --settings=config.settings.backup
```

Success reports only `media_objects`, aggregate `media_bytes`, `database_references`, and `unreferenced_media`. Missing database image references fail closed. Extra media can be valid cleanup-pending evidence and is reported only as an aggregate.

Cleanup immediately after recording only aggregate results and tool versions:

```powershell
docker rm --force ecotrace-restore-pg
Remove-Item Env:BACKUP_ENCRYPTION_KEY -ErrorAction SilentlyContinue
Remove-Item Env:RESTORE_DATABASE_URL -ErrorAction SilentlyContinue
Remove-Variable pgPassword, escapedPassword -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $root -Recurse -Force
```

Do not retain the plaintext workspace, env file, or container. A failed verification also requires the same cleanup before retrying with a fresh workspace.

## Scheduling and environment approval

The daily schedule is enabled after the accepted restore rehearsal. It references `production-backup`, so GitHub Environment required reviewers put each scheduled job in a waiting state before it can access environment secrets; an owner must approve each run. This intentionally keeps scheduled backup owner-approved rather than unattended. Removing approval would change the security control and requires separate owner acceptance.

## Capacity and cost guardrail

The policy retains at most 24 distinct artifacts (`7 + 5 + 12`; overlaps reduce this). With the enforced 1 GiB encrypted-artifact ceiling, the theoretical retained maximum is 24 GiB, so the current 10 GB-month R2 Standard free storage allowance is exceeded once retained average artifacts exceed roughly 427 MiB. Each backup also reads source media, writes one destination object, and retention lists/heads/deletes objects; measure Class A/B operations before enabling a schedule. Check current provider terms before activation: [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/).

Monitor backup bucket storage/operation costs and encrypted-artifact size. After the assessment, retain only required artifacts, revoke backup credentials, remove the GitHub Environment secrets, and delete the dedicated bucket according to the owner-approved retention/decommissioning plan.
