#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

IP="${1:-127.0.0.1}"
DAYS="${2:-30}"

if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl tidak ditemukan. Pasang openssl terlebih dahulu." >&2
  exit 1
fi

openssl ecparam -name prime256v1 -genkey -noout -out lab.key
openssl req -new -x509 -key lab.key -out lab.crt -days "$DAYS" \
  -subj "/CN=quic-lab" \
  -addext "subjectAltName=IP:${IP}"

echo "Sertifikat siap di lab-server/lab.crt dan lab-server/lab.key (SAN IP: ${IP})"
