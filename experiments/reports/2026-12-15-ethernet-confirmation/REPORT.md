# Laporan Uji Konfirmasi Ethernet QUIC/HTTP/3 (15 Desember 2026)

Tanggal: 15 Desember 2026.  
Testbed: **Dua mesin fisik terpisah via kabel patch Ethernet langsung (Vention Cat.6 UTP)** — Generator Windows (`192.168.33.1`, interface `Ethernet` *Realtek PCIe GbE*, balanced 5 proses) ↔ Server fisik Laptop 2 ThinkPad X270 (`192.168.33.2`, interface `enp0s31f6`, CPU `Intel Core i5-7300U @ 2.60GHz`, 4 vCPU, `GOMAXPROCS=2`).  
**Koreksi OS & Link Terukur (`preflight.json`):**
- **OS Laptop 2:** **`Linux Mint 22.2 (Zara)`** (`UBUNTU_CODENAME=noble`, bukan Ubuntu 24.04 — Ubuntu 24.04 adalah VM VirtualBox), kernel **`7.0.0-38-generic`** (`#38~24.04.4-Ubuntu SMP PREEMPT_DYNAMIC`).
- **Link Ethernet (`ethtool enp0s31f6` & Windows `Get-NetAdapter`):** Ternegosiasi pada **`100Mb/s Full Duplex`** (`Link detected: yes`), bukan 1000 Mb/s. Beban uji QUIC (~2 Mbps) tetap <2% kapasitas tautan dan terisolasi penuh dari *jitter* nirkabel Wi-Fi.
- **Binary server:** `server_phys_v2` yang **identik tanpa perubahan parameter** dari sesi 24 & 27 November 2026 (`quic-go v0.65.0` upstream, `Go 1.27.3`, `CGO_ENABLED=0`, SHA-256 `abc5076ca0753e6a806cd6c0dc9b16d4fa4e44b7c47466c86c0b9424ad1f2f70`). Sertifikat TLS ECDSA P-256 (`prime256v1`) baru dibuat khusus untuk SAN `IP:192.168.33.2`.

Salinan artefak lengkap tersimpan lokal di `outputs/quic-ethernet-20261215/` dan di Laptop 2 `~/Documents/QUIC/quic-ethernet-20261215/`.

---

## 1. Ringkasan Pelaksanaan dan Validitas

Total **68 run QUIC/HTTP/3 aktual (48 valid, 20 invalid; 70,6% valid)** dan **6 run mikrobenchmark UDP `sendto`**, dengan **0 *kernel packet drop*** di seluruh 68 run. Verifikasi integritas mencatat **410/410 berkas mentah cocok SHA-256** antara Laptop 2 dan lokal (`0 mismatch`, `0 missing`).

| Tahap | Selesai | Valid | Invalid ID | Skenario |
|---|---:|---:|---|---|
| `eth-iobench` | 6 | 6 | — | Mikrobenchmark UDP `sendto` 900 datagram × 1.200 B (`eth_to_win` vs `loopback`) |
| `eth-lan-fwd` | 12 | 11 | `ef03-02-fwd-rate60` (21 skips) | LAN bersih (`fq_codel`), transisi maju 47 s (`warm→A1→A2→Flash→rec` @ 150/s) |
| `eth-lan-rev` | 12 | 10 | `er02-01-rev-retry2` (14 skips), `er02-02-rev-rate60` (11 skips, lag95 27,8 ms) | LAN bersih (`fq_codel`), transisi balik 51 s (`warm→A2→A1→Flash→rec` @ 150/s) |
| `eth-wan-fwd` | 12 | 9 | `ewf01-02-fwd-rate60` (28 skips, lag95 46,8 ms), `ewf02-01-fwd-retry2` (24 skips), `ewf03-01-fwd-off2` (12 skips) | WAN `tc netem delay 50ms 10ms loss 1%` pada `enp0s31f6`, transisi maju 47 s @ 120/s |
| `eth-wan-rev` | 20 | 8 | Blok 2–5 (`ewr02-02..04`, `ewr03-01..03`, `ewr04-02..04`, `ewr05-01,03,04`) | WAN `tc netem` pada `enp0s31f6`, transisi balik 51 s @ 120/s (3 blok awal + 2 blok utuh tambahan `ewr04/05`) |
| `eth-wan-flash` | 12 | 10 | `ewfl01-01-flash-adaptive` (22 skips), `ewfl01-02-flash-off2` (24 skips, lag95 79,8 ms) | WAN `tc netem` pada `enp0s31f6`, *Flash Crowd* murni 60 h3/s (25 s) |

