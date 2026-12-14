# Heroku deployment runbook

This is an owner-operated deployment checklist, not evidence of a deployment. Google OAuth and scheduled backups stay disabled until their stated verification gates pass.

## Prerequisites

- Heroku application and release authority; Node.js buildpack **before** Python buildpack.
- Committed `frontend/package-lock.json`, `requirements.txt`, and `requirements-dev.txt`; build uses `npm ci`, never an unlocked npm install.
- Neon PostgreSQL runtime URL in `DATABASE_URL` with verified TLS; use the application/runtime endpoint, while backup work (not yet operational) requires a separate direct endpoint.
- Private R2 bucket and bucket-scoped application credential: `R2_ENABLED=True`, HTTPS endpoint, bucket, key ID, secret, and `R2_REGION=auto`. Keep bucket public access off.
- Upstash `CELERY_BROKER_URL` only as authenticated query-free `rediss://...upstash.io:<port>/0`; set `CELERY_PROCESSING_DISPATCH_ENABLED=False` until the worker rehearsal.
- Production-only `SECRET_KEY`, `ALLOWED_HOSTS`, and HTTPS `CSRF_TRUSTED_ORIGINS`. Do not place them in Git, local `.env`, or command lines.

## Build and process contract

The Node buildpack must run first so `heroku-postbuild` can perform locked frontend installation and Vite build before Python `collectstatic`. `Procfile` defines:

- `web`: Gunicorn with `config.settings.production`, binding `$PORT`.
- `release`: migrations only; review the target and release logs before allowing it.
- `worker`: one `ecotrace`-queue Celery worker with concurrency one. Keep at zero scale until one controlled dispatch/consume/retry/shutdown rehearsal succeeds.

WhiteNoise serves collected staticfiles; Vite's pre-hashed assets must not be rehashed. Verify the manifest, lazy chunks, Leaflet images, favicon, and ordinary Django static assets in the deployed slug.

## Deployment rehearsal

1. Configure the variables in Heroku Config Vars, then run `python manage.py check --deploy --settings=config.settings.production` in an isolated release/rehearsal environment.
2. Confirm release migration targets the intended database; do not run it against an unreviewed target.
3. Scale web only, verify HTTPS redirect/HSTS/cookies, host/CSRF behavior, static assets, normal login, and authenticated private-media authorization.
4. Re-run the bounded R2 and Upstash probes from `docs/PRODUCTION_READINESS.md` in isolated processes. Their accepted connectivity results do not prove application worker execution.
5. Enable dispatch, scale one worker, then verify one synthetic task's dispatch, consumption, retry/failure visibility, graceful shutdown, and Upstash command usage. Disable dispatch and scale worker to zero if any step fails.

## Costs, safety, and decommissioning

Monitor Heroku dyno time, Neon connections/storage, R2 object/storage/operation counts, and Upstash commands/bandwidth/queue depth. Upstash Free capacity is unmeasured for continuous polling; do not assume it supports a permanently running worker.

The backup workflow is preflight-only and scheduled backups are disabled. Before production data is accepted, implement and rehearse an encrypted backup and isolated restore using the separate backup credentials in `docs/BACKUP_RESTORE.md`.

After assessment, scale worker/web down, revoke R2/Upstash/Neon/Google/backup credentials, remove GitHub Environment and Heroku Config Vars, delete assessment data and buckets according to the owner-approved retention plan, and review platform bills.
