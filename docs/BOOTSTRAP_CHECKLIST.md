# EcoTrace Bootstrap Checklist

## Status and authorization boundary

This checklist began as an owner-side implementation plan. Day 01 bootstrap work and the Day 02 data/authorization foundation are now present. `AGENTS.md` governs current task modes and authorization.

## Current baseline verified by inspection

- `manage.py`, ASGI and WSGI default to `config.settings.development`.
- The single `config/settings.py` and root `core/` are absent. `apps/core` is registered through `CoreConfig.name = "apps.core"`; it has no domain model and only `migrations/__init__.py`.
- `base.py` derives repository-root `BASE_DIR`; development, testing and production settings exist with separate responsibilities.
- Root `.gitignore`, `.env.example`, dependency manifests/locks, `.python-version`, static source directories, templates and media exist.
- The six initial migrations, custom User, seven applications, eleven domain models, pytest configuration, and `bootstrap_roles` command exist; the owner confirms local SQLite migrations and 72 isolated tests pass.
- `.gitignore` excludes local environment files, SQLite data, caches, media, IDE configuration, virtual environments, backups, and private keys while retaining examples, migrations, locks, and source.

## Required owner-authored bootstrap file inventory

| File or path | Change purpose | Acceptance criterion |
|---|---|---|
| `apps/__init__.py` | Package boundary for Django apps | Python can import `apps.core` |
| `apps/core/` | Relocate the existing root `core` without recreation | Existing app files remain intact; no duplicate core app |
| `apps/core/apps.py` | Set `name = "apps.core"`, `label = "core"` | Django registers label `core` |
| `config/settings/__init__.py` | Make settings a package | Stable import path exists |
| `config/settings/base.py` | Shared settings and recalculated `BASE_DIR` | Root-derived paths resolve correctly |
| `config/settings/development.py` | Local safe defaults and Docker service configuration | Local startup does not need cloud credentials |
| `config/settings/testing.py` | Isolated database/media/cache configuration | Tests cannot target real services |
| `config/settings/production.py` | Fail-fast security settings | Missing required production variables stop startup |
| `manage.py`, `config/asgi.py`, `config/wsgi.py` | Point default local selection to development settings | Admin and standard entry points import the correct module |
| `.env.example` | Placeholder-only environment variable inventory | No real secret or credential appears |
| `.gitignore` | Permanent repository tracking policy | Sources/migrations/locks/examples stay trackable |
| `requirements*.in/txt`, `.python-version`, `pyproject.toml` | Reproducible bootstrap dependencies/tool configuration | Root production lock remains Heroku-compatible |

## Historical Day 01 implementation checklist

The following records the completed Day 01 sequence. It is retained as historical context, not as a current instruction to recreate or move existing files.

1. Confirm the working tree and index are clean enough for the intended owner-authored bootstrap; do not stage local materials.
2. Verify `core/migrations/` still contains only `__init__.py`. If it does not, stop and plan relocation/migration dependencies before moving the app.
3. Create `apps` and move the existing `core` directory to `apps/core`; do not recreate files. Change `CoreConfig` to `name = "apps.core"` and `label = "core"`.
4. Update the registered app import and any affected imports. Keep the admin route in the URL configuration.
5. Replace single-file settings with the approved settings package. For files inside `config/settings/`, calculate the project root by ascending three levels from `base.py`; verify the resulting root contains `manage.py`.
6. Set the documented default local entry point to `config.settings.development` in `manage.py`, WSGI and ASGI. Do not let production be an implicit default.
7. Add environment parsing only after resolving/installing the approved `django-environ` version. Keep development usable with placeholder/default local values only; do not add cloud credentials.
8. Verified complete: the generated hardcoded secret assignment was removed; the real value belongs only in ignored `.env`, while `.env.example` retains a placeholder.
9. Implement production settings with `DEBUG=False`, environment-specific `ALLOWED_HOSTS`, required `SECRET_KEY`, database and Redis variables, secure cookie/HTTPS settings, and explicit failure when required values are missing.
10. Keep `testing.py` isolated: test database, temporary media, non-production cache/broker behavior, and no real OAuth, R2, Neon or OpenRouter credentials.
11. Add only bootstrap dependencies: retain Django 6.1.3, add dependency-management tooling and `django-environ` only after current-version/compatibility confirmation. Do not add DRF, media, OAuth, Celery, API or React packages now.
12. Add `.gitignore` rules for IDE files, virtual environments, Python/test/coverage caches, real environment files, SQLite files, media, node modules/build artifacts, Playwright reports, backups and private keys. Do not ignore `.env.example`, migrations, static source assets, documentation, manifests or locks.
13. Do not create the `accounts` app or set `AUTH_USER_MODEL` until its `User(AbstractUser)` model is implemented and reviewed. Before any initial authentication migration: create `apps.accounts`, define `User`, set `AUTH_USER_MODEL = "accounts.User"`, register `AccountsConfig`, then generate migrations.
14. Run the verification gate below. Do not run migration consistency checks until Custom User configuration is valid; do not apply migrations in this task.

