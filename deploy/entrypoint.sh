#!/bin/sh
# Runs every time the web container starts, then hands over to gunicorn (CMD).
set -e

echo "Applying migrations..."
python manage.py migrate --noinput

python manage.py createcachetable

echo "Collecting static files..."
python manage.py collectstatic --noinput

exec "$@"
