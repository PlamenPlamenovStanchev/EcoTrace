# EcoTrace Architecture

## Status

This document records approved architecture and implemented boundaries. Day 02 delivered the model/settings foundation; Day 03 delivered account-facing pages; Day 04 delivered owner-managed observation CRUD and verified public presentation. Day 05 adds the owner-confirmed private-media boundary described below, with 301 passing regression tests and zero failures. Async processing, R2 integration, CI, and deployment remain planned.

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
├── scripts/                        # Later operational helpers
├── .github/workflows/              # Later CI workflow files
├── requirements.in                 # Bootstrap dependency inputs
├── requirements.txt                # Generated production lock for Heroku
├── requirements-dev.in             # Development dependency inputs
├── requirements-dev.txt            # Generated development lock
├── .python-version                 # Python runtime declaration
└── pyproject.toml                  # Tool configuration, not dependency resolution authority
```

Do not create empty application packages merely to fill the tree. Each application is introduced with its first owner-approved responsibility and focused tests.

## Core application placement

The original root `core/` had no migration beyond `__init__.py` and no domain implementation. It was moved to `apps/core/` during the Day 01 bootstrap, before migrations. The import path is `apps.core.apps.CoreConfig`, with `name = "apps.core"` and `label = "core"`. Keeping label `core` preserves conventional template/static names and avoids a needless public-domain rename.

The move is complete. Do not move any app after it has released migrations without an explicit migration/import plan.

## Application responsibility matrix

| App | Model ownership | Public interface | Dependencies allowed | Prohibited dependencies | Tests | Milestone |
|---|---|---|---|---|---|---|
| `core` | None initially | Home/about, shared error handlers and presentation-only helpers | Django, settings; no domain app import | Domain business rules | Route/template/error rendering | Bootstrap |
| `accounts` | Custom `User` | Registration, login/logout, profile | Django auth; `core` presentation only | `observations`/review logic imports | Identity, auth, group/permission tests | First migration |
| `observations` | Category, Tag, Observation | Public/private observation CBVs and selectors | `accounts`; narrow references to media/verification contracts | `engagement`/`api` business ownership | Model, ownership, visibility and filter tests | Domain models |
| `media_assets` | ObservationImage plus non-domain StorageCleanupTask outbox | Private upload/retrieval/deletion and cleanup boundary | `observations`; Django storage abstraction | Direct R2/vendor use from other apps | Upload, access, cleanup and task tests | Day 05 |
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

Implemented modules are `config.settings.base`, `development`, `testing`, and `production`. `DJANGO_SETTINGS_MODULE` selects the environment; local owner startup defaults to `config.settings.development`, never an implicit production fallback.

| Module | Responsibility |
|---|---|
| `base.py` | Installed apps, middleware, templates, internationalization, shared validation, default local filesystem storage and environment parsing primitives |
| `development.py` | Debug-safe local defaults, console email, local static paths, and an application-controlled private filesystem storage alias; no cloud credentials required |
| `testing.py` | Isolated in-memory SQLite, `DEBUG=False`, locmem mail/cache, and temporary private-media fallback; pytest supplies a unique private filesystem root per storage-dependent test and does not load `.env` |
| `production.py` | Required environment variables, `DEBUG=False`, allowed hosts, secure cookies, HTTPS/CSRF settings, PostgreSQL/Neon boundary, WhiteNoise, and an unavailable private-media backend until approved object storage is configured |

Production does not fall back to public or ephemeral media storage: private-media operations fail safely until a future approved R2-compatible backend is configured. No Celery worker, Redis broker, Docker worker, R2 bucket, or cloud connection is implemented.

## Day 05 private-media lifecycle

The named `private_media` storage alias is the only application storage boundary. It accepts canonical keys of the form `observations/<observation-id>/<uuid>/original|optimized|thumbnail.<extension>` and rejects traversal, absolute paths, backslashes, invalid namespaces, control characters, and unsupported extensions. Application services do not use `Storage.path()` or storage URLs.

Pillow validates actual static JPEG/PNG/WebP data before upload metadata is persisted. Originals are owner-only evidence downloads, streamed as attachments with no-store/nosniff headers; public templates never receive original URLs or raw storage keys. The private gallery displays only metadata and state (`PENDING`, `PROCESSING`, `READY`, `FAILED`) until verified derivatives exist.

Deleting image metadata schedules `StorageCleanupTask` records for distinct non-empty keys in the same transaction. The outbox survives cascade deletion and has no foreign key to the deleted image. The explicit processor may run only after commit, checks all current image key columns before deleting, treats missing objects idempotently, retries unavailable storage with bounded backoff, and retains `FAILED`/`BLOCKED` tasks. Reconciliation is bounded and read-only. SQLite tests do not establish PostgreSQL locking or multiple-worker safety.

Day 06 may add Celery only after approved dependency review. A worker must recheck image and parent existence, coordinate consistently with upload/deletion, prevent retired-key reuse, handle partial derivatives and crashes, strip EXIF/GPS from derivatives, apply orientation, and preserve the single-cleanup-processor restriction until real PostgreSQL concurrency verification succeeds. Remaining Day 04 timezone round-trip/precision coverage and deployment request limits/throttling also remain release obligations.

Google OAuth is optional and enabled only when its client variables are provided. OpenRouter is P2, disabled by default, feature-flagged, isolated from verification decisions, and unavailable without explicit authorization.

## Engineering workflow

`AGENTS.md` is the canonical source for task operating modes, verification, evidence-based acceptance, owner acceptance, and AI-authoring policy. This architecture document does not create a separate authorization gate. AI-assisted engineering workflow is distinct from the optional P2 OpenRouter product integration described above.

## Custom User bootstrap order

1. Create and register `apps.accounts`.
2. Define `User(AbstractUser)` and its admin integration.
3. Set `AUTH_USER_MODEL = "accounts.User"` in base settings.
4. Register `apps.accounts.apps.AccountsConfig` in `INSTALLED_APPS` before any migration generation.
5. Only then generate and apply the first authentication/domain migrations.

Do not apply built-in authentication migrations against the default user model first.

## Git tracking policy

The root `.gitignore` ignores `.idea/`, `.vscode/`, `.venv/`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.ruff_cache/`, coverage output, real `.env` files, local SQLite files, uploads/media, `node_modules/`, frontend build output, Playwright reports/traces, backup archives, credentials and private keys. It tracks `.env.example`, migrations, source static assets, dependency input/lock files and documentation. Do not ignore the complete `static/` source tree.

`.local/` remains a local exclusion and must never be used to hide authorship or tracked project work. `AGENTS.md` is intentionally not part of the proposed publication allowlist.
