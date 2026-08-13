#!/usr/bin/env bash
# ===================================================================
#  TawfikTunnel - TERMINAL (COMMAND LINE) VERSION  for Linux / macOS
#      chmod +x tawfiktunnel-cli.sh
#      ./tawfiktunnel-cli.sh                 # asks for a port
#      ./tawfiktunnel-cli.sh --port 3000     # or pass options straight through
#  Developed by Dr. Mohammed Tawfik
# ===================================================================
set -euo pipefail
cd "$(dirname "$0")/python"

PY=${PYTHON:-python3}
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python 3 not found. Install it with your package manager."
  exit 1
fi

if [ "$#" -gt 0 ]; then
  exec "$PY" -m tawfiktunnel share "$@"
fi

read -r -p "Which local port do you want to share? [8000]: " PORT
PORT=${PORT:-8000}
exec "$PY" -m tawfiktunnel share --port "$PORT"
