# EcoTrace Requirements Traceability Matrix

## Status legend

`PLANNED` means the requirement is described in the Blueprint but has no implementation evidence in the repository. `P0` is an exam requirement, `P1` is a professional engineering enhancement, and `P2` is conditional/optional. The official Django Advanced Retake Exam requirements take precedence over the Blueprint.

## Current baseline

At ET-D01-T05, the repository contains the owner-authored Day 01 bootstrap: `apps.core`, split settings, local environment loading, dependency manifests/locks, a Python runtime declaration, root static/template/media directories, and planning documentation. No domain models, Custom User, migrations, application pages, API, tests, CI workflow, worker, cloud service, or deployment is implemented. These are workspace/bootstrap facts, not evidence for product requirements; every product requirement below remains `PLANNED`.

## Official assessment categories

| ID | Assessment category | Official requirement | Max points | Mandatory minimum | Planned EcoTrace implementation | Expected evidence location | Verification method | Priority | Status |
|---|---|---|---:|---|---|---|---|---|---|
| EX-01 | Originality and concept | Original, relevant, creative project concept | 10 | Cohesive independently developed concept | Citizen environmental-monitoring and biodiversity platform | `README.md`, `docs/ARCHITECTURE.md`, deployed site | Review concept, provenance, and user flows | P0 | PLANNED |
| EX-02 | Database design and relationships | Sound models, fields, constraints, methods, Meta, query use, M2M and FK relations | 5 | At least 5 models; at least 2 many-to-one and 2 many-to-many relations | 11 proposed domain models; `Observation.tags` and `Collection.observations` are explicit M2M; multiple FKs | domain `models.py`, migrations, tests | Count models/relations; inspect migrations and constraints | P0 | PLANNED |
| EX-03 | User model, groups, permissions, authentication | Extend built-in User; registration/login/logout; at least 2 admin groups with distinct permissions | 5 | Custom/extended User; 2 groups | `accounts.User(AbstractUser)`; Observer, Expert, Moderator roles; Django sessions | `accounts/`, group setup/migration or management evidence, auth tests | Inspect `AUTH_USER_MODEL`, group permissions and auth flows | P0 | PLANNED |
| EX-04 | Forms, validation, media | Validated forms, user-friendly errors, model/form validation, labels/help/placeholders, media | 5 | At least 9 forms; 2 forms with disabled/read-only fields; delete confirmation | 13 identified forms; server-authoritative fields; private image workflow | `*/forms.py`, templates, validation/media tests | Count forms; submit valid/invalid data; inspect disabled-field handling | P0 | PLANNED |
| EX-05 | Views implementation | Business logic, correct GET/POST, validation/save, redirect after create/update; approximately 90% CBVs | 10 | ~90% CBVs | Django CBVs and ownership/role mixins; PRG | `*/views.py`, `urls.py`, view tests | Inventory views and test PRG/permissions | P0 | PLANNED |
| EX-06 | Pages | Design, navigation, dynamic database data | 10 | At least 17 templates/pages; at least 12 dynamic; 3 owner-managed CRUD; responsive navigation/footer; inheritance, tags/filters, error pages | 24 planned page templates, 20 dynamic; Observation, Collection, Comment CRUD; Bootstrap/Django templates | `templates/`, app templates, static files, browser tests | Count reachable pages/dynamic views; navigation and responsive smoke test | P0 | PLANNED |
| EX-07 | Asynchronous processing | Background task processing | 10 | Asynchronous processing mechanism | Celery + Redis image processing and notifications with idempotency/retry | task modules, worker config, task tests | Run isolated worker integration test and inspect post-commit dispatch | P0 | PLANNED |
| EX-08 | RESTful APIs | Serializers, API views, appropriate permissions/integration | 10 | At least 2 RESTful endpoints/services | Versioned DRF `/api/v1/`; planned public list/detail, map, statistics and private endpoints | `api/`, serializers, API tests/schema | Exercise endpoints for validation, visibility and permissions | P0 | PLANNED |
| EX-09 | Deployment and environment configuration | Cloud deployment, functional deployed version, GitHub synchronization | 10 | Cloud-based functional deployment | Preferred provider: Heroku; alternative: Render; final infrastructure remains pending compatibility and cost verification | settings, `docs/ARCHITECTURE.md`, deployment records, live URL | Clean setup and authorized deployed smoke test | P0 | PLANNED |
| EX-10 | Tests | Tests for custom logic, views and user functionality | 5 | Minimum 20 tests | pytest/DRF tests; later optional E2E coverage | test modules, CI output | Run suite and report actual count/results | P0 | PLANNED |
| EX-11 | Security, data protection, advanced features | Prevent SQL injection, XSS, CSRF, parameter tampering; secrets in environment | 10 | Security controls and no hardcoded sensitive data | Django protections, object authorization, private media, coordinate protection, constraints | settings, forms/services, security tests, `.env.example` | Security review and negative tests for IDOR/CSRF/XSS/tampering | P0 | PLANNED |
| EX-12 | Project documentation | Clear GitHub README, setup/dependencies/deployment, sample environment setup | 4 | Comprehensive README and sample `.env` instructions | README, architecture, operations and evidence documentation | `README.md`, `docs/`, `.env.example` | Read clean-checkout instructions and compare to actual commands | P0 | PLANNED |
| EX-13 | Version control | Git discipline, structure, descriptive messages | 3 | Public GitHub repo; at least 9 commits on 9 separate days | Owner-managed public GitHub history | GitHub history, release checklist | Count distinct commit dates/messages after repository has commits | P0 | PLANNED |
| EX-14 | Code quality and architecture | OOP, encapsulation, exception handling, inheritance/abstraction/polymorphism as relevant, cohesion/coupling/readability | 3 | Maintainable implementation | Modular Django monolith, business services only where warranted, constraints/selectors | source review, tests, architecture docs | Review dependency direction, duplication, naming and error paths | P0 | PLANNED |

