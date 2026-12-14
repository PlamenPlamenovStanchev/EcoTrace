# EcoTrace Architecture

## Status

This document records approved architecture and implemented boundaries. Day 02 delivered the model/settings foundation; Day 03 delivered account-facing pages; Day 04 delivered owner-managed observation CRUD and verified public presentation; Days 05–07 delivered private media and verification workflow. Day 08 adds expert evidence access, archival, private collections, comments, and cross-feature lifecycle boundaries. Day 09 adds notifications and content-report moderation. Days 10–13 add the API, React islands, OAuth boundary, Vitest, and CI. Day 14 adds isolated Chromium E2E coverage. Day 15 adds a production deployment candidate and an R2 storage backend candidate; provider verification remains planned.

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
├── frontend/                       # React-island source and npm lockfile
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

Implemented modules are `config.settings.base`, `development`, `testing`, `development_postgres`, and `production`. `DJANGO_SETTINGS_MODULE` selects the environment; local owner startup defaults to `config.settings.development`, never an implicit production fallback.

| Module | Responsibility |
|---|---|
| `base.py` | Installed apps, middleware, templates, internationalization, shared validation, default local filesystem storage and environment parsing primitives |
| `development.py` | Debug-safe local defaults, console email, local static paths, and an application-controlled private filesystem storage alias; no cloud credentials required |
| `testing.py` | Isolated in-memory SQLite, `DEBUG=False`, locmem mail/cache, and temporary private-media fallback; pytest supplies a unique private filesystem root per storage-dependent test and does not load `.env` |
| `development_postgres.py` | Explicit opt-in local PostgreSQL integration profile; reads local infrastructure first from `.local/compose.dev.env`, then optional root `.env` application values, never `DATABASE_URL`, permits only loopback PostgreSQL/Redis hosts, and uses `media/private-postgres/` |
| `production.py` | Required environment variables, `DEBUG=False`, allowed hosts, secure cookies, HTTPS/CSRF settings, PostgreSQL/Neon boundary, WhiteNoise, and explicit private R2 configuration that otherwise fails closed |

Production does not fall back to public or ephemeral media storage: `R2_ENABLED=True` requires a complete HTTPS R2 endpoint, private bucket, bucket-scoped access key/secret, and `R2_REGION=auto`; otherwise the alias remains unavailable. The R2 backend permits only validated individual keys and no public/signed URLs or bucket inventory. `compose.dev.yaml` supplies local PostgreSQL and Redis plus an explicitly selected `worker` profile. The Linux worker uses only Compose service names (`postgres`, `redis`) and mounts the same private-media directory as Windows PostgreSQL development; Windows uses loopback ports. Celery routes the smoke, image-processing, and bounded cleanup tasks to `ecotrace`; only the latter two operate on media. Automatic upload dispatch is post-commit and only enabled by the explicit PostgreSQL profile. Notifications and production scheduling remain unimplemented.

## Day 05 private-media lifecycle

The named `private_media` storage alias is the only application storage boundary. It accepts canonical keys of the form `observations/<observation-id>/<uuid>/original|optimized|thumbnail.<extension>` and rejects traversal, absolute paths, backslashes, invalid namespaces, control characters, and unsupported extensions. Application services do not use `Storage.path()` or storage URLs.

Pillow validates actual static JPEG/PNG/WebP data before upload metadata is persisted. Originals are owner-only evidence downloads, streamed as attachments with no-store/nosniff headers; public templates never receive original URLs or raw storage keys. The private gallery displays only metadata and state (`PENDING`, `PROCESSING`, `READY`, `FAILED`) until verified derivatives exist.

