#!/usr/bin/env bash
# ===================================================================
#  TawfikTunnel - DESKTOP (GUI) VERSION   for Linux / macOS
#      chmod +x tawfiktunnel-gui.sh && ./tawfiktunnel-gui.sh
#  Developed by Dr. Mohammed Tawfik
# ===================================================================
set -euo pipefail
cd "$(dirname "$0")/python"

PY=${PYTHON:-python3}
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python 3 not found. Install it with your package manager, e.g."
  echo "  sudo apt install python3 python3-tk      (Debian/Ubuntu)"
  echo "  brew install python-tk                   (macOS)"
  exit 1
fi

# Tkinter is a separate package on many Linux distributions.
if ! "$PY" -c "import tkinter" >/dev/null 2>&1; then
  echo "Tkinter is missing, so the GUI cannot start. Install it with:"
  echo "  sudo apt install python3-tk              (Debian/Ubuntu)"
  echo "  sudo dnf install python3-tkinter         (Fedora)"
  echo "  brew install python-tk                   (macOS)"
  echo
  echo "Or use the terminal version instead:  ./tawfiktunnel-cli.sh"
  exit 1
fi

exec "$PY" -m tawfiktunnel gui
