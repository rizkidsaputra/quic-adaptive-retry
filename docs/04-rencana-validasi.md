# Dari pilot ke hasil yang bisa dipertanggungjawabkan

## Apa yang selesai pada tahap lab

Tim dapat membuat server, menghasilkan trafik sah dan Initial, memilih empat kebijakan Retry, merekam resource proses, serta mengambil data ke Windows. Hasil pilot dipakai untuk menemukan kesalahan alat dan menentukan rentang beban. Ia belum menjawab bahwa satu kebijakan lebih baik secara umum.

## Urutan kerja tim

1. Ulangi tes manual S0 dan Always Retry. Pastikan satu klien sah dapat mengirim dan menerima echo.
2. Ulangi A2 pada Always Retry. Lihat token Initial di generator dan kenaikan pending di server. Catat bahwa completion tetap berasal dari klien sah.
3. Jalankan pilot matriks. Periksa file JSON generator: jangan menaikkan beban bila banyak attempt dilewati. Periksa juga timestamp untuk melihat rate aktual, karena generator bisa terlambat lalu mengejar jadwal dalam burst.
4. Pisahkan folder tuning. Uji beberapa threshold statis, burst, dan parameter adaptive pada trafik yang ditetapkan sebagai tuning. Burst statis sekarang mengikuti rate; perubahan burst terpisah memerlukan penambahan flag dan pencatatan commit.
5. Bekukan source dan konfigurasi. Commit kode, build ulang VM, simpan hash binary. Jangan mengedit script saat batch berjalan. Hindari instalasi paket, download besar, dan aktivitas host lain pada tahap evaluasi.
6. Jalankan evaluasi pada urutan acak dengan paling sedikit lima replikasi independen. Tambahkan durasi pemulihan yang cukup agar pending kembali ke baseline sebelum run berikutnya.
7. Analisis per run dahulu. Bandingkan success rate, latency koneksi sukses, CPU, RSS, pending, waktu aktivasi dan pemulihan. Jelaskan kegagalan dan timeout bersamaan dengan quantile latency.

## Kriteria membatalkan atau mengulang run

Ulangi bila generator berhenti dengan error, port server bentrok, konfigurasi VM berubah, hash binary berbeda tanpa disengaja, jam host/guest melompat untuk analisis lintas mesin, atau trafik aktual jauh dari rate yang direncanakan. Batas toleransi rate harus dipilih sebelum evaluasi. Simpan run yang dibatalkan dan alasannya; jangan menghapus hasil karena kebijakan tertentu terlihat buruk.

## Baseline native yang perlu diperhatikan

Pada source quic-go v0.64.1, `internal/protocol/params.go` menetapkan MaxAcceptQueueSize=32. Ini batas antrean koneksi yang menunggu aplikasi menerima, **bukan** batas universal 32 pending handshake. Server lab memakai ListenEarly dan segera menguras listener agar bisa mengamati completion sesudah admission. Pilihan ini memengaruhi hubungan accept queue dan handshake dibanding server yang memakai Listen biasa. Semua kebijakan lab menggunakan jalur yang sama.

Source library tidak diubah. Bandingkan lagi dengan perilaku Listen biasa atau instrumentasi qlog sebelum menggeneralisasi hasil ke deployment aplikasi lain. Untuk membuat baseline pending-cap yang berbeda, tentukan titik admission dan semantik penolakannya terlebih dahulu. Jangan menyebut batas tambahan buatan aplikasi sebagai native cap.

## Bagian yang masih perlu dikembangkan untuk paper

- Audit event token tervalidasi, Retry benar-benar terkirim, native rejection, dan timeout melalui qlog atau packet capture. Counter callback saat ini tidak menggantikan seluruh event tersebut.
- Ablation rate-only, pending-only, tanpa smoothing, dan tanpa cooldown, dengan kode serta konfigurasi yang dicatat.
- Model A3 dengan retransmission/deadline yang eksplisit bila ingin mengklaim slow-handshake occupancy. Implementasi sekarang hanya generator rate rendah yang berhenti memproses server TLS.
- Pengukuran overhead controller terpisah dari biaya instrumentasi dan goroutine per admission.
- Estimasi confidence interval pada unit run, perhitungan effect size, serta definisi activation/recovery time yang disepakati sebelum analisis.
- Validasi terbatas dengan aioquic sebagai server. aioquic pada lab saat ini digunakan sebagai klien/generator, sehingga belum memenuhi validasi lintas server-stack.

## Berbagi repository

Repo lokal sudah terpisah dari folder literature dan dokumen SoW. Sebelum diunggah, tentukan pemilik repository, izin akses, lisensi, dan apakah raw data boleh dibagikan. Tidak ada password SSH di source. Binary, virtual environment, capture, dan raw results diabaikan Git.

Untuk mencatat pekerjaan berikutnya:

```powershell
git status
git add cmd lab tools scripts docs README.md go.mod go.sum requirements.txt requirements-windows.lock requirements-linux.lock .gitignore
git diff --cached
git commit -m "Describe the experiment change"
```

Setelah remote tim tersedia:

```powershell
git remote add origin <URL-repo-tim>
git push -u origin main
```

Perintah remote tersebut belum dijalankan pada tahap penyiapan. Untuk data paper, bagikan paket hasil terpisah yang memuat manifest, raw CSV, log, ringkasan, dan alasan run yang dikeluarkan.
