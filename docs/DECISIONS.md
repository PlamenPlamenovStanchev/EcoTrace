# EcoTrace Architecture Decisions

| ADR | Decision | Status | Rationale |
|---|---|---|---|
| ADR-001 | Modular Django monolith with eight apps | Accepted plan | Meets scope while keeping web/API on one origin |
| ADR-002 | Django templates primary; React islands P1 | Accepted plan | Limits frontend complexity and preserves accessible server-rendered pages |
| ADR-003 | Root `core` moves to `apps/core` before migrations | Implemented | Completed before initial domain migrations; `core` remains model-free |
| ADR-004 | Split settings modules | Implemented | Development, testing, and production settings have separate responsibilities |
| ADR-005 | pip-tools locks and npm package-lock | Accepted plan | Reproducible while remaining simple for PyCharm, CI and Heroku |
| ADR-006 | Native Windows Django; Docker PostgreSQL/Redis/Linux Celery worker | Accepted plan | Avoids unsupported native Windows Celery execution |
| ADR-007 | Local storage by default; Neon/R2 only in production | Accepted plan | Local startup does not require cloud credentials |
| ADR-008 | Heroku preferred; Render alternative | Accepted plan | Final provider compatibility/cost verification remains required |
| ADR-009 | Executable CI only after real checks exist | Implemented; first three revised jobs remotely verified | Backend, frontend, and PostgreSQL-concurrency checks remain isolated; the fourth Chromium E2E job awaits its first owner-controlled remote run |
| ADR-010 | OpenRouter integration remains P2 and isolated | Accepted plan | Cannot affect verification workflow and requires separate authorization |
| ADR-011 | Owner-maintained internal engineering workflow | Accepted | Task mode governs implementation, review, or documentation work; official assessment rules and recorded clarification remain authoritative, and generated artifacts require human verification and owner acceptance. Internal instructions are intentionally excluded from public documentation. |
| ADR-012 | Private media uses Django's named storage alias, not public media URLs | Owner-verified Day 05 | `private_media` works with local private filesystem storage in development/test and fails safely in production until an approved R2-compatible backend exists. Function-scoped pytest roots prevent test-order contamination. |
| ADR-016 | Release assignment on NEEDS_INFO resubmission | Owner-verified Day 07 | Owner edits retain the current expert assignment and immutable audit records; a successful transactional resubmission clears only `assigned_expert` so the existing unassigned claim policy controls the next review. Prior expert attribution remains in `VerificationReview` and `ObservationStatusHistory`. |
| ADR-013 | Upload records use server-generated canonical keys and Pillow validation | Owner-verified Day 05 | Actual JPEG/PNG/WebP decoding, static-image limits, server-derived MIME/size, and private originals prevent filename/MIME spoofing and avoid `ImageField` path coupling. Canonical fixtures cover normal cascade paths. |
| ADR-014 | Metadata deletion schedules durable outbox cleanup before physical deletion | Owner-verified Day 05 | `StorageCleanupTask` is persisted atomically with image/cascade metadata deletion. Explicit post-commit processing is idempotent and retryable; reconciliation is report-only. The cleanup guard has no pytest-specific production bypass. |
| ADR-015 | Cleanup uses durable outbox ownership, not a second worker implementation | Owner-verified local behavior | The bounded Celery adapter delegates to the existing cleanup/recovery services; row claims, reference checks, retry limits, and retired-key protection remain authoritative. No Beat scheduler exists. |
| ADR-016 | Local PostgreSQL/Redis run in Compose; Django remains native Windows | Owner-verified local behavior | `postgres:17.12-bookworm` and `redis:7.4.12-bookworm` use named volumes, loopback-only published ports, and a dedicated bridge network. SQLite remains default. |
| ADR-017 | PostgreSQL profile is explicit and local-only | Owner-verified local behavior | `development_postgres` reads `.local/compose.dev.env`, rejects non-loopback hosts, does not consume `DATABASE_URL`, and isolates private media at `media/private-postgres/`. |
| ADR-018 | Celery uses Redis with explicit environment profiles | Owner-verified local behavior | Default development/testing use in-memory transport; PostgreSQL integration uses loopback Redis; Linux worker accepts only Compose `postgres`/`redis` hosts. JSON-only serialization, UTC, short time limits, and a dedicated `ecotrace` queue are required. |
| ADR-019 | Processing is fenced by token, lease, and attempt-specific reservations | Implemented; local PostgreSQL concurrency verified | A claim creates two `RESERVED` records before derivative writes. READY publication requires the live matching token/lease and consumes only that attempt's reservations. |
| ADR-020 | Reservation recovery is conservative and reconciliation remains required | Implemented; local behavior verified | Recovery waits five minutes past expiry, never deletes directly, and protects current references. Late obsolete-worker writes remain a reconciliation concern, not an exactly-once guarantee. |
| ADR-021 | Expert evidence is current-assignment private media, not a template-only grant | Owner-verified Day 08 | Each detail/original/derivative request requires authentication, review permissions, current non-owner assignment, `UNDER_REVIEW`, and non-hidden state. READY derivatives are previews; originals use explicit private retrieval. |
| ADR-022 | Completed observations archive without deletion | Owner-verified Day 08 | Owner or explicit visibility moderator may transition only `VERIFIED`/`REJECTED` to `ARCHIVED` under an observation lock, preserving evidence and audit records while adding one history row. |
| ADR-023 | Collections remain private and membership follows current visibility | Owner-verified Day 08 | Server ownership and explicit form fields prevent owner forgery. Transactional membership accepts only owned or current-public observations; inaccessible former members are not displayed. |
| ADR-024 | Comments use author-only mutations and current-public creation/edit gates | Owner-verified Day 08 | Body-only forms, parent-first locks, moderated-comment exclusion, autoescaping, and safe author deletion after parent visibility changes keep comments separate from observation authority and moderation state. |
| ADR-025 | Verification notifications are post-commit, recipient-deduplicated, and best-effort | Owner-verified Day 09 | Persisted review identity supplies recipient-scoped deduplication; callback failure cannot reverse a committed decision and no outbox is claimed. |
| ADR-026 | Content reports use parent-first locking and existing moderator permissions | Owner-verified Day 09 | Reporting rechecks public visibility under lock; resolving/dismissing requires report permission, and hiding requires both a resolve decision and the explicit visibility permission. |

