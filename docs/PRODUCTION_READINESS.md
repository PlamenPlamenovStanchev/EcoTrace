# Production readiness audit — ET-D15-T01

**Audit scope:** repository-only review at `6e465f41a8d155be9a24c658b381cb1ebb3b5866`; no secrets, provider accounts, databases, storage, migrations, backups, or deployment were accessed. Statuses describe implemented repository capability, not deployed-service evidence.

**Day 15 owner-evidence reconciliation:** locks regenerated, `cryptography 51.0.1` installed, and `pip check` passed. Accepted focused evidence is: runtime safety 7; T02 26; T03 17; media 168; T04 infrastructure 40; Google OAuth 10; T05/R01 backup 3. The bounded R2 smoke passed all six create/existence/read-byte-equality/delete/absence checks. The Upstash TLS probe passed all seven checks, including certificate and hostname validation, authentication, and `PING`. This is not deployment, worker-consumption, live OAuth, backup-execution, or restore evidence.

## Capability matrix

| Capability | Status | Repository evidence / gap |
|---|---|---|
| Django production configuration | READY | `config.settings.production` requires non-empty `SECRET_KEY`, explicit non-wildcard `ALLOWED_HOSTS`, HTTPS-only CSRF origins, `DEBUG=False`, and PostgreSQL `DATABASE_URL`; `.env.example` provides placeholders only. Deployed configuration remains unverified. |
| HTTPS, cookies, CSRF, HSTS, proxy | READY | Secure session/CSRF cookies, explicit HTTPS CSRF origins, redirect, one-year HSTS without preload, and constrained `X-Forwarded-Proto` trust are configured. Ingress behavior requires deployment verification. |
| PostgreSQL / Neon | PARTIAL | `psycopg[binary]` and URL-based PostgreSQL configuration exist; no Neon runtime/pooler, TLS, migration, or restore validation exists. |
| Redis / Celery | PARTIAL | Production uses an explicit Upstash-only authenticated `rediss://` contract with certificate/hostname verification, disabled dispatch sentinel, no eager fallback, no result backend, and one-concurrency worker controls. Owner verified TLS/authentication/PING; worker task consumption, idle usage, recovery, and scaling remain owner actions. |
| Private storage / Cloudflare R2 | READY (owner-verified) | Production has a private S3-compatible R2 backend behind the validated media facade. The owner verified the bounded live synthetic-object smoke test; bucket policy/credential rotation remain operational owner duties. |
| Private originals, derivatives, sensitive locations | READY | Originals have authenticated owner/expert streaming routes; derivatives are authorization-gated; public map uses privacy-filtered data. Production storage remains unavailable by design until R2 is implemented. |
| Vite/staticfiles | READY | Root Node build hook uses locked frontend installation then Vite build before Python `collectstatic`; WhiteNoise serves collected files and custom storage preserves Vite's manifest asset graph while hashing ordinary static assets. Provider build remains unverified. |
| WSGI/ASGI and deployment entry point | READY | Gunicorn, explicit production defaults, and Procfile web/release declarations exist; actual server start remains unverified. |
| Heroku compatibility | PARTIAL | Procfile and Node-before-Python build contract are present; locks and `pip check` are owner-verified. No provider build, release migration, or dyno smoke has run. |
| Google OAuth production callback | PARTIAL | Settings fail closed unless enabled credentials are supplied; the required callback is `https://<deployed-host>/accounts/google/login/callback/`. Google Console registration and live callback validation remain owner actions. Django redacts callback queries only in its own server logger, not Heroku router/platform logs. |
| Backup, integrity, restore | PARTIAL | T05 provides offline AES-GCM artifact verification, SHA-256 manifest/archive validation, direct-Neon/least-privilege R2 contracts, deterministic retention policy, and an inactive manual-only workflow. No provider backup or isolated restore rehearsal has run. |
| Logging and health checks | PARTIAL | Django server callback-query redaction exists; it explicitly excludes proxy/platform logs. No structured production logging, error reporting, readiness/liveness endpoint, or external monitoring configuration exists. |

## Findings and owner actions

### High

1. **Upstash Free broker capacity is unmeasured.** TLS/authentication/PING are verified, but Celery workers poll Redis while idle. Monitor commands, bandwidth, queue growth, task consumption, and recovery before scaling.
2. **Backup execution and restore are not implemented/verified.** Offline encrypted-artifact primitives and a verification command exist, but no backup orchestrator, provider backup, retention execution, or isolated restore rehearsal exists.

### Medium

