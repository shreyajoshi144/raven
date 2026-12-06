#!/bin/sh
# Single-container start for small hosts (Render free tier): migrations, then the worker beside the web server.
set -e
alembic upgrade head
( while true; do python -m app.workers.main || true; echo "worker exited; restarting" >&2; sleep 5; done ) &
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*'
