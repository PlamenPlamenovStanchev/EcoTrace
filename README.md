# EcoTrace

## Engineering workflow

[`AGENTS.md`](AGENTS.md) is the canonical internal workflow, AI-assistance, verification, and owner-acceptance policy. The official examination requirements remain authoritative. Generated artifacts are reviewed candidates, and the owner remains responsible for understanding, testing, accepting, and publishing them.

EcoTrace is a planned citizen environmental-monitoring platform. It will allow observers to submit evidence-backed observations, experts to review them, and visitors to explore verified public information.

## Current status

Day 02 establishes the database and authorization foundation. The project has seven registered applications, a custom `accounts.User`, eleven approved domain models, 15 explicit domain foreign keys, and two explicit domain many-to-many relationships: `Observation.tags` and `Collection.observations`.

Initial migrations for the six model-owning applications are generated and owner-applied locally. The `bootstrap_roles` management command provisions distinct Expert and Moderator groups without assigning users or granting staff/superuser status. The owner confirms 72 isolated pytest cases pass using Python 3.13.17, Django 6.1.3, pytest 9.2.0, and pytest-django 4.14.0.

Not yet implemented: registration/login/logout pages, profile forms, observation CRUD and verification workflows, media upload/processing, REST API, frontend, asynchronous processing, cloud integration, CI, and deployment.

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

## Planned functionality

Future owner-approved work includes user-facing authentication and profiles, owner-managed CRUD, verification workflows, media processing, DRF API endpoints, Celery/Redis processing, CI, and deployment. Each feature remains planned until actual implementation evidence exists.
