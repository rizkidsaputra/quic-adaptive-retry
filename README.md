# Lab QUIC Adaptive Retry

Lab ini dipakai untuk mempelajari biaya pembentukan koneksi QUIC dan menguji kebijakan Retry. Server berjalan di Ubuntu VM. Laptop Windows menjalankan klien sah, pembangkit beban, dan pengatur eksperimen.

Mulai dari [panduan membuat lab](docs/01-membuat-lab.md), kemudian baca [cara eksperimen dan membaca hasil](docs/02-eksperimen.md). Catatan mesin dan pengujian tersedia di [status lab](docs/03-status-lab.md).

Untuk tahap sesudah pilot, gunakan [rencana validasi untuk paper](docs/04-rencana-validasi.md).

## Isi repository

```text
cmd/server/       server QUIC dan controller Retry
lab/traffic.py    klien sah serta pembangkit Initial terbatas
lab/run.py        pengatur eksperimen Windows -> VM
lab/monitor.py    pengukur CPU/RSS proses di Linux
lab/analyze.py    ringkasan hasil per run
tools/vm.py       kirim kode, jalankan perintah, ambil hasil lewat SSH
scripts/          persiapan lingkungan
docs/             panduan tim
go.mod, go.sum    versi dependensi server
requirements*    versi dependensi Python
results/          data lokal, tidak masuk Git
```

Implementasi awal memakai QUIC v1 dan ALPN `quic-lab-v1`, dengan layanan echo sederhana. Ini bukan server HTTP/3: kita mengisolasi pembentukan koneksi dari pemrosesan HTTP dan QPACK. Sertifikat dibuat saat server mulai dan hanya digunakan di lab. Klien lab menonaktifkan verifikasi sertifikat; jangan menyalin pengaturan itu ke aplikasi produksi.

Repo ini merupakan prototipe eksperimen. Threshold bawaan adalah titik awal pilot, belum hasil optimasi atau bukti efektivitas. S0–S4 sudah mempunyai runner; S5 membutuhkan konfigurasi jaringan yang dijelaskan terpisah. Validasi aioquic sebagai server dan evaluasi statistik antar-run belum diimplementasikan.
