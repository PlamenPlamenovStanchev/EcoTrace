# EcoTrace Requirements Traceability Matrix

## Status legend

`IMPLEMENTED` means source and migrations exist; `OWNER-VERIFIED` adds owner-confirmed local runtime evidence; `PLANNED` means no implementation evidence yet. `P0` is an exam requirement, `P1` is a professional engineering enhancement, and `P2` is conditional/optional. The official Django Advanced Retake Exam requirements take precedence over the Blueprint.

## Current baseline

### Current Day 07 evidence (supersedes earlier current-baseline statements)

The accepted Day 06 quality gate is owner-confirmed: **386 SQLite tests, 33 focused cleanup tests, and 3 opt-in PostgreSQL concurrency tests passed**. Day 07 owner-confirmed focused evidence: submission 9, queue/claim 9, decisions 7, correction/regression 36, workflow integration 4, and two real local PostgreSQL workflow races passed. The owner-confirmed final default regression passed 485 tests in 306.97 seconds; `pip check`, Django checks for development/testing/PostgreSQL, and migration-drift checks passed. This evidence is local-only and does not establish cloud deployment or production scheduling.

Current implemented inventory: 7 registered applications; 11 countable domain models; 1 infrastructure-only model (`StorageCleanupTask`, excluded from examination-domain counts); 15 explicit domain foreign keys; 2 explicit domain many-to-many relationships; 2 managed groups; 8 reference categories; 8 concrete application forms (plus one shared observation base form); 3 qualifying disabled/server-protected fields; 20 normal rendered page routes plus custom error templates; 14 database-driven rendered routes; and 1 complete owner-managed CRUD workflow (Observation). The original-download response is an authorized streaming endpoint, not an HTML page. All registered application handlers are CBVs or Django built-in CBVs; Celery workers provide the implemented asynchronous processing boundary.

Day 06 adds private derivative processing, token/lease ownership fencing, attempt-specific durable reservations, bounded reservation recovery, post-commit dispatch, owner-only READY derivative gallery retrieval, and bounded cleanup-task invocation. Public observation access remains Verified AND not hidden. Sensitive category/override presentation suppresses coordinates and region labels; free-text descriptions are not automatically anonymized. A stale worker can still make a late storage write after lease expiry; reconciliation remains the required detection path.

## Official assessment categories

