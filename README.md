# EcoTrace

## Engineering workflow

The official examination requirements remain authoritative. Generated artifacts are reviewed candidates, and the owner remains responsible for understanding, testing, accepting, and publishing them. Internal task-operating instructions are deliberately local-only and are not public documentation.

EcoTrace is a planned citizen environmental-monitoring platform. It will allow observers to submit evidence-backed observations, experts to review them, and visitors to explore verified public information.

## Current status

EcoTrace has seven registered Django applications, eleven domain models, and one non-domain infrastructure model (`StorageCleanupTask`). The six accepted initial migrations are preserved. An owner-generated, not-yet-owner-applied `media_assets.0002_storagecleanuptask` migration adds only the cleanup outbox.

Day 04 implements owner-managed Draft observation CRUD and Verified/non-hidden public observation presentation. Day 05 implements private local observation-image storage, actual Pillow-backed JPEG/PNG/WebP validation, owner/Draft-only upload and deletion, owner-only attachment download, a metadata-only private gallery, and durable cleanup scheduling. Private originals are never exposed through media URLs or public templates.

The Day 05 quality gate is owner-confirmed: **301 passed, zero failed** in 153.54 seconds, a net increase of 95 passing tests over the accepted 206-test Day 04 baseline. This closes the three final T05 regressions: legacy-key rollback transaction handling, per-test reconciliation isolation, and canonical cascade-fixture coverage. `pip check`, development/testing system checks, migration-drift checks, and `git diff --check` were also owner-confirmed. Pillow 13.0.0 plus JPEG/PNG/WebP codec support are verified.

Not yet implemented: image processing/derivatives, Celery/Redis, R2 integration, expert workflow access to originals, REST API, React islands, CI, cloud deployment, and verification workflows.

## Approved architecture

EcoTrace is planned as a modular Django monolith. Django Templates remain the primary frontend. React islands are a later P1 enhancement for interactive map and analytics components.

- Django applications live under `apps/`.
- `apps.core` provides the initial core application and retains the Django app label `core`.
- Settings use `config.settings.development`, `testing`, and `production` modules built on `base`.
- Development uses local SQLite. PostgreSQL, Redis, Celery, Neon, Cloudflare R2, Google OAuth, and OpenRouter remain later milestones.
- Heroku is the preferred deployment provider; Render is the alternative. Neither is configured.

See the architecture and decision records in `docs/` for planned boundaries and operational constraints.

## Prerequisites

- Python 3.13 (the project declares `3.13`; the owner environment uses Python 3.13.17).
- A project virtual environment at `.venv`.
- PowerShell or PyCharm Terminal.

## Create and activate a virtual environment

From the repository root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation under a local policy, use the interpreter path shown in the remaining commands instead of changing system-wide execution policy.

## Install dependencies

The committed dependency locks are generated from `requirements.in` and `requirements-dev.in` using pip-tools. Install the appropriate lock file; do not install unpinned dependencies manually.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
```

Linux compatibility of Windows-generated locks must be verified before introducing the Docker worker or deployment.

## Local environment setup

Create a real `.env` file at the repository root. It is ignored by Git. Start from `.env.example`, but replace the secret placeholder with a locally generated value.

Generate a local Django secret without printing it into source control:

```powershell
.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Place that value only in the local `.env` file. Never commit `.env`, real credentials, private keys, or cloud connection strings. `.env.example` must contain placeholders only.

The current local environment variables are:

```text
SECRET_KEY=<local secret>
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
```

No cloud credentials are needed for the current bootstrap.

## Database, roles, and settings selection

`manage.py`, WSGI, and ASGI default to development settings. Production deployment must explicitly set `DJANGO_SETTINGS_MODULE=config.settings.production` and provide the mandatory production environment variables.

