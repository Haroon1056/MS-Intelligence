#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=config.settings.production
python -m pip install -r requirements.txt
python manage.py check --deploy
python manage.py collectstatic --noinput