> **Catatan transparansi validitas (`eth-wan-rev`):** Pada tahap `eth-wan-rev` (durasi 51 s, laju 120/s, `recv_timeout_s=1.2`), blok 2–3 mengalami `generator_skip` di sisi `asyncio` Windows sehingga ditambahkan 2 blok acak utuh (`ewr04` & `ewr05`) tanpa menghapus data awal. Hasil akhir `eth-wan-rev` memiliki **8/20 run valid** (1 blok berpasangan penuh `ewr01`, serta rata-rata grup `adaptive` n=3, `retry2` n=2, `rate60` n=2, `off2` n=1). Seluruh run invalid tetap disimpan dan tidak dibuang diam-diam.

---

## 2. Mikrobenchmark UDP (`eth-iobench.json`)

| Lingkungan & Path | Blok | `cpu_ms_per_send` (rata-rata) | `wall_ms_per_send` (rentang) | Perbandingan vs VM `e1000` |
|---|---:|---:|---|---|
| VM VirtualBox `e1000` (`host-path`, 13 Nov) | 4 | 0,740 ms | — | Baseline artefak virtualisasi |
| Laptop 2 Wi-Fi 5 GHz (`wifi_to_win`, 24 Nov) | 3 | 0,0135 ms | 0,1214–0,2177 ms | ~55× lebih cepat |
| **Laptop 2 Ethernet (`eth_to_win`, 15 Des)** | **3** | **0,0082 ms** (`0,0047–0,0110`) | **0,0937–0,0957 ms** | **~90× lebih cepat (wall sangat stabil)** |
| Laptop 2 `loopback` (`sendto` 127.0.0.1, 15 Des) | 3 | 0,0279 ms | 0,0242–0,0306 ms | *Unconnected `sendto` memicu softirq ICMP port unreachable lokal* |

---

## 3. Hasil Utama Ethernet per Tahap

### A. LAN Ethernet (`eth-lan-fwd` 11/12 valid & `eth-lan-rev` 10/12 valid)

Pada tautan kabel LAN, **100,00% seluruh run valid (21/21 run)** pada semua kebijakan mencapai **H3 ≤ 250 ms = 100,00%**, **H3 ≤ 500 ms = 100,00%**, dan **Fallback ≤ 250 ms = 100,00%**.

| Tahap & Kebijakan | n valid | H3 ≤250 ms (%) | H3 P95 (ms) | CPU Total (core-s) | RSS Peak (MiB) | Retries | Switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| LAN Fwd `off2` | 3 | 100,00 | 38,1 | 27,41 | 49,1 | 0 | 0,0 |
| LAN Fwd `rate60` | 2 | 100,00 | 45,7 | 23,04 | 49,1 | 2.430 | 0,0 |
| LAN Fwd `retry2` | 3 | 100,00 | 52,0 | 21,57 | 49,6 | 4.730 | 0,0 |
| **LAN Fwd `adaptive` (v2)** | **3** | **100,00** | **42,4** | **20,49** | **48,9** | **2.081** | **6,0** |
| LAN Rev `off2` | 3 | 100,00 | 40,9 | 30,48 | 49,1 | 0 | 0,0 |
| LAN Rev `rate60` | 2 | 100,00 | 62,0 | 25,41 | 49,4 | 2.830 | 0,0 |
| LAN Rev `retry2` | 2 | 100,00 | 64,4 | 24,07 | 49,0 | 5.370 | 0,0 |
| **LAN Rev `adaptive` (v2)** | **3** | **100,00** | **52,1** | **22,24** | **49,0** | **2.513** | **7,0** |

Kontras berpasangan CPU `adaptive` v2 pada LAN (menang di **100% blok valid**):
- **LAN Forward (`A1 → A2 → Flash`):** vs `off2` **−6,92 core-s** `[−8,11..−5,21]` (3/3), vs `rate60` **−2,55 core-s** `[−2,76..−2,33]` (2/2), vs `retry2` **−1,08 core-s** `[−1,71..−0,66]` (3/3) dengan P95 **−9,56 ms** dan **−56,0% Retry**.
- **LAN Reverse (`A2 → A1 → Flash`):** vs `off2` **−8,24 core-s** `[−9,32..−7,41]` (3/3), vs `rate60` **−2,63 core-s** `[−2,77..−2,49]` (2/2), vs `retry2` **−1,30 core-s** `[−1,38..−1,21]` (2/2) dengan P95 **−12,94 ms** dan **−53,2% Retry**.

### B. WAN Ethernet (`tc netem delay 50ms 10ms loss 1%` pada `enp0s31f6`)