## Environment-variable inventory

| Category | Placeholder names |
|---|---|
| Required production | `SECRET_KEY`, `DATABASE_URL`, `DATABASE_DIRECT_URL`, `ALLOWED_HOSTS`, `REDIS_URL`, `DJANGO_SETTINGS_MODULE` |
| Local development | `DEBUG`, local database connection placeholders, local Redis URL, media path |
| Optional later integrations | R2 endpoint/bucket/access key/secret, Google OAuth client ID/secret, OpenRouter key and feature flag, backup encryption key |

`.env.example` contains placeholders only. Real `.env` files must be ignored and never committed, printed, or used in CI.

## Dependency bootstrap plan

Proposed owner commands only; none were executed by this task:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip pip-tools
.\.venv\Scripts\python.exe -m pip install "django-environ~=0.14.0"
.\.venv\Scripts\python.exe -m pip check
```

The owner must first verify the resolved `django-environ` release supports Django 6.1.3. `requirements.in` records direct production dependencies; `requirements.txt` is the pip-tools-generated, pinned production lock. Development inputs include `-r requirements.txt` (or equivalent constraint) so development resolution cannot drift from production. Generate/verify locks on both Windows and Linux before relying on a Linux Docker worker or Heroku.

## Day 02 verification gate

Run in PyCharm Terminal:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.testing
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.development
.\.venv\Scripts\python.exe -m pytest -q
git status --short
git diff --cached --name-status
```

Owner-confirmed Day 02 evidence: Python 3.13.17, Django 6.1.3, six local SQLite migrations applied, groups provisioned twice idempotently, and 72 pytest cases passed. Do not claim CI works until `.github/workflows/ci.yml` exists and an actual workflow run succeeds.

## CI readiness

After Day 02, genuine initial CI may install locked dependencies, run `pip check`, Django checks, migration-drift checks, and isolated pytest. CI receives no production secrets and has no deployment step.

## Day 03 owner-verified evidence

The Day 03 authentication, private profile, shared-template, and responsive-UI foundation was first verified after the template correction with 138 passing tests. Final post-T05 owner verification supersedes that current baseline: 27 focused tests passed in 17.57 seconds and 144 total tests passed in 67.50 seconds, with zero failures. `pip check` found no broken requirements; development/testing system checks reported zero issues; the testing-settings migration-drift check reported no changes; and `git diff --check` passed. Browser smoke testing covered registration, login, dashboard access, profile editing, and responsive rendering. This evidence does not establish CI, Linux, PostgreSQL, accessibility conformance, or deployment verification.

## Pending acceptance criteria

Pending verification: Linux lockfile compatibility, PostgreSQL runtime/schema verification, CI, and all later product workflows. The custom User is configured before the applied initial migrations.
