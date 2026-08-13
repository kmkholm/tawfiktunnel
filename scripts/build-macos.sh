#!/usr/bin/env bash
# Build the TawfikTunnel GUI on macOS.
#   Prerequisites: Xcode Command Line Tools, Node.js, Rust (rustup).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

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

echo ">> Done. Bundles are in gui/src-tauri/target/release/bundle/ (.app and .dmg)"
