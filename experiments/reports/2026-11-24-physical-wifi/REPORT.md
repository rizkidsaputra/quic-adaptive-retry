# Laporan Eksperimen Isolasi Fisik dan Decisive Test QUIC/HTTP/3 (24 November 2026)

Tanggal: 24 November 2026.  
Testbed: **Dua mesin fisik terpisah** — Generator Windows (`192.168.18.11`, balanced 5 proses, Python `aioquic` + `h2`) ↔ Server fisik Laptop 2 ThinkPad X270 (`192.168.18.194`, Ubuntu 24.04.4, Intel i5-7300U, `wlp3s0` Wi-Fi 5GHz, `GOMAXPROCS=2`).  
Server: `quic-go v0.65.0` upstream dibangun dengan `Go 1.27.3` (`CGO_ENABLED=0`, `go mod verify` lulus), sertifikat ECDSA P-256 baru dengan SAN IP.  
Salinan lengkap artefak tersimpan di Laptop 2 (`~/Documents/QUIC/quic-physical-20261124/`) dan lokal (`outputs/quic-physical-20261124/`).

---

## 1. Ringkasan Pelaksanaan dan Validitas

Total **144 run QUIC/HTTP/3 aktual (143 valid, 1 invalid; 99,3% valid)** dan **6 run mikrobenchmark UDP `sendmsg`**, dengan **0 kernel packet drop** di seluruh 144 run. Verifikasi integritas mencatat **578/578 berkas SHA-256 cocok** antara Laptop 2 dan lokal (`0 mismatch`, `0 missing`).

| Tahap | Selesai | Valid | Invalid ID | Tujuan |
|---|---:|---:|---|---|
| `phys-cal` | 3 | 3 | — | Kalibrasi awal & smoke fisik (sebelum perbaikan sampling PID `monitor.py`) |
| `phys-prof` | 5 | 5 | — | Profiling CPU (`go tool pprof`) & skrining beban 90/150/240/s |
| `phys-rep` | 45 | 44 | `r02-03-benign-rate60` (lag/skip) | Replikasi 5 blok acak (`benign`, `a1`, `a2` @ 90/s × `off2`, `retry2`, `rate60`) |
| `phys-high` | 15 | 15 | — | Replikasi 5 blok acak `a2` @ 150/s × `off2`, `retry2`, `rate60` |
| `phys-trans` | 20 | 20 | — | Transisi 47 s (`warm→A1→A2→Flash→rec`, 150/s) — mengungkap bug lag EWMA pada `adaptive` v1 |
| `phys-trans-v2` | 20 | 20 | — | Transisi 47 s (5 blok acak) dengan `server_phys_v2` (*token pass-through* `adaptive` v2) |
| `phys-impair` | 36 | 36 | — | Fairness WAN (`tc netem delay 50ms 10ms loss 1%`, 3 blok × `benign`/`flash`/`transition`) |
| `phys-iobench` | 6 | 6 | — | Mikrobenchmark UDP `sendmsg` 900 datagram/run (`wifi_to_win` vs `loopback`) |

---

## 2. Temuan 1 — Isolasi Fisik Membongkar Artefak Virtualisasi I/O

Perbandingan langsung antara VM VirtualBox (13 November, `quic-go v0.65.0`, `GOMAXPROCS=2`) dan server fisik Laptop 2 (`GOMAXPROCS=2`) menunjukkan perbedaan struktural yang sangat tajam:

1. **Mikrobenchmark UDP `sendmsg` (`phys-iobench.json`):**
   - VM VirtualBox `e1000` (13 Nov): `host-path` = **0,740 ms/send**, `loopback` = **0,373 ms/send**.
   - Laptop 2 fisik (24 Nov): `wifi_to_win` = **0,0135 ms/send** (~55× lebih cepat), `loopback` = **0,0064 ms/send** (~58× lebih cepat).
2. **Profiling CPU (`phys-prof`, `go tool pprof -top -cum`):**
   - Pada VM VirtualBox (13 Nov, A2 90/s `retry2`): `oobConn.WritePacket` mendominasi **55,06–57,46%** CPU (total sampled ~22,5–23,1 s), sementara `TLSHandshakeContext` hanya **10,89–11,23%**.
   - Pada Laptop 2 fisik (24 Nov, `p03-a2-retry2-90`): **`crypto/tls.(*Conn).HandshakeContext` menjadi bottleneck utama sebesar 35,22%** (didominasi `x25519ScalarMult` 17,84% + `x25519.GenerateKey`), sedangkan **`oobConn.WritePacket` turun drastis menjadi hanya 13,08%** (total sampled 10,93 s). Pada 150/s (`p04`) dan 240/s (`p05`), `TLSHandshakeContext` tetap dominan (35,15% dan 36,62%) vs `WritePacket` (13,30% dan 14,46%).