## Detailed mandatory requirements and traceability

| ID | Assessment category | Official requirement | Max points | Mandatory minimum | Planned EcoTrace implementation | Expected evidence location | Verification method | Priority | Status |
|---|---|---|---:|---|---|---|---|---|---|
| FUN-01 | Functional baseline | Application is downloadable, installable and runnable with default configuration after dependency install and migrations | — | Runnable default setup | Reproducible Django setup with documented environment placeholders | `README.md`, lockfiles, settings, CI | Clean isolated checkout, install, migrate, start | P0 | PLANNED |
| TECH-01 | Technical stack | Use the latest stable Django and/or Django REST Framework versions | — | Latest stable supported versions | Python 3.13.17 and Django 6.1.3 are owner-verified baseline; DRF 3.18.3 is an API-milestone candidate. Recheck stable releases and compatibility before installation; do not prematurely pin unverified dependencies | dependency manifest, `docs/ENVIRONMENT.md`, `README.md`, CI | Inspect installed/pinned versions against official release documentation at approved setup time | P0 | PLANNED |
| APP-01 | Django applications | Clearly responsible Django apps | — | At least 5 Django apps | Proposed: `core`, `accounts`, `observations`, `media_assets`, `verification`, `engagement`, `notifications`, `api` | app packages and `INSTALLED_APPS` | Count registered apps and inspect responsibilities | P0 | PLANNED |
| DB-00 | Database model count | Models connected through inheritance or one-to-one relationships count as one model for assessment purposes | — | At least 5 countable models | Count the proposed 11 domain models using the official inheritance/one-to-one rule; do not inflate the count through profile inheritance | models, migrations, model inventory | Review model inheritance and one-to-one relations before rubric count | P0 | PLANNED |
| DB-01 | Database | Relational database system | — | PostgreSQL or another relational DB | PostgreSQL locally/CI and Neon for staging/production proposed | settings, deployment docs | Inspect configured engine and run migrations in isolated DB | P0 | PLANNED |
| DB-02 | Foreign keys | Many-to-one relationships | — | At least 2 | `Observation` has a ForeignKey to `User` and a ForeignKey to `Category`, plus further planned foreign keys | models/migrations | Inspect schema and relation tests | P0 | PLANNED |
| DB-03 | Many-to-many | Many-to-many relationships | — | At least 2 | `Observation.tags`; `Collection.observations` | models/migrations | Inspect schema and relationship tests | P0 | PLANNED |
| AUTH-01 | Authentication | Public and authenticated-private sections | — | Both sections | Verified public observations; dashboards/authoring/review private | URLs, templates, authorization tests | Anonymous/authenticated route matrix | P0 | PLANNED |
| AUTH-02 | Authentication | Registration, login, logout | — | All three flows | Django session authentication; POST logout | `accounts/`, templates, tests | Browser or client flow tests | P0 | PLANNED |
| AUTH-03 | Authorization | Groups and permissions | — | 2 distinct groups in admin | Expert and Moderator permissions, distinct from Observer | group setup, admin, tests | Inspect admin/groups and forbidden-role tests | P0 | PLANNED |
| FORM-01 | Forms | Proper forms/validation and user-friendly messages | — | 9 forms | 13 explicit forms with field metadata/errors | forms/templates/tests | Form inventory plus invalid POST tests | P0 | PLANNED |
| FORM-02 | Forms | Read-only/disabled fields and excluded unnecessary fields | — | 2 forms with disabled/read-only fields | Profile/review fields; authoritative values recomputed server-side | forms/templates/tests | Inspect HTML and forged POST behavior | P0 | PLANNED |
| FORM-03 | Forms | Confirmation before any deletion | — | Every delete has confirmation | Dedicated confirmation templates and POST-only delete flows | delete views/templates/tests | Test GET confirmation and POST deletion | P0 | PLANNED |
| VIEW-01 | Views | CBVs as main approach | — | Approximately 90% CBVs | CBV-first views with mixins | views and test inventory | Count custom CBVs/function views | P0 | PLANNED |
| VIEW-02 | CRUD | Owner-managed full CRUD | — | 3 models | Observation, Collection and Comment | URLs, views, templates, tests | Exercise owner CRUD and foreign-user denial | P0 | PLANNED |
| UI-01 | Templates | Dynamic templates/pages | — | 17 pages; 12 database-dynamic; base excluded | 24 planned templates, 20 dynamic | template inventory, URLs, tests | Count distinct reachable rendered templates/data-backed pages | P0 | PLANNED |
| UI-02 | Frontend | Inheritance, reusable partials, filters/tags | — | Built-in and custom filters/tags | Base/partials and custom status badge tag/filter | template/tag modules | Render tests and template review | P0 | PLANNED |
| UI-03 | Frontend | Navigation, footer, responsive design, no orphan pages | — | Consistent links/footer; responsive design | Navbar/account/role menus; Bootstrap responsive design | templates, static, browser tests | Link crawl and viewport smoke test | P0 | PLANNED |
| UI-04 | Error handling | Custom error pages | — | 404, 500 etc. | Custom 403/404/500 pages | handlers/templates/tests | Request missing/forbidden/server-error test setup | P0 | PLANNED |
| API-01 | REST API | DRF endpoints/services with serializers and permissions | — | 2 endpoints | Planned 8 versioned endpoints, explicit serializers/visibility policies | `api/`, schema, tests | API contract and permission tests | P0 | PLANNED |
| ASYNC-01 | Async | Asynchronous processing | — | One supported approach | Celery/Redis tasks for images and notifications | task modules/config/tests | Isolated worker test; retry/idempotency checks | P0 | PLANNED |
| TEST-01 | Testing | Custom logic, views and user functionality tests | — | 20 tests | 75–115 substantive tests targeted; optional Playwright later | tests and CI | Run suite; count collected/passed tests | P0 | PLANNED |
| OPS-01 | Static/media | Store and serve media/static files properly | — | Correct static/media handling | Local storage initially; private R2 only after approved configuration | settings/storage/tests | Upload/access checks and collectstatic | P0 | PLANNED |
| DEP-01 | Deployment | Cloud-hosted accessible application | — | Deployed and synchronized with GitHub | Preferred provider: Heroku; alternative provider: Render; final infrastructure configuration awaits compatibility and cost verification | `docs/ARCHITECTURE.md`, deployment docs, provider records | Authorized live smoke and SHA comparison | P0 | PLANNED |
| DOC-01 | Documentation | README, setup, dependencies, deployment, environment variables/credentials for local testing | — | Accurate public documentation | README plus sanitized `.env.example`; no secret values | `README.md`, `docs/`, `.env.example` | Clean setup walkthrough and secret review | P0 | PLANNED |
| GIT-01 | Submission | GitHub public repository and history | — | 9 commits on 9 separate days | Owner commits/pushes following daily plan | GitHub repository | Check public access and distinct commit dates | P0 | PLANNED |
| SUB-01 | Submission | Submit public GitHub link before deadline | — | Before 15:59, 18 Dec 2026 | Internal target: 12:00 Europe/Sofia; no push during evaluation | owner submission receipt/release checklist | Owner confirmation before deadline | P0 | PLANNED |
| AI-01 | Authorship | No AI-generated code except HTML/CSS layouts or documentation; over 60% AI-generated project is disqualified | — | Must comply | Agent remains reviewer/documentation assistant unless exact written instructor authorization and owner approval are supplied | task reports, authorship record, source provenance | Owner/instructor authorization review and code provenance audit | P0 | PLANNED |