Run these checks before committing bootstrap changes:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.testing
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.development
.\.venv\Scripts\python.exe -m pytest -q
git status --short
git diff --cached --name-status
```

After confirming the selected development database is the intended local SQLite file, apply the generated migrations and provision the managed groups:

```powershell
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings.development
.\.venv\Scripts\python.exe manage.py bootstrap_roles --settings=config.settings.development
```

Testing settings use isolated in-memory SQLite, `DEBUG=False`, locmem mail/cache, and a temporary media fallback. Pytest additionally overrides the `private_media` storage alias to a unique `tmp_path` root per test, which clears Django's storage-handler cache through the settings-change signal. Tests do not load the real `.env`.

## Available routes

| Route | Availability | Current purpose |
|---|---|---|
| `/` | Public | EcoTrace introduction and account calls to action. |
| `/about/` | Public | Project purpose and planned workflow overview. |
| `/accounts/register/` | Anonymous | Account registration with username, normalized email, and validated password. |
| `/accounts/login/` | Anonymous | Username/password login with safe `next` redirects. |
| `/accounts/logout/` | Authenticated, POST only | Standard session logout. |
| `/accounts/dashboard/` | Authenticated | Private navigation foundation; no fabricated statistics. |
| `/accounts/profile/` | Authenticated | Current user's private profile. |
| `/accounts/profile/edit/` | Authenticated | Edit display name and biography; email remains server-protected. |

## Day 04 observation workflow

Observation is the first complete owner-managed CRUD workflow. Authenticated owners can create private Drafts, list and view only their own observations, edit and delete only Drafts, and must confirm deletion with a CSRF-protected POST. Public routes expose only Verified, non-hidden observations. Sensitive categories, or an explicit sensitive-location override, suppress exact coordinates and region labels; observer-written descriptions are not automatically redacted.

After applying migrations and running `bootstrap_roles`, initialize the approved category inventory once against the confirmed local SQLite database:

```powershell
.\.venv\Scripts\python.exe manage.py bootstrap_categories --settings=config.settings.development
```

The owner-confirmed Day 04 quality gate recorded 206 passing tests with zero failures. This supersedes the Day 03 144-test result as the current baseline; older counts remain historical evidence.

Start the local development server after environment setup, migrations, and role provisioning:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

## Day 05 private media lifecycle

`Pillow==13.0.0` is the approved runtime dependency for content validation. Install the committed locks with the commands above; do not install unpinned alternatives.

- Upload accepts one actual static JPEG, PNG, or WebP per request. The server decodes and verifies content, derives the trusted MIME type, limits payloads to 10 MiB, decoded pixels to 25,000,000, and either dimension to 10,000 pixels. Filenames and client MIME declarations are not trusted.
- Only a Draft observation owner can upload or delete; all image states consume one of five slots. Uploads create `PENDING` metadata records with server-generated canonical keys. Original evidence remains private and may contain EXIF; Day 06 derivatives must remove sensitive metadata and apply orientation handling.
- Owners can download their own originals as attachment responses only. Downloads have approved server-controlled MIME types, safe generated filenames, `Cache-Control: private, no-store`, and `X-Content-Type-Options: nosniff`.
- Development uses a private local `private_media` storage alias beneath local media. Testing replaces it per test. Production intentionally fails media operations until an owner-approved private object-storage backend is configured; no R2 connection or public bucket exists.
- Image deletion removes metadata and schedules every non-empty original/derivative key in `StorageCleanupTask` in the same database transaction. A later explicit processor is required: `process_storage_cleanup --dry-run` is read-only, while `--execute --limit 20` is destructive and must run only after committed outbox work. The processor retries storage failures with 60-second exponential backoff capped at one hour, up to five automatic attempts; terminal `FAILED` and `BLOCKED` tasks are retained.
- `reconcile_private_media --limit 100` is read-only and bounded. An unreferenced object is not automatically safe to delete because it may belong to an in-progress or uncertain transaction.

Do not run destructive cleanup against existing local evidence without a separate owner safety review. Before applying `media_assets.0002`, verify the local SQLite target and take a backup; the migration has not been applied as part of this work.

## Planned functionality

Future owner-approved work includes owner-managed CRUD, verification workflows, media processing, DRF API endpoints, React islands, Celery/Redis processing, CI, and deployment. Each feature remains planned until actual implementation evidence exists.