## ADR-027 — Versioned DRF adapter and public privacy boundary

**Decision:** Introduce DRF only as a thin, model-free `apps.api` adapter under `/api/v1/`. Keep session authentication, JSON-only rendering, authenticated global defaults, fixed pagination, and explicit view-level `AllowAny` exceptions for public reads. Do not add JWT, token authentication, CORS changes, domain models, or API migrations.

**Rationale:** Existing Django session/CSRF controls and domain selectors already establish the security boundary. API views must adapt, rather than recreate, visibility or workflow rules.

**Consequences:** Public list/detail/statistics use `public_observations()`. HTML/JSON use `public_presentation()` for location concealment. GeoJSON uses `public_mappable_observations()` so eligible sensitive observations remain in non-geographic aggregates but are excluded from geographic output. Map work is bounded in SQL at 501 eligible rows, returning at most 500 features and explicit truncation metadata. User-specific statistics are request-user-only and use private/no-store cache controls.

**Status:** Owner-confirmed final Day 10 verification: 561 default and 7 opt-in PostgreSQL concurrency cases passed. React/Leaflet/chart consumers, schema tooling, CORS policy changes, and API deployment remain undecided or planned.

## ADR-028 — Django staticfiles-backed React islands

**Decision:** Keep Django Templates as the primary UI and add only same-origin React islands for the public map, public analytics, and authenticated current-user analytics. Build Vite output into ignored `static/frontend/` before `collectstatic`; use a non-dot manifest, Django static resolution, and route-specific dynamic imports.

**Rationale:** Django retains routing, sessions, CSRF, authorization, and usable no-JavaScript fallbacks. A Vite manifest avoids hardcoded hashed names, while source-manifest and collected-manifest lookup supports development and production staticfiles storage. Dynamic imports avoid loading Leaflet or Chart.js on the home page or pages without islands.

**Consequences:** The Node lockfile and `npm.cmd ci/typecheck/build` commands are part of the reproducible Windows workflow. The frontend build must precede `collectstatic`. Public islands use only public API contracts; private analytics remains request-user scoped and `no-store`. Leaflet popups use DOM APIs, and the map accepts only validated same-origin public-detail links. OSM attribution is required; tile availability remains external, with controlled manual recovery rather than automatic retries or provider bypasses. Browser/runtime verification remains an owner obligation.

**Status:** Owner-verified Day 11 quality gate: 573 default tests passed in 499.95 seconds and 7 opt-in local PostgreSQL concurrency tests passed in 11.94 seconds (580 successful cases across separate suites, zero failures). The PostgreSQL suite requires `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` with the established loopback `development_postgres` test infrastructure; it is not part of default collection. At that gate, frontend automation, Playwright, CI/CD, and deployment were pending; Day 13 later adds frontend automation and a CI candidate, while remote CI and deployment remain pending.

## ADR-029 — Optional provider-only Google OAuth boundary

**Decision:** Add `django-allauth[socialaccount]==65.23.0` as a runtime dependency while retaining EcoTrace's custom user model and Django username/password routes. Enable Google only through complete environment configuration. Register a single settings-backed provider app, include only Google provider URLs, and use a social adapter that rejects unverified/missing emails, local-email collisions, and authenticated-session social completion.

**Rationale:** Google sign-in is optional and must not weaken established ownership, validation, session, or privilege controls. A provider-only route surface prevents allauth's general account-management and connection routes from bypassing EcoTrace policy. Environment configuration supports local and production setup without committing credentials or duplicating them in the database.

**Consequences:** OAuth initiation is POST/CSRF protected; allauth state validation and PKCE remain enabled; scopes are limited to `openid`, `email`, and `profile`; offline access and token persistence are disabled. New users receive normalized email, generated unique username, and no elevated role. The default test profile is OAuth-disabled and explicitly skips four enabled-only route tests; `testing_google_oauth` uses dummy credentials and executes them. Any worker image must be rebuilt when the runtime lock changes. Production OAuth verification remains pending.

