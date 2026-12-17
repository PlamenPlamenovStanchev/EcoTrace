# EcoTrace

## Engineering workflow

The official examination requirements remain authoritative. Generated artifacts are reviewed candidates, and the owner remains responsible for understanding, testing, accepting, and publishing them. Internal task-operating instructions are deliberately local-only and are not public documentation.

EcoTrace is a planned citizen environmental-monitoring platform. It will allow observers to submit evidence-backed observations, experts to review them, and visitors to explore verified public information.

## Current status

EcoTrace has seven registered Django applications, eleven domain models, and one non-domain infrastructure model (`StorageCleanupTask`). The Day 06 `media_assets.0003_processing_ownership` and `0004_processing_reservations` migrations are owner-applied to the dedicated local PostgreSQL database; existing SQLite data was not copied or changed by that work.

Day 04 implements owner-managed Draft observation CRUD and Verified/non-hidden public observation presentation. Day 05 implements private local observation-image storage, actual Pillow-backed JPEG/PNG/WebP validation, owner/Draft-only upload and deletion, owner-only attachment download, a metadata-only private gallery, and durable cleanup scheduling. Private originals are never exposed through media URLs or public templates.

The final Day 06 quality gate is owner-confirmed: **386 SQLite tests, 33 focused cleanup tests, and 3 opt-in PostgreSQL concurrency tests passed**. PostgreSQL migrations `0003`/`0004`, Redis, the non-root Linux Celery worker, shared private storage, post-commit dispatch, and distributed image processing to `READY` with both derivatives were also verified locally. This is local-development evidence, not production evidence.

Celery/Redis processing is implemented and locally verified: upload dispatch occurs after commit, processing uses 120-second ownership leases and attempt-specific derivative reservations, and the private gallery refreshes only while its images are pending or processing. Cleanup is a bounded, manually invoked Celery task; no Beat scheduler exists. The owner verified the Upstash TLS/authentication/PING probe (7/7) and the bounded R2 smoke (6/6); worker task consumption, usage measurement, deployment, and OAuth remain separate production gates. Day 14's four CI jobs were owner-verified remotely, including the runtime-safety gate.

## Day 07 verification workflow

Owners submit visible, complete observations only when at least one image is `READY`. Experts with explicit review permissions can claim an unassigned submitted observation, then record a `VERIFIED`, `REJECTED`, or `NEEDS_INFO` decision with a required rationale. All transitions use transactional row locking and append immutable review/status-history records.

For `NEEDS_INFO`, only the owner may correct the observation; the latest correction rationale is private and escaped. Editing retains the assignment and audit trail. Successful resubmission atomically releases the assignment so the observation returns to the unassigned queue; immutable review and history records retain prior expert attribution. Public presentation remains restricted to visible `VERIFIED` observations and still suppresses sensitive locations. Owner-confirmed Day 07 focused evidence is recorded in the requirement matrix; the final default regression passed 485 tests.

## Day 08 engagement and lifecycle controls

Assigned experts with the required review permissions may inspect only their current, non-hidden `UNDER_REVIEW` assignment. Review content omits sensitive coordinates and storage metadata; READY derivatives are private previews and originals are private, no-store downloads. Access is rechecked on every request and ends after completion, reassignment, hiding, or permission revocation.

Owners, and users holding the explicit observation-visibility moderation permission, may archive only `VERIFIED` or `REJECTED` observations. Archiving is a locked transaction that preserves content, evidence, assignment, reviews, and prior history while appending one `ARCHIVED` audit record. Archived observations remain owner-accessible but leave public selectors.

Collections and comments complete the three implemented owner-managed CRUD domains: observations, private collections, and authored comments. Collections are private, owner-scoped, and may contain only owner observations or currently public observations; inaccessible former members are not rendered. Authenticated users can comment only on currently public observations. Comment edits require an author-owned, non-moderated comment on a currently public observation; authors may still delete their own comment after parent visibility changes. Forms expose only approved fields, and templates autoescape user content.