Deleting image metadata schedules `StorageCleanupTask` records for distinct non-empty keys in the same transaction. The outbox survives cascade deletion and has no foreign key to the deleted image. Image processing claims have UUID tokens and 120-second leases; each attempt creates two durable `RESERVED` derivative records before storage I/O. READY publication consumes only the matching reservations under lock. Expired reservations wait a five-minute grace period before recovery can atomically convert unreferenced keys to ordinary pending cleanup. The bounded processor may run only after commit, checks all current image key columns before deleting, treats missing objects idempotently, retries unavailable storage with bounded backoff, and retains `FAILED`/`BLOCKED` tasks. Reconciliation is bounded and read-only.

The worker rechecks image ownership and parent existence, prevents retired-key reuse, handles partial derivatives conservatively, strips copied metadata, and applies orientation. Owner evidence covers real PostgreSQL claim/publication and cleanup-claim concurrency tests, but a database lease is not storage-level fencing: an obsolete worker can still write late. Attempt-specific keys, durable reservations, and reconciliation make such objects discoverable; they do not provide exactly-once delivery. No automatic scheduler exists, so cleanup remains manually invoked. Remaining release obligations include production request limits/throttling, cloud storage, and deployment.

## Day 07 verification workflow

Observation workflow mutations are centralized in transactional services. Submission locks the observation then its images and records status history. Expert claim and decision lock the observation first, recheck permissions and object state inside the transaction, and atomically persist the status change plus immutable review/history rows. Generic forms never control ownership, assignment, or status; decision forms expose a genuinely disabled observation field. CBVs enforce login, permissions, owner/assignment querysets, POST-only mutations where applicable, CSRF, and PRG.

`NEEDS_INFO` permits only owner correction. Its latest expert rationale is private and normally escaped. Editing preserves assignment and append-only evidence; successful owner resubmission clears `assigned_expert` atomically with `NEEDS_INFO -> SUBMITTED`, returning the observation to the unassigned review queue. The review/history rows preserve the prior expert attribution. Review pages do not expose private media keys/originals or coordinates; public selectors remain `VERIFIED` and non-hidden, with sensitive-location suppression.

## Day 08 engagement and lifecycle boundaries

Expert evidence routes are protected by login, explicit review permissions, current assignment, `UNDER_REVIEW`, non-hidden state, and non-ownership; every detail and private-media request reapplies those predicates. READY derivatives are the preview path, originals remain explicitly authorized private downloads, and no raw storage key or coordinate reaches the expert template. Review completion, reassignment, hiding, or revoked permission removes access.

Archiving is an observation service transition restricted to an owner or the explicit `moderate_observation_visibility` permission. It locks the observation, rechecks authorization and eligible completed status, writes only `status`/`updated_at`, then appends one immutable history record. It does not alter evidence, assignment, reviews, or prior history. The public selector already excludes `ARCHIVED` because it admits only visible `VERIFIED` observations.

`engagement` owns private Collection and Comment CBVs, forms, and services. Collection forms allowlist name, description, and members; membership is rechecked transactionally as owner-owned or currently public. Collection detail renders only currently eligible members. Comment forms allowlist body; public-detail pagination uses non-moderated comments with `select_related('author')`. Comment writes lock the parent observation first, recheck current visibility and authorship/moderation state, and update only body/timestamp. Author deletion remains available after a parent becomes inaccessible without rendering parent data.

Google OAuth is optional and disabled by default. When explicitly enabled with complete environment credentials, it adds only the Google provider routes and settings-backed provider app; no `SocialApp` record is required. OpenRouter is P2, disabled by default, feature-flagged, isolated from verification decisions, and unavailable without explicit authorization.

## Day 09 notifications and moderation

Day 09 adds recipient-isolated notifications and moderator-only content reporting. Notification creation uses `transaction.on_commit` with the active database alias and a persisted-review recipient key; generic messages omit rationale, evidence, coordinates, and storage metadata. Inbox/read mutations are authenticated, recipient-scoped, POST/CSRF protected, and idempotent. The unread-count context processor queries only for normal authenticated requests, avoiding notification queries for anonymous and resolver-less error rendering.

