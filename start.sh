#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ "$(uname -s)" == "Darwin" ]]; then
  export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
fi

find_python() {
  if [[ -x "$SCRIPT_DIR/.venv/bin/python" ]]; then
    echo "$SCRIPT_DIR/.venv/bin/python"
    return 0
  fi
  if command -v python3 >/dev/null 2>&1 && python3 -c "import sys, venv" >/dev/null 2>&1; then
    command -v python3
    return 0
  fi
  return 1
}

PYTHON_BIN="$(find_python || true)"

if [[ -z "$PYTHON_BIN" ]]; then
  echo "[setup] Python 3 (with venv) not found. Attempting automatic install..."
  SUDO=""
  if [[ "${EUID:-$(id -u)}" -ne 0 ]] && command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
  fi
  if command -v pacman >/dev/null 2>&1; then
    $SUDO pacman -S --needed --noconfirm python ffmpeg
  elif command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update && $SUDO apt-get install -y python3 python3-venv python3-tk ffmpeg
  elif command -v dnf >/dev/null 2>&1; then
    $SUDO dnf install -y python3 python3-tkinter ffmpeg
  elif command -v zypper >/dev/null 2>&1; then
    $SUDO zypper install -y python3 ffmpeg
  elif command -v brew >/dev/null 2>&1; then
    brew install python ffmpeg
  fi
  PYTHON_BIN="$(find_python || true)"
fi

if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: Python 3 (with venv module) could not be installed automatically." >&2
  echo "Install Python 3 and FFmpeg for your OS, then run ./start.sh again." >&2
  exit 1
fi

exec "$PYTHON_BIN" "$SCRIPT_DIR/launch.py" "$@"
