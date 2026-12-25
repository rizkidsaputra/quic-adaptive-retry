#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

OS="$(uname -s)"
ARCH="$(uname -m)"

# 1. Pasang paket sistem jika memakai Ubuntu/Debian dan apt-get tersedia
if [ "$OS" = "Linux" ] && command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y git python3 python3-venv sysstat iproute2 tcpdump curl ca-certificates openssl ethtool
elif [ "$OS" = "Linux" ]; then
  echo "Catatan: bukan Debian/Ubuntu. Pastikan git, python3, openssl, iproute2, dan tcpdump sudah terpasang."
fi

# 2. Naikkan batas buffer UDP di Linux agar quic-go tidak memberi peringatan
if [ "$OS" = "Linux" ] && [ -f config/90-quic-lab.conf ] && command -v sysctl >/dev/null 2>&1; then
  if sudo -n true 2>/dev/null || [ "${EUID:-$(id -u)}" -eq 0 ]; then
    sudo install -m 644 config/90-quic-lab.conf /etc/sysctl.d/90-quic-lab.conf
    sudo sysctl -p /etc/sysctl.d/90-quic-lab.conf
  else
    echo "Catatan: melewati pengaturan sysctl buffer UDP (butuh sudo)."
  fi
fi

# 3. Gunakan Go yang sudah ada di PATH atau ~/opt/go, atau unduh Go 1.27.3 untuk Linux x86_64
if [ -x "$HOME/opt/go/bin/go" ]; then
  export PATH="$HOME/opt/go/bin:$PATH"
fi

if ! command -v go >/dev/null 2>&1; then
  if [ "$OS" = "Linux" ] && [ "$ARCH" = "x86_64" ]; then
    mkdir -p "$HOME/opt"
    curl -fL https://go.dev/dl/go1.27.3.linux-amd64.tar.gz -o /tmp/quic-lab-go.tar.gz
    echo '65efbc80fdc1fa2cd2631cad5b481777a68e8725f34e89f50fc6ac714e379b40  /tmp/quic-lab-go.tar.gz' | sha256sum -c -
    tar -C "$HOME/opt" -xzf /tmp/quic-lab-go.tar.gz
    export PATH="$HOME/opt/go/bin:$PATH"
  else
    echo "Go tidak ditemukan untuk ${OS}/${ARCH}. Pasang Go 1.24+ dari https://go.dev/dl/ lalu jalankan ulang skrip ini." >&2
    exit 1
  fi
fi

echo "Memakai $(go version)"
go mod download
go mod verify
mkdir -p bin

OUT_BIN="bin/quic-server"
case "$OS" in
  MINGW*|MSYS*|CYGWIN*) OUT_BIN="bin/quic-server.exe" ;;
esac

CGO_ENABLED=0 go build -o "$OUT_BIN" ./cmd/server
echo "Build selesai: lab-server/${OUT_BIN}"

if [ ! -f lab.crt ] || [ ! -f lab.key ]; then
  if command -v openssl >/dev/null 2>&1; then
    bash ./gen-cert.sh 127.0.0.1
  else
    echo "Sertifikat belum dibuat. Jalankan: bash lab-server/gen-cert.sh <IP_SERVER>"
  fi
fi
