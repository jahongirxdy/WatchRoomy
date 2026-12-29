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
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    if [[ -t 0 ]] && command -v sudo >/dev/null 2>&1; then
      SUDO="sudo"
    elif command -v pkexec >/dev/null 2>&1; then
      SUDO="pkexec"
    elif command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
      SUDO="sudo -n"
    fi
  fi
  if [[ "${EUID:-$(id -u)}" -eq 0 || -n "$SUDO" ]]; then
    if command -v pacman >/dev/null 2>&1; then
      $SUDO pacman -S --needed --noconfirm python ffmpeg || true
    elif command -v apt-get >/dev/null 2>&1; then
      $SUDO apt-get update && $SUDO apt-get install -y python3 python3-venv python3-tk ffmpeg || true
    elif command -v dnf >/dev/null 2>&1; then
      $SUDO dnf install -y python3 python3-tkinter ffmpeg || true
    elif command -v zypper >/dev/null 2>&1; then
      $SUDO zypper install -y python3 ffmpeg || true
    elif command -v brew >/dev/null 2>&1; then
      brew install python ffmpeg || true
    fi
  fi
  PYTHON_BIN="$(find_python || true)"
fi

if [[ -z "$PYTHON_BIN" ]]; then
  ERR_MSG="Python 3 (with venv module) is required to run WatchRoomy. Install Python 3 and FFmpeg for your OS, then try again."
  echo "ERROR: $ERR_MSG" >&2
  if [[ ! -t 0 ]]; then
    if command -v zenity >/dev/null 2>&1; then
      zenity --error --title="WatchRoomy" --text="$ERR_MSG" --no-markup 2>/dev/null || true
    elif command -v kdialog >/dev/null 2>&1; then
      kdialog --error "$ERR_MSG" --title "WatchRoomy" 2>/dev/null || true
    elif command -v notify-send >/dev/null 2>&1; then
      notify-send -u critical "WatchRoomy" "$ERR_MSG" 2>/dev/null || true
    fi
  fi
  exit 1
fi

exec "$PYTHON_BIN" "$SCRIPT_DIR/launch.py" "$@"
