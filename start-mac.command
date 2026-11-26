#!/bin/bash
# Double-click to run Content Studio locally on http://localhost:8000
cd "$(dirname "$0")"
[ -f .env ] && set -a && . ./.env && set +a
if [ ! -f frontend/dist/index.html ]; then
  echo "Building the dashboard (first run only)..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi
cd backend
( sleep 3 && open "http://localhost:${PORT:-8000}" ) &
uv run uvicorn app.main:app --port "${PORT:-8000}"