Content-report creation locks and rechecks the public parent observation. Moderator decisions lock the parent before the report row, recheck report state and permissions, and may hide only on `RESOLVED` with the existing visibility permission; `DISMISSED` plus hide is rejected before mutation. The established public selector then revokes public observation, commenting, and foreign collection presentation. Reports and reporter identities have no public presentation. Delivery is best-effort without an outbox; report resolution uses server-managed `updated_at` rather than a separate immutable timestamp. Owner-confirmed final evidence is 513 default tests in 373.80 seconds and 7 opt-in PostgreSQL concurrency tests in 11.27 seconds (520 successful cases total), plus a passing browser smoke. Production deployment, API completion, and aggregate evidence beyond these stated suites are not implied.

## Day 10 API adapter

`apps.api` is a model-free DRF adapter under `/api/v1/`; it owns no domain state or migrations. DRF is configured for JSON-only rendering, explicit session authentication, authenticated-by-default permissions, and fixed page-number pagination (`PAGE_SIZE=25`). Django's CSRF middleware remains active, so unsafe session-authenticated requests remain CSRF-protected. No JWT, token authentication, or CORS relaxation is configured.

The authenticated API root returns only API name/version metadata. The four deliberate public exceptions are the public observation list/detail, GeoJSON map, and public statistics views; each declares `AllowAny` itself. The current-user statistics view declares `IsAuthenticated`, accepts no user identifier, and is decorated with `never_cache`, producing private/no-store cache directives.

Public observation list/detail and public statistics all begin with `public_observations()` (`VERIFIED`, non-hidden). The explicit `PublicObservationSerializer` uses a safe field allowlist. `public_presentation()` remains the shared HTML/JSON location boundary; sensitive categories and true overrides conceal region/coordinates. `public_mappable_observations()` adds non-null coordinates plus the same non-sensitive-location condition for GeoJSON, so sensitive observations can count in non-geographic aggregates but never become map features.

GeoJSON uses longitude-first Point coordinates and only five feature properties: public observation ID, title, category, observation date, and the existing safe public detail URL. Ordered eligible map rows are sliced at 501 in SQL; the first 500 become features and the extra row sets `metadata.truncated`. Public statistics aggregate in the ORM to a total, name-ordered category counts, and twelve zero-filled timezone-aware calendar months. Current-user statistics aggregate only the request user's observation statuses, collections, and unread notifications, with all status buckets returned in enum order.

Owner-confirmed final Day 10 verification is 561 default tests in 378.49 seconds and 7 opt-in PostgreSQL concurrency tests in 11.07 seconds. The 48 Day 10 API cases reconcile exactly with the prior 513-test default baseline. `pip check`, Django development/testing/development-PostgreSQL checks, migration dry-run, and Git whitespace check passed. Browser smoke confirmed public and protected response behavior, GeoJSON empty-state metadata, current-user data, and no-store caching; automated tests cover non-empty-map and sensitive-location scenarios.

## Day 11 frontend integration

EcoTrace remains a hybrid Django Templates plus React-islands application, not an SPA. Django owns routing, rendering, session authentication, CSRF, and domain authorization. React mounts only into explicit hosts on `/map/`, `/statistics/`, and the authenticated `/accounts/dashboard/`; each host contains server-rendered fallback content that remains useful when a frontend asset is unavailable.

`frontend/` uses the lockfile-resolved React 19.3.1, React DOM 19.3.1, TypeScript 5.9.3, Vite 7.3.8, `@vitejs/plugin-react` 5.2.0, Leaflet 1.9.4 with `@types/leaflet` 1.9.23, Chart.js 4.6.3, and react-chartjs-2 6.0.0. A typed native-fetch client uses relative same-origin `/api/v1/` URLs, session credentials, runtime response-contract validation, typed request errors, and `AbortSignal` cancellation. Public islands call public endpoints only. Personal analytics calls only the request-user statistics endpoint; it accepts no user ID and is explicitly `no-store`.

