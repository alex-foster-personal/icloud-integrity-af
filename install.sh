#!/bin/bash
# Install the throttle as a per-user LaunchAgent. Safe to run again. Does not need sudo.
set -euo pipefail

LABEL="io.github.alex-foster-personal.icloud-integrity-af"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/Library/Application Support/$LABEL"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
CONFIG="${ICLOUD_INTEGRITY_AF_CONFIG:-$HOME/.config/icloud-integrity-af/config.ini}"

[ "$(uname)" = "Darwin" ] || { echo "[ERROR] macOS only" >&2; exit 1; }
[ -f "$CONFIG" ] || { echo "[ERROR] no config file at $CONFIG (copy config.example.ini there)" >&2; exit 1; }
PYTHON="$(python3 -c 'import sys; print(sys.executable)')"

mkdir -p "$APP_DIR" "$HOME/Library/LaunchAgents"
cp "$HERE/icloud_common.py" "$HERE/icloud_throttle.py" "$APP_DIR/"

# Write to a temporary file first so a bad config cannot leave a broken plist behind.
"$PYTHON" "$APP_DIR/icloud_throttle.py" --config "$CONFIG" --print-plist > "$APP_DIR/agent.plist"
mv "$APP_DIR/agent.plist" "$PLIST"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "[OK] $LABEL installed"