| ID | Assessment category | Official requirement | Max points | Mandatory minimum | Planned EcoTrace implementation | Expected evidence location | Verification method | Priority | Status |
|---|---|---|---:|---|---|---|---|---|---|
| EX-01 | Originality and concept | Original, relevant, creative project concept | 10 | Cohesive independently developed concept | Citizen environmental-monitoring and biodiversity platform | `README.md`, `docs/ARCHITECTURE.md`, deployed site | Review concept, provenance, and user flows | P0 | PLANNED |
| EX-02 | Database design and relationships | Sound models, fields, constraints, methods, Meta, query use, M2M and FK relations | 5 | At least 5 models; at least 2 many-to-one and 2 many-to-many relations | 11 implemented domain models; 15 explicit domain FKs; `Observation.tags` and `Collection.observations` are explicit M2M | domain `models.py`, six initial migrations, model tests | Static audit plus owner-confirmed SQLite tests | P0 | OWNER-VERIFIED |
| EX-03 | User model, groups, permissions, authentication | Extend built-in User; registration/login/logout; at least 2 admin groups with distinct permissions | 5 | Custom/extended User; 2 groups | `accounts.User(AbstractUser)` and Expert/Moderator groups with distinct allowlists; user-facing authentication is still planned | `accounts/`, management command, migrations, tests | Static audit plus owner-confirmed provisioning/tests | P0 | IMPLEMENTED (partial) |
| EX-04 | Forms, validation, media | Validated forms, user-friendly errors, model/form validation, labels/help/placeholders, media | 5 | At least 9 forms; 2 forms with disabled/read-only fields; delete confirmation | 6 concrete application forms; server-authoritative observation/media fields; Pillow-backed image form; confirmation pages. Threshold still unmet. | `*/forms.py`, templates, validation/media tests | Owner-confirmed valid/invalid regression suite | P0 | IMPLEMENTED (partial) |
| EX-05 | Views implementation | Business logic, correct GET/POST, validation/save, redirect after create/update; approximately 90% CBVs | 10 | ~90% CBVs | CBV-only application routes, PRG, owner-scoped Draft mutation and private media responses | `*/views.py`, `urls.py`, view tests | Owner-confirmed PRG/permission regression suite | P0 | IMPLEMENTED |
| EX-06 | Pages | Design, navigation, dynamic database data | 10 | At least 17 templates/pages; at least 12 dynamic; 3 owner-managed CRUD; responsive navigation/footer; inheritance, tags/filters, error pages | 16 normal rendered routes, 10 database-driven; owner Observation CRUD plus image sub-workflows. Collection/Comment CRUD and threshold remain unmet. | `templates/`, app templates, static files, browser tests | Automated rendering verified; browser evidence remains pending | P0 | IMPLEMENTED (partial) |
| EX-07 | Asynchronous processing | Background task processing | 10 | Asynchronous processing mechanism | Celery + Redis image processing, post-commit dispatch, bounded cleanup, and idempotency/retry; notifications remain planned | task modules, worker config, task tests | Owner-confirmed worker/image-processing smoke plus local concurrency tests | P0 | OWNER-VERIFIED (partial) |
| EX-08 | RESTful APIs | Serializers, API views, appropriate permissions/integration | 10 | At least 2 RESTful endpoints/services | Versioned DRF `/api/v1/` provides authenticated root/current-user statistics plus public list/detail, map, and statistics with serializers/permissions. | `apps/api/`, selectors, API tests | Owner-confirmed Day 10 focused, integration, and final regression evidence | P0 | OWNER-VERIFIED (partial) |
| EX-09 | Deployment and environment configuration | Cloud deployment, functional deployed version, GitHub synchronization | 10 | Cloud-based functional deployment | Preferred provider: Heroku; alternative: Render; final infrastructure remains pending compatibility and cost verification | settings, `docs/ARCHITECTURE.md`, deployment records, live URL | Clean setup and authorized deployed smoke test | P0 | PLANNED |
| EX-10 | Tests | Tests for custom logic, views and user functionality | 5 | Minimum 20 tests | Owner-confirmed Day 06: 386 SQLite tests, 33 focused cleanup tests, and 3 opt-in PostgreSQL concurrency tests | `tests/`, `pyproject.toml` | Owner-confirmed isolated and opt-in pytest runs | P0 | OWNER-VERIFIED (partial) |
| EX-11 | Security, data protection, advanced features | Prevent SQL injection, XSS, CSRF, parameter tampering; secrets in environment | 10 | Security controls and no hardcoded sensitive data | CSRF, owner scoping, forged-field protection, private storage, content validation, safe retrieval/deletion, coordinate protection, and cleanup lifecycle regression coverage | settings, forms/services, security tests, `.env.example` | Owner-confirmed security regression suite; deployment controls remain pending | P0 | IMPLEMENTED (partial) |
| EX-12 | Project documentation | Clear GitHub README, setup/dependencies/deployment, sample environment setup | 4 | Comprehensive README and sample `.env` instructions | Day 02 README/setup evidence is implemented; deployment documentation remains future work | `README.md`, `docs/`, `.env.example` | Static reconciliation; clean-checkout rehearsal remains pending | P0 | IMPLEMENTED (partial) |
| EX-13 | Version control | Git discipline, structure, descriptive messages | 3 | Public GitHub repo; at least 9 commits on 9 separate days | Owner-managed public GitHub history | GitHub history, release checklist | Count distinct commit dates/messages after repository has commits | P0 | PLANNED |
| EX-14 | Code quality and architecture | OOP, encapsulation, exception handling, inheritance/abstraction/polymorphism as relevant, cohesion/coupling/readability | 3 | Maintainable implementation | Modular Django monolith, business services only where warranted, constraints/selectors | source review, tests, architecture docs | Review dependency direction, duplication, naming and error paths | P0 | PLANNED |

## Detailed mandatory requirements and traceability

