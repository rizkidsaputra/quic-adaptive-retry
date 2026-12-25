# Pengatur Eksperimen, Analisis, dan Laporan Terverifikasi

Folder ini berisi runner eksperimen HTTP/3 terpadu, validator *quality gate*, jadwal contoh, serta laporan hasil eksperimen fisik yang sudah terverifikasi.

## Isi Folder

| File / Folder | Fungsi |
|---|---|
| `runner_http3.py` | Runner terpadu HTTP/3 + HTTP/2 + fallback dengan generator berimbang 5 proses, capture `tcpdump`, monitor CPU/RSS, dan SSH/SFTP auto-reconnect |
| `analyze_http3.py` | Evaluator metrik deadline (`100/250/500/1000/3000 ms`), P50/P95, CPU/RSS, dan pemeriksaan *quality gate* |
| `schedules/` | Jadwal JSON siap pakai (`sample-transition-fwd.json`, `sample-transition-rev.json`, `sample-mix.json`, `sample-wan-flash.json`) |
| `reports/` | Laporan terverifikasi (`REPORT.md`, `DECISION.md`, `analysis_master.json`, `*-iobench.json`, `preflight.json`, `validation.json`) dari 3 kampanye fisik (253/276 valid) |
| `run.py`, `analyze.py`, `check_results.py`, `check-loopback.sh` | Skrip runner/analisis tahap awal (echo lab) |
| `requirements.txt`, `requirements-*.lock` | Dependensi Python (`aioquic`, `h2`, `paramiko`) |

## Menjalankan `runner_http3.py`

Siapkan variabel lingkungan (kredensial tidak disimpan di source):

```powershell
$env:QUIC_LAB_HOST = "192.168.33.2"
$env:QUIC_LAB_SOURCE = "192.168.33.1"
$env:QUIC_LAB_USER = "<ssh_user>"
$env:QUIC_LAB_PASSWORD = "<ssh_password>"
$env:QUIC_LAB_IFACE = "enp0s31f6"
$env:QUIC_LAB_REMOTE_BASE = "/home/<ssh_user>/quic-adaptive-retry/lab-server"
$env:QUIC_LAB_CERT = ".\lab.crt"

python experiments/runner_http3.py eth-lan-fwd experiments/schedules/sample-transition-fwd.json
python experiments/analyze_http3.py results/http3/eth-lan-fwd
```

## Skenario yang Didukung

- `benign`: trafik sah murni (`h3`, `h2`, `fallback`)
- `a1`: flood QUIC Initial tanpa balas Retry
- `a2`: flood QUIC Initial yang membalas Retry token lalu berhenti sebelum TLS selesai
- `mix`: campuran simultan 50:50 A1 + A2
- `flash`: lonjakan sah 60 `h3`/s
- `transition`: transisi maju 5 fase (`warm → A1 → A2 → Flash → recovery`)
- `rev_transition`: transisi balik 5 fase (`warm → A2 → A1 → Flash → recovery`)

## Quality Gate (`analyze_http3.py`)

Satu run dinyatakan **valid** hanya bila seluruh syarat berikut terpenuhi:
1. `skips == 0` (nol `generator_skip` pada sisi klien)
2. `p95_lag_ms <= 25.0` ms (penjadwalan generator tidak tertinggal)
3. `dropped_kernel == 0` pada `capture.log` (`tcpdump`)
4. `admission.json` tersimpan utuh dan `resources.csv` memiliki minimal 5 sampel

Run yang tidak lolos gate tetap disimpan secara transparan dan tidak dihapus diam-diam.
