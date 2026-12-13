#!/usr/bin/env bash
# Start prod (next start) or dev (next dev) on loopback, run USECACHE probe, kill server.
set -u
MODE="${1:?usage: run-usecache.sh <prod|dev>}"
cd "$(dirname "$0")/.."
mkdir -p ../output
export NEXT_TELEMETRY_DISABLED=1
PORT=3199
HOST=127.0.0.1
BASE="http://${HOST}:${PORT}"
LOG="../output/server-usecache-${MODE}.log"

if [ "$MODE" = dev ]; then
  rm -rf .next
  CMD=dev
elif [ "$MODE" = prod ]; then
  CMD=start
else
  echo "unknown mode: $MODE" >&2; exit 2
fi

node -v >> "$LOG" 2>&1 || true
node -e "console.log('next', require('next/package.json').version)" >> "$LOG" 2>&1 || true
node node_modules/next/dist/bin/next "$CMD" -p "$PORT" -H "$HOST" >> "$LOG" 2>&1 &
PID=$!
cleanup() { kill -TERM "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }
trap cleanup EXIT INT TERM

for _ in $(seq 1 60); do
  if curl -s -o /dev/null "$BASE/"; then break; fi
  sleep 2
done
sleep 2
bash probes/usecache-probe.sh "$BASE" "../output/usecache-${MODE}.txt"
