# Heroku deployment runbook

This is an owner-operated deployment checklist, not evidence of a deployment. Google OAuth and scheduled backups stay disabled until their stated verification gates pass.

## Prerequisites

- A verified personal Heroku account with an Eco dyno subscription (or active Heroku for GitHub Students eligibility), plus authority to create the app and release it. Do not provision add-ons or activate other paid services during this preflight.
- The official classic buildpacks, in this exact order: `heroku/nodejs`, then `heroku/python`. Node must run first for `heroku-postbuild`; Python is the primary runtime and therefore runs last.
- Committed root `package.json` **and** root `package-lock.json`, plus the independent committed `frontend/package-lock.json` and root `requirements.txt`. The root lock selects npm for Heroku's Node buildpack; `heroku-postbuild` then runs the separately locked frontend install with `npm ci --include=dev`, so TypeScript and Vite remain available when Heroku sets `NODE_ENV=production`.
- `.python-version` is `3.13`; do not add deprecated `runtime.txt`. The deployed Python buildpack runs `collectstatic` unless `DISABLE_COLLECTSTATIC` is set. On the confirmed Heroku-24 build stack, `manage.py` selects production settings specifically for that build-time command, so WhiteNoise's manifest is post-processed. Do not set that variable.
- Neon PostgreSQL runtime URL in `DATABASE_URL` must use the application/runtime endpoint and exactly these TLS query parameters: `sslmode=verify-full`, `sslrootcert=system`, and `channel_binding=require`. Production settings reject missing, weaker, duplicate, or conflicting values, then replace the effective `sslrootcert` with certifi's packaged, readable CA bundle; no operator-supplied CA path is accepted. Backup work remains inactive and needs its separately authorized direct endpoint.
- Private R2 bucket and bucket-scoped application credential: `R2_ENABLED=True`, HTTPS endpoint, bucket, key ID, secret, and `R2_REGION=auto`. Keep bucket public access off.
- Upstash `CELERY_BROKER_URL` only as authenticated query-free `rediss://...upstash.io:<port>/0`; production settings append Kombu's internal `ssl_cert_reqs=required` and `ssl_check_hostname=true` parameters after validation. Set `CELERY_PROCESSING_DISPATCH_ENABLED=False` until the worker rehearsal.
- Production-only `SECRET_KEY`, `ALLOWED_HOSTS`, and HTTPS `CSRF_TRUSTED_ORIGINS`. Do not place production values in Git or command lines. The ignored local `.env` is for development-only values and must never contain production credentials.

