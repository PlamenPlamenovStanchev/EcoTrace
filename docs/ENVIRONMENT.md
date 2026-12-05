# EcoTrace Environment and Dependency Decisions

## Decision status and verification date

This document records planning decisions and Day 02 environment evidence. Future dependency introductions still require their own compatibility checks.

## Day 06 local integration foundation

`compose.dev.yaml` defines the local-only PostgreSQL 17.12 and Redis 7.4.12 foundation. The command must explicitly select the ignored `.local/compose.dev.env`; root `.env` is not injected into containers. PostgreSQL is published only as `127.0.0.1:${ECOTRACE_POSTGRES_HOST_PORT}` and Redis only as `127.0.0.1:${ECOTRACE_REDIS_HOST_PORT}`. Named volumes retain local service state. Owner-confirmed runtime environment: Docker Desktop 4.101.0, Docker Engine 29.10.1, and Docker Compose 5.8.1.

`config.settings.development_postgres` is an opt-in Windows-host profile. It requires `DJANGO_SECRET_KEY`, `ECOTRACE_POSTGRES_DB`, `ECOTRACE_POSTGRES_USER`, `ECOTRACE_POSTGRES_PASSWORD`, `ECOTRACE_POSTGRES_HOST`, and optional `ECOTRACE_POSTGRES_HOST_PORT` from that local file. Its host must be `127.0.0.1` or `localhost`; it never uses `DATABASE_URL`. The profile uses loopback Redis for post-commit image dispatch; the Linux worker uses the separately restricted Compose-service profile.

The approved driver input is `psycopg[binary]==3.3.9`. Psycopg documents support for Python 3.10–3.15, PostgreSQL 10–19, Windows, and Linux. Its binary extra brings matching `psycopg-binary` wheels and bundled client libraries; lock compilation must be performed on each target platform before adding the future Linux worker. The owner subsequently verified Psycopg's binary implementation, compiled genuine locks, started healthy PostgreSQL 17.12 and Redis 7.4.12 services, applied all existing migrations to the dedicated local PostgreSQL database, and initialized the approved groups and eight categories. This is owner-side runtime evidence, not evidence of a Celery worker.

### Settings-test regression remediation

The initial infrastructure test helper imported `development_postgres` after writing synthetic files but did not control the corresponding process-environment keys. `django-environ` may populate those keys during `read_env()`, so a non-loopback value from a negative test could survive and override a later valid synthetic file. The helper now clears and explicitly sets every PostgreSQL-profile key with pytest's `monkeypatch` before each import; scoped negative/positive imports prove the rejected host cannot contaminate a valid configuration. The application profile remains loopback-only and unchanged. Post-correction pytest evidence is pending owner execution.

## Day 06 Celery and Redis foundation

`celery[redis]==5.7.0` is the selected runtime input. Celery 5.7 supports Python 3.11+ and Django integration through the standard Django settings namespace. It is configured with JSON task/result serialization only, UTC, a dedicated `ecotrace` queue, bounded broker/task timeouts, and no import-time task dispatch or broker connection. The Redis broker uses logical database 0; the short-lived result backend uses database 1 with a five-minute expiry.

Default SQLite development uses Celery's in-memory transport and does not require Redis or a worker. Testing uses the same transport with eager task execution; that is deterministic unit evidence, not evidence of distributed execution. The opt-in Windows PostgreSQL profile uses loopback Redis at the configured local port. `development_worker` is a Linux-container profile that accepts only `postgres` and `redis` Compose service hosts, connects on standard container ports, and mounts the same `media/private-postgres` storage root as Windows PostgreSQL development.

The `worker` Compose profile builds `Dockerfile.worker` from a Python 3.13 slim Linux image, installs the generated runtime lock, and runs Celery as an unprivileged user with concurrency one. It receives only an explicit worker environment allowlist and has no published port, Docker socket, privileged mode, root execution, or credentials baked into the image. Windows bind-mount ACL behavior must be verified by the owner during the real smoke test; do not recursively alter host ownership or permissions.

