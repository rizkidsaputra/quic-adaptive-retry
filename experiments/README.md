# Eksperimen, Runner, dan Laporan Hasil

Folder ini berisi runner eksperimen HTTP/3 (`runner_http3.py`), pemeriksa hasil (`analyze_http3.py`), contoh jadwal JSON (`schedules/`), dan laporan hasil pengujian fisik (`reports/`).

## Cara Kerja Runner (`runner_http3.py`)

Runner membagi pembangkitan trafik ke 5 proses Python agar antrean jadwal tidak menumpuk di satu proses. Ada dua mode yang didukung:

1. **Mode lokal (`--local` atau `QUIC_LAB_MODE=local`)**
   Menjalankan server dan generator di satu komputer yang sama (default `127.0.0.1:8443`). Tidak memerlukan SSH atau `sudo`, bisa dipakai di Linux, macOS, maupun Windows.

2. **Mode remote (`QUIC_LAB_MODE=remote`)**
   Generator berjalan di komputer ini, sedangkan server, monitor CPU/RAM, dan `tcpdump` dijalankan di komputer Linux terpisah lewat SSH. Mendukung login pakai SSH key (`QUIC_LAB_SSH_KEY`) maupun password (`QUIC_LAB_PASSWORD`).

Konfigurasi cukup ditulis di file `.env` pada root repo (salin dari `.env.example`).

## Contoh Menjalankan

Mode lokal (1 komputer):

```bash
python experiments/runner_http3.py --local coba-lokal experiments/schedules/sample-transition-fwd.json
python experiments/analyze_http3.py results/http3/coba-lokal
```

Mode remote (2 komputer, setelah `.env` diisi):

```bash
python experiments/runner_http3.py uji-lan experiments/schedules/sample-transition-fwd.json
python experiments/analyze_http3.py results/http3/uji-lan
```

Jika akun SSH di server tidak punya izin `sudo` untuk `tcpdump`, tambahkan `QUIC_LAB_SKIP_CAPTURE=1` di `.env`.

## Skenario yang Didukung

- `benign` : trafik pengguna sah murni (`5 h3/s`, `5 h2/s`, `5 fallback/s`).
- `flash` : lonjakan pengguna sah (`60 h3/s` ditambah `5 h2/s` dan `5 fallback/s`).
- `a1` : flood paket Initial tanpa membalas Retry.
- `a2` : flood paket Initial yang membalas token Retry lalu berhenti sebelum TLS selesai.
- `mix` : campuran simultan 50:50 antara `a1` dan `a2`.
- `transition` : lima fase beruntun `warm -> A1 -> A2 -> Flash -> recovery`.
- `rev_transition` : lima fase beruntun urutan balik `warm -> A2 -> A1 -> Flash -> recovery`.

Contoh berkas jadwal tersedia di `schedules/`: `sample-transition-fwd.json`, `sample-transition-rev.json`, `sample-mix.json`, dan `sample-wan-flash.json`.

## Syarat Validitas Hasil (`analyze_http3.py`)

Satu sesi dinyatakan valid pada pengujian penuh jika:
- `skips == 0` (tidak ada permintaan yang terlewat di sisi generator),
- `p95_lag_ms <= 25.0` ms (jadwal pengiriman tidak tertinggal),
- `dropped_kernel == 0` pada `capture.log` (jika capture aktif),
- `admission.json` dan `resources.csv` (minimal 5 sampel) tersimpan utuh.

Sesi yang gagal syarat tetap disimpan apa adanya agar evaluasi tetap transparan.
