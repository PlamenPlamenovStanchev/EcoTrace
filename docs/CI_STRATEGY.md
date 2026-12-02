# EcoTrace CI Strategy

## Workflow authority

Owner-maintained internal engineering instructions govern operating modes, AI-assistance, verification, and owner acceptance; they are intentionally not public documentation. This CI strategy does not alter official assessment requirements or create an independent authorization rule. AI-assisted engineering workflow is separate from the optional OpenRouter product integration.

## Status

No workflow file exists or is created by this task. The planned future location is `.github/workflows/ci.yml`.

## Triggers and safety

Use `push`, `pull_request`, and `workflow_dispatch`. CI uses locked dependencies and isolated services only. It receives no production secrets, accesses no production database/R2 bucket, issues no paid OpenRouter calls, and never deploys.

## Phased workflow

| Phase | Real checks introduced only when available |
|---|---|
| Domain foundation | Checkout; Python 3.13; install locked requirements; `pip check`; Django checks; migration-drift check; isolated pytest using `config.settings.testing` |
| Backend extension | PostgreSQL service; Redis service when task code needs it; Ruff; pytest/coverage; Bandit; pip-audit |
| Frontend | Supported Node; `npm ci`; ESLint; TypeScript; Vitest; Vite production build |
| E2E | Playwright browser install; isolated app/services; critical journeys; upload reports/screenshots/traces only on failure |

CI must fail honestly for missing or broken checks. It must not use placeholder tests, production configuration, or automatic deployment. Pin Actions by reviewed immutable revision before creating the workflow.

## CI evidence

Each phase records the exact lockfiles, runtime versions, commands, test counts and artifacts appropriate to the implemented feature. Migration drift uses a disposable CI database; media uses temporary storage; OAuth, AI and R2 use fakes/mocks only.