| ID | Assessment category | Official requirement | Max points | Mandatory minimum | Planned EcoTrace implementation | Expected evidence location | Verification method | Priority | Status |
|---|---|---|---:|---|---|---|---|---|---|
| FUN-01 | Functional baseline | Application is downloadable, installable and runnable with default configuration after dependency install and migrations | — | Runnable default setup | Reproducible Django setup with documented environment placeholders | `README.md`, lockfiles, settings, CI | Clean isolated checkout, install, migrate, start | P0 | PLANNED |
| TECH-01 | Technical stack | Use the latest stable Django and/or Django REST Framework versions | — | Latest stable supported versions | Python 3.13.17 and Django 6.1.3 are owner-verified baseline; DRF 3.18.3 is an API-milestone candidate. Recheck stable releases and compatibility before installation; do not prematurely pin unverified dependencies | dependency manifest, `docs/ENVIRONMENT.md`, `README.md`, CI | Inspect installed/pinned versions against official release documentation at approved setup time | P0 | PLANNED |
| APP-01 | Django applications | Clearly responsible Django apps | — | At least 5 Django apps | Seven registered apps: core, accounts, observations, media_assets, verification, engagement, notifications; API is planned | app packages and `INSTALLED_APPS` | Static audit | P0 | IMPLEMENTED |
| DB-00 | Database model count | Models connected through inheritance or one-to-one relationships count as one model for assessment purposes | — | At least 5 countable models | Eleven implemented countable domain models; no profile one-to-one inflation | models, migrations, model inventory | Static audit and owner-applied migrations | P0 | OWNER-VERIFIED |
| DB-01 | Database | Relational database system | — | PostgreSQL or another relational DB | Local SQLite and dedicated local PostgreSQL schemas are owner-applied; Neon remains planned | settings, migrations, owner evidence | Owner-confirmed local migration application | P0 | OWNER-VERIFIED (local only) |
| DB-02 | Foreign keys | Many-to-one relationships | — | At least 2 | Fifteen explicit domain ForeignKeys | models/migrations | Static audit and tests | P0 | OWNER-VERIFIED |
| DB-03 | Many-to-many | Many-to-many relationships | — | At least 2 | `Observation.tags`; `Collection.observations` | models/migrations | Static audit and tests | P0 | OWNER-VERIFIED |
| AUTH-01 | Authentication | Public and authenticated-private sections | — | Both sections | Public Verified/non-hidden presentation; authenticated owner authoring/private originals; permission- and assignment-scoped expert review | URLs, templates, authorization tests | Owner-confirmed Day 07 focused authorization evidence | P0 | IMPLEMENTED (partial) |
| AUTH-02 | Authentication | Registration, login, logout | — | All three flows | Django session authentication; POST logout | `accounts/`, templates, tests | Browser or client flow tests | P0 | PLANNED |
| AUTH-03 | Authorization | Groups and permissions | — | 2 distinct groups in admin | Expert and Moderator allowlists; expert queue, claim, assignment and decision authorization are enforced server-side | management command, services/views/tests | Owner-confirmed Day 07 focused authorization evidence | P0 | OWNER-VERIFIED (partial) |
| FORM-01 | Forms | Proper forms/validation and user-friendly messages | — | 9 forms | 8 concrete application forms, including submission confirmation and decision rationale validation; threshold remains unmet | forms/templates/tests | Owner-confirmed focused form evidence | P0 | IMPLEMENTED (partial) |
| FORM-02 | Forms | Read-only/disabled fields and excluded unnecessary fields | — | 2 forms with disabled/read-only fields | Profile email, draft status, and disabled decision observation field; workflow ownership/status/assignment remain server-controlled | forms/templates/tests | Owner-confirmed forged-field regression coverage | P0 | IMPLEMENTED |
| FORM-03 | Forms | Confirmation before any deletion | — | Every delete has confirmation | Observation and image delete confirmations with CSRF-protected POST flows | delete views/templates/tests | Owner-confirmed confirmation/CSRF regression coverage | P0 | IMPLEMENTED |
| VIEW-01 | Views | CBVs as main approach | — | Approximately 90% CBVs | All registered application handlers are custom or Django built-in CBVs | views and test inventory | Static inventory plus owner-confirmed view regression suite | P0 | IMPLEMENTED |
| VIEW-02 | CRUD | Owner-managed full CRUD | — | 3 models | Observation is complete owner CRUD; media is an observation sub-workflow, not a second domain CRUD; Collection/Comment remain planned | URLs, views, templates, tests | Exercise owner CRUD and foreign-user denial | P0 | IMPLEMENTED (partial) |
| UI-01 | Templates | Dynamic templates/pages | — | 17 pages; 12 database-dynamic; base excluded | 20 reachable rendered routes, 14 database-driven; queue/workspace/submission/decision added, threshold met | template inventory, URLs, tests | Owner-confirmed route/template verification | P0 | IMPLEMENTED |
| UI-02 | Frontend | Inheritance, reusable partials, filters/tags | — | Built-in and custom filters/tags | Base/partials, status badge tag/filter, and manifest-based Vite template tag | template/tag modules | Owner-confirmed render and focused template tests | P0 | OWNER-VERIFIED |
| UI-03 | Frontend | Navigation, footer, responsive design, no orphan pages | — | Consistent links/footer; responsive design | Navbar/account/role menus plus public map/statistics links; responsive Django and island layouts | templates, static, browser tests | Owner-confirmed browser smoke; final link crawl pending | P0 | IMPLEMENTED (partial) |
| UI-04 | Error handling | Custom error pages | — | 404, 500 etc. | Custom 403/404/500 pages and island loading/empty/error fallbacks | handlers/templates/tests | Owner-confirmed error/template evidence and final Day 11 quality gate | P0 | IMPLEMENTED (partial) |
| API-01 | REST API | DRF endpoints/services with serializers and permissions | — | 2 endpoints | Six versioned API v1 routes: authenticated root/current-user statistics; public observation list/detail, GeoJSON map, and statistics. Explicit serializer/property allowlists and visibility policies apply. | `apps/api/`, selectors, tests | Owner-confirmed 48-case Day 10 API evidence and 561-case final default regression | P0 | OWNER-VERIFIED (partial) |
| ASYNC-01 | Async | Asynchronous processing | — | One supported approach | Celery/Redis image processing and bounded cleanup; notification persistence is post-commit but intentionally not an asynchronous delivery system | task modules/config/tests | Owner-confirmed worker smoke, task tests, and PostgreSQL concurrency tests | P0 | OWNER-VERIFIED (partial) |
| TEST-01 | Testing | Custom logic, views and user functionality tests | — | 20 tests | Owner-confirmed final Day 11 quality gate: 573 default tests passed in 499.95 seconds (12 net additions over Day 10); 7 opt-in local PostgreSQL concurrency tests passed in 11.94 seconds | `tests/`, `pyproject.toml` | Owner-confirmed final run, focused evidence, and checks | P0 | OWNER-VERIFIED (partial) |
| OPS-01 | Static/media | Store and serve media/static files properly | — | Correct static/media handling | Private local named storage, per-test isolated roots, no public original URLs; R2 remains planned and production fails safely without it | settings/storage/tests | Owner-confirmed storage/media regression suite | P0 | IMPLEMENTED (partial) |
| DEP-01 | Deployment | Cloud-hosted accessible application | — | Deployed and synchronized with GitHub | Preferred provider: Heroku; alternative provider: Render; final infrastructure configuration awaits compatibility and cost verification | `docs/ARCHITECTURE.md`, deployment docs, provider records | Authorized live smoke and SHA comparison | P0 | PLANNED |
| DOC-01 | Documentation | README, setup, dependencies, deployment, environment variables/credentials for local testing | — | Accurate public documentation | README and Day 06 local-operation documentation; deployment remains planned | `README.md`, `docs/`, `.env.example` | Static reconciliation; clean-checkout and deployment rehearsal remain pending | P0 | IMPLEMENTED (partial) |
| GIT-01 | Submission | GitHub public repository and history | — | 9 commits on 9 separate days | Owner commits/pushes following daily plan | GitHub repository | Check public access and distinct commit dates | P0 | PLANNED |
| SUB-01 | Submission | Submit public GitHub link before deadline | — | Before 15:59, 18 Dec 2026 | Internal target: 12:00 Europe/Sofia; no push during evaluation | owner submission receipt/release checklist | Owner confirmation before deadline | P0 | PLANNED |
| AI-01 | Authorship | No AI-generated code except HTML/CSS layouts or documentation; over 60% AI-generated project is disqualified | — | Must comply | Retain the official restriction; record the owner-reported instructor clarification, disclose AI participation, and verify artifacts against requirements without inventing an exemption | task reports, authorship record, clarification record if applicable, source provenance, owner verification | Review official rule, applicable clarification scope, provenance and owner verification; do not mark compliant without evidence | P0 | PLANNED |