| Tahap & Kebijakan | n valid | H3 ≤250 ms (%) | H3 P95 (ms) | FB ≤250 ms (%) | CPU Total (core-s) | Retries | Switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| WAN Fwd `off2` | 2 | 99,35 | 142,7 | 1,39 | 25,83 | 0 | 0,0 |
| WAN Fwd `rate60` | 2 | 98,75 | 197,1 | 0,83 | 22,97 | 1.713 | 0,0 |
| WAN Fwd `retry2` | 2 | 96,55 | 226,2 | 0,00 | 20,49 | 4.023 | 0,0 |
| **WAN Fwd `adaptive` (v2)** | **3** | **98,85** | **191,2** | **1,30** | **19,64** | **1.757** | **6,0** |
| WAN Rev `off2` | 1 | 98,60 | 148,8 | 0,50 | 29,56 | 0 | 0,0 |
| WAN Rev `rate60` | 2 | 95,12 | 206,4 | 0,50 | 21,97 | 1.642 | 0,0 |
| WAN Rev `retry2` | 2 | 95,76 | 233,1 | 0,00 | 23,15 | 4.551 | 0,0 |
| **WAN Rev `adaptive` (v2)** | **3** | **98,60** | **202,3** | **0,50** | **21,40** | **2.103** | **7,0** |
| WAN Flash `off2` | 2 | 98,70 | 145,1 | 3,33 | 11,10 | 0 | 0,0 |
| WAN Flash `rate60` | 3 | 98,36 | 181,5 | 2,59 | 8,74 | 61 | 0,0 |
| WAN Flash `retry2` | 3 | 96,42 | 228,7 | 0,00 | 10,16 | 1.255 | 0,0 |
| **WAN Flash `adaptive` (v2)** | **2** | **98,24** | **171,1** | **0,56** | **10,85** | **0** | **2,0** |

*(Catatan: nilai CPU `rate60` WAN Flash dipengaruhi 1 run ber-CPU rendah `ewfl02-01` = 4,49 s dengan 116 sampel utuh dan seluruh 1.080 permintaan selesai akibat variasi penjadwalan/scaling CPU Laptop 2; metrik utama tahap *Flash Crowd* WAN adalah H3 ≤ 250 ms dan P95).*

Kontras berpasangan kunci di bawah WAN `netem`:
- **WAN Forward (`n=2` berpasangan):** `adaptive` mencatat CPU terendah di seluruh pasangan: **−6,50 core-s** vs `off2` (2/2), **−3,08 core-s** vs `rate60` (2/2), **−0,80 core-s** vs `retry2` (2/2); sekaligus mengalahkan `retry2` pada H3 ≤ 250 ms sebesar **+2,26 pp** dan memangkas P95 **−33,23 ms** (2/2).
- **WAN Reverse (`ewr01`, `n=1` berpasangan; plus rata-rata grup n=3 vs n=2/1):** pada blok berpasangan penuh `ewr01`, `adaptive` menghemat **−8,16 s** vs `off2`, **−3,28 s** vs `rate60`, **−1,54 s** vs `retry2`, serta menaikkan H3 ≤ 250 ms **+2,44 pp** vs `retry2` (P95 **−23,08 ms**).
- **WAN Flash (`n=2` berpasangan `ewfl02/03`):** `adaptive − retry2` menaikkan H3 ≤ 250 ms **+2,04 pp** `[+1,94..+2,13]` (2/2), memangkas P95 **−62,57 ms** `[−76,25..−48,88]` (2/2), dengan **0 false-positive Retry** vs 1.255 pada `retry2`.
- **Fallback HTTP/2 sintetis di WAN:** tetap **`0,00–3,33%`** di bawah batas 250 ms pada semua tahap WAN, mengonfirmasi bahwa fallback ke HTTP/2 tidak dapat menyelamatkan deadline 250 ms di jaringan ber-RTT WAN.

---

## 4. Perbandingan Langsung Ethernet vs Wi-Fi 5 GHz (24 & 27 Nov)

Perbandingan *apples-to-apples* memakai `server_phys_v2` identik (`GOMAXPROCS=2`) menunjukkan dua kesimpulan krusial:

