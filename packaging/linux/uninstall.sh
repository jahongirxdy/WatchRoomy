#!/usr/bin/env bash
set -euo pipefail

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
INSTALL_ROOT="$DATA_HOME/WatchRoomy"
BIN_LINK="$HOME/.local/bin/watchroomy"
APP_DESKTOP="$DATA_HOME/applications/watchroomy.desktop"

DESKTOP_DIR=""
if command -v xdg-user-dir >/dev/null 2>&1; then
  DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
fi
if [[ -z "$DESKTOP_DIR" ]]; then
  DESKTOP_DIR="$HOME/Desktop"
fi

rm -rf "$INSTALL_ROOT"
rm -f "$BIN_LINK" "$APP_DESKTOP" "$DESKTOP_DIR/WatchRoomy.desktop"
rm -f "$DATA_HOME/icons/hicolor/512x512/apps/watchroomy.png"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/watchroomy.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi

echo "WatchRoomy has been uninstalled."