## Day 11 implementation evidence (quality-gate reconciliation)

| Area | Actual Day 11 evidence | Status |
|---|---|---|
| Hybrid frontend | Django Templates remain primary with same-origin React islands for `/map/`, `/statistics/`, and authenticated `/accounts/dashboard/`; server-rendered fallbacks remain when assets are missing. | OWNER-VERIFIED focused/browser evidence |
| Static build integration | Vite manifest and hashed JS/CSS/Leaflet images build beneath ignored `static/frontend/`; the Django tag resolves source or collected manifest entries. Build before `collectstatic` is required. | OWNER-VERIFIED focused evidence |
| Typed API and boundaries | Native fetch uses relative URLs, sessions, validation, errors, and cancellation. Public islands consume only public GeoJSON/statistics; current-user statistics accepts no user ID and is no-store. Existing API selectors continue to conceal sensitive/non-public locations. | OWNER-VERIFIED focused/browser evidence |
| Map and analytics UX | Leaflet map shows public markers only, safe same-origin detail links, loading/empty/error/truncation/tile states, and controlled tile recovery. Charts use real aggregates, responsive layouts, integer axes, and accessible text summaries. | OWNER-VERIFIED browser evidence |
| Dependencies and performance | package-lock resolves React 19.3.1, TypeScript 5.9.3, Vite 7.3.8, Leaflet 1.9.4, Chart.js 4.6.3, and react-chartjs-2 6.0.0. Dynamic imports reduce the main loader from 574.05 KB / 182.63 KB gzip to 223.71 KB / 69.89 KB gzip; route chunks remain additional transfer. | OWNER-VERIFIED build evidence |
| Final quality gate / residual limits | Owner reports focused template/map/statistics/Vite runs, Django checks, collection/static discovery, and browser smoke passed. The final quality gate passed: 573 default tests in 499.95 seconds (12 net additions over the 561-test Day 10 baseline) and 7 opt-in local PostgreSQL concurrency tests in 11.94 seconds, for 580 successful cases across separate suites and zero failures. The obsolete dashboard context assertion was corrected to verify the current-user statistics contract and owner isolation, not a business-logic defect. PostgreSQL concurrency requires `ECOTRACE_RUN_POSTGRES_CONCURRENCY=1` with loopback `development_postgres`; the opt-in was removed before the default regression. OSM tile delivery remains external. Dedicated frontend automation, Playwright, CI/CD, OAuth, and production deployment remain pending. | OWNER-VERIFIED / PASS |

