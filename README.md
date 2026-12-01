# EcoTrace

EcoTrace is a planned citizen environmental-monitoring platform. It will allow observers to submit evidence-backed observations, experts to review them, and visitors to explore verified public information.

## Current status

The project has a verified Django bootstrap only. It uses Python 3.13, Django 6.1.3, split settings, a local environment file, pinned Python dependency locks, root static-source directories, and a relocated `apps.core` application.

No domain models, Custom User model, migrations, REST API, background worker, PostgreSQL/Redis services, React islands, CI workflow, automated tests, cloud storage, or deployment are implemented or operational yet. Do not apply migrations until the Custom User bootstrap is complete.

## Approved architecture

EcoTrace is planned as a modular Django monolith. Django Templates remain the primary frontend. React islands are a later P1 enhancement for interactive map and analytics components.

- Django applications live under `apps/`.
- `apps.core` provides the initial core application and retains the Django app label `core`.
- Settings use `config.settings.development`, `testing`, and `production` modules built on `base`.
- Development uses local SQLite temporarily. PostgreSQL, Redis, Celery, Neon, Cloudflare R2, Google OAuth, and OpenRouter are later milestones.
- Heroku is the preferred deployment provider; Render is the alternative. Neither is configured.

See the architecture and decision records in `docs/` for planned boundaries and operational constraints.

## Prerequisites

- Python 3.13 (the project declares `3.13`; the owner environment uses Python 3.13.17).
- A project virtual environment at `.venv`.
- PowerShell or PyCharm Terminal.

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

## Settings selection and verification

`manage.py`, WSGI, and ASGI default to development settings. Production deployment must explicitly set `DJANGO_SETTINGS_MODULE=config.settings.production` and provide the mandatory production environment variables.

Run these checks before committing bootstrap changes:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.testing
git status --short
git diff --cached --name-status
```

Testing settings use an isolated in-memory SQLite database and do not load the real `.env`.

## Planned functionality

Future owner-approved work includes the Custom User model, domain applications and models, authentication/permissions, owner-managed CRUD, media processing, DRF API endpoints, Celery/Redis processing, tests, CI, and deployment. Each feature remains planned until actual implementation evidence exists.
