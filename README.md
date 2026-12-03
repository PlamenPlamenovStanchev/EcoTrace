# EcoTrace

## Engineering workflow

The official examination requirements remain authoritative. Generated artifacts are reviewed candidates, and the owner remains responsible for understanding, testing, accepting, and publishing them. Internal task-operating instructions are deliberately local-only and are not public documentation.

EcoTrace is a planned citizen environmental-monitoring platform. It will allow observers to submit evidence-backed observations, experts to review them, and visitors to explore verified public information.

## Current status

Day 03 adds the first product-facing authentication and presentation foundation on top of the Day 02 data and authorization foundation. The project has seven registered applications, a custom `accounts.User`, eleven approved domain models, 15 explicit domain foreign keys, and two explicit domain many-to-many relationships: `Observation.tags` and `Collection.observations`.

Initial migrations for the six model-owning applications are generated and owner-applied locally. The `bootstrap_roles` management command provisions distinct Expert and Moderator groups without assigning users or granting staff/superuser status. Day 03 implements registration, username/password login, POST-only logout, a private self-profile, public Home/About pages, a protected dashboard foundation, shared Django templates, local responsive CSS, and custom 403/404/500 templates. The owner confirms the final Day 03 suite passed: 144 tests in 67.50 seconds, with no failures; `pip check`, development/testing system checks, migration-drift check, and `git diff --check` also passed. Earlier 138-test template-correction evidence remains a historical milestone. Browser smoke testing successfully covered registration, login, dashboard, profile editing, and responsive rendering.

Not yet implemented: observation CRUD and verification workflows, media upload/processing, REST API, React islands, asynchronous processing, cloud integration, CI, and deployment.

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

Testing settings use isolated in-memory SQLite, `DEBUG=False`, locmem mail/cache, and temporary media storage. They do not load the real `.env`.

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

## Planned functionality

Future owner-approved work includes owner-managed CRUD, verification workflows, media processing, DRF API endpoints, React islands, Celery/Redis processing, CI, and deployment. Each feature remains planned until actual implementation evidence exists.