**Status:** Owner-confirmed focused and real-local-browser evidence is recorded for Day 12. The final quality gate passed with zero failures: 591 default passes and 4 intentional skips in 395.88 seconds, 10 dedicated Google-enabled passes in 2.34 seconds, and 7 opt-in PostgreSQL concurrency passes in 12.19 seconds. These are 608 successful executions with six overlapping adapter cases, or 602 distinct passing cases. `pip check`, four Django settings checks, and migration dry-run passed; the PostgreSQL opt-in was removed afterward. Production OAuth verification remains pending.

## ADR-030 — Day 13 test boundaries and CI candidate

**Decision:** Use the locked development-only Vitest 5.1.2/jsdom 31.1.0/React Testing Library 16.3.3/jest-dom 8.0.0/user-event 14.6.15 stack for deterministic client and component tests. Keep test setup and discovery outside production entries. Add the initial three-job GitHub Actions workflow only after meaningful suites exist.

**Consequences:** API tests mock native fetch and validate public behavior; component tests mock API, Leaflet, and Chart.js boundaries. The map has distinct manual retries for API data and OSM tile backgrounds. CI uses read-only permissions, immutable action revisions, lockfile-aware caches, testing/dummy-OAuth profiles, and synthetic loopback PostgreSQL. It does not deploy, use repository secrets, call external application services, or suppress failures. Remote CI evidence is required before acceptance.

**Status:** Owner-confirmed Day 13 local evidence is 597 default pytest passes with 4 expected skips (400.51 seconds), 10 dummy-enabled Google OAuth passes (2.35 seconds), 7 PostgreSQL concurrency passes (12.88 seconds), and 51 Vitest passes across five files; `npm ci`, typecheck, production build, browser API/background recovery checks, and actual `runserver` callback-query redaction passed. Baseline remote [run 48974594550](https://github.com/PlamenPlamenovStanchev/EcoTrace/actions/runs/48974594550) succeeded in 2:29 on `2722273e315b4aa0a70028875894e1b23dce5e83`; its three jobs completed backend 2:26, frontend 0:15, and PostgreSQL concurrency 0:37. T01 subsequently owner-verified those three revised Node-24 jobs without warnings. Do not combine overlapping backend/OAuth executions into a unique-test total. Production staticfiles/logging validation and cloud/R2/backups remain pending; the fourth E2E job is separately pending remote verification.

## ADR-031 — Isolated Chromium browser acceptance harness

**Decision:** Use locked `@playwright/test` 1.66.0 for Chromium-only, one-worker browser journeys against a fresh local Django E2E instance. Keep the settings profile, SQLite database, media/static paths, fixtures, server, test discovery, and diagnostics separate from normal development, Vitest, and production Vite output.

**Rationale:** Meaningful browser tests need real Django routes, sessions, templates, APIs, and built React assets, but must not touch developer data, real credentials, external providers, or a running local server. Chromium is sufficient for the initial acceptance suite; deterministic interception makes tile failures and API recovery reproducible without OSM access.

**Consequences:** The 20 scenarios cover navigation, authentication, draft CRUD/ownership, map privacy/detail links, public/personal analytics, and explicit API/tile recovery. Bootstrap stages use fixed Windows/Linux commands, filtered environments, repository-root fixture discovery, `config.settings.e2e`, synthetic data, and loopback `127.0.0.1:8014`. CI installs only the locked local Chromium CLI and retains report/test diagnostics after failures for three days. Owner-verified local runs are 20/20 headless (42.1 seconds) and 20/20 headed (about 1.1 minutes); remote Linux E2E remains pending.

**Status:** The bootstrap now validates the physical repository root, requires the direct `.e2e` child, uses `lstat` before cleanup, rejects files and observable symbolic links/Windows junctions, checks descendants without following links, then revalidates the newly created directory. Focused Node tests cover missing/ordinary directories, files, external runtime links, nested links, outside candidates, and external sentinels. Portable Node metadata cannot prove protection from every vendor-specific Windows reparse point or a concurrent hostile filesystem mutation; the checks therefore fail closed for object types Node can identify and do not claim universal filesystem-race protection.

## Secret remediation checklist

The generated hardcoded development secret has been removed. Development reads `SECRET_KEY` from the ignored `.env`; keep only placeholders in `.env.example` and never copy real values into source, docs, test fixtures, screenshots or CI logs.

Required production variables: `SECRET_KEY`, `DATABASE_URL`, `DATABASE_DIRECT_URL`, `ALLOWED_HOSTS`, `REDIS_URL`, `DJANGO_SETTINGS_MODULE`.

Local optional/default variables: `DEBUG`, local database host/port/name/user/password placeholders, local media path, local Redis URL.

Optional integration variables: R2 endpoint/bucket/access key/secret, Google OAuth client ID/secret, OpenRouter key and feature flag, backup encryption key. Production settings fail fast for required values; testing uses isolated explicit values and never reads real cloud credentials.