`ecotrace.core.smoke` is harmless infrastructure evidence. `ecotrace.media.process_image` accepts only an image identifier; `ecotrace.media.cleanup` accepts no arguments and runs one bounded pass of existing reservation recovery followed by durable cleanup. It does not use Celery Beat or introduce a second cleanup implementation. Claiming, reference checks, backoff, and retry limits remain in the cleanup services; exactly-once semantics are not claimed.

### Manual cleanup task invocation

First inspect candidates without mutation:

```powershell
.\.venv\Scripts\python.exe manage.py process_storage_cleanup --dry-run --limit 20 --settings=config.settings.development_postgres
# After owner review confirms the local PostgreSQL target and intended
# private-media scope, publish one bounded worker pass:
.\.venv\Scripts\python.exe manage.py shell --settings=config.settings.development_postgres -c "from apps.media_assets.tasks import process_media_cleanup_task; process_media_cleanup_task.delay()"
```

Do not schedule this command automatically and do not use it as a substitute for reconciliation or owner review.

### Manual pending-image redispatch

Broker publication failures retain committed images in `PENDING`. After confirming the local PostgreSQL target and broker health, an owner may republish at most 20 pending identifiers without changing image metadata:

```powershell
.\.venv\Scripts\python.exe manage.py shell --settings=config.settings.development_postgres -c "from apps.media_assets.services import redispatch_pending_image_processing; print(redispatch_pending_image_processing())"
```

Duplicate publication is safe only because the worker reclaims through token/lease ownership; this is not a scheduler or an exactly-once guarantee.

### Owner-side Celery verification

```powershell
# Mutates lock files / virtual environment only when dependency changes are approved.
.\.venv\Scripts\python.exe -m piptools compile --output-file requirements.txt requirements.in
.\.venv\Scripts\python.exe -m piptools compile --output-file requirements-dev.txt requirements-dev.in
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -c "import celery, redis; print(celery.__version__); print(redis.__version__)"
.\.venv\Scripts\python.exe -m pip check

# Unit/configuration checks, followed by the full regression suite.
.\.venv\Scripts\python.exe -m pytest -q tests/test_infrastructure_settings.py tests/test_celery_integration.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.testing
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.development

# Read-only Compose validation, then explicitly build/start only the worker profile.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml config --quiet
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml --profile worker build worker
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml --profile worker up -d worker
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml ps
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml logs --tail 100 worker
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml exec worker celery -A config inspect registered

# Publish from Windows PostgreSQL settings; this must return and retrieve the smoke result.
.\.venv\Scripts\python.exe manage.py shell --settings=config.settings.development_postgres -c "from apps.core.tasks import celery_smoke_task; result=celery_smoke_task.delay(); print(result.id); print(result.get(timeout=15))"
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml logs --tail 100 worker

# Stop only the worker, preserving PostgreSQL and Redis volumes/services.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml stop worker
git diff --check
```

Compile the Linux worker lock in the selected Linux build environment if its resolver output differs from the owner-verified Windows lock; never hand-edit lock entries. Owner evidence confirms the non-root worker, Redis dispatch, shared private-media bind mount, and distributed image-processing smoke locally; this does not establish production readiness.

## Owner execution checklist (PowerShell)

Run these commands from the repository root, in order. Commands marked **mutates** create or change local dependencies, containers, or database data; review the target before running them.

### Phase A — dependency setup

```powershell
# Mutates lock files; run with the configured Python 3.13 virtual environment.
.\.venv\Scripts\python.exe -m piptools compile --output-file requirements.txt requirements.in
.\.venv\Scripts\python.exe -m piptools compile --output-file requirements-dev.txt requirements-dev.in
# Mutates the virtual environment.
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -c "import psycopg; print(psycopg.__version__)"
.\.venv\Scripts\python.exe -m pip check
```

Review the generated locks before accepting them. For a future Linux worker, compile the same inputs in the selected Linux build environment and retain that platform's genuine resolution; do not hand-edit or assume a Windows binary-wheel lock is a Linux lock.

### Phase B — infrastructure configuration

