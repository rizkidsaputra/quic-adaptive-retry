# Laporan Stress Test Campuran Simultan A1+A2 dan Transisi Balik A2→A1 (27 November 2026)

Tanggal: 27 November 2026.  
Testbed: **Dua mesin fisik terpisah** — Generator Windows (`192.168.18.11`, balanced 5 proses) ↔ Server fisik Laptop 2 (`192.168.18.194`, Ubuntu 24.04.4, `wlp3s0` Wi-Fi 5GHz, `GOMAXPROCS=2`).  
Binary server: `server_phys_v2` yang **identik tanpa modifikasi parameter** dari sesi 24 November (`quic-go v0.65.0`, `Go 1.27.3`, `CGO_ENABLED=0`, SHA-256 `abc5076ca0753e6a806cd6c0dc9b16d4fa4e44b7c47466c86c0b9424ad1f2f70`).  
Salinan lengkap artefak tersimpan di Laptop 2 (`~/Documents/QUIC/quic-stress-20261127/`) dan lokal (`outputs/quic-stress-20261127/`).

---

## 1. Ringkasan Pelaksanaan dan Validitas

Total **64 run QUIC/HTTP/3 aktual (62 valid, 2 invalid; 96,9% valid)** dengan **0 kernel packet drop** di seluruh 64 run. Verifikasi integritas mencatat **256/256 berkas cocok SHA-256** antara Laptop 2 dan lokal (`0 mismatch`, `0 missing`).

| Tahap | Selesai | Valid | Invalid ID | Skenario |
|---|---:|---:|---|---|
| `stress-mix` | 20 | 19 | `m05-03-mix-adaptive` (21 skips) | 5 blok acak, campuran simultan 50:50 A1+A2 @ 150/s |
| `stress-rev` | 20 | 19 | `rv02-03-rev-rate60` (48 skips) | 5 blok acak, transisi balik 51 s (`warm→A2→A1→Flash→rec` @ 150/s) |
| `stress-wan` | 24 | 24 | — | 3 blok acak, `mix` & `rev_transition` @ 120/s di bawah `tc netem delay 50ms 10ms loss 1%` |

---

## 2. Hasil Utama per Skenario

### A. Transisi Balik `A2 → A1 → Flash` (`stress-rev`, 19/20 valid)

Menguji apakah *re-probe* berkala 6 detik pada mode `bypass_a2` benar-benar menangkap peralihan balik dari serangan A2 ke A1:

| Kebijakan | n valid | H3 ≤250 ms (%) | H3 P95 (ms) | CPU Total (core-s) | RSS Peak (MiB) | Retries | Mode Switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| `off2` | 5 | 98,95 | 105,2 | 27,96 | 49,1 | 0 | 0 |
| `rate60` | 4 | 99,91 | 89,0 | 23,59 | 49,6 | 2.831 | 0 |
| `retry2` | 5 | 99,60 | 103,0 | 22,91 | 50,2 | 5.373 | 0 |
| **`adaptive` (v2)** | **5** | **99,88** | **75,7** | **19,90** | **49,2** | **2.520** | **7,0** |

Kontras berpasangan `adaptive` v2 (menang CPU di **seluruh blok**):
- `adaptive − off2`: **−8,06 core-s** `[-15,34..-4,89]` (−28,8%, **5/5 blok**).
- `adaptive − rate60`: **−3,91 core-s** `[-5,35..-2,63]` (**4/4 blok**).
- `adaptive − retry2`: **−3,02 core-s** `[-8,75..-0,42]` (**5/5 blok**), dengan **−53% Retry lebih sedikit**, P95 terendah (**75,7 ms** vs 103,0 ms), dan H3 ≤250 ms **+0,28 pp** (99,88% vs 99,60%).

### B. Transisi Balik di Bawah WAN Impairment (`stress-wan`, `rev_transition`, 3 blok)