Owner-confirmed focused evidence: 13 expert-access, 17 archive, 8 collection, 14 comment, and 5 integration cases passed (57 new cases). The final default regression passed 485 tests in 306.97 seconds; `pip check`, Django checks for development/testing/PostgreSQL, and migration-drift checks also passed. Prior PostgreSQL concurrency evidence remains separately recorded as 5 passing tests.

## Day 09 notifications and content reporting

Expert verification decisions create owner-only generic notifications after commit. A recipient/key constraint deduplicates repeated delivery for one persisted review but allows later cycles. Delivery is best-effort: failures do not reverse decisions. Authenticated recipients have a private paginated inbox, recipient-scoped idempotent read actions, unread counts, and authorized owner-route targets.

Authenticated users may report only currently public observations. Parent-first locking and active-report uniqueness protect creation. Moderators with `engagement.manage_content_reports` resolve or dismiss reports; only a resolve decision may hide, and hiding additionally requires `observations.moderate_observation_visibility`. It immediately revokes public visibility while preserving workflow records. Report data remains private. Resolution uses `updated_at`, not an immutable dedicated timestamp.

Owner-confirmed final evidence: 513 default tests passed in 373.80 seconds and 7 opt-in PostgreSQL concurrency tests passed in 11.27 seconds (520 successful cases total). Browser smoke passed, including rejected Dismiss + Hide and successful Resolve + Hide. Previous dependency, system, and migration checks passed. This is not production or API-completion evidence.

## Approved architecture

EcoTrace is a modular Django monolith. Django Templates remain the primary frontend, with same-origin React islands for the public map and analytics components.

- Django applications live under `apps/`.
- `apps.core` provides the initial core application and retains the Django app label `core`.
- Settings use `config.settings.development`, `testing`, `development_postgres`, and `production` modules built on `base`.
- Default development uses local SQLite. An explicit PostgreSQL/Redis Docker profile and Linux Celery worker exist; Google OAuth is optional and disabled by default. Production Neon, private Cloudflare R2, and Upstash contracts are implemented and provider-smoke verified; no deployment is configured.
- Heroku is the target hosting provider. See `docs/DEPLOYMENT.md` for owner-side prerequisites and the still-required deployment rehearsal.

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

`psycopg[binary]==3.3.9` is the approved PostgreSQL driver input. Recompile locks on the target platform before introducing the Docker worker: Windows and Linux select different binary wheels.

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

## Optional Google OAuth

`django-allauth[socialaccount]==65.23.0` provides an optional Google sign-in path without replacing EcoTrace username/password registration, login, POST-only logout, profiles, roles, or session authentication. It is disabled unless all three variables are deliberately configured in the selected runtime environment:

```text
GOOGLE_OAUTH_ENABLED=True
GOOGLE_OAUTH_CLIENT_ID=<Google OAuth web-client ID>
GOOGLE_OAUTH_CLIENT_SECRET=<Google OAuth web-client secret>
```

When enabled, incomplete credentials cause a startup configuration error without revealing their values. Use one settings-backed provider configuration; do not create a duplicate allauth `SocialApp` database record. In Google Cloud, create a Web application OAuth client, configure only `openid`, `email`, and `profile`, and add this exact local authorized redirect URI:

```text
http://127.0.0.1:8000/accounts/google/login/callback/
```

Do not commit downloaded Google credential JSON files or real client credentials. Store downloaded credential files outside the repository or in ignored `.local/`. The default testing profile ignores real OAuth environment variables. The dedicated `config.settings.testing_google_oauth` profile supplies dummy credentials only.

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

## Optional PostgreSQL and Redis integration foundation

SQLite remains the default development and pytest workflow. PostgreSQL is an explicit opt-in integration profile; it neither reads `DATABASE_URL` nor permits a non-loopback database host.

```powershell
Copy-Item compose.dev.env.example .local/compose.dev.env
# Edit only .local/compose.dev.env with local development values.
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml config --quiet
docker compose --env-file .local/compose.dev.env -f compose.dev.yaml up -d postgres redis
```

