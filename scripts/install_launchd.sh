#!/usr/bin/env bash
# Installs the musicevent-notificator launchd job to run once a day.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UV_PATH="$(command -v uv)"
LABEL="local.musicevent-notificator"
PLIST_SRC="$REPO_DIR/launchd/$LABEL.plist"
PLIST_DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
# Outside ~/Desktop, ~/Documents etc.: macOS denies launchd access to the log
# files there (job exits 78 before it starts), so logs must not live in the repo.
LOG_DIR="$HOME/Library/Logs/musicevent-notificator"

if [ -z "$UV_PATH" ]; then
    echo "uv not found on PATH - install it first (https://docs.astral.sh/uv/)." >&2
    exit 1
fi

mkdir -p "$REPO_DIR/data"
mkdir -p "$LOG_DIR"
mkdir -p "$HOME/Library/LaunchAgents"

sed -e "s|__REPO_DIR__|$REPO_DIR|g" -e "s|__UV_PATH__|$UV_PATH|g" \
    -e "s|__LOG_DIR__|$LOG_DIR|g" \
    "$PLIST_SRC" > "$PLIST_DEST"

launchctl unload "$PLIST_DEST" 2>/dev/null || true
launchctl load "$PLIST_DEST"

echo "Installed and loaded $LABEL (runs daily at 09:00)."
echo "Logs: $LOG_DIR/launchd.stdout.log / .stderr.log"
echo "To change the run time: edit $PLIST_SRC and re-run this script."
echo "To uninstall: launchctl unload $PLIST_DEST && rm $PLIST_DEST"
