#!/bin/sh
# Container start-up script for the backend (runs before gunicorn).
# set -e: stop at the first failing command, so a failed migration never starts the API.
set -e

# Apply database migrations (safe to run on every start: already-applied ones are skipped).
python manage.py migrate --noinput
# Optionally load demo data. seed_demo skips itself if the demo company already exists.
if [ "${SEED_DEMO:-0}" = "1" ]; then
  python manage.py seed_demo
fi
# Replace this shell with the CMD from the Dockerfile (gunicorn), so it receives
# stop signals from Docker directly.
exec "$@"