`compose.dev.yaml` defines only loopback-bound PostgreSQL (`127.0.0.1:5433`) and Redis (`127.0.0.1:6380`) services, their named volumes, and the `ecotrace_dev` network. `config.settings.development_postgres` reads local infrastructure first from `.local/compose.dev.env`, then optional application configuration from root `.env`; it never uses `DATABASE_URL`, and accepts only loopback PostgreSQL and Redis hosts. It uses the dedicated `ecotrace_dev` database and stores private objects beneath ignored `media/private-postgres/`, separate from SQLite development media.

Do not migrate this database until the owner has reviewed the target. After explicit approval, inspect first and then run:

```powershell
.\.venv\Scripts\python.exe manage.py showmigrations --plan --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py bootstrap_roles --settings=config.settings.development_postgres
.\.venv\Scripts\python.exe manage.py bootstrap_categories --settings=config.settings.development_postgres
```

The Linux Celery worker uses `postgres:5432` and `redis:6379` on `ecotrace_dev`, while the Windows Django process uses the loopback values above. Both map the same underlying `media/private-postgres` directory at their respective private-media roots; this non-root shared-storage contract is owner-verified locally.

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
- Only a Draft observation owner can upload or delete; all image states consume one of five slots. Uploads create `PENDING` metadata records with server-generated canonical keys and publish identifier-only processing after commit in the PostgreSQL profile. Original evidence remains private and may contain EXIF; generated derivatives apply orientation handling and omit copied metadata.
- Owners can download their own originals as attachment responses only. Downloads have approved server-controlled MIME types, safe generated filenames, `Cache-Control: private, no-store`, and `X-Content-Type-Options: nosniff`.
- Development uses a private local `private_media` storage alias beneath local media. Testing replaces it per test. Production fails closed until explicit private R2 configuration is present; the owner verified a bounded live R2 smoke without enabling public bucket access.
- Image deletion removes metadata and schedules every non-empty original/derivative key in `StorageCleanupTask` in the same database transaction. Processing leases use attempt-specific, durable `RESERVED` cleanup records; an expired reservation receives a five-minute recovery grace period before it can become ordinary cleanup work. The bounded `ecotrace.media.cleanup` task reuses the existing processor, which retries storage failures with 60-second exponential backoff capped at one hour, up to five automatic attempts; terminal `FAILED` and `BLOCKED` tasks are retained.
- `reconcile_private_media --limit 100` is read-only and bounded. An unreferenced object is not automatically safe to delete because it may belong to an in-progress or uncertain transaction.

Do not run destructive cleanup against existing local evidence without a separate owner safety review. `media_assets.0002` has been applied to the existing SQLite database after an owner-created backup.

## Day 10 API v1

DRF 3.18.3 is installed alongside Django 6.1.3. The API uses JSON rendering, session authentication, Django's existing CSRF middleware, authenticated-by-default permissions, and a fixed page size of 25. No token/JWT authentication or CORS relaxation is configured. Every public read endpoint explicitly declares `AllowAny`; other endpoints retain the global authenticated default.

| Route | Access | Contract |
|---|---|---|
| `GET /api/v1/` | Authenticated | `{"name": "EcoTrace API", "version": "v1"}`. |
| `GET /api/v1/observations/` | Public | Paginated verified, non-hidden observations; optional `?category=<slug>`; ordered `-observed_at`, `-pk`. |
| `GET /api/v1/observations/<id>/` | Public | One eligible public observation, otherwise `404`. |
| `GET /api/v1/map/observations/` | Public | GeoJSON `FeatureCollection`; optional `?category=<slug>`; maximum 500 features with truncation metadata. |
| `GET /api/v1/statistics/` | Public | `total_observations`, name-ordered `by_category`, and 12 oldest-to-current zero-filled `by_month` buckets. |
| `GET /api/v1/me/statistics/` | Authenticated | Current user's total, fixed-order `by_status`, private collection count, and unread notification count. |

The observation serializer is an explicit allowlist: ID, title, description, category name, tags, observation time, region label, latitude, longitude, and `location_protected`. It never exposes owner identity, workflow state, private media/storage data, review rationale, or audit records. HTML and JSON use the same public-presentation privacy rule: a sensitive category or an explicit sensitive-location override conceals coordinates and region labels. Such observations remain eligible for non-geographic public list/detail/statistics output, but are excluded from GeoJSON.