```powershell
# Mutates a deliberately ignored local file; never copy root .env into it.
Copy-Item compose.dev.env.example .local/compose.dev.env
# Edit .local/compose.dev.env and replace only the documented local placeholders.
git check-ignore -v .local/compose.dev.env media/private-postgres
# Read-only validation: emits no expanded secret values.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml config --quiet
# Read-only port check; no rows is expected before startup.
Get-NetTCPConnection -State Listen | Where-Object LocalPort -in 5433,6380
# Mutates Docker state: starts only the approved services.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml up -d postgres redis
# Read-only health/status check.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml ps
```

### Phase C — PostgreSQL initialization

First confirm the local file contains `ECOTRACE_POSTGRES_HOST=127.0.0.1` (or `localhost`), the expected local host port, and `ECOTRACE_POSTGRES_DB=ecotrace_dev`. Confirm that no remote target or data requiring preservation is involved. Do not print the file or credentials.

```powershell
# Read-only connectivity/target summary; it never prints the password.
.\.venv\Scripts\python.exe manage.py shell --settings=config.settings.development_postgres -c "from django.conf import settings; from django.db import connection; connection.ensure_connection(); db=settings.DATABASES['default']; print(f\"connected: engine={db['ENGINE']}, host={db['HOST']}, port={db['PORT']}, name={db['NAME']}\")"
# Read-only migration plan; obtain owner approval before the next command.
.\.venv\Scripts\python.exe manage.py showmigrations --plan --settings=config.settings.development_postgres
# Mutates the new dedicated PostgreSQL database only after approval.
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py showmigrations --settings=config.settings.development_postgres
# Mutates reference data after migrations complete.
.\.venv\Scripts\python.exe manage.py bootstrap_roles --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py bootstrap_categories --settings=config.settings.development_postgres
# Aggregate-only verification.
.\.venv\Scripts\python.exe manage.py shell --settings=config.settings.development_postgres -c "from apps.accounts.models import User; from apps.observations.models import Category; print(f\"users={User.objects.count()} categories={Category.objects.count()}\")"
```

### Phase D — regression verification

```powershell
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.testing
.\.venv\Scripts\python.exe manage.py check --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.development
.\.venv\Scripts\python.exe -m pytest -q tests/test_infrastructure_settings.py
.\.venv\Scripts\python.exe -m pytest -q
git diff --check
git status --short
```

### Phase E — handover evidence

```powershell
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml exec redis redis-cli ping
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml ps
Test-Path media/private-postgres
```

Record the actual loopback ports and service names. For T02, mount the Windows `media/private-postgres` directory into the Linux worker at its `PRIVATE_MEDIA_ROOT`; configure that container with `ECOTRACE_POSTGRES_HOST=postgres`, port `5432`, `ECOTRACE_REDIS_HOST=redis`, and port `6379`. The host-side profile must retain loopback endpoints. Shut down without deleting named volumes using `docker compose --env-file .local/compose.dev.env -f compose.dev.yaml down` when appropriate; never use `down -v` for this environment.

## Bootstrap implementation evidence

Static review on 1 December 2026 confirms the Day 01 bootstrap and Day 02 foundation: seven registered applications, a custom user, six initial migrations, pytest configuration, and isolated test settings. No CI workflow, external service, or deployment was created.

## Owner-session verification update

The owner verified in PyCharm Terminal that the virtual environment works with Python 3.13.17, Django 6.1.3, pytest 9.2.0, pytest-django 4.14.0, clean dependency/system checks, six local SQLite migrations, idempotent role provisioning, and 72 passing isolated tests. The initial commit is `1add3fa58949f4a6a72008f03bef49ad16880abd`; local database artifacts remain ignored.

The earlier Git-index, interpreter, Docker-config and WSL access failures are sandbox observations, not current owner-environment blockers. They remain relevant only to what the sandbox can independently verify.

## Local environment inventory

