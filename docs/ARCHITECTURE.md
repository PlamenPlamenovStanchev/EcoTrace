# EcoTrace Architecture

## Status

This document defines approved planning decisions. The Day 01 bootstrap now includes `apps/core`, split settings, root static/template/media directories, dependency manifests and locks, and a runtime declaration. The remaining domain applications, services, integrations and CI workflow below do not yet exist.

## Proposed repository tree

```text
EcoTrace/
├── config/                         # Existing; later holds settings package
│   └── settings/                   # Bootstrap: base/development/testing/production
├── apps/                           # Bootstrap package
│   ├── core/
│   ├── accounts/
│   ├── observations/
│   ├── media_assets/
│   ├── verification/
│   ├── engagement/
│   ├── notifications/
│   └── api/
├── frontend/                       # P1 React-island source and npm lockfile
├── templates/                      # Existing root template directory
├── static/                         # Bootstrap source static assets, not build output
├── tests/                          # Cross-app integration tests
├── docs/                           # Planning and evidence documents
├── scripts/                        # Later owner-authored operational helpers only
├── .github/workflows/              # Later CI workflow files
├── requirements.in                 # Bootstrap dependency inputs
├── requirements.txt                # Generated production lock for Heroku
├── requirements-dev.in             # Development dependency inputs
├── requirements-dev.txt            # Generated development lock
├── .python-version                 # Python runtime declaration
└── pyproject.toml                  # Tool configuration, not dependency resolution authority
```

Do not create empty application packages merely to fill the tree. Each application is introduced with its first owner-approved responsibility and focused tests.

## Existing core relocation

The existing root `core/` has no migration beyond `__init__.py` and no domain implementation. Moving it to `apps/core/` at bootstrap is therefore lower risk than after models/migrations exist. The planned import path is `apps.core.apps.CoreConfig`, with `name = "apps.core"` and `label = "core"`. Keeping label `core` preserves conventional template/static names and avoids a needless public-domain rename.

Perform the move once, together with `INSTALLED_APPS` and imports, before migrations. Do not move any app after it has released migrations without an explicit migration/import plan.

## Application responsibility matrix

| App | Model ownership | Public interface | Dependencies allowed | Prohibited dependencies | Tests | Milestone |
|---|---|---|---|---|---|---|
| `core` | None initially | Home/about, shared error handlers and presentation-only helpers | Django, settings; no domain app import | Domain business rules | Route/template/error rendering | Bootstrap |
| `accounts` | Custom `User` | Registration, login/logout, profile | Django auth; `core` presentation only | `observations`/review logic imports | Identity, auth, group/permission tests | First migration |
| `observations` | Category, Tag, Observation | Public/private observation CBVs and selectors | `accounts`; narrow references to media/verification contracts | `engagement`/`api` business ownership | Model, ownership, visibility and filter tests | Domain models |
| `media_assets` | ObservationImage | Authorized media access and processing state | `observations`; storage abstraction | Direct R2/vendor use from other apps | Upload validation, access and task tests | Media |
| `verification` | VerificationReview, status history | Expert queue and decisions | `accounts`, `observations`, notifications contract | Mutating observation state outside defined service | Role, transition and race tests | Review workflow |
| `engagement` | Collection, Comment, ContentReport | Collections, comments, reports | `accounts`, `observations` | Expert verification decisions | Ownership, moderation and XSS tests | CRUD/moderation |
| `notifications` | Notification | Private inbox and event dispatch contract | `accounts`; stable domain identifiers | Importing every domain model for convenience | Recipient isolation/idempotency tests | Async |
| `api` | No domain models | Versioned DRF serializers/views | All domain apps through selectors/services | Duplicate business rules or direct state bypass | Contract, permission and schema tests | API |

`api` adapts established domain behavior; CBVs and API views share selectors/services only where actual rules are complex. Do not introduce generic service/base-class frameworks before such rules exist.

## Dependency directions

```text
core          accounts
                 │
                 ▼
            observations ──► media_assets
                 │  ├──────► verification ───► notifications
                 │  └──────► engagement
                 ▼
                api (adapter layer; no domain models)
```

Cross-app calls use stable model identifiers, selectors or explicit services. `notifications` receives events after a domain transaction commits; it must not own verification logic. `api` must apply the same visibility and object-permission rules as HTML views. These constraints prevent `observations`↔`verification`, `observations`↔`engagement`, and domain↔`api` circular imports.

## Settings architecture

Planned modules: `config.settings.base`, `development`, `testing`, and `production`. `DJANGO_SETTINGS_MODULE` selects the environment; local owner startup defaults to `config.settings.development` only through documented commands, never an implicit production fallback.

| Module | Responsibility |
|---|---|
| `base.py` | Installed apps, middleware, templates, internationalization, shared validation, default local filesystem storage and environment parsing primitives |
| `development.py` | Debug-safe local defaults, Docker PostgreSQL/Redis endpoints, console email, local media/static paths; no cloud credentials required |
| `testing.py` | Isolated test database/media/cache, fast password hashing where appropriate, eager/mock task boundaries only for unit tests |
| `production.py` | Required environment variables, `DEBUG=False`, allowed hosts, secure cookies, HTTPS/CSRF settings, PostgreSQL/Neon, WhiteNoise and production storage |

Local Docker Compose will provide PostgreSQL and Redis. Django runs natively on Windows. The Linux Celery worker container mounts the repository and the same named local media volume/path used by Django, so task-created originals and derivatives are visible to both processes. Production replaces local storage with private R2 and local PostgreSQL with Neon; cloud credentials are optional locally and mandatory only in production.

Google OAuth is optional and enabled only when its client variables are provided. OpenRouter is P2, disabled by default, feature-flagged, isolated from verification decisions, and unavailable without explicit authorization.

## Custom User bootstrap order

1. Create and register `apps.accounts`.
2. Define `User(AbstractUser)` and its admin integration.
3. Set `AUTH_USER_MODEL = "accounts.User"` in base settings.
4. Register `apps.accounts.apps.AccountsConfig` in `INSTALLED_APPS` before any migration generation.
5. Only then generate and apply the first authentication/domain migrations.

Do not apply built-in authentication migrations against the default user model first.

## Git tracking policy

The future root `.gitignore` must ignore `.idea/`, `.vscode/`, `.venv/`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.ruff_cache/`, coverage output, real `.env` files, local SQLite files, uploads/media, `node_modules/`, frontend build output, Playwright reports/traces, backup archives, credentials and private keys. It must track `.env.example`, migrations, source static assets, dependency input/lock files and documentation. Do not ignore the complete `static/` source tree.

`../.local/AGENTS_v1_backup.md` and `.local/` remain local exclusions in `.git/info/exclude`; that policy must never be used to hide authorship or tracked project work.