The map query uses the shared public-mappable selector, deterministic `-observed_at`, `-pk` ordering, and a SQL-level limit of 501 eligible rows: one extra row determines `metadata.truncated` while the response emits no more than 500 features. `/api/v1/me/statistics/` has no user-ID parameter, is derived only from the authenticated request user, and sends private/no-store cache controls. Statistics use database aggregation; public monthly buckets and private status buckets include predictable zero counts.

Owner-confirmed focused Day 10 evidence is: foundation 6, public observation 12, GeoJSON map 13, statistics 12, and integration 5 passing cases: **48 additions exactly**. The owner-confirmed final default regression is **561 passed in 378.49 seconds**; this reconciles the Day 09 baseline of 513 plus 48 Day 10 additions. The separate PostgreSQL concurrency run passed **7 cases in 11.07 seconds**. `pip check`, Django development/testing/development-PostgreSQL checks, migration dry-run, and Git whitespace check passed; browser smoke confirmed public `200`, anonymous protected `403`, authenticated root/personal-statistics `200`, GeoJSON empty metadata, and private/no-store personal statistics. Day 11 adds the accepted React, Leaflet, and chart UI described below; CI and cloud deployment remain pending.

## Planned functionality

Future owner-approved work includes cloud storage, production scheduling, deployment, reactions, and unimplemented exam requirements. Each feature remains planned until actual implementation evidence exists.

## Optional intelligence review

Intelligence analysis is advisory-only and disabled by default. Assigned Experts
can request and review a durable, privacy-screened analysis; only identifier and
decision values cross the Celery boundary, and AI never changes Observation
status or data. OpenRouter requires explicit environment configuration and an
owner-controlled smoke command; normal application startup and tests make no
live provider request.

## Day 11 frontend islands

Django remains the application, authentication, and routing authority. React is used only for same-origin islands: the public map at `/map/`, public analytics at `/statistics/`, and private current-user analytics at `/accounts/dashboard/`. Every island has useful server-rendered fallback content when JavaScript or a frontend build is unavailable.

The frontend source is `frontend/`, using React 19.3.1, React DOM 19.3.1, TypeScript 5.9.3, Vite 7.3.8, `@vitejs/plugin-react` 5.2.0, Leaflet 1.9.4 with `@types/leaflet` 1.9.23, Chart.js 4.6.3, and react-chartjs-2 6.0.0. Exact resolved versions are locked in `frontend/package-lock.json`. Use Windows-compatible commands:

```powershell
Set-Location frontend
cmd.exe /d /c npm.cmd ci --cache .npm-cache
cmd.exe /d /c npm.cmd run typecheck
cmd.exe /d /c npm.cmd run build --cache .npm-cache
Set-Location ..
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
```

The Vite build must finish before `collectstatic`: it writes the manifest, hashed JavaScript/CSS chunks, and Leaflet image assets into ignored `static/frontend/`. Django resolves the manifest without hardcoded hashes and also falls back to collected staticfiles. Route-specific dynamic imports mean the home page loads no frontend JavaScript; map and analytics chunks load only on pages with their corresponding island. The prior single entry was 574.05 KB minified / 182.63 KB gzip. The current main loader is 223.71 KB / 69.89 KB gzip; the map chunk is 152.60 KB / 44.64 KB gzip; the shared analytics chunk is 188.96 KB / 65.70 KB gzip; public and personal analytics entry chunks are 3.15 KB and 2.64 KB. The smaller main entry is not the total size for every route.

The typed native-fetch client uses relative same-origin URLs, session credentials, runtime contract validation, typed HTTP/network/response errors, and `AbortSignal` cancellation. Public islands consume only public API contracts. Personal statistics have no user-ID parameter and retain `cache: 'no-store'`. Public map features come only from the privacy-filtered GeoJSON endpoint: sensitive or non-public locations are never reconstructed. Popups use DOM nodes rather than injected HTML and accept only same-origin public-observation detail paths.

