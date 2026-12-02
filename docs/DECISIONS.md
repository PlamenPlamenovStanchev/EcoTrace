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
| ADR-009 | No executable CI workflow until real checks exist | Accepted plan | Avoids fake green CI and premature dependencies |
| ADR-010 | OpenRouter integration remains P2 and isolated | Accepted plan | Cannot affect verification workflow and requires separate authorization |
| ADR-011 | Owner-maintained internal engineering workflow | Accepted | Task mode governs implementation, review, or documentation work; official assessment rules and recorded clarification remain authoritative, and generated artifacts require human verification and owner acceptance. Internal instructions are intentionally excluded from public documentation. |

## Secret remediation checklist

The generated hardcoded development secret has been removed. Development reads `SECRET_KEY` from the ignored `.env`; keep only placeholders in `.env.example` and never copy real values into source, docs, test fixtures, screenshots or CI logs.

Required production variables: `SECRET_KEY`, `DATABASE_URL`, `DATABASE_DIRECT_URL`, `ALLOWED_HOSTS`, `REDIS_URL`, `DJANGO_SETTINGS_MODULE`.

Local optional/default variables: `DEBUG`, local database host/port/name/user/password placeholders, local media path, local Redis URL.

Optional integration variables: R2 endpoint/bucket/access key/secret, Google OAuth client ID/secret, OpenRouter key and feature flag, backup encryption key. Production settings fail fast for required values; testing uses isolated explicit values and never reads real cloud credentials.