3. **Implikasi pada Replikasi 90/s (`phys-rep`, 5 blok) dan 150/s (`phys-high`, 5 blok):**
   - Penurunan drastis H3 ≤250 ms pada A2 90/s `retry2` di VM (85,78%) **tidak terulang** di server fisik (`phys-rep` A2 `retry2` = **99,33%**, sama dengan `off2` **99,33%**; selisih berpasangan **0,00 pp** `[-1,11..+1,11]`). Pada A2 150/s (`phys-high`), `retry2` masih 95,11% vs `off2` 96,22% (selisih −1,11 pp).
   - **Namun dilema CPU A1 vs A2 100% tetap nyata pada perangkat keras fisik:**
     - **A1 90/s (`phys-rep`):** `retry2 − off2` menghemat **−6,97 core-s** `[-7,34..-6,71]` (3,59 vs 10,56 core-s, menang di **5/5 blok**) dan menurunkan RSS peak **−55,5%** (15,36 vs 34,55 MiB).
     - **A2 90/s (`phys-rep`):** `retry2 − off2` menambah **+2,24 core-s** `[+2,08..+2,80]` (12,81 vs 10,57 core-s, lebih boros di **5/5 blok**).
     - **A2 150/s (`phys-high`):** `retry2 − off2` menambah **+2,63 core-s** `[+1,74..+3,38]` (16,65 vs 14,02 core-s, lebih boros di **5/5 blok**).

---

## 3. Temuan 2 — Skenario Transisi Beban (`A1 → A2 → Flash`) dan Pitfall Umpan Balik Tertunda

### A. Pitfall `adaptive` v1 (`phys-trans`, 20/20 valid)
Pada `server_phys` v1 yang memakai EWMA `admit_rate` dan `fail_rate` (idle timeout 2 s), saat `p_a1` dimulai (`t=9,5 s`), Retry langsung menyaring 95% A1 (`admit_rate` turun dari 156/s menjadi 8/s pada `t=10,0 s`). Namun karena EWMA `admit_rate` masih tinggi akibat lag tick sebelumnya (`82/s`), *controller* salah mengira kondisi itu sebagai A2 dan langsung mematikan Retry (`retries` rata-rata hanya 133, CPU tetap boros 24,46 core-s). Ini menjadi temuan teknis penting tentang *delayed-feedback / EWMA-lag confounding* pada pengendali adaptif QUIC.

### B. Evaluasi `adaptive` v2 berbasis *Token Pass-Through Ratio* (`phys-trans-v2`, 20/20 valid)
`server_phys_v2` mengganti sinyal lag EWMA dengan **rasio instan *token pass-through* (`admit_rate / verify_rate`)** dan laju penyelesaian (`complete_rate`):
- Jika `retryActive=true` dan `pass_through < 0,55` → Retry efektif menyaring **A1** (pertahankan Retry).
- Jika `retryActive=true`, `pass_through >= 0,55`, dan `complete_rate < 25/s` → penyerang lolos token tanpa selesai (**A2**; matikan Retry dan *re-probe* berkala tiap 6 s).
- Jika `complete_rate >= 30/s` dan rasio selesai `>= 0,55` → **Flash Crowd sah** (matikan Retry).

Hasil 5 blok acak (`phys-trans-v2`, 150/s A1 → 150/s A2 → 60/s Flash):

| Kebijakan | n valid | CPU Total (core-s) | RSS Peak (MiB) | Retries | H3 ≤250 ms Total (%) | H3 P95 Total (ms) |
|---|---:|---:|---:|---:|---:|---:|
| `off2` | 5 | 24,80 | 49,58 | 0 | 95,21 | 323,4 |
| `rate60` | 5 | 22,73 | 49,36 | 2.433 | 99,43 | 112,8 |
| `retry2` | 5 | 21,06 | 49,88 | 4.733 | 99,67 | 124,9 |
| **`adaptive` (v2)** | **5** | **19,09** | **49,30** | **2.077** | **96,55** | **158,0** |

