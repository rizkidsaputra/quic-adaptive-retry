#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then
  echo "Python 3 tidak ditemukan. Pasang Python 3.11+ terlebih dahulu." >&2
  exit 1
fi

"$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
printf 'Traffic builder siap: traffic-builder/.venv/bin/python\n'