## Day 10 implementation evidence (quality-gate reconciliation)

| Area | Actual Day 10 evidence | Status |
|---|---|---|
| Foundation/security defaults | DRF 3.18.3 with Django 6.1.3; JSON renderer, session authentication, CSRF-preserving middleware, authenticated global defaults, fixed pagination, and explicit `AllowAny` public reads. | OWNER-VERIFIED |
| Public observations | Public list/detail reuse `public_observations()` and the allowlisted public presentation mapping. Category slug filtering, deterministic ordering, pagination, 404 visibility boundary, and location concealment are covered. | OWNER-VERIFIED |
| GeoJSON map | Public map uses the shared mappable selector, longitude/latitude ordering, safe feature-property allowlist, category filter, SQL limit 501, response maximum 500, and truncation metadata. | OWNER-VERIFIED |
| Analytics | Public ORM aggregates include verified/non-hidden observations only, with category counts and 12 timezone-aware zero-filled months. Current-user aggregates are owner-isolated, use stable status buckets, count private collections/unread notifications, and are private/no-store. | OWNER-VERIFIED |
| Cross-feature security | Archive and moderation services revoke list/detail/map/statistics visibility; sensitive observations remain in non-geographic public aggregates but not GeoJSON. | OWNER-VERIFIED |
| Focused evidence / reconciliation | Owner-confirmed module runs: 6 foundation, 12 public observation, 13 map, 12 statistics, 5 integration: 48 cases exactly. The final default regression is 561 passed in 378.49 seconds, reconciling the Day 09 baseline of 513 plus 48 Day 10 additions. PostgreSQL concurrency is 7 passed in 11.07 seconds. | OWNER-VERIFIED |

## Day 09 implementation evidence (quality-gate reconciliation)