1. **Production Redis/Celery worker validation remains required.** The existing business tasks do not require result storage. Validate worker startup/shutdown, dispatch/consumption, retry/failure observability, idle command usage, and recovery before scaling.
2. **Neon and OAuth need provider-side configuration.** Verify Neon direct versus pooled runtime URL, TLS and connection behavior with the chosen hosting model using [Neon connection guidance](https://neon.com/docs/connect/connect-from-any-app); register exactly `https://<deployed-host>/accounts/google/login/callback/` and validate proxy/platform logging redaction.
3. **Transport and static serving need provider verification.** Validate ingress header stripping, TLS redirect/HSTS behavior, generated manifest/chunks/favicon, and `check --deploy` in an isolated host environment.

## Safety boundary retained

The Node runtime-safety checks fail closed for observable links and Windows junctions. Portable Node metadata cannot prove detection of every vendor-specific Windows reparse point, and validation cannot eliminate a concurrent hostile filesystem replacement between validation and cleanup. This is deliberately not claimed as universal filesystem protection.

## Required owner actions before release

1. Approve a hosting/provider design and the ET-D15-T02 deployment contract; create accounts and secrets outside the repository.
2. Provide only variable names/placeholders in documentation: `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`, `CELERY_PROCESSING_DISPATCH_ENABLED`, `CELERY_BROKER_URL`, `R2_ENABLED`, `R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_REGION`, and Google OAuth client/callback configuration.
3. In an isolated deployment environment, run `python manage.py check --deploy --settings=config.settings.production`, release-specific migration/static build checks, a smoke health check, authenticated private-image authorization checks, worker dispatch, backup integrity, and a restore rehearsal.
4. Deploy an isolated staging/rehearsal application, then verify provider build, release migration, static serving, health/authenticated-media behaviour, Celery consumption, and rollback before treating the revision as production-ready.

### Bounded Upstash TLS probe (owner only)

This accepted probe is retained for repeatable diagnostics. Run it in a separate PowerShell process after explicitly loading a local `.env` into that process only; it performs one authenticated TLS `PING`, closes the connection, and prints neither URL nor credentials. It does not enqueue a task, access Django models, Redis keys, databases, or R2. Offline settings tests use synthetic subprocess environments; this live probe deliberately loads the effective production configuration and is not a substitute for those isolation tests.

```powershell
@'
import ssl
import sys
from pathlib import Path
import environ
import django
environ.Env.read_env(Path.cwd() / '.env')
import os
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.production'
django.setup()
from django.conf import settings
from redis import Redis

if not settings.CELERY_PROCESSING_DISPATCH_ENABLED:
    print('Upstash probe FAILED: production dispatch is disabled.')
    raise SystemExit(1)
if not settings.CELERY_BROKER_URL.startswith('rediss://'):
    print('Upstash probe FAILED: production does not select TLS Redis.')
    raise SystemExit(1)

client = None
try:
    client = Redis.from_url(
        settings.CELERY_BROKER_URL,
        ssl_cert_reqs=ssl.CERT_REQUIRED,
        ssl_check_hostname=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    if not client.ping():
        raise RuntimeError('PING did not succeed')
except Exception:
    print('Upstash probe FAILED: TLS, hostname, authentication, or connectivity check failed.')
    raise SystemExit(1)
finally:
    if client is not None:
        client.close()

print('Upstash probe PASS: verified TLS, hostname, authentication, and PING.')
'@ | .\.venv\Scripts\python.exe -
```

Monitor the Upstash console before and after a short worker-only interval. Record command, bandwidth, data-size, queue-depth, failed-task, and worker-restart evidence without copying credentials. Upstash Free is assessment-only pending measured idle polling usage; revoke the token and delete the database after assessment if it is no longer needed.

### Bounded R2 operational check (owner only)

This accepted probe is retained for repeatable diagnostics. Run it in a separate PowerShell process after explicitly loading `.env` in that process only. It creates a UUID-derived synthetic key, deletes only the object if this invocation successfully created it, closes all streams, and emits no configuration values or provider errors. It does not list a bucket or access observation records. Offline R2/settings tests use synthetic isolated settings; this live probe intentionally uses the effective production configuration.

```powershell
@'
import os
from pathlib import Path
from io import BytesIO
from uuid import uuid4
import environ
environ.Env.read_env(Path.cwd() / '.env')
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.production'
import django
django.setup()
from apps.media_assets.storage import private_media_storage
s = private_media_storage()
k = f'observations/999999/{uuid4().hex}/original.png'
created = False
try:
    assert s.save(k, BytesIO(b'ecotrace-r2-check')) == k
    created = True
    with s.open(k) as f: assert f.read() == b'ecotrace-r2-check'
finally:
    if created:
        s.delete(k)
        assert not s.exists(k)
print('R2 probe PASS: synthetic object lifecycle verified.')
'@ | .\.venv\Scripts\python.exe -
```

The bucket must stay private. Create credentials with Cloudflare R2 **Object Read & Write** permission restricted to that one bucket; do not add public-bucket access, browser credentials, or presigned URLs for this release.

## Recommended next-task boundaries

**ET-D15-T02 completed candidate:** production web/worker entry-point and environment contract, static build/collectstatic release path, deployment security settings, and focused tests are implemented pending dependency lock and runtime verification. Do not provision services, configure R2, enact backup automation, or change application behavior without separate authorization.

**ET-D15-T03 owner-verified:** private R2 storage/backend, deterministic tests, and bounded live smoke passed. **ET-D15-T04-R01 candidate:** Upstash TLS broker source contract and focused offline tests are implemented; live provider/worker verification remains pending. OAuth source contract is present but Google Console/provider verification remains pending. **ET-D15-T05:** backup/restore, production observability, and release rehearsal.
