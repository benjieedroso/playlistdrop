#!/usr/bin/env bash
# One-command launcher for PlaylistDrop on macOS, Linux, and Windows POSIX
# shells (Git Bash, MSYS2, UCRT64).
# Usage: ./start.sh [port]        (default port: 8000)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
PORT="${1:-8000}"

case "$PORT" in
  '' | *[!0-9]*)
    echo "Port must be a number, for example: ./start.sh 8000" >&2
    exit 1
    ;;
esac
if [ "$PORT" -lt 1 ] || [ "$PORT" -gt 65535 ]; then
  echo "Port must be between 1 and 65535." >&2
  exit 1
fi

# Use absolute interpreter paths: the script changes into backend/ before
# running Django, so a relative .venv path would no longer resolve.
if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"   # Windows (Git Bash / MSYS2 / UCRT64)
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"           # macOS / Linux
else
  echo "Creating Python virtual environment..."
  if ! { python3 -m venv "$ROOT/.venv" 2>/dev/null || python -m venv "$ROOT/.venv"; }; then
    echo "Could not create a virtual environment. Install Python 3.12+ first." >&2
    exit 1
  fi
  if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
    PY="$ROOT/.venv/Scripts/python.exe"
  else
    PY="$ROOT/.venv/bin/python"
  fi
fi

if [ ! -x "$PY" ]; then
  echo "Python interpreter not found at $PY" >&2
  echo "Delete the .venv folder and run ./start.sh again to recreate it." >&2
  exit 1
fi

# A copied or half-installed .venv can be missing packages; install them when
# the app's imports do not resolve.
if ! "$PY" -c "import django, rest_framework, yt_dlp, imageio_ffmpeg, mutagen, requests, zipstream, dotenv" >/dev/null 2>&1; then
  echo "Installing Python dependencies..."
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r "$ROOT/backend/requirements.txt"
fi

if [ ! -f "$ROOT/frontend/dist/index.html" ] || [ "${REBUILD:-0}" = "1" ]; then
  echo "Building the React frontend..."
  (cd "$ROOT/frontend" && npm install && npm run build)
fi

# If an instance is already serving this port, point at it instead of failing
# with a confusing "address already in use" error.
if command -v curl >/dev/null 2>&1 && curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/api/health/" 2>/dev/null | grep -q '"app":"PlaylistDrop"'; then
  echo
  echo "  PlaylistDrop is already running at http://127.0.0.1:${PORT}"
  echo "  Stop that instance first if you want to restart it with new settings."
  echo
  exit 0
fi

export DJANGO_DEBUG="${DJANGO_DEBUG:-false}"

cd "$ROOT/backend"
"$PY" manage.py migrate --noinput >/dev/null
echo
echo "  PlaylistDrop is starting at http://127.0.0.1:${PORT}"
echo "  Press Ctrl+C to stop."
echo
exec "$PY" manage.py runserver "127.0.0.1:${PORT}" --noreload
