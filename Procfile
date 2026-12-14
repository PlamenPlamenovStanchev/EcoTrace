web: DJANGO_SETTINGS_MODULE=config.settings.production gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --access-logfile - --error-logfile -
worker: DJANGO_SETTINGS_MODULE=config.settings.production celery -A config worker --loglevel=INFO --queues=ecotrace --concurrency=1 --hostname=ecotrace-worker@%h
release: DJANGO_SETTINGS_MODULE=config.settings.production python manage.py migrate --noinput
