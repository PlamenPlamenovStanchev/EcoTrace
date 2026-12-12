# EcoTrace CI Strategy

## Workflow authority

Owner-maintained internal engineering instructions govern operating modes, AI-assistance, verification, and owner acceptance; they are intentionally not public documentation. This CI strategy does not alter official assessment requirements or create an independent authorization rule. AI-assisted engineering workflow is separate from the optional OpenRouter product integration.

## Status

`.github/workflows/ci.yml` runs on pushes to `main`, pull requests targeting
`main`, and manual dispatch. It has independent backend, frontend, and
PostgreSQL-concurrency jobs with workflow-level cancellation for superseded
runs. The workflow has read-only repository permission and uses no repository
secrets, deployment credentials, production services, or `pull_request_target`.

## Triggers and safety

Use `push`, `pull_request`, and `workflow_dispatch`. CI uses locked dependencies and isolated services only. It receives no production secrets, accesses no production database/R2 bucket, issues no paid OpenRouter calls, and never deploys.

## Implemented workflow

| Job | Isolated checks |
|---|---|
| Backend | Python 3.13; cached locked requirements; `pip check`; Django check and migration-drift check under `config.settings.testing`; default pytest; then the dummy-enabled Google OAuth suite under `config.settings.testing_google_oauth` |
| Frontend | Node 24; lockfile-keyed npm cache; `npm ci`, typecheck, Vitest, and production build from `frontend/` |
| PostgreSQL concurrency | PostgreSQL 17.12 service with synthetic credentials; loopback-only `development_postgres` settings; the three opt-in concurrency modules with `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` |

The PostgreSQL job supplies no Redis service because the selected concurrency
modules do not dispatch broker work. Django creates only the disposable
`test_ecotrace_ci` test database, which the modules assert by name.

Remote execution remains pending until the owner commits and pushes the
workflow; local evidence is not GitHub Actions evidence.

## Deferred workflow additions

| Phase | Real checks introduced only when available |
|---|---|
| Existing baseline | Backend/default and dummy-enabled OAuth suites; frontend typecheck/Vitest/build; PostgreSQL concurrency are implemented in `ci.yml` |
| Backend extension | Redis service when a selected task actually dispatches broker work; Ruff; pytest/coverage; Bandit; pip-audit |
| Frontend extension | ESLint or other owner-approved checks beyond the implemented npm/typecheck/Vitest/build sequence |
| E2E | Playwright browser install; isolated app/services; critical journeys; upload reports/screenshots/traces only on failure |

CI must fail honestly for missing or broken checks. It must not use placeholder tests, production configuration, or automatic deployment. Actions are pinned to reviewed immutable revisions.

## CI evidence

Each phase records the exact lockfiles, runtime versions, commands, test counts and artifacts appropriate to the implemented feature. Migration drift uses a disposable CI database; media uses temporary storage; OAuth, AI and R2 use fakes/mocks only.
