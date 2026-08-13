#!/usr/bin/env bash
# Build the TawfikTunnel GUI on Ubuntu / Debian.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo ">> Installing build dependencies (Debian/Ubuntu)…"
sudo apt-get update
sudo apt-get install -y \
  libwebkit2gtk-4.1-dev build-essential curl wget file \
  libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev

if ! command -v cargo >/dev/null 2>&1; then
  echo ">> Installing Rust…"
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  # shellcheck disable=SC1091
  source "$HOME/.cargo/env"
fi

echo ">> Generating icons…"
node "$ROOT/scripts/make-icons.js"

echo ">> Building GUI bundles…"
cd "$ROOT/gui"
npm install
npm run build

echo ">> Done. Bundles are in gui/src-tauri/target/release/bundle/"
echo "   (.deb and .AppImage)"