| Item | Observed fact | Status |
|---|---|---|
| Host | Windows; PowerShell 5.1 execution context | Verified |
| Project interpreter | `.venv\\Scripts\\python.exe`, configured by PyCharm as CPython 3.13.17 | Verified from IDE metadata |
| Virtual-environment isolation | `pyvenv.cfg` has `include-system-site-packages = false` | Verified |
| Virtual-environment execution | The sandbox cannot access the inherited base Python executable; Python, pip, Django and package-list commands therefore failed with access denied | Blocked by sandbox access, not evidence of missing packages |
| Global Python launcher | `python` unavailable; `py -0p` reports no installed Python to this execution account | Verified for sandbox account only |
| Node.js | `node --version` returned `v24.16.0` | Verified |
| npm | Present, but PowerShell script execution blocks `npm.ps1` | Verified access limitation; use `npm.cmd` or an approved execution-policy solution later |
| Git | `git version 2.43.0.windows.1` | Verified |
| Docker | Docker 27.2.0 and Compose 2.29.2 are installed; sandbox cannot read the user Docker config | Installed; sandbox-limited |
| WSL | `wsl --status` and distribution listing return `E_ACCESSDENIED` | Sandbox access denied; WSL presence is unverified |
| Database baseline | Six project initial migrations; owner confirms they applied successfully to authorized local SQLite | PostgreSQL physical verification remains later work |

The generated settings file identifies Django 6.1.3, and owner-session verification confirms that Django 6.1.3 is executable in the project virtual environment. The earlier sandbox execution failure remains historical only.

## Compatibility decision table

| Topic | Evidence and assessment | Decision |
|---|---|---|
| Python 3.13.17 | Django recommends current Python; DRF 3.17 declares Python 3.10+ and Django 5.2/6.0/6.1 support | Suitable, subject to successful local interpreter access and dependency resolution |
| Django | Official sources conflict on latest patch visibility: PyPI showed 6.1.3 while development release notes list 6.1.4. Neither development documentation nor an unexecuted generator banner should select a version | At approved installation time, select the latest final Django patch release supported by DRF; reject prereleases |
| DRF | DRF 3.17.0 release notes and PyPI metadata support Django 6.1 and Python 3.13 | Use current final DRF 3.17.x after resolving against the selected Django patch |
| Celery | Celery 5.7.0 is stable and its documentation explicitly says Windows is unsupported | Use only in Linux Docker/WSL2, never as the native Windows worker |
| django-allauth | PyPI classifiers include Django 6.1 and Python 3.13 | Introduce only with the optional Google OAuth milestone; password login must work independently |
| PostgreSQL adapter | Psycopg 3 is the current adapter for new projects | Use `psycopg` with binary extra only if the target platform needs it; test the locked build on Heroku |
| Frontend | Node 24.16.0 is installed; Vite/React use must be verified against the final lockfile | Use React islands only, bundle at build time, serve built assets through Django/WhiteNoise |
| Heroku | Official Python and Node buildpacks are supported; Heroku supports only its currently supported runtime patches | Recheck supported Python/Node runtime versions and cost/plan constraints immediately before provisioning |

## Backend dependency inventory

`Latest verified stable` is exact only where this task retrieved an authoritative current release. For the remaining packages, the exact latest version is intentionally recorded as **UNVERIFIED** rather than guessed; resolve and lock it only during the owner-approved dependency setup.

