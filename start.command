#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

find_python() {
  if [[ -x ".venv/bin/python" ]]; then
    echo ".venv/bin/python"
    return 0
  fi
  for candidate in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys, venv" >/dev/null 2>&1; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

PYTHON_BIN="$(find_python || true)"

if [[ -z "$PYTHON_BIN" ]]; then
  echo "[setup] Python 3 not found."
  if command -v brew >/dev/null 2>&1; then
    echo "[setup] Installing Python and FFmpeg via Homebrew..."
    brew install python ffmpeg
    PYTHON_BIN="$(find_python || true)"
  fi
fi

if [[ -z "$PYTHON_BIN" ]]; then
  echo ""
  echo "ERROR: Python 3 is required to run WatchRoomy."
  echo "Opening https://www.python.org/downloads/macos/ ..."
  open "https://www.python.org/downloads/macos/" >/dev/null 2>&1 || true
  echo "Install Python 3, then double-click start.command again."
  read -r -p "Press Enter to close..." _
  exit 1
fi

STATUS=0
"$PYTHON_BIN" launch.py "$@" || STATUS=$?
if [[ "$STATUS" -ne 0 ]]; then
  echo ""
  read -r -p "Press Enter to close..." _
fi
exit "$STATUS"