The map shows loading, empty, API-error, truncation, and background-tile failure states. API failure has an explicit data-request retry; a tile failure does not remove returned markers or links and has a separate controlled background retry. OpenStreetMap availability remains external. Charts include accessible text summaries, accurate zero-data states, and responsive layouts. The local `static/images/favicon.svg` is served through Django staticfiles. Day 15 adds the production-staticfiles contract, owner-verified R2 and Upstash connectivity probes, and offline backup primitives; provider build/static serving, actual worker processing, deployment, backup execution/restore, and OAuth remain pending.

The Day 11 technical quality gate passed with **573 default tests in 499.95 seconds** (12 net additions over the 561-test Day 10 baseline) and **7 opt-in local PostgreSQL concurrency tests in 11.94 seconds**, for **580 successful cases across the two separate suites** and zero failures. The obsolete dashboard context assertion was corrected to verify the accepted current-user statistics architecture and owner isolation; it did not identify a business-logic defect. PostgreSQL concurrency tests require `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` and use only the established loopback `development_postgres` test infrastructure; the variable was removed before the default regression.

## Day 12 authentication, OAuth, and frontend hardening

Google OAuth is available only when explicitly enabled. The login page renders its POST and CSRF-protected “Continue with Google” action only in that state. The Google provider exposes only its login/callback/cancellation routes; allauth account-management and social-connection routes are not included. OAuth uses provider state validation and PKCE, requests only `openid`, `email`, and `profile`, does not request offline access, and does not persist provider tokens.

EcoTrace admits a new Google identity only when it supplies a valid, verified email. It normalizes that email, generates a unique username, and grants no staff, superuser, Expert, or Moderator privilege. A collision with an existing local email is rejected rather than linked or authenticated. Automatic email authentication and email-based auto-connect remain disabled. An authenticated session attempting social completion is rejected, preventing silent account connection or session switching. Returning linked identities remain subject to normal account-activation checks.

Django-controlled `django.server` access logging suppresses the complete query string for the Google callback while retaining its method, route, and status. This does not configure reverse-proxy, hosting-platform, or production HTTP-server access logs; deployment must independently redact callback query strings at each of those layers.

`python -m piptools compile` generated the accepted runtime and development locks after adding allauth; no unrelated dependency upgrades were introduced. Any image built from `Dockerfile.worker` must be rebuilt after this runtime lock changes. Local SQLite and PostgreSQL allauth migrations were owner-applied; no project migration was added by Day 12.

The Day 12 focused evidence is owner-confirmed: allauth foundation 14, standard OAuth/authentication 23, enabled OAuth 8, settings regression 8, authentication security 28, enabled security 10, and Vite/map/statistics 12 passing cases; the enabled-only module explicitly skips 4 cases in default settings and executes 4 cases in the dummy-enabled profile, with the combined enabled OAuth/adapter suite passing 10. These focused runs overlap and must not be aggregated.

The final Day 12 quality gate is owner-confirmed: the default regression passed **591 cases with 4 intentional skips in 395.88 seconds**, the dedicated Google-enabled regression passed **10 cases in 2.34 seconds**, and the opt-in PostgreSQL concurrency suite passed **7 cases in 12.19 seconds**, with zero failures. This is 18 additional default passing cases over Day 11. The three executions total 608 successful runs, including six overlapping adapter cases, or 602 distinct passing cases based on the verified suite inventory. `pip check` passed; all four Django settings checks reported zero issues; migration dry-run found no changes; the PostgreSQL opt-in variable was removed after execution; and Git whitespace checking reported only LF/CRLF warnings.

Day 12 resolved AUD-D11-06 through AUD-D11-10: the public-statistics H1 persists in every client state; request and response parsing preserve `AbortError`; API values receive finite/range/non-negative-integer validation; malformed map detail URLs are safely rejected; and malformed Vite manifests degrade to server-rendered fallback. AUD-D11-11 production staticfiles compatibility, Playwright, cloud storage/backups, production deployment, and production OAuth verification remain pending.

## Day 13 frontend tests and CI candidate

Vitest 5.1.2 runs in jsdom 31.1.0 with React Testing Library 16.3.3, jest-dom 8.0.0, and user-event 14.6.15. These are development-only dependencies locked in `frontend/package-lock.json`; `frontend/src/test/` and `*.test.ts(x)` modules are discovered only by `frontend/vitest.config.ts` and are not production entry points. Run `npm.cmd run test` for a single deterministic run or `npm.cmd run test:watch` during development.