| Dependency | Purpose | Latest verified stable | Recommended project constraint | Introduction | Compatibility and security notes |
|---|---|---|---|---|---|
| Django | Web framework | Final 6.1-series patch must be rechecked; source conflict noted above | Exact final patch after approved resolution | Immediate | No prerelease; use environment-only production secrets |
| djangorestframework | REST API | 3.17.0 | `~=3.17.0` after resolver test | API milestone | Official metadata supports Django 6.1/Python 3.13 |
| psycopg | PostgreSQL adapter | UNVERIFIED | Current final Psycopg 3 release, exact-pinned | PostgreSQL migration milestone | Do not use connection strings in source or logs |
| django-environ | Environment parsing | 0.14.0 | `~=0.14.0` | Settings-security milestone | Supports Python 3.9+; check Django 6.1 release compatibility before lock |
| django-allauth | OAuth support | UNVERIFIED exact; classifiers include Django 6.1 | Current final release, exact-pinned | Optional P1 OAuth milestone | OAuth secrets/redirects require owner configuration |
| django-storages | Django storage abstraction | UNVERIFIED | Current final release, exact-pinned | R2 milestone | Keep local filesystem storage as default without cloud credentials |
| boto3 | S3-compatible client for R2 backend | UNVERIFIED | Current final release, exact-pinned | R2 milestone | Least-privilege credentials; never expose originals publicly |
| Pillow | Image validation/transforms | UNVERIFIED | Current final release, exact-pinned | Media milestone | Validate bytes, dimensions and format; protect against decompression bombs |
| Celery | Background tasks | 5.7.0 | `~=5.7.0` after Linux worker smoke test | Async milestone | Unsupported on Windows; require Docker/WSL2 Linux worker |
| redis | Redis Python client | UNVERIFIED | Current final release, exact-pinned | Async milestone | Broker URL is secret configuration |
| django-filter | Allowlisted filtering | UNVERIFIED | Current final release, exact-pinned | List/API filtering milestone | Allowlist fields and ordering; do not expose arbitrary query access |
| drf-spectacular | OpenAPI schema | UNVERIFIED | Current final release, exact-pinned | API schema milestone | Explicit serializers/permissions remain authoritative |
| Gunicorn | Linux production WSGI server | UNVERIFIED | Current final release, exact-pinned | Deployment milestone | Unix-only; not a Windows development server |
| WhiteNoise | Static-file serving | UNVERIFIED | Current final release, exact-pinned | Deployment/static milestone | Appropriate for same-origin Heroku static assets |
| pytest | Test runner | 9.2.0 | Locked in `requirements-dev.txt` | Day 02 | Dev-only; owner-confirmed installed |
| pytest-django | Django integration | 4.14.0 | Locked in `requirements-dev.txt` | Day 02 | Dev-only; selects explicit testing settings |
| pytest-cov | Coverage | 7.1.0 | `~=7.1.0` | Testing baseline | Requires compatible coverage dependency |
| Ruff | Lint/format | UNVERIFIED exact | Current final release, exact-pinned | Quality milestone | Dev-only; configure deliberately |
| Bandit | Python security linter | UNVERIFIED | Current final release, exact-pinned | CI security milestone | Finding triage must be documented, not suppressed wholesale |
| pip-audit | Dependency vulnerability audit | UNVERIFIED | Current final release, exact-pinned | CI security milestone | Audit locked dependencies; no automatic `--fix` in CI |

## Frontend dependency inventory

| Dependency | Purpose | Latest verified stable | Recommendation | Introduction | Notes |
|---|---|---:|---|---|---|
| React / React DOM | Interactive islands | React 19.3.1; React DOM must match React exactly | Exact matching pair | P1 map/charts | Do not replace Django templates as primary UI |
| TypeScript | Typed frontend | 7.0.2 | Exact-pinned after Vite compatibility test | P1 frontend setup | Latest major requires Node >=16.20; Node 24 meets this |
| Vite | Build tool | UNVERIFIED exact | Current final version after Node/React/TS resolution | P1 frontend setup | Production uses generated assets only; no development server |
| Bootstrap | Responsive template styling | 5.3.9 | Exact-pinned | Template/UI milestone | Can be used directly by Django templates |
| Leaflet | Map rendering | 1.9.4 | Exact-pinned | P1 map | Observe tile-provider terms and attribution |
| React Leaflet | React map bindings | UNVERIFIED | Match supported React/Leaflet versions | P1 map | Keep non-JS list/filter fallback |
| Chart.js / react-chartjs-2 | Charts | UNVERIFIED | Resolve a compatible pair together | P1 analytics | Supply text alternatives and explicit units |
| Vitest | Frontend tests | UNVERIFIED | Match Vite major | P1 frontend tests | Run with locked Node/npm versions |
| React Testing Library | Component tests | UNVERIFIED | Current final release, exact-pinned | P1 frontend tests | Test user behavior rather than internals |
| Playwright | Browser E2E | UNVERIFIED | Approved P1; exact-pinned | P1 E2E milestone | Linux CI browser install and traces; no production credentials |
| ESLint | JS/TS linting | UNVERIFIED | Current final release compatible with chosen Vite/TS | P1 frontend setup | Dev-only |

## Dependency introduction roadmap