Kontras berpasangan CPU `adaptive` v2 (5/5 blok konsisten lebih hemat):
- `adaptive − off2`: **−5,71 core-s** `[-6,97..-4,89]` (−23,0%, menang **5/5 blok**).
- `adaptive − rate60`: **−3,63 core-s** `[-4,72..-2,31]` (−16,0%, menang **5/5 blok**).
- `adaptive − retry2`: **−1,97 core-s** `[-3,07..-0,41]` (−9,4%, menang **5/5 blok**) dengan **−56% keputusan Retry lebih sedikit**.
- Catatan transparansi varians Wi-Fi: 4 dari 5 blok `adaptive` mencapai H3 ≤250 ms sebesar 98,93–100,0%, sedangkan 1 blok (`v2b04`) mengalami lonjakan latensi sesaat Wi-Fi (84,17%), serupa dengan `off2` pada blok `v2b03` (86,79%).

---

## 4. Temuan 3 — Fairness di Bawah Impairment WAN (`tc netem delay 50ms 10ms loss 1%`, `phys-impair`, 36/36 valid)

Di bawah RTT WAN realistis (~105 ms pulang-pergi) + loss 1%, dua temuan kritis muncul:

1. **HTTP/2 Fallback Sintetis Gagal Menjaga Deadline 250 ms (`0,0%` di hampir semua run):**
   Karena fallback menunggu H3 selama 100 ms lalu memulai TCP+TLS+H2 (≥2 RTT), total waktu melewati 250 ms. Artinya, pada jaringan WAN dengan deadline ketat, **ketahanan langsung HTTP/3 tidak dapat digantikan begitu saja oleh fallback**.
2. **Dampak 1-RTT Ekstra pada *Flash Crowd* Sah (60 h3/s, 3 blok):**

| Kebijakan (`flash` WAN) | H3 ≤250 ms (%) | H3 ≤500 ms (%) | H3 P95 (ms) | Retries | CPU (core-s) |
|---|---:|---:|---:|---:|---:|
| `off2` | 97,96 | 99,97 | 168,0 | 0 | 10,75 |
| `retry2` | **89,57** | 97,65 | **424,3** | 1.260 | 10,90 |
| `rate60` | 96,17 | 99,91 | 206,7 | 62 | 10,72 |
| **`adaptive` (v2)** | **98,33** | **100,00** | **173,5** | **0** | **10,57** |

- Kontras berpasangan `flash` WAN: `adaptive − retry2` menaikkan H3 ≤250 ms sebesar **+8,77 pp** `[+2,59..+19,44]` (menang **3/3 blok**) dan memangkas P95 sebesar **−250,8 ms** `[-602,6..-34,2]` (menang **3/3 blok**), dengan **0 false-positive Retry**.
- Kontras berpasangan `transition` WAN (3 blok): `adaptive` v2 kembali mencatat **CPU terendah di 3/3 blok** (**19,39 core-s** vs `retry2` 20,77, `rate60` 23,34, `off2` 25,35; penghematan **−5,96 core-s vs `off2`**, **−3,95 vs `rate60`**, **−1,38 vs `retry2`**), sambil memangkas Retry **57%** vs `retry2` (1.735 vs 4.032).

---

## 5. Verifikasi Akhir dan Batas

- **Integritas & Cleanup (`validation.json`):** 578/578 berkas cocok SHA-256 antara Laptop 2 dan lokal; `tc qdisc` Laptop 2 pulih ke `noqueue`, VM tetap `fq_codel`, port `8443` kosong di kedua mesin, nol proses `server_phys`/`tcpdump`/`monitor.py` tertinggal.
- **Batas yang tetap berlaku:** Jaringan fisik menggunakan Wi-Fi 5GHz (memiliki jitter/spike sesaat yang tampak pada 1–2 blok individual); workload masih 1 IP sumber (NAT/multi-IP belum diuji), koneksi selalu baru (belum ada *connection reuse*), payload 12 byte, serta belum menguji `adaptive` v2 terhadap serangan *mix* A1+A2 simultan 50:50 atau laju jauh di atas 150/s. Tidak ada klaim SLA produksi atau ROI rupiah.

Artefak lengkap: [analysis_master.json](analysis_master.json) · [validation.json](validation.json) · [phys-iobench.json](phys-iobench.json) · [DECISION.md](DECISION.md).