Vite writes hashed output and `frontend/manifest.json` beneath ignored `static/frontend/`. The template tag reads the source manifest when available and falls back to the collected-staticfiles manifest. It resolves every manifest asset through Django staticfiles rather than hardcoding hashes. Vite's `/static/frontend/` base keeps dynamic JavaScript/CSS imports and emitted Leaflet images compatible with `STATIC_URL`; the build must run before `collectstatic`. `collectstatic` must include the non-dot manifest file and all dynamic chunks before deployment.

The entry loader mounts route-specific dynamic imports only when an island host exists. The home page has no frontend entry request. Current measured output is a 223.71 KB / 69.89 KB gzip main loader, 152.60 KB / 44.64 KB gzip map chunk, 188.96 KB / 65.70 KB gzip shared analytics chunk, and 3.15 KB / 2.64 KB public/personal analytics chunks. This reduces the old 574.05 KB / 182.63 KB gzip single entry, but it does not make every route's total transfer equal to the main loader.

The public map consumes only the privacy-filtered GeoJSON contract, converts longitude/latitude deliberately for Leaflet, and creates popup DOM nodes without injected API HTML. Detail links are constrained to valid same-origin public-observation paths. It supports loading, empty, API-error, truncation, and tile-failure states; API retry repeats only the API request, while a tile error preserves markers and exposes only controlled manual background recovery. OSM tile delivery remains an external dependency. Public and personal analytics provide responsive charts with accessible text summaries and accurate zero-data states. `static/images/favicon.svg` is a local static asset.

