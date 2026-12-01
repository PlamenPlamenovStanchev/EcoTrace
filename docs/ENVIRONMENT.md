# EcoTrace Environment and Dependency Decisions

## Decision status and verification date

This document records planning decisions and Day 02 environment evidence. Future dependency introductions still require their own compatibility checks.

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
