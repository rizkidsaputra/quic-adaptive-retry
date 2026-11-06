# Pengatur eksperimen dan analisis

Folder untuk tahap eksperimen. Pembuatan lab cukup memasang `lab-server` dan `traffic-builder`; komponen di sini belum perlu dijalankan.

| File | Fungsi |
|---|---|
| `run.py` | Mengacak urutan run, memulai server lewat SSH, menjalankan generator lokal, dan mengambil log |
| `analyze.py` | Ringkasan keberhasilan, latency, CPU/RSS, pending, dan perpindahan mode per run |
| `check_results.py` | Pemeriksaan konsistensi counter dan bukti A2 pada Always Retry |
| `check-loopback.sh` | Tes server dan generator satu VM pada UDP 4434; otomatis menghentikan server miliknya |
| `requirements.txt` | Gabungan dependensi generator dan SSH |
| `requirements-*.lock` | Lingkungan pengatur run lengkap untuk setiap platform |

`run.py` dijalankan pada mesin traffic builder. Interpreter yang menjalankannya juga digunakan untuk proses generator, sehingga membutuhkan aioquic dan Paramiko. Siapkan venv terpisah di `experiments/.venv` dengan lock platform yang sesuai saat tahap eksperimen dimulai.

Server VM diharapkan berada di `/home/<user>/quic-adaptive-retry/lab-server/bin/quic-server`. Monitor berada di `lab-server/monitor.py` dan generator di `traffic-builder/traffic.py`. Nama direktori clone VM harus mengikuti pola tersebut kecuali script disesuaikan.

Keluaran runner disimpan di `results/<batch>/<timestamp>` pada root repo. Manifest berisi parameter, commit, hash source/binary, build info Go, versi Python, dan keadaan VM/jaringan. Password diminta saat berjalan atau dibaca dari `QUIC_LAB_PASSWORD`, tanpa ditulis ke manifest. Host key harus sudah dikenal melalui OpenSSH atau `tools/vm.py`.

Analisis memakai semua attempt sah yang diluncurkan sebagai penyebut success rate, sedangkan latency dihitung hanya dari koneksi sukses. Pengguna sah tambahan S1 ikut digabungkan. Confidence interval antar-run, ablation, dan validasi server-stack lain belum otomatis. Panduan skenario dan interpretasi hasil akan dibuat terpisah.

`check-loopback.sh` membutuhkan binary server dan venv Linux `traffic-builder/.venv` yang sudah terpasang. Raw results lama dipertahankan; commit sebelum penataan folder memakai path source yang berbeda.
