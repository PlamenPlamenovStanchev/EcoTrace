# EcoTrace CI Strategy

## Workflow authority

Owner-maintained internal engineering instructions govern operating modes, AI-assistance, verification, and owner acceptance; they are intentionally not public documentation. This CI strategy does not alter official assessment requirements or create an independent authorization rule. AI-assisted engineering workflow is separate from the optional OpenRouter product integration.

## Status

`.github/workflows/ci.yml` runs on pushes to `main`, pull requests targeting
`main`, and manual dispatch. It has independent backend, frontend,
PostgreSQL-concurrency, and end-to-end browser-test jobs with workflow-level
cancellation for superseded runs. The workflow has read-only repository
permission and uses no repository secrets, deployment credentials, production
services, or `pull_request_target`.

## Triggers and safety

Use `push`, `pull_request`, and `workflow_dispatch`. CI uses locked dependencies and isolated services only. It receives no production secrets, accesses no production database/R2 bucket, issues no paid OpenRouter calls, and never deploys.

## Implemented workflow

| Job | Isolated checks |
|---|---|
| Backend | Python 3.13; cached locked requirements; `pip check`; Django check and migration-drift check under `config.settings.testing`; default pytest; then the dummy-enabled Google OAuth suite under `config.settings.testing_google_oauth` |
| Frontend | Node 24; lockfile-keyed npm cache; `npm ci`, typecheck, Vitest, and production build from `frontend/` |
| PostgreSQL concurrency | PostgreSQL 17.12 service with synthetic credentials; loopback-only `development_postgres` settings; the three opt-in concurrency modules with `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` |
| End-to-end browser tests | Python 3.13 and Node 24 with lockfile-aware caches; locked dependencies; `node --test e2e/e2e-runtime-safety.test.mjs`; local locked Playwright Chromium plus Linux dependencies; `npm run test:e2e` from `frontend/` against its fresh loopback-only Django E2E server |

The PostgreSQL job supplies no Redis service because the selected concurrency
modules do not dispatch broker work. Django creates only the disposable
`test_ecotrace_ci` test database, which the modules assert by name.

The E2E bootstrap builds the current frontend assets, creates its configured
project-owned `.e2e` SQLite/media runtime, migrates and seeds
synthetic fixtures, and starts a fresh `127.0.0.1:8014` Django server. It
retains the Playwright HTML report and test diagnostics only after a failure,
for three days; it never uploads the E2E database, media, environment files,
or repository contents.

Previously accepted evidence includes the Day 13 baseline [run 48974594550](https://github.com/PlamenPlamenovStanchev/EcoTrace/actions/runs/48974594550), which succeeded on `2722273e315b4aa0a70028875894e1b23dce5e83`: overall 2:29, backend 2:26, frontend 0:15, and PostgreSQL concurrency 0:37; remote Vitest reported 51 passes across five files. Day 14 owner-confirmed remote Linux evidence then passed all four jobs: backend 2m 15s, frontend 15s, PostgreSQL concurrency 42s, and E2E browser 1m 2s. It includes Playwright 20/20 and the accepted 51-case Vitest result, but does not make them a combined test count. Owner-verified Windows runtime safety was 7 passes with zero skips; independent Linux safety was 6 passes with one expected Windows-specific skip. The revised workflow's added runtime-safety CI step is a candidate only until the owner publishes it and verifies its remote execution.

## Deferred workflow additions

| Phase | Real checks introduced only when available |
|---|---|
| Existing baseline | Backend/default and dummy-enabled OAuth suites; frontend typecheck/Vitest/build; PostgreSQL concurrency are implemented in `ci.yml` |
| Backend extension | Redis service when a selected task actually dispatches broker work; Ruff; pytest/coverage; Bandit; pip-audit |
| Frontend extension | ESLint or other owner-approved checks beyond the implemented npm/typecheck/Vitest/build sequence |
| E2E | Implemented Chromium-only isolated app and critical-journey suite; failure-only Playwright report, screenshot, and trace diagnostics retained for three days |

CI must fail honestly for missing or broken checks. It must not use placeholder tests, production configuration, or automatic deployment. Actions are pinned to reviewed immutable revisions.

## CI evidence

Each phase records the exact lockfiles, runtime versions, commands, test counts and artifacts appropriate to the implemented feature. Migration drift uses a disposable CI database; media uses temporary storage; OAuth, AI and R2 use fakes/mocks only. Accepted Day 13 local evidence is 597 default pytest passes with 4 expected skips (400.51 seconds), 10 dummy-enabled Google OAuth passes (2.35 seconds), 7 PostgreSQL concurrency passes (12.88 seconds), and 51 Vitest passes across five files; `npm ci`, TypeScript typecheck, production Vite build, both real-browser map recovery checks, and actual `runserver` OAuth callback-query redaction passed. These overlapping executions must not be represented as one unique-test count.
