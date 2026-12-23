#!/bin/sh
set -eu

# Fly release-command machines do not share the app machine's persistent
# volume. Run migrations here so they target the SQLite database on /data.
python manage.py migrate --noinput
exec gunicorn config.wsgi:application -c /app/deploy/gunicorn.conf.py