| Kondisi & Kebijakan | H3 ≤250 ms Eth (%) | H3 ≤250 ms Wi-Fi (%) | P95 Eth (ms) | P95 Wi-Fi (ms) | CPU Eth (s) | CPU Wi-Fi (s) |
|---|---:|---:|---:|---:|---:|---:|
| **LAN Fwd `off2`** | **100,00** (n=3) | 95,21 (n=5) | **38,1** | 323,4 | 27,41 | 24,80 |
| **LAN Fwd `retry2`** | **100,00** (n=3) | 99,67 (n=5) | **52,0** | 119,8 | 21,57 | 21,06 |
| **LAN Fwd `adaptive`** | **100,00** (n=3) | 96,55 (n=5) | **42,4** | 158,0 | **20,49** | **19,09** |
| **LAN Rev `off2`** | **100,00** (n=3) | 98,95 (n=5) | **40,9** | 105,2 | 30,48 | 27,96 |
| **LAN Rev `retry2`** | **100,00** (n=2) | 99,60 (n=5) | **64,4** | 103,0 | 24,07 | 22,91 |
| **LAN Rev `adaptive`** | **100,00** (n=3) | 99,88 (n=5) | **52,1** | 75,7 | **22,24** | **19,90** |
| **WAN Fwd `off2`** | 99,35 (n=2) | 97,70 (n=3) | 142,7 | 163,8 | 25,83 | 25,35 |
| **WAN Fwd `retry2`** | 96,55 (n=2) | 94,80 (n=3) | 226,2 | 263,2 | 20,49 | 20,77 |
| **WAN Fwd `adaptive`** | **98,85** (n=3) | 94,40 (n=3) | **191,2** | 252,4 | **19,64** | **19,39** |
| **WAN Rev `retry2`** | 95,76 (n=2) | 93,95 (n=3) | 233,1 | 275,8 | 23,15 | 20,92 |
| **WAN Rev `adaptive`** | **98,60** (n=3) | 95,31 (n=3) | **202,3** | 235,8 | **21,40** | **20,85** |
| **WAN Flash `retry2`** | 96,42 (n=3) | 89,57 (n=3) | 228,7 | 424,3 | 10,16 | 10,90 |
| **WAN Flash `adaptive`** | **98,24** (n=2) | **98,33** (n=3) | **171,1** | **173,5** | 10,85 | 10,57 |

1. **Hilangnya artefak *jitter* Wi-Fi:** Pada LAN Wi-Fi (`phys-trans-v2`), `adaptive` v2 dan `off2` masing-masing sempat turun ke 96,55% dan 95,21% akibat satu blok *spike* nirkabel (`v2b04` 84,17% & `v2b03` 86,79%). Pada kabel Ethernet, **seluruh 21/21 run valid LAN mencapai 100,00% H3 ≤ 250 ms** dan P95 turun ~2–3× lebih ketat (`42,4–52,1 ms` vs `75,7–158,0 ms`).
2. **Konsistensi keunggulan `adaptive` v2:** Tanpa *jitter* Wi-Fi, `adaptive` v2 tetap menjadi kebijakan dengan **CPU terendah di seluruh skenario transisi maju maupun transisi balik (LAN & WAN)**, memangkas keputusan Retry **53–56%**, serta mempertahankan **H3 ≤ 250 ms dan P95 lebih unggul daripada `retry2` di seluruh skenario WAN** (`+2,26 pp` WAN Forward, `+2,44 pp` blok berpasangan / `+2,85 pp` mean grup WAN Reverse, `+2,04 pp` WAN Flash).

---

## 5. Verifikasi Akhir, Integritas, dan Cleanup (`validation.json`)

- **Integritas berkas:** **410/410 berkas mentah cocok SHA-256** (`wire.pcap`, `capture.log`, `server.log`, `resources.csv`, `admission.json`, `run.json`, `eth-iobench.json`, `lab.crt`) antara Laptop 2 dan lokal (`0 mismatch`, `0 missing`).
- **Kernel packet drops:** **`0`** di seluruh 68 run (`eth-lan-fwd`, `eth-lan-rev`, `eth-wan-fwd`, `eth-wan-rev`, `eth-wan-flash`).
- **Kredensial:** `credential_hits` mencatat 6 pencocokan numerik sub-detik pada kolom float `start_unix` di 3 file CSV (`requests.csv` + `shard-*.csv` yang merupakan kebetulan angka timestamp UNIX); **0 kemunculan kredensial** pada seluruh skrip, log, JSON, konfigurasi, maupun dokumentasi.
- **State akhir Laptop 2:** `tc qdisc show dev enp0s31f6` pulih ke `fq_codel`, port `8443` kosong (`PORT8443=FREE`), dan nol proses `server_phys`/`tcpdump`/`monitor.py` aktif (`PROCS=NONE`).

Artefak: [analysis_master.json](analysis_master.json) · [validation.json](validation.json) · [preflight.json](preflight.json) · [eth-iobench.json](eth-iobench.json).
