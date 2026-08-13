#!/usr/bin/env bash
# ===================================================================
#  TawfikTunnel - FREE PUBLIC LINK (one command)
#
#  Gives you a public HTTPS link for a local port, plus a QR code you
#  can scan from a phone. No account, no VPS, no cost. Works on every
#  device, including mobile data.
#
#  Uses a free third-party relay (localhost.run / serveo). Your traffic
#  passes through that relay - read PRIVACY.md before sharing anything
#  sensitive.
#
#  Usage:  ./tawfiktunnel-free.sh [PORT]      (PORT defaults to 8000)
#
#  Developed by Dr. Mohammed Tawfik
# ===================================================================
set -e

DIR="$(cd "$(dirname "$0")" && pwd)/python"
cd "$DIR"

if ! command -v ssh >/dev/null 2>&1; then
    echo "  The 'ssh' command is required. Install it:"
    echo "    Linux:  sudo apt install openssh-client"
    echo "    macOS:  ssh ships with the system"
    exit 1
fi

if command -v python3 >/dev/null 2>&1; then
    PY=python3
elif command -v python >/dev/null 2>&1; then
    PY=python
else
    echo "  Python was not found. Install it from https://www.python.org/downloads/"
    exit 1
fi

PORT="${1:-8000}"
echo "  Opening a free public link for localhost:${PORT} ..."
echo "  (Press Ctrl+C to stop sharing.)"
echo
exec "$PY" -m tawfiktunnel relay --port "$PORT"
