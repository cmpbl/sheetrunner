#!/usr/bin/env bash
# Run backend (FastAPI) and frontend (Vite) together.
# Ctrl-C stops both.
set -euo pipefail

cd "$(dirname "$0")"

(
  cd server
  source env/bin/activate
  exec python main.py
) &
BACKEND_PID=$!

(
  cd client
  exec npm run dev
) &
FRONTEND_PID=$!

cleanup() {
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