Owner-confirmed Day 11 evidence covers npm installation/build/typecheck, focused Django tests, Django checks, collection/static discovery, real-map and chart browser smoke, responsive dashboard charts, route-specific dynamic chunk loading, and public/private API responses. The technical quality gate passed with 573 default tests in 499.95 seconds (12 net additions over Day 10's 561) and 7 opt-in local PostgreSQL concurrency tests in 11.94 seconds: 580 successful cases across the two distinct suites and zero failures. The obsolete dashboard context-count test was corrected to exercise the accepted current-user statistics contract and owner isolation; no business-logic defect was found. PostgreSQL concurrency tests require `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` and use only the loopback `development_postgres` test infrastructure; that opt-in was removed before the default regression. No deployment claim is implied. At this milestone Playwright was pending; Day 14 subsequently adds it. Production deployment remains pending.

## Day 12 authentication boundary

`django-allauth==65.23.0` supplies social-account infrastructure alongside Django's existing model backend; existing EcoTrace registration, password login, POST-only logout, profiles, roles, and sessions remain authoritative. Base settings fail closed: signup is disabled in allauth, automatic email authentication/auto-connect are disabled, login initiation on GET is disabled, and provider-token storage is disabled.

`config.settings.oauth.configure_google_oauth()` is invoked only by development, development-PostgreSQL, production, and the dedicated dummy-enabled test profile. It defaults to disabled, requires both credentials when enabled, and registers the Google provider only after validation. Default tests do not call it and therefore cannot inherit real credentials. The dedicated profile has dummy credentials only; its four route tests are conditionally skipped in default settings and execute under the enabled profile.

The social adapter admits only verified, valid emails for first-time users, normalizes them, creates a unique username, and forces no privileged flags. It rejects local-email collisions and any authenticated-session social completion; it does not implement email-based linking. Provider identity, not email matching, identifies a returning linked account. The verified local callback is `http://127.0.0.1:8000/accounts/google/login/callback/`; provider state validation and PKCE remain in the installed allauth flow. Django-controlled `django.server` access logs suppress the Google callback query string while retaining method, route, and status. This is not a universal guarantee: reverse-proxy, hosting-platform, and production HTTP-server access logs require independent deployment redaction.

The Day 12 frontend hardening retains API privacy contracts while rejecting invalid coordinates/counters and malformed map detail URLs, preserves cancellation semantics, maintains a public-statistics H1, and safely ignores malformed Vite manifests. The owner-confirmed final quality gate has zero failures: 591 default passes with 4 intentional skips in 395.88 seconds, 10 Google-enabled passes in 2.34 seconds, and 7 opt-in PostgreSQL concurrency passes in 12.19 seconds. That is 608 successful executions across the three suites, including six overlapping adapter cases, or 602 distinct passing cases; the default run added 18 passes over Day 11. `pip check`, all four Django settings checks, and migration-drift checks passed; the PostgreSQL opt-in was removed after use. Git whitespace checking reported only LF/CRLF warnings. At the Day 12 gate, AUD-D11-11 production-staticfiles compatibility, Playwright, cloud storage/backups, and production deployment/OAuth remained pending; Day 14 subsequently adds isolated Playwright coverage.

## Day 13 test and CI architecture

`frontend/vitest.config.ts` supplies a jsdom environment, React plugin, explicit `src/**/*.test.{ts,tsx}` discovery, setup import, DOM cleanup, and mock clearing/reset/restoration. The test-only stack is Vitest 5.1.2, jsdom 31.1.0, React Testing Library 16.3.3, jest-dom 8.0.0, and user-event 14.6.15. It remains outside Vite's production entry graph. The owner-confirmed five-file, 51-case suite includes one infrastructure test, 32 API-client tests, and 18 component tests; mocks replace fetch, Chart.js, Leaflet, and client boundaries, preventing external service access.

The manifest template tag now accepts only unambiguous relative asset paths and rejects backslashes, traversal (including encoded forms), encoded separators, absolute paths, external URLs, and malformed manifest values. It continues to load valid hashed JavaScript/CSS assets and falls back to the server-rendered route when a manifest is absent or invalid. Synthetic OAuth settings tests isolate `os.environ`, settings-module cache/import state, and `sys.modules`; no real `.env` or OAuth credentials are used.

`OAuthCallbackQueryRedactionFilter` rewrites the actual `django.server` development-server access-log record before formatting for the Google callback. It retains request method, callback route, and status while suppressing the complete query string. It does not alter the OAuth request, state validation, PKCE, or authentication flow, and it does not cover reverse-proxy, hosting-platform, or production HTTP-server logging. Those infrastructure layers require independent production configuration.

`.github/workflows/ci.yml` has independent Ubuntu backend, frontend, PostgreSQL-concurrency, and Chromium E2E jobs, minimal `contents: read` permissions, cancellation of superseded ref/workflow runs, timeouts, and supported lockfile-aware caches. The backend uses `config.settings.testing` for checks, migration drift, and default pytest, then `config.settings.testing_google_oauth` for dummy-enabled OAuth tests. The PostgreSQL job uses only synthetic loopback service credentials and the existing disposable-`test_` safeguards; no Redis service is needed by its selected modules. The E2E job runs the seven-case Node runtime-safety suite before local locked Playwright Chromium and the isolated E2E bootstrap. Day 14 remote Linux evidence verifies all four jobs. Production staticfiles compatibility, cloud deployment, backup execution/restore, and production logging redaction remain pending.

## Day 14 isolated E2E architecture

`@playwright/test` 1.66.0 is a development-only, Chromium-only harness with one worker, zero retries, bounded timeouts, and failure-only screenshot/trace retention. Its four specification files contain 20 independent scenarios: four smoke/navigation checks, four authentication checks, four draft CRUD/ownership checks, and eight map/analytics/recovery checks. Vitest discovery remains separate from `frontend/e2e/`, and Playwright remains outside the production Vite entry graph.

`config.settings.e2e` forces a disposable file-backed SQLite database and media/static roots beneath `.e2e/`, synthetic configuration, local mail/cache/task behavior, and disabled Google OAuth. The bootstrap creates a fresh loopback `127.0.0.1:8014` server and current frontend build, filters inherited environment variables, runs migrations/category bootstrap/fixture seeding only under the E2E settings module, and reports every subprocess failure. The fixture script derives and validates the repository root from its own location before adding it to `sys.path`, which makes direct Windows and Linux invocation independent of caller working directory. Browser tests intercept external tile requests and inject only deliberate local API failures; normal success paths use the real local Django endpoints and React assets.

The fourth CI job runs the focused Node runtime-safety suite before installing Chromium, installs Chromium and Linux dependencies only through `./node_modules/.bin/playwright`, executes `npm run test:e2e`, and uploads only `frontend/playwright-report/` and `frontend/test-results/` after a failure for three days. Day 14 remote Linux E2E passed 20/20 in 1m 2s; the owner also verified the seven-case safety suite. No production staticfiles, cloud, backup, or deployment result is implied.

## Engineering workflow

## Day 15 production deployment foundation

The root `Procfile` explicitly selects `config.settings.production` for Gunicorn, the Celery `ecotrace` worker, and release migrations. Gunicorn binds `0.0.0.0:${PORT}`. WSGI, ASGI, and Celery now default to production settings if invoked without `DJANGO_SETTINGS_MODULE`; local `manage.py` retains its development default and isolated profiles explicitly select their own settings.

Heroku's Node buildpack must run before its Python buildpack. The root `heroku-postbuild` uses locked `frontend/package-lock.json` installation (`npm --prefix frontend ci`) then Vite's production build, allowing the Python buildpack to run `collectstatic` afterward. `EcoTraceStaticFilesStorage` applies WhiteNoise/Django manifest hashing to ordinary assets but preserves the Vite-generated `frontend/` filenames and manifest so lazy JavaScript/CSS chunks and Leaflet images keep their referenced paths. The production storage alias intentionally remains unavailable until T03.

Production settings require HTTPS CSRF origins and explicit hosts, use secure cookies and `X-Forwarded-Proto` only behind a trusted terminating proxy, redirect HTTP, and set one-year HSTS with subdomains but no preload. The intentional `security.W021` remains because HSTS preload is disabled. Upstash is the production Celery broker: explicit dispatch requires an authenticated, query-free `rediss://` `CELERY_BROKER_URL` ending in `.upstash.io`, while settings force `CERT_REQUIRED` and hostname verification through Kombu/redis-py. Disabled dispatch uses the non-transport `disabled://` sentinel, never localhost, memory, eager mode, or a result backend. Existing tasks route to `ecotrace`, retain JSON-only serialization, time limits, retries, visibility timeout, and idempotency. Production business tasks use `ignore_result=True`; the non-business smoke task returns an eager-test value, so a production result backend is not required.

The Heroku worker remains one `ecotrace` queue process at concurrency one. Celery broker pooling and prefetch are one, while remote control and task events are disabled to reduce idle Upstash traffic; this does not disable task acknowledgement/recovery. Upstash Free limits and Celery polling must be monitored before continuous operation is assumed viable. Heroku/Upstash provider-runtime verification remains separate from source configuration.

Google OAuth stays optional and uses the existing allauth provider, PKCE, state handling, verified-email admission adapter, and disabled provider-token storage. When enabled in production, Google Cloud Console must register exactly `https://<deployed-host>/accounts/google/login/callback/`; the URL configuration exposes no wildcard callback. Django's callback-query redaction covers only its application logger, never Heroku router/platform logs.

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

## Day 15 deployment and resilience closeout

The production source contract is implemented and its dependency locks/pip check are owner-verified. The owner also verified the bounded Cloudflare R2 synthetic-object lifecycle (6/6), Upstash TLS/hostname/authentication/PING probe (7/7), and the offline backup primitive tests (3). These separate executions do not establish a Heroku build/deployment, release migration, static serving, Celery task consumption/recovery, live OAuth callback, backup upload/pruning, or isolated restore rehearsal. `docs/DEPLOYMENT.md` is the authoritative owner-side deployment checklist; `docs/BACKUP_RESTORE.md` labels the backup workflow preflight-only and keeps scheduled backups disabled.
