#!/usr/bin/env bash
# This helper restores the fq_codel defaults observed on this Ubuntu lab VM.
set -euo pipefail
action=${1:-status}
iface=${2:-enp0s8}
[[ "$iface" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Invalid interface'; exit 1; }
state="/run/quic-lab-netem-$iface"
restore() {
  tc qdisc replace dev "$iface" root fq_codel limit 10240 flows 1024 quantum 1514 target 5ms interval 100ms memory_limit 32Mb ecn drop_batch 64
}
case "$action" in
 status) tc -s qdisc show dev "$iface" ;;
 on)
  [[ $EUID -eq 0 ]] || { echo 'Run using sudo'; exit 1; }
  delay=${3:-25}; loss=${4:-1}
  python3 - "$delay" "$loss" <<'PY'
import sys
delay, loss=map(float,sys.argv[1:])
assert 0 <= delay <= 500 and 0 <= loss <= 10, 'delay 0..500 ms; loss 0..10 percent'
PY
  before=$(tc qdisc show dev "$iface")
  [[ "$before" == 'qdisc fq_codel '* && "$before" == *'limit 10240p flows 1024 quantum 1514 target 5ms interval 100ms memory_limit 32Mb ecn drop_batch 64'* ]] || { echo 'Expected original Ubuntu fq_codel defaults; inspect manually'; exit 1; }
  mkdir -m 700 "$state"
  printf '%s\n' "$before" > "$state/before.txt"
  trap 'restore; rm -f "$state/before.txt"; rmdir "$state"' ERR
  tc qdisc replace dev "$iface" root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
  tc qdisc add dev "$iface" parent 1:3 handle 30: netem delay "${delay}ms" loss "${loss}%"
  tc filter add dev "$iface" protocol ip parent 1: prio 1 u32 match ip protocol 17 0xff match ip sport 4433 0xffff flowid 1:3
  trap - ERR
  tc -s qdisc show dev "$iface"
  ;;
 off)
  [[ $EUID -eq 0 ]] || { echo 'Run using sudo'; exit 1; }
  [[ -d "$state" ]] || { echo 'No netem state owned by this helper'; exit 1; }
  restore
  rm -f "$state/before.txt"
  rmdir "$state"
  tc qdisc show dev "$iface"
  ;;
 *) echo 'Usage: sudo bash lab-server/netem.sh on|off|status [interface] [delay_ms] [loss_percent]'; exit 1 ;;
esac
