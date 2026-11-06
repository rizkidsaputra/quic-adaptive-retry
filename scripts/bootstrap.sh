#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y git python3 python3-venv sysstat iproute2 tcpdump curl ca-certificates
sudo install -m 644 config/90-quic-lab.conf /etc/sysctl.d/90-quic-lab.conf
sudo sysctl -p /etc/sysctl.d/90-quic-lab.conf
mkdir -p "$HOME/opt"
if [ ! -x "$HOME/opt/go/bin/go" ]; then
  curl -fL https://go.dev/dl/go1.27.3.linux-amd64.tar.gz -o /tmp/quic-lab-go.tar.gz
  echo '65efbc80fdc1fa2cd2631cad5b481777a68e8725f34e89f50fc6ac714e379b40  /tmp/quic-lab-go.tar.gz' | sha256sum -c -
  tar -C "$HOME/opt" -xzf /tmp/quic-lab-go.tar.gz
fi
export PATH="$HOME/opt/go/bin:$PATH"
test "$(go env GOVERSION)" = go1.27.3 || { echo 'Expected go1.27.3'; exit 1; }
python3 -m venv .venv
if [ -f requirements-linux.lock ]; then
  .venv/bin/python -m pip install -r requirements-linux.lock
else
  .venv/bin/python -m pip install -r requirements.txt
fi
go mod download
go build -o bin/quic-server ./cmd/server
