#!/usr/bin/env bash
# Starts the API (port 8000) and the Angular dev server (port 4200) together. Ctrl+C stops both.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
py="$root/backend/.venv/bin/python"

if [ ! -x "$py" ]; then
  echo "Missing backend/.venv. Run: cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi
if [ ! -d "$root/frontend/node_modules" ]; then
  echo "Missing frontend/node_modules. Run: cd frontend && npm install" >&2
  exit 1
fi

pids=()
cleanup() {
  trap - INT TERM EXIT
  for pid in "${pids[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd "$root/backend" && exec "$py" -m uvicorn app.main:app --reload --port 8000) &
pids+=($!)
(cd "$root/frontend" && exec npm start) &
pids+=($!)

echo "API http://127.0.0.1:8000  |  App http://localhost:4200  (Ctrl+C to stop both)"
wait -n "${pids[@]}" 2>/dev/null || wait