The five-file suite covers one test-infrastructure smoke test, 32 API-client cases, and 18 component cases. It uses mocked `fetch`, Chart.js, Leaflet, and API-client boundaries only; it does not require Django, a database, Redis, OAuth, OSM, or another external network service. API coverage includes validation, same-origin/no-store options, errors, cancellation, and pagination URL safety. Component coverage includes loading, empty, success, retry, unmount cancellation, and map cleanup states. The map keeps API-request retry independent from tile-background retry, retains safe popup DOM/link handling, and preserves truncation feedback.

Vite manifest loading rejects traversal, encoded separators, backslashes, absolute/external paths, and malformed entries before falling back to server-rendered content. Synthetic OAuth settings-import tests restore environment/module import state, so dummy configuration does not depend on execution order or local OAuth configuration. Django's application-controlled `django.server` callback access log strips the callback query string; reverse proxies, hosting platforms, and production HTTP servers remain outside that guarantee and need deployment-specific redaction.

The CI workflow at `.github/workflows/ci.yml` runs on `main` pushes, PRs targeting `main`, and manual dispatch with `contents: read`, cancellation of superseded runs, lockfile-aware pip/npm caching, and separate backend, frontend, and PostgreSQL-concurrency jobs. It uses testing settings for the default suite, dummy-enabled OAuth settings for its separate suite, and a synthetic loopback PostgreSQL service for the opt-in concurrency modules. It has no deployment job, production credentials, or external service dependency.