| Area | Actual Day 09 evidence | Status |
|---|---|---|
| Notifications | Post-commit owner delivery, review-identity deduplication, recipient-only inbox/read actions, safe targets, and unread counts. | OWNER-VERIFIED focused evidence (12 cases) |
| Content reports | Current-public-only reporting, server-controlled fields, uniqueness, parent-first visibility recheck, and no public report presentation. | OWNER-VERIFIED focused evidence (5 cases) |
| Moderation | Existing report/visibility permissions gate locked resolve/dismiss; only resolve may hide, with visibility permission, without altering workflow records. | OWNER-VERIFIED final evidence |
| Cross-feature / concurrency | Hiding revokes public, comment-edit/create, and foreign-collection presentation; 2 integration and 2 opt-in PostgreSQL concurrency cases passed. | OWNER-VERIFIED focused evidence |
| Final evidence / residual limits | 513 default tests passed in 373.80 seconds; 7 PostgreSQL concurrency tests passed in 11.27 seconds; browser smoke passed. Best-effort notification delivery has no outbox; resolution uses `updated_at`, not an immutable dedicated timestamp. | OWNER-VERIFIED; production limits remain |

## Day 08 implementation evidence (quality-gate reconciliation)

| Area | Actual Day 08 evidence | Status |
|---|---|---|
| Owner-managed CRUD | Three implemented owner-managed domains: observations (Day 04), private Collections, and authored Comments. Collection and Comment forms are database-backed ModelForms with explicit field allowlists; collection names normalize and retain owner-scoped case-insensitive uniqueness. | OWNER-VERIFIED (partial against broader exam scope) |
| Expert evidence | Assigned experts require explicit review permissions and a current, non-hidden `UNDER_REVIEW` assignment. Detail/original/READY-derivative routes recheck on every request; completion, hiding, reassignment, and permission loss revoke access. | OWNER-VERIFIED |
| Archiving | Owner or explicit visibility moderator may archive only `VERIFIED`/`REJECTED`. Locked service persistence preserves observation content, images, assignment, reviews, and prior history, then appends one `ARCHIVED` history record. | OWNER-VERIFIED |
| Collections | Owner-scoped CBV list/detail/create/update/delete pages are private. Membership is rechecked in the transaction as owner-owned or currently public; inaccessible former members are omitted without exposing private data or sensitive coordinates. | OWNER-VERIFIED |
| Comments | Public-detail comments are paginated, `select_related('author')`, autoescaped, and limited to non-moderated records. Creation/edit require a current public parent; authors alone mutate their own comments, with deletion retained after a parent becomes inaccessible. | OWNER-VERIFIED |
| Forms and pages | Actual Day 08 forms: collection create/update (`name`, `description`, `observations`) and comment create/update (`body`). Existing disabled server-authoritative fields remain profile email and review-decision observation. Reachable templates include expert review detail, archive confirmation, four collection pages, comment edit/delete, and public-detail comments. | IMPLEMENTED (official thresholds require separate final mapping) |
| CBVs and mutation controls | Day 08 uses owner-scoped List/Detail/Create/Update/Delete CBVs plus protected evidence, archive, and comment CBVs. Mutations are POST/CSRF/PRG guarded; services apply object checks and parent-first locking where comments mutate. | OWNER-VERIFIED |
| Focused evidence | Owner-confirmed: T01 13, T02 17, T03 8, T04 14, T05 5; 57 new focused cases total. Final default regression: 485 passed in 306.97 seconds. Prior PostgreSQL concurrency evidence remains separately recorded: 5 passed. | OWNER-VERIFIED |
| Deferred / outstanding | Required exam-threshold reconciliation; API, CI, deployment, cloud private storage, reactions, scheduling, and publication/submission evidence remain pending. | PLANNED / PENDING |

## Day 03 implementation evidence (quality-gate reconciliation)

The entries below record implemented Day 03 evidence without changing the official minimum thresholds above.

