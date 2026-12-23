#!/usr/bin/env bash
# Run from Finder or Terminal. No API key is needed for the local demo.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
  py=""
  for candidate in python3.12 python3.13 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; assert sys.version_info >= (3,10)' >/dev/null 2>&1; then
      py="$candidate"; break
    fi
  done
  if [[ -z "$py" ]]; then
    echo "Python 3.10 or newer is required. Install Python 3.12 from https://www.python.org/downloads/ and retry."
    exit 1
  fi
  echo "Creating a virtual environment using $py..."
  "$py" -m venv .venv
fi

echo "Installing project dependencies (first launch can take a few minutes)..."
.venv/bin/python -m pip install -r requirements.txt
port="${PORT:-8000}"
export PORT="$port"
export MCP_INTERNAL_URL="http://127.0.0.1:$port/mcp"
export PUBLIC_BASE_URL="http://127.0.0.1:$port"
echo
echo "Starting Twiggy Genie. Keep this Terminal window open."
echo "Once startup completes, open http://127.0.0.1:$port in Chrome."
echo "Press Control-C to stop."
echo
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$port"
