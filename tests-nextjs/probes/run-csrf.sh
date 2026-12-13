#!/usr/bin/env bash
# Start prod (next start) on loopback, run NEXT-CSRF probe, kill server.
# Assumes a prod build exists (workflow builds before this step; dev .next is removed there).
set -u
cd "$(dirname "$0")/.."
mkdir -p ../output
export NEXT_TELEMETRY_DISABLED=1
PORT=3217
HOST=127.0.0.1
BASE="http://${HOST}:${PORT}"
LOG="../output/server-csrf-prod.log"

node -v >> "$LOG" 2>&1 || true
node -e "console.log('next', require('next/package.json').version)" >> "$LOG" 2>&1 || true
node node_modules/next/dist/bin/next start -p "$PORT" -H "$HOST" >> "$LOG" 2>&1 &
PID=$!
cleanup() { kill -TERM "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }
trap cleanup EXIT INT TERM

for _ in $(seq 1 60); do
  if curl -s -o /dev/null "$BASE/csrf"; then break; fi
  sleep 2
done
sleep 1
bash probes/csrf-probe.sh "$BASE" "../output/csrf-prod.txt"