## Optional professional engineering features

These do not replace any exam requirement and must not delay P0 completion.

| ID | Feature | Blueprint classification | Decision gate | Status |
|---|---|---|---|---|
| OPT-01 | React islands with Vite for map/charts/gallery | P1 | Keep same-origin; Django templates remain sufficient for mandatory pages | PLANNED |
| OPT-02 | Cloudflare R2 private media and backups | P1 | Only after local storage works and approved credentials/hosting exist | PLANNED |
| OPT-03 | Neon PostgreSQL | P1 provider choice within P0 relational DB need | Confirm account, region, cost, direct/runtime URL usage | PLANNED |
| OPT-04 | Google OAuth via django-allauth | P1 | Standard password login must remain complete and functional | PLANNED |
| OPT-05 | Playwright E2E | Approved P1 engineering enhancement | Add only after the required test suite is stable | PLANNED |
| OPT-06 | GitHub Actions CI/CD | Approved P1 engineering enhancement | CI is valuable; deployment must be gated and owner-approved | PLANNED |
| OPT-07 | Automated encrypted backups/restore rehearsal | Approved P1 engineering enhancement | Requires isolated credentials, retention design and owner authorization | PLANNED |
| OPT-08 | EcoTrace Intelligence / OpenRouter multi-agent integration | P2 | Only after P0/P1 are green and both-course AI compatibility is explicitly confirmed | PLANNED |

