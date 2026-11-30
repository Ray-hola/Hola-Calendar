#!/bin/bash
# Smoke test of the packaged app: unzips the release zip the way a user would,
# checks the signature and both architectures, then starts the real menu-bar
# app once per architecture and checks it is still running a few seconds later.
# The window server and the Keychain are the CI runner's, so this is meant for
# CI; a developer Mac would read its own saved sessions from the Keychain.
#
#   scripts/smoke-test.sh dist/Hola-Desktop-macOS-<version>-universal.zip
set -euo pipefail
ZIP="${1:?usage: scripts/smoke-test.sh <release.zip>}"
WORK="$(mktemp -d)"
PID=""
trap '[ -n "$PID" ] && kill "$PID" 2>/dev/null || true; rm -rf "$WORK"' EXIT

ditto -x -k "$ZIP" "$WORK"
APP="$(ls -d "$WORK"/*.app)"
BIN="$APP/Contents/MacOS/HolaDesktop"
echo "→ $(basename "$APP")"
codesign --verify --deep --strict "$APP" && echo "  ok   signature survives the zip"
archs="$(lipo -archs "$BIN")"
for want in arm64 x86_64; do
  [[ " $archs " == *" $want "* ]] || { echo "  FAIL missing $want slice (have: $archs)"; exit 1; }
done
echo "  ok   universal ($archs)"

start_and_check() {  # $1 label, rest: command that starts the app
  local label="$1"; shift
  "$@" >"$WORK/$label.log" 2>&1 &
  PID=$!
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    sleep 0.5
    kill -0 "$PID" 2>/dev/null || { echo "  FAIL $label exited early:"; sed 's/^/       /' "$WORK/$label.log"; PID=""; return 1; }
  done
  echo "  ok   $label still running after 6s"
  kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; PID=""
}

start_and_check "native ($(uname -m))" "$BIN"

# The Intel slice of a universal app on an Apple-silicon runner needs Rosetta.
if [ "$(uname -m)" = "arm64" ]; then
  if ! arch -x86_64 /usr/bin/true 2>/dev/null; then
    softwareupdate --install-rosetta --agree-to-license >/dev/null 2>&1 || true
  fi
  if arch -x86_64 /usr/bin/true 2>/dev/null; then
    start_and_check "x86_64 under Rosetta" arch -x86_64 "$BIN"
  else
    echo "  SKIPPED the x86_64 launch: Rosetta is not available on this machine"
  fi
fi
echo "smoke: all checks passed"
