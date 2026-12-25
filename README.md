# QUIC Adaptive Retry (HTTP/3 & Pass-Through-Aware Controller)

Repository eksperimen dan implementasi **Pass-Through-Aware Adaptive Retry v2** untuk server **QUIC / HTTP/3** berbasis `quic-go v0.65.0` (Go 1.27.3), lengkap dengan pembangkit trafik berimbang 5 proses (`aioquic` + `h2`), validator *quality gate*, serta laporan empiris terverifikasi pada testbed **dua mesin fisik terpisah** (Wi-Fi 5 GHz & Ethernet langsung, total **253/276 run fisik valid**, **1.244/1.244 berkas mentah cocok SHA-256**, **0 kernel packet drop**).

## Ringkasan Temuan Empiris

1. **Artefak Virtualisasi I/O pada Shared-Host VM:** Pada VM VirtualBox `e1000`, biaya UDP `sendmsg` mencapai `0,740 ms/send` dan `oobConn.WritePacket` mendominasi `55–57%` CPU. Pada mesin fisik terpisah (Linux Mint 22.2 Zara / Ubuntu noble, kernel `7.0.0-38-generic`), `sendmsg` turun **55×–90×** (`0,0135 ms/send` Wi-Fi; `0,0082 ms/send` Ethernet), dan **X25519 TLS handshake (`35–41%`)** terungkap sebagai bottleneck sejati.
2. **Dilema Struktural A1 vs A2 & Kegagalan Fallback WAN:** `Always Retry` (`retry2`) menghemat CPU drastis pada serangan A1 (`−6,97 core-s`), tetapi membebani CPU pada A2 (`+2,24 s` hingga `+2,63 s`) dan menjatuhkan *Flash Crowd* WAN (`tc netem delay 50ms 10ms loss 1%`) akibat penalti 1-RTT. Sementara itu, fallback HTTP/2 sintetis turun ke **`0,0–3,33%`** pada batas deadline `≤250 ms` di WAN.
3. **Pass-Through-Aware Adaptive Retry v2 (`lab-server/cmd/server/main.go`):** Menggunakan rasio instan *token pass-through* (`admit_rate / verify_rate`) dan `complete_rate` (tick `500 ms`, *re-probe* `6 s`) untuk menghindari *delayed-feedback lag* EWMA. Pada seluruh skenario transisi maju (`A1 → A2 → Flash`) dan transisi balik (`A2 → A1 → Flash`) di LAN & WAN (Wi-Fi maupun Ethernet), `adaptive` v2 mencatat **CPU terendah di seluruh blok valid**, memangkas keputusan Retry **53–57%** dibanding `retry2`, serta menjaga *Flash Crowd* WAN dengan **0 false-positive Retry** (`98,24–98,33%` H3 `≤250 ms` vs `89,57–96,42%` pada `retry2`).
4. **Kejujuran Batas Operasi:** Pada serangan campuran simultan 50:50 A1+A2 (tepat di batas ambang `pass_through = 0,55`), `adaptive` v2 tetap stabil tanpa kolaps, lebih hemat CPU daripada `off2` dan lebih tinggi H3 `≤250 ms` daripada `retry2` (`+1,39 pp` LAN, `+2,59 pp` WAN), dengan trade-off CPU `+1,58–1,60 core-s` vs `retry2`.

## Struktur Repository

| Folder | Isi | Mesin |
|---|---|---|
| [lab-server](lab-server/README.md) | Server HTTP/3 + HTTP/2 (`quic-go v0.65.0`, `server_phys_v2`), `setup.sh`, `monitor.py`, sysctl buffer UDP, `netem.sh` | Server Linux fisik (Linux Mint 22.2 / Ubuntu 24.04) atau VM |
| [traffic-builder](traffic-builder/README.md) | Klien QUIC/HTTP/3/HTTP/2 (`aioquic` + `h2`) dan installer Windows/Linux | Generator Windows (atau Linux) |
| [experiments](experiments/README.md) | Runner terpadu `runner_http3.py`, validator `analyze_http3.py`, jadwal contoh `schedules/`, dan laporan terverifikasi `reports/` | Mesin generator |
| [tools](tools/README.md) | Helper SSH dan sinkronisasi opsional (`vm.py`) | Laptop pengelola |

## Instalasi Cepat

### 1. Server Linux (`lab-server`)

```bash
git clone https://github.com/rizkidsaputra/quic-adaptive-retry.git
cd quic-adaptive-retry
bash lab-server/setup.sh
```

Buat sertifikat ECDSA P-256 dengan SAN IP server (lihat detail di [lab-server/README.md](lab-server/README.md)).

### 2. Generator Windows (`traffic-builder`)

```powershell
git clone https://github.com/rizkidsaputra/quic-adaptive-retry.git
Set-Location quic-adaptive-retry
powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
```

## Laporan Eksperimen Terverifikasi

Ringkasan lengkap hasil eksperimen, statistik berpasangan, profil I/O, dan validasi SHA-256 tersimpan di `experiments/reports/`:

- **24 Nov 2026 — Isolasi Fisik & Decisive Test (Wi-Fi 5 GHz, 143/144 valid):** [REPORT.md](experiments/reports/2026-11-24-physical-wifi/REPORT.md) · [DECISION.md](experiments/reports/2026-11-24-physical-wifi/DECISION.md) · [validation.json](experiments/reports/2026-11-24-physical-wifi/validation.json)
- **27 Nov 2026 — Stress Test Mix 50:50 & Transisi Balik (Wi-Fi 5 GHz, 62/64 valid):** [REPORT.md](experiments/reports/2026-11-27-stress-mix-rev/REPORT.md) · [validation.json](experiments/reports/2026-11-27-stress-mix-rev/validation.json)
- **15 Des 2026 — Konfirmasi Ethernet Langsung (Cat.6 100 Mb/s, 48/68 valid):** [REPORT.md](experiments/reports/2026-12-15-ethernet-confirmation/REPORT.md) · [preflight.json](experiments/reports/2026-12-15-ethernet-confirmation/preflight.json) · [validation.json](experiments/reports/2026-12-15-ethernet-confirmation/validation.json)

Data mentah (`results/`, `*.pcap`, `*.csv`), binary kompilasi (`bin/`), private key (`*.key`, `*.pem`), dan virtual environment (`.venv/`) tidak masuk Git. Kredensial SSH tidak pernah disimpan dalam source code.