| Area | Actual Day 03 evidence | Status |
|---|---|---|
| Authentication | Custom-User registration, standard username/password `LoginView`, safe `next` handling, inactive-user rejection, and standard session handling; `LogoutView` accepts POST only | IMPLEMENTED |
| Public/private access | Public Home and About; login-protected Dashboard, Profile detail, and Profile edit; anonymous protected requests use the named login route with a safe next value | IMPLEMENTED |
| Forms | Three user-facing form flows: registration, standard login, and profile edit. Registration validates normalized case-insensitive email uniqueness and Django password policy; profile edit allowlists `display_name` and `bio` | IMPLEMENTED (partial: the official nine-form minimum is not met) |
| Disabled/read-only fields | Profile `email` is declared disabled in the Django form, initialized from `request.user`, excluded from the ModelForm allowlist, and covered by forged-POST tests | IMPLEMENTED (partial: one of two required qualifying fields) |
| Views and PRG | Eight Day 03 application route handlers are class-based when Django built-in login/logout views are included; all eight are CBVs (100% by route-handler count). Registration and profile update use PRG | IMPLEMENTED (partial: domain CRUD is not implemented) |
| Reachable pages | Seven rendered user-facing pages: Home, About, Register, Login, Dashboard, Profile detail, Profile edit. Dashboard/profile detail/profile edit use authenticated user data. Logout is an action endpoint, not a rendered page | IMPLEMENTED (partial: official 17-page/12-dynamic thresholds are not met) |
| Templates and UI | `base.html`; navigation, messages, and footer partials; local responsive stylesheet; named links; custom 403/404/500 templates. The owner accepted the Day 03 visual identity after browser smoke testing | IMPLEMENTED (partial) |
| Error responses | Isolated testing URL configuration supplies controlled 403/500 views only under `override_settings`; production `config.urls` does not include them. Tests compile all owned templates and exercise DEBUG=False 403/404/500 responses | OWNER-VERIFIED in final post-T05 suite |
| Security | CSRF tokens on writes; explicit CSRF-client tests; generic login failures; external/protocol-relative `next` rejection; profile ownership, field allowlisting, narrow `update_fields`, autoescaping, and POST-only logout | IMPLEMENTED (partial: future domain authorization is pending) |
| Tests | Day 02 owner-confirmed baseline: 72 passing. Historical Day 03 T04-R01 milestone: 138 passing. Final post-T05 result: 27 focused tests passed in 17.57 seconds and 144 total tests passed in 67.50 seconds, with zero failures; controlled error-response, CSRF, and concurrent-field persistence regressions are included | OWNER-VERIFIED |

## Day 03 remaining backlog

1. The official nine-form, two disabled/read-only-form, 17-page, 12-dynamic-page, and three owner-CRUD thresholds remain unmet; Day 04 domain work must add these deliberately rather than counting partials or placeholders.
2. `UserManager`, registration, and profile paths preserve email normalization, but unsupported direct bulk ORM operations can bypass Python-level normalization/validation. Future services must avoid using bulk paths for identity changes unless an approved database-level design addresses the invariant.
3. Application-level append-only restrictions for future domain records can likewise be bypassed by direct bulk ORM operations; future write services need explicit authorization and mutation boundaries.
4. Object/workflow authorization for observations, verification, collections, comments, and future services remains a Day 04+ obligation. Navigation visibility is not authorization.
5. Linux and PostgreSQL physical verification, CI workflow implementation, Bootstrap 5 integration (if still desired), Playwright, APIs, async processing, and deployment are pending. No current evidence supports marking them complete.

## Optional professional engineering features

These do not replace any exam requirement and must not delay P0 completion.

| ID | Feature | Blueprint classification | Decision gate | Status |
|---|---|---|---|---|
| OPT-01 | React islands with Vite for map/charts/gallery | P1 | Same-origin map and analytics islands implemented; gallery remains outside Day 11 scope | OWNER-VERIFIED (partial) |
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
7. **AI-authoring compliance.** The official requirements retain their stated AI restriction and disqualification threshold. The owner-confirmed instructor clarification is recorded in `AGENTS.md` for this assessed project; it permits AI-assisted executable code and tests subject to transparent participation, review, understanding, and testing. The clarification does not waive unrelated assessment requirements.

## Current evidence gap

The Day 02 repository provides implementation evidence for the data, authorization, migration, and testing foundation. It does not yet provide evidence for product-facing authentication flows, pages, APIs, asynchronous processing, CI, or deployment.

## Baseline security issue

Development settings now obtain `SECRET_KEY` from the ignored `.env` and reject an empty value. No secret value is reproduced in project documentation.

## Git baseline note

The initial commit exists at `1add3fa58949f4a6a72008f03bef49ad16880abd`. Six initial project migrations now exist and the owner confirms they have been applied to authorized local SQLite. Local database artifacts remain ignored.