## Risks, contradictions, and decisions requiring owner approval

1. **Mandatory vs optional architecture.** Django/DRF must use supported latest stable versions at setup time; relational data, private/public sections, authentication, groups, forms, pages, API, async work, testing, deployment, documentation and Git history are exam requirements. React, R2, Neon as a specific vendor, Google OAuth, Playwright, CI/CD, backups and AI are not mandatory as named technologies. The Blueprint correctly labels most as P1/P2, but the schedule must reduce P1/P2 before P0 quality.
2. **Hybrid Django/React risk.** React islands add Node/Vite, static-manifest, accessibility and production-build risk. The proposed same-origin approach avoids a separate SPA deployment, but all mandatory pages must remain navigation-reachable and Django-rendered behavior must not depend on JavaScript.
3. **Cloud and vendor dependencies.** R2, Neon, Redis/Celery hosting, OAuth and deployment depend on accounts, credentials, quotas, network availability and cost. None is configured in this workspace. Do not provision or add dependencies without owner approval.
4. **Async risk.** The exam requires asynchronous processing, but Celery/Redis involves a worker/broker and operational evidence. A concrete supported approach, failure behavior and isolated test plan are still required before implementation.
5. **Security and privacy risk.** Environmental observations can reveal sensitive locations; uploads are untrusted. Object-level permissions, coordinate generalization, file validation, private media and environment-only secrets must be implementation-tested rather than inferred from the Blueprint.
6. **Schedule risk.** The plan allocates 18 development days through 17 December, with an internal 17 December release target. Any unclosed P0 requirement, test/deployment failure, or missing 9-day Git history threatens submission; P1/P2 should be deferred first.
7. **AI-authoring blocker.** The official requirements prohibit AI-generated code except HTML/CSS layouts and documentation, with a stated disqualification threshold. The Blueprint references only a reported verbal permission, which is insufficiently specific. Written instructor authorization defining whether agent-generated application code is permitted is unresolved. Until then, the reviewer must not generate application code, tests, scripts, configuration, or migrations.

## Current evidence gap

The current repository does not provide implementation evidence for the matrix. It has only the generated Django baseline (`config`, `core`, root `templates`), this planning matrix, and no committed Git history. This document is a planning and traceability artifact, not evidence that a planned feature is complete.

## Baseline security issue

The generated development settings currently contain a hardcoded Django `SECRET_KEY`. Its value is intentionally not reproduced here. Before the first public commit, it must be replaced through an owner-authorized settings change with an environment-based secret configuration; no application settings are changed by this task.

## Git baseline note

An unborn `HEAD` is expected immediately after `git init` and is not an independent blocker. It becomes actionable only when the owner is ready to make the first approved commit. At this baseline, no database migrations have been applied and no database file exists.
