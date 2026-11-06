#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="results/loopback-check-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"
./bin/quic-server -listen 127.0.0.1:4434 -policy always -metrics "$out/server.csv" >"$out/server.log" 2>&1 &
pid=$!
cleanup() { kill -INT "$pid" 2>/dev/null || true; wait "$pid" || true; }
trap cleanup EXIT
sleep 1
kill -0 "$pid"
grep ready "$out/server.log"
.venv/bin/python lab/traffic.py --host 127.0.0.1 --port 4434 --kind legit --rate 2 --duration 3 --output "$out/legit.csv"
printf 'Loopback check output: %s\n' "$out"
