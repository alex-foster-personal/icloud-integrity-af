#!/bin/bash
# Remove the LaunchAgent and lift background priority. Keeps your config and logs.
set -uo pipefail

LABEL="io.github.alex-foster-personal.icloud-integrity-af"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/Library/Application Support/$LABEL"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
python3 "$HERE/icloud_throttle.py" --restore || echo "[WARN] could not restore priority, it resets when the daemons restart" >&2
rm -rf "$APP_DIR"
echo "[OK] $LABEL removed"
