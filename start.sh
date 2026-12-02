#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=config.settings.production
python manage.py migrate --noinput
python manage.py bootstrap_demo_admin
# Do not pass bootstrap credentials into the application worker environment.
unset MSIP_BOOTSTRAP_EMAIL MSIP_BOOTSTRAP_PASSWORD
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 2 --timeout 120 --access-logfile - --error-logfile -
