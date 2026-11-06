# Status lab, 6 November 2026

## Mesin dan susunan yang digunakan

Server: Ubuntu 24.04.5 LTS, kernel 6.8.0-147-generic, dua vCPU, RAM 6.111.043.584 byte (sekitar 5,7 GiB), swap sekitar 4 GiB. Root filesystem 26 GB; sesudah instalasi tersedia sekitar 17 GB. Partisi dan alokasi VirtualBox tidak diubah.

NAT berada di `enp0s3` (`10.0.2.15`). Host-only berada di `enp0s8` (`192.168.56.108/24`). Windows mencapai server melalui host-only pada UDP 4433. SSH memakai akun `quic` dan TCP 22.

Laptop mempunyai delapan logical processor dan sekitar 13,9 GiB RAM. Generator memakai Python Windows 3.13.14, bukan WSL. WSL Kali tersedia tetapi tidak menjadi bagian jalur utama yang diuji. Server menggunakan Go 1.27.3 dan quic-go v0.64.1. Python VM 3.12.3; virtual environment Linux juga disiapkan untuk mode satu VM. Dependensi Python direkam terpisah pada lock Windows dan Linux.

Source Windows berada di `D:\Foresty\intern\quic-adaptive-retry`; source VM berada di `/home/quic/quic-adaptive-retry`. Password tidak disimpan di source, manifest, atau Git.

## Pengujian yang sudah selesai

### Smoke pertama

Folder lokal: `results/smoke/20261106-105608`.

Dua run, masing-masing Always Retry pada S0 dan S4, delapan detik pengiriman. Total 80 dari 80 operasi pengguna sah berhasil. Pada S4, seluruh 40 operasi A2 menerima Retry dan mengirim Initial bertoken. Server mencatat pending tambahan tanpa menghitung A2 sebagai handshake selesai. Pemeriksaan counter lolos.

Smoke ini dijalankan sebelum preferensi key exchange server dikunci ke X25519, dan sebelum batas buffer UDP diperbesar. Ia disimpan sebagai bukti fungsi awal, bukan dibandingkan langsung dengan batch konfigurasi akhir.

### Matriks pilot

Folder lokal: `results/pilot/20261106-105853`. Ringkasan lokal tersedia di `results/pilot-summary.json`.

20 run: S0–S4 dikalikan Never Retry, Always Retry, Static, dan Adaptive. Satu replikasi tiap kombinasi, 12 detik pengiriman dasar, lima attempt sah/detik, tambahan 80 operasi/detik pada fase beban, kecuali A3 yang memakai delapan/detik. Threshold rate dan pending masing-masing 30. Cooldown antar-run enam detik. Urutan run diacak dengan seed 42.

Total 3.120 operasi sah, termasuk tambahan flash crowd, berhasil seluruhnya; generator tidak melewati attempt karena batas concurrency. Seluruh 20 run lolos pemeriksaan konsistensi counter. Adaptive berganti mode pada S1, S2, S3, dan S4, sedangkan pada S0 tidak berganti mode.

Batch ini memakai batas buffer UDP default Ubuntu, `rmem_max=wmem_max=212992`. Log menunjukkan quic-go tidak bisa mendapatkan buffer sebesar yang diminta. Konfigurasi tersebut sama sepanjang batch. Sesudah batch selesai, batas buffer diubah menjadi 7.340.032 byte mengikuti panduan quic-go dan dibuat persisten lewat `/etc/sysctl.d/90-quic-lab.conf`.

Hasil ini menunjukkan jalur eksperimen berjalan dan controller merespons beban. Ia belum menunjukkan keunggulan: semua kebijakan masih melayani seluruh pengguna sah pada beban pilot. Satu replikasi dan durasi pendek juga belum cukup untuk klaim statistik atau P99 yang stabil. Jangan mencampur batch sebelum dan sesudah perubahan buffer sebagai satu kondisi benchmark.

### Verifikasi setelah perbaikan buffer

Folder: `results/verification-buffer7mb/20261106-110643`. Delapan run (S0 dan S4 pada empat kebijakan), masing-masing delapan detik. Seluruh 320 operasi sah berhasil, delapan run lolos pemeriksaan counter, dan peringatan buffer tidak muncul. Ringkasan: `results/verification-buffer7mb-summary.json`.

### Delay/loss dan pemulihan jaringan

Folder: `results/s5-delay25-loss1/20261106-110933`. Dua run Always Retry dengan trafik dasar S0 dan mixed A2 S4. Netem memberi delay 25 ms serta loss 1% pada egress UDP source port 4433. Seluruh 80 operasi sah berhasil. Median handshake sekitar 71–72 ms pada dua run tersebut. Angka itu hanya pemeriksaan efek konfigurasi, bukan estimasi performa umum.

Kedua run lolos pemeriksaan counter. `scripts/netem.sh` berhasil memasang dan melepas aturan, termasuk saat dipakai ulang. Interface kembali ke fq_codel dengan parameter awal; nomor handle qdisc dapat berubah tanpa mengubah parameter. Log pemasangan/pemulihan pertama disimpan di `results/netem-check`. Netem sudah tidak aktif ketika penyiapan diselesaikan.

### Seluruhnya satu VM

`bash scripts/check-loopback.sh` diuji pada VM dengan server UDP 4434. Enam dari enam operasi sah berhasil dan server dihentikan otomatis. Hasil VM disalin ke `results/vm/loopback-check-20261106-041039` di laptop. Jalur utama tetap generator Windows.

Folder yang dibuat Windows mengikuti waktu laptop (WIB), sedangkan log dan folder yang dibuat langsung di VM memakai UTC. Timestamp CSV berupa Unix time dapat dipakai untuk menyelaraskan keduanya.

## Cara memeriksa ulang

```powershell
Set-Location D:\Foresty\intern\quic-adaptive-retry
.\.venv\Scripts\python.exe lab\check_results.py results/pilot
.\.venv\Scripts\python.exe lab\analyze.py results/pilot
```

Server sudah lolos build dan `go vet`. Script Python diperiksa dengan compileall, dan script shell diperiksa dengan `bash -n`. Pemeriksaan fungsi memakai koneksi sungguhan dari Windows ke VM, tidak hanya pemeriksaan source.

## Batas hasil

Tidak dilakukan spoofing, serangan HTTP/3/QPACK, eksploitasi CVE, atau trafik ke layanan publik. Eksperimen ini belum mengukur overhead controller secara terpisah, belum melakukan ablation, belum menala baseline statis, dan belum memvalidasi aioquic sebagai server. A3 masih model rate rendah dengan penghentian handshake, bukan implementasi slow-handshake dengan retransmission yang dikendalikan. Rincian tindak lanjut ada di `04-rencana-validasi.md`.
