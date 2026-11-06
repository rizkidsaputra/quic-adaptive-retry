#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-linux.lock
printf 'Traffic builder siap: traffic-builder/.venv/bin/python\n'
