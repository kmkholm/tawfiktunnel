#!/usr/bin/env bash
#
# End-to-end test for TawfikTunnel (Linux / macOS).
#
#   1. builds the CLI
#   2. starts the Flask demo on $PORT (if not already up)
#   3. opens a tunnel with the CLI
#   4. fetches the PUBLIC url and checks /health returns status "ok"
#
# Requires a reachable control server. With the default configuration this is
# the public tunnelto.dev service (anonymous tunnels). To test against your own
# self-hosted server, export CTRL_HOST / CTRL_PORT before running.
#
# Usage:  PORT=8000 ./scripts/test-tunnel.sh
set -euo pipefail

PORT="${PORT:-8000}"
HOST="${CTRL_HOST:-tunnelto.dev}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/core/target/release/tawfiktunnel"

cleanup() {
  [ -n "${TUN_PID:-}" ] && kill "$TUN_PID" 2>/dev/null || true
  [ -n "${FLASK_PID:-}" ] && kill "$FLASK_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo ">> Building CLI (release)…"
( cd "$ROOT/core" && cargo build --release -p tawfiktunnel )

if ! curl -sf "http://localhost:$PORT/health" >/dev/null 2>&1; then
  echo ">> Starting Flask demo on port $PORT…"
  ( cd "$ROOT/examples/flask-demo" && PORT="$PORT" python3 app.py >/tmp/tt-flask.log 2>&1 ) &
  FLASK_PID=$!
  for _ in $(seq 1 20); do
    curl -sf "http://localhost:$PORT/health" >/dev/null 2>&1 && break
    sleep 0.5
  done
fi
echo ">> Local server is up."

LOG="$(mktemp)"
echo ">> Opening tunnel…"
"$BIN" --port "$PORT" >"$LOG" 2>&1 &
TUN_PID=$!

URL=""
for _ in $(seq 1 30); do
  URL="$(grep -Eo "https?://[a-zA-Z0-9-]+\.${HOST//./\\.}" "$LOG" | head -n1 || true)"
  [ -n "$URL" ] && break
  sleep 1
done

if [ -z "$URL" ]; then
  echo "FAIL: could not obtain a public URL. Tunnel output:"
  cat "$LOG"
  exit 1
fi

echo ">> Public URL: $URL"
echo ">> Testing $URL/health …"
sleep 2
if curl -sf "$URL/health" | grep -q '"status":"ok"'; then
  echo "PASS: public URL served the local Flask app."
  exit 0
else
  echo "FAIL: public URL did not return a healthy response."
  exit 1
fi
