#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
INSTALL_ROOT="$DATA_HOME/WatchRoomy"
APP_DIR="$INSTALL_ROOT/app"
BIN_DIR="$HOME/.local/bin"

echo "Installing WatchRoomy into $APP_DIR ..."
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR" "$BIN_DIR"

cp -a "$SCRIPT_DIR/WatchRoomy" "$APP_DIR/"
cp -a "$SCRIPT_DIR/_internal" "$APP_DIR/"
for extra in README.txt LICENSE uninstall.sh; do
  if [[ -f "$SCRIPT_DIR/$extra" ]]; then
    cp -a "$SCRIPT_DIR/$extra" "$APP_DIR/"
  fi
done
chmod +x "$APP_DIR/WatchRoomy"
if [[ -f "$APP_DIR/uninstall.sh" ]]; then
  chmod +x "$APP_DIR/uninstall.sh"
fi

ln -sfn "$APP_DIR/WatchRoomy" "$BIN_DIR/watchroomy"
"$APP_DIR/WatchRoomy" --install-shortcut-only

echo ""
echo "WatchRoomy installed!"
echo "  App menu / Desktop shortcut created."
echo "  CLI command: $BIN_DIR/watchroomy"
echo "  To uninstall later: $APP_DIR/uninstall.sh"