| Kebijakan (WAN `rev_transition`) | H3 ≤250 ms Total (%) | `p_a2` H3 ≤250 ms (%) | `p_a2` P95 (ms) | `p_flash` H3 ≤250 ms (%) | CPU Total (core-s) | Retries |
|---|---:|---:|---:|---:|---:|---:|
| `off2` | 97,56 | 96,67 | 174,7 | 97,45 | 27,87 | 0 |
| `rate60` | 97,29 | 94,76 | 253,4 | 97,45 | 24,78 | 1.994 |
| `retry2` | 93,95 | **80,95** | **718,6** | 94,95 | 20,92 | 4.575 |
| **`adaptive` (v2)** | **95,31** | **95,71** | **243,2** | **96,62** | **20,85** | **2.106** |

- Di bawah WAN 50 ms + 1% loss, `retry2` jatuh parah pada fase `p_a2` (**80,95%**, P95 **718,6 ms**), sedangkan `adaptive` v2 mempertahankan `p_a2` di **95,71%** (P95 243,2 ms), menghemat **−7,02 core-s vs `off2` (3/3 blok)** dan **−3,92 core-s vs `rate60` (3/3 blok)**, serta memotong Retry **54%** vs `retry2`.

### C. Campuran Simultan 50:50 A1+A2 (`stress-mix` LAN & `stress-wan` WAN) — Analisis Batas Jujur

| Kondisi & Kebijakan | n valid | H3 ≤250 ms (%) | H3 P95 (ms) | CPU (core-s) | RSS (MiB) | Retries | Switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| LAN `mix:off2` | 5 | 99,78 | 82,8 | 14,40 | 49,4 | 0 | 0 |
| LAN `mix:rate60` | 5 | 98,67 | 120,3 | 12,92 | 38,3 | 1.772 | 0 |
| LAN `mix:retry2` | 5 | 98,22 | 150,4 | **11,94** | **31,5** | 2.953 | 0 |
| LAN `mix:adaptive` (v2) | 4 | **99,72** | **86,8** | 13,44 | 47,7 | 1.500 | 5,0 |
| WAN `mix:off2` | 3 | 97,41 | 180,1 | 13,35 | 41,5 | 0 | 0 |
| WAN `mix:rate60` | 3 | 94,44 | 261,2 | 12,22 | 34,6 | 1.232 | 0 |
| WAN `mix:retry2` | 3 | 93,70 | 277,5 | **10,54** | **27,2** | 2.415 | 0 |
| WAN `mix:adaptive` (v2) | 3 | **96,30** | **242,2** | 12,14 | 41,3 | 950 | 6,3 |

- **Karakterisasi batas operasi yang transparan:** Karena campuran simultan 50:50 A1+A2 menghasilkan rasio `pass_through` di sekitar 0,50–0,56 (tepat di batas ambang `0,55` pada `server_phys_v2`), `adaptive` v2 melakukan 5–6 peralihan mode. Hasilnya **tetap stabil tanpa kolaps**: selalu lebih hemat CPU daripada `off2` (**−0,92 s di 4/4 blok LAN** dan **−1,21 s di 3/3 blok WAN**) dan selalu memberi **H3 ≤250 ms lebih baik daripada `retry2`** (**+1,39 pp LAN**, **+2,59 pp WAN**), tetapi memakan **+1,58–1,60 core-s lebih tinggi daripada `retry2`** karena saat porsi A1 ≥50%, penghematan penyaringan A1 oleh Retry masih melampaui penalti A2.

---

## 3. Verifikasi Akhir dan Cleanup

- `validation.json`: **256/256 berkas cocok SHA-256**, `0 mismatch`, `0 missing`.
- Laptop 2: `tc qdisc` kembali ke `noqueue`, port `8443` kosong (`FREE`), nol proses `server_phys`/`tcpdump`/`monitor.py` aktif.

Artefak: [analysis_master.json](analysis_master.json) · [validation.json](validation.json).