Authoritative references: [Heroku Node.js Support](https://devcenter.heroku.com/articles/nodejs-support), [Managing Buildpacks](https://devcenter.heroku.com/articles/managing-buildpacks), [Heroku Django configuration](https://devcenter.heroku.com/articles/django-app-configuration), [Heroku Python support](https://devcenter.heroku.com/articles/python-support), [Procfile](https://devcenter.heroku.com/articles/procfile), and [Heroku pricing](https://www.heroku.com/pricing/).

## Build and process contract

The Node buildpack must run first so `heroku-postbuild` can perform locked frontend installation and Vite build before Python `collectstatic`. `Procfile` defines:

- `web`: Gunicorn with `config.settings.production`, binding `$PORT`, and a path-only access format using Gunicorn's `%(U)s` field. It deliberately excludes the query string; this is application-server logging only and does **not** claim to redact Heroku router-level logs.
- `release`: migrations only; review the target and release logs before allowing it.
- `worker`: one `ecotrace`-queue Celery worker with concurrency one. Keep at zero scale until one controlled dispatch/consume/retry/shutdown rehearsal succeeds.

Production inserts WhiteNoise immediately after Django's security middleware to serve the collected staticfiles tree; Vite's pre-hashed assets must not be rehashed. Verify the manifest, lazy chunks, Leaflet images, favicon, and ordinary Django static assets in the deployed slug. Private media is not served by WhiteNoise.

## Deployment rehearsal

Perform these commands only as the owner, after reviewing charges and confirming the target application name. They create/configure an app and deploy a release; they are intentionally not run by this repository preflight.

1. Confirm the account's plan/credit status in the Heroku dashboard. Eco is $5/month and sleeps after 30 minutes; the current GitHub Students program applies at most $13/month (up to the stated $312/24-month allocation) to eligible Heroku products. It can cover one Eco dyno ($5), one Mini Postgres ($5), and one Mini Data Key-Value Store ($3), but cannot cover paid third-party add-ons. This project uses external Neon/R2/Upstash, whose costs and free-tier limits must be reviewed separately.
2. Create/select the app, then set official classic buildpacks in order: `heroku buildpacks:clear -a <app>`; `heroku buildpacks:add heroku/nodejs -a <app>`; `heroku buildpacks:add heroku/python -a <app>`; `heroku buildpacks -a <app>`. Confirm Node is first and Python last before any release.
3. In the Heroku Dashboard, add only these Config Vars with real secret values: `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`, `GOOGLE_OAUTH_ENABLED=False`, `R2_ENABLED`, `R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_REGION=auto`, `CELERY_PROCESSING_DISPATCH_ENABLED=False`. If R2 is enabled, all five R2 values are required. Do not configure Google credentials, backup variables, `DISABLE_COLLECTSTATIC`, or a broker URL while dispatch is disabled. Never paste secrets into shell history, Git, or this repository.
4. In the Dashboard's Config Vars view, verify the configuration **names** without disclosing their values. Confirm `DATABASE_URL` is the intended Neon PostgreSQL runtime URL with the strict TLS query parameters required above, and `GOOGLE_OAUTH_ENABLED`/dispatch are both false.
5. Deploy the reviewed commit with `git push heroku HEAD:main`, inspect build output for the root npm lock install, frontend `heroku-postbuild`, Python dependency install, and production `collectstatic` output that reports post-processing. Inspect the release-phase migration output and stop if the database target is not the intended Neon database.
6. Scale **only** the web process: `heroku ps:scale web=1 worker=0 -a <app>`. Do not add a scheduler. Run `heroku run python manage.py check --deploy --settings=config.settings.production -a <app>`, then verify HTTPS redirect/HSTS/cookies, host/CSRF behavior, static assets, normal login, and authenticated private-media authorization.
7. Re-run the bounded R2 and Upstash probes from `docs/PRODUCTION_READINESS.md` in isolated processes. Their accepted connectivity results do not prove application worker execution. Keep Google OAuth and backup scheduling disabled. A future separately approved worker rehearsal may enable dispatch, scale `worker=1`, test one synthetic task, then return dispatch to false and worker to zero on any failure.

After a worker release, verify Celery's actual read/write/clone connection objects without printing the broker URL or credentials:

```powershell
heroku run python manage.py shell --settings=config.settings.production -a <app> -c "import ssl; from config.celery import app; r=app.connection_for_read(); w=app.connection_for_write(); c=r.clone(); expected={'ssl_cert_reqs': ssl.CERT_REQUIRED, 'ssl_check_hostname': True}; assert all(x.ssl == expected for x in (r, w, c)); print('Celery TLS connection policy PASS')"
```

## Costs, safety, and decommissioning

Monitor Heroku dyno time, Neon connections/storage, R2 object/storage/operation counts, and Upstash commands/bandwidth/queue depth. Upstash Free capacity is unmeasured for continuous polling; do not assume it supports a permanently running worker.

The backup workflow is preflight-only and scheduled backups are disabled. Before production data is accepted, implement and rehearse an encrypted backup and isolated restore using the separate backup credentials in `docs/BACKUP_RESTORE.md`.

After assessment, scale worker/web down, revoke R2/Upstash/Neon/Google/backup credentials, remove GitHub Environment and Heroku Config Vars, delete assessment data and buckets according to the owner-approved retention plan, and review platform bills.