Owner-confirmed Day 13 local evidence is: 597 default pytest passes with 4 expected skips (400.51 seconds), 10 dummy-enabled Google OAuth passes (2.35 seconds), 7 PostgreSQL concurrency passes (12.88 seconds), and 51 Vitest passes across five files; `npm ci`, TypeScript typecheck, and the production Vite build passed. Browser checks passed for map API failure/retry and map-background failure/recovery, and an actual Django `runserver` callback check verified OAuth-query redaction. The first remote run, [GitHub Actions run 48974594550](https://github.com/PlamenPlamenovStanchev/EcoTrace/actions/runs/48974594550), succeeded for baseline commit `2722273e315b4aa0a70028875894e1b23dce5e83` in 2 minutes 29 seconds: backend 2:26, frontend 0:15, and PostgreSQL concurrency 0:37; remote Vitest reported 51 passes across five files. These executions overlap and must not be combined into a unique-test total. Day 14 T01 subsequently migrated the action pins and owner-verified the same three jobs without Node-20 warnings; only the new fourth E2E job remains remotely unverified.

## Day 14 isolated Chromium E2E

The locked development dependency is `@playwright/test` **1.66.0**. Playwright is Chromium-only and discovers 20 browser scenarios across four files in `frontend/e2e/`: smoke/navigation, registration/login/logout, owner draft create/edit/delete plus foreign-owner denial, and public-map/public-statistics/personal-analytics journeys. The map coverage uses the real local API and built React assets; it proves privacy filtering of sensitive locations, accessible marker detail links, account-scoped analytics, and separate recovery from deliberately simulated API and tile-background failures. Tile requests are intercepted so tests never depend on external OSM availability.

The E2E process uses `config.settings.e2e`, a fresh file-backed SQLite database and media/static paths beneath the ignored project-owned `.e2e/` runtime, synthetic fixture users/data, disabled Google OAuth, in-memory task/cache configuration, and a new loopback-only Django server at `127.0.0.1:8014`. It does not use a developer database, cloud services, real credentials, or a running development server. The cross-platform bootstrap builds current frontend assets, reports failed subprocess stages, resolves the fixture repository root from the script location, uses Windows `cmd.exe`/`npm.cmd` handling, and uses the project virtual environment or CI `python3` on Linux.

Owner-verified Day 14 evidence is 4/4 smoke, then 12/12 authentication/CRUD, then 20/20 complete Chromium scenarios in both headless and headed modes; the final headless run took 42.1 seconds and headed run about 1.1 minutes. The existing Vitest suite remains 51 passing cases across five files; typecheck and the current production frontend build passed. These are separate executions and are not a combined unique-test count. Run from `frontend/`:

```powershell
npm.cmd run test:e2e
npm.cmd run test:e2e:headed
```

On Linux/CI use `npm run test:e2e`; CI installs only Chromium using the locked local CLI. Day 14's fourth GitHub Actions job passed its remote Linux execution with 20/20 Playwright tests in 1m 2s, and the owner verified the seven-case Node runtime-safety suite. The workflow retains Playwright reports and diagnostics only after failure, for three days; it never uploads the E2E database, media, environment files, or repository contents.

## Production deployment foundation

Day 15 adds a repository-only Heroku deployment contract: `Procfile` declares Gunicorn web, Celery worker, and release-migration process types; the web process binds the platform `PORT` and explicitly selects `config.settings.production`. The root `heroku-postbuild` script performs `npm ci` and the Vite production build from `frontend/`; configure the Node buildpack before Python so Vite output exists before Python buildpack `collectstatic` runs. WhiteNoise serves collected static files, while Vite's own hashed `frontend/` asset graph is preserved to avoid stale manifest references or double hashing. Ordinary Django static assets, including the favicon and stylesheet, remain manifest-hashed. Dependency locks and `pip check` are owner-verified; provider build/static serving remains unverified.

Production settings fail closed for secret, explicit hosts, HTTPS CSRF origins, and PostgreSQL. They enforce secure cookies, HTTPS redirect, a one-year HSTS policy without preload, and trust `X-Forwarded-Proto` only at a proxy that strips client-supplied values and sets it itself. The Celery `worker` Procfile entry is declarative only: do not scale it until ET-D15-T04 supplies and verifies the production Redis/broker contract. No deployed-service, migration, static-serving, broker, or OAuth callback verification is claimed.

Day 15 T03 adds a private S3-compatible Cloudflare R2 backend beneath the existing validated `private_media` facade. It supports only per-object create/read/head/delete operations; it never publishes media URLs, signs browser URLs, or inventories a bucket. Production enables it only when `R2_ENABLED=True` and complete HTTPS endpoint, bucket, bucket-scoped access-key/secret, and `R2_REGION=auto` configuration are supplied; otherwise media stays fail-closed. The owner verified the bounded synthetic-object create/existence/read-byte-equality/delete/absence smoke test. Bucket policy, credential rotation, and broader deployment verification remain owner duties.

The existing production OAuth contract remains optional and fail-closed: enable it only with both Google credentials and register exactly `https://<deployed-host>/accounts/google/login/callback/` in Google Cloud Console. The callback is HTTPS-only, allauth state/PKCE and the existing admission adapter remain authoritative, and Django redacts callback queries only in application-controlled `django.server` logs. Heroku router/platform logging is outside that protection and must be verified before enabling OAuth.

Day 15 T04-R01 selects Upstash Redis as the production Celery broker while Heroku continues to host web and worker dynos. Enable dispatch only with `CELERY_PROCESSING_DISPATCH_ENABLED=True` and an authenticated, query-free `CELERY_BROKER_URL` of the form `rediss://:<token>@<endpoint>.upstash.io:<port>/0`. Settings separately force certificate validation and hostname checks; they reject `redis://`, localhost, non-Upstash endpoints, missing credentials, alternate Redis DBs, and all URL query overrides. Disabled dispatch uses no broker, no eager mode, and no result backend; do not scale the worker until enabled configuration has passed the owner probe.

The Procfile worker keeps `--concurrency=1` and `--queues=ecotrace`. Broker pooling is one connection, prefetch is one, task events and remote control are disabled to limit idle command traffic; task routing, JSON-only serialization, visibility timeout, retries, time limits, and idempotency remain unchanged. Upstash documents that Celery polls while idle; Free currently permits 500K monthly commands, 250 MB, and 10 GB bandwidth, so monitor usage and do not assume continuous worker polling fits the assessment quota. On shutdown, let Heroku send its normal termination signal and allow Celery to finish/restore work according to existing task acknowledgement and retry behavior. Revoke the Upstash token and delete the database after assessment if no longer needed.