| Classification | Dependencies |
|---|---|
| Required immediately after owner approval | Django exact final patch, PostgreSQL adapter, django-environ; test tooling only when tests are introduced |
| Required in later milestones | DRF, django-filter, drf-spectacular, Pillow, Celery/redis, django-storages/boto3, WhiteNoise, Gunicorn |
| Optional approved P1 | React/React DOM/TypeScript/Vite, Leaflet, charts, Vitest, Testing Library, Playwright, GitHub Actions, automated backups, django-allauth |
| Conditional P2 | OpenRouter multi-agent integration; separate service, budget and feature flag only after explicit go/no-go |
| Not recommended now | Separate SPA deployment, JWT browser storage, native Windows Celery worker, unpinned installs, cloud-only local startup |

## Dependency management strategy

Recommend **pip with `requirements.in` source files and pip-tools-generated, fully pinned `requirements*.txt` lock files**. This keeps examiner installation simple (`pip install -r requirements.txt`), works with PyCharm, GitHub Actions and Heroku, and avoids changing the existing virtual environment manager. Use separate production and development input/lock files; commit generated locks and use `pip-sync` only after explicit approval.

For JavaScript, use npm with a committed `package-lock.json`. Developers use `npm install` only when intentionally changing dependencies; CI and reproducibility checks use `npm ci`. The production deployment runs a deterministic `npm ci` plus `npm run build`, then serves the emitted, versioned frontend assets as Django static files. It never relies on a Vite development server.

## Recommended local infrastructure architecture

Choose **A with a Linux worker container**:

1. Run Django’s development server natively from PyCharm/Windows using the existing virtual environment.
2. Run PostgreSQL and Redis in Docker Compose.
3. Run the Celery worker in a Linux Docker container against the same project bind mount and locked Python dependencies.

This is simpler than moving all editing/debugging into WSL2, avoids Celery’s unsupported native Windows worker, and remains close to Heroku’s Linux runtime. WSL2 is a valid alternative only if the owner confirms it works outside this sandbox. Fully containerized development is deferred because it adds debugging and bind-mount complexity before the project has a domain model.

## Bootstrap prerequisites and proposed commands

Commands are proposals only; they were not run by this task.

```powershell
# After owner-approved dependency setup
.\.venv\Scripts\python.exe -m pip install -U pip pip-tools
.\.venv\Scripts\pip-compile.exe requirements.in
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Frontend after owner-approved P1 setup
npm.cmd ci
npm.cmd run build
```

The custom User model and `AUTH_USER_MODEL` were configured before the six initial migrations. The generated hardcoded development `SECRET_KEY` has been replaced with environment-based configuration. Local development works with local SQLite and no cloud credentials; tests use isolated in-memory SQLite, locmem mail/cache, and temporary media. Google OAuth and OpenRouter remain optional and fail closed when unset.

## Official references

- Django release notes: https://docs.djangoproject.com/en/stable/releases/
- Django release process: https://docs.djangoproject.com/en/dev/internals/release-process/
- Django REST Framework release notes: https://www.django-rest-framework.org/community/release-notes/
- DRF package metadata: https://pypi.org/project/djangorestframework/
- Celery supported platforms: https://docs.celeryq.dev/en/stable/faq.html
- Celery requirements: https://docs.celeryq.dev/en/stable/getting-started/introduction.html
- Heroku Python support: https://devcenter.heroku.com/articles/python-support
- Heroku official buildpacks: https://devcenter.heroku.com/articles/officially-supported-buildpacks
- PyPI package metadata: https://pypi.org/
- npm registry package metadata: https://registry.npmjs.org/

## Historical sandbox observations

1. The sandbox previously could not write Git’s index, execute the inherited base Python, read the user Docker configuration, or query WSL. Owner-session verification has resolved these as project-environment concerns.
2. Recheck final stable Django/DRF releases and compatibility immediately before approved dependency installation; do not prematurely pin unverified packages.
3. pytest-django 4.14.0 was resolved, installed, and owner-tested with Django 6.1.3.
4. Follow the canonical AI-authoring policy in `AGENTS.md`; the official assessment restriction remains authoritative and the recorded owner-confirmed instructor clarification applies only within its stated scope.
