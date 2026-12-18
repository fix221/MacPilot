#!/bin/zsh
# MacPilot launcher.
#
# Creates a .venv with the system python3 (only if one is missing), verifies the
# interpreter is Python 3.10+, installs requirements, then starts the local
# server bound to 127.0.0.1 only.
set -e

cd "$(dirname "$0")"

REQUIRED="3.10"
MIN_MAJOR=3
MIN_MINOR=10
APP_URL="http://127.0.0.1:8765"

# ---------- pick an interpreter -------------------------------------------
# Reuse an existing .venv, otherwise use python3 / python3.x from PATH.
PY=""
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PY="$(command -v "$candidate")"
      break
    fi
  done
fi

if [ -z "$PY" ]; then
  echo "Python not found. Install Python $REQUIRED or newer first:"
  echo "  https://www.python.org/downloads/macos/"
  exit 1
fi

# ---------- version check --------------------------------------------------
# Prints "major minor patch". Fails loudly if the interpreter is unusable.
VERSION="$("$PY" -c 'import sys; print(f"{sys.version_info.major} {sys.version_info.minor} {sys.version_info.micro}")' 2>/dev/null || true)"
if [ -z "$VERSION" ]; then
  echo "Cannot run $PY. If it is a broken virtual environment, delete .venv and retry."
  exit 1
fi
set -- ${=VERSION}
MAJOR=$1
MINOR=$2
PATCH=$3

if [ "$MAJOR" -lt "$MIN_MAJOR" ] || { [ "$MAJOR" -eq "$MIN_MAJOR" ] && [ "$MINOR" -lt "$MIN_MINOR" ]; }; then
  echo "MacPilot requires Python $REQUIRED or newer; found $MAJOR.$MINOR.$PATCH ($PY)."
  echo ""
  echo "Install a newer Python, for example:"
  echo "  brew install python@3.12"
  echo "or download an installer from https://www.python.org/downloads/macos/"
  if [ -x ".venv/bin/python" ]; then
    echo ""
    echo "Note: the current .venv uses the old version. After installing a newer Python, delete it first:"
    echo "  rm -rf .venv"
  fi
  exit 1
fi
echo "Using Python $MAJOR.$MINOR.$PATCH ($PY)"

# ---------- virtualenv -----------------------------------------------------
if [ ! -x ".venv/bin/python" ]; then
  echo "Creating virtual environment .venv ..."
  "$PY" -m venv .venv
  PY=".venv/bin/python"
fi

# ---------- dependencies ---------------------------------------------------
# uv-created virtualenvs have no pip, so only try pip when it is actually there.
if "$PY" -c 'import pip' >/dev/null 2>&1; then
  echo "Installing dependencies ..."
  "$PY" -m pip install -r requirements.txt || {
    echo ""
    echo "Dependency installation failed. Check your network connection and retry."
    exit 1
  }
elif command -v uv >/dev/null 2>&1; then
  echo "Installing dependencies (uv) ..."
  uv pip install --python "$PY" -r requirements.txt || {
    echo ""
    echo "Dependency installation failed. Check your network connection and retry."
    exit 1
  }
else
  echo "The current .venv has no pip, and uv is not installed."
  echo "Choose one of these and retry:"
  echo "  rm -rf .venv && ./start.command          # rebuild with python3 (includes pip)"
  echo "  or install uv: https://docs.astral.sh/uv/"
  exit 1
fi

# ---------- preflight ------------------------------------------------------
# The UI polls /api/metrics right away; fail here with a readable message
# instead of showing empty cards in the browser.
if ! "$PY" - <<'PYCHECK'
import sys
try:
    import fastapi, uvicorn, psutil  # noqa: F401
except ImportError as exc:
    sys.exit(f"Missing dependencies: {exc}")
try:
    import app.main  # noqa: F401
except Exception as exc:
    sys.exit(f"Failed to import the app: {exc!r}")
PYCHECK
then
  echo "Preflight check failed. See the error above."
  exit 1
fi

echo ""
echo "MacPilot is starting: $APP_URL"
echo "Press Ctrl+C to stop the server."
echo ""

# ---------- run ------------------------------------------------------------
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8765
