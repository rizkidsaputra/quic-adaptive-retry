# Menjalankan eksperimen dan membaca hasil

## Pertanyaan yang diuji

Apakah Retry yang dikendalikan rate dan jumlah pending handshake memberi layanan pengguna sah lebih baik daripada Never Retry, Always Retry, dan rate limiter statis pada mesin serta trafik yang sama?

Jangan menyimpulkan bahwa token Retry membedakan penyerang dan pengguna sah. A2 sengaja menunjukkan batas tersebut. Jangan menyimpulkan kebaruan hanya dari penggunaan EWMA atau hysteresis. Prototipe ini mengukur dua sinyal; CPU/RSS direkam sebagai outcome, belum menjadi input controller.

## Kebijakan server

- `never`: callback tidak meminta validasi alamat. Batas internal quic-go tetap berlaku.
- `always`: semua alamat yang belum tervalidasi diminta melalui Retry.
- `static`: token bucket membolehkan laju `-rate` dengan burst sebesar nilai rate yang dibulatkan ke integer, minimal satu. Ketika bucket habis, callback meminta Retry. Ini bukan drop limiter.
- `adaptive`: setiap satu detik hitung EWMA callback alamat belum tervalidasi, dengan bobot sampel baru 0,3. Retry menyala bila EWMA mencapai `-rate` **atau** pending mencapai `-pending-high`. Retry padam bila kedua sinyal berada di bawah setengah threshold. Jarak perubahan mode minimal tiga detik. Nilai di bawah setengah menggunakan pembulatan integer untuk pending.

Static dan adaptive belum setara hanya karena memakai angka rate sama: adaptive juga punya threshold pending dan smoothing. Karena itu tuning baseline tetap pekerjaan eksperimen tersendiri. Native cap tidak dimatikan, tetapi baseline cap yang dituning terpisah belum tersedia pada runner awal.

Server memakai QUIC v1, TLS 1.3, preferensi key exchange X25519, sertifikat RSA 2048 bit, timeout idle handshake lima detik, dan timeout idle koneksi sepuluh detik. Semantik quic-go dapat memperpanjang total durasi handshake yang masih menunjukkan kemajuan; lima detik bukan jaminan deadline absolut semua attempt. Klien baru dibuat untuk setiap attempt, tanpa reuse koneksi, token cache, atau session resumption yang dibagikan antar-attempt.

## Jenis trafik

`legit` menyelesaikan handshake, mengirim `ping`, menunggu echo, lalu menutup koneksi. `handshake_ms` diambil sesaat handshake berhasil; `elapsed_ms` mencakup pertukaran aplikasi dan penutupan koneksi.

`a1` mengirim datagram Initial valid yang dibuat aioquic, lalu tidak membaca balasan server. Ia tidak membalas Retry.

`a2` mengirim Initial dan memeriksa datagram pertama server. Bila Retry, generator memvalidasi/memprosesnya lewat aioquic dan mengirim Initial berikutnya yang membawa token. Generator tidak memproses flight TLS server, sehingga handshake tidak selesai. Tanpa Retry, Initial pertama sudah menjadi beban handshake. Periksa `retry_seen` dan `token_initial_sent`; generator tidak mengklaim token diterima server hanya karena paket sudah dikirim.

`a3` memakai urutan A2 pada rate lebih rendah dan mempertahankan socket selama lima detik. Ini model awal okupansi handshake, **belum** serangan yang secara sengaja memperpanjang state dengan retransmission terjadwal. Hold mempertahankan socket klien; masa hidup state server ditentukan server. Jangan mengklaim evaluasi slow-handshake lengkap dari skenario ini.

Semua alamat pengirim asli, tidak ada spoofing. Generator dibatasi maksimal 1.000 attempt/detik, 1.000 operasi serentak, dan 600 detik per pemanggilan. Nilai tersebut batas operasional alat, bukan rekomendasi beban benchmark. Mulai rendah dan periksa apakah generator mampu memenuhi rate.

## Skenario runner

Setiap run memiliki tiga fase: 25% awal trafik dasar, 50% tengah trafik dasar ditambah beban skenario, dan 25% akhir pemulihan. S0 hanya trafik dasar sepanjang run. Setelah klien selesai, server tetap direkam satu detik sebelum berhenti. Klien yang menunggu timeout dapat membuat durasi run lebih panjang dari durasi pengiriman.

- S0: trafik sah rate dasar.
- S1: tambahan trafik sah sebagai flash crowd. Tambahan pengguna sah disimpan di `load.csv`; untuk menilai seluruh pengguna sah S1, gabungkan `legit.csv` dan `load.csv`.
- S2: trafik dasar ditambah A1 pada `--load-rate`.
- S3: trafik dasar ditambah A3 pada sepersepuluh `--load-rate`, minimal satu/detik.
- S4: trafik dasar ditambah A2 pada `--load-rate`.
- S5: variasi latency/loss. Belum bagian otomatis runner; lihat bagian jaringan di bawah.

Contoh uji kecil dari PowerShell, di root repo:

```powershell
.\.venv\Scripts\python.exe lab\run.py --scenarios s0,s4 --policies always --seconds 8 --load-rate 10 --cooldown 2 --output results/smoke
```

Pilot empat kebijakan, lima skenario:

```powershell
.\.venv\Scripts\python.exe lab\run.py --seconds 20 --repeats 1 --legit-rate 5 --load-rate 60 --rate-threshold 30 --pending-high 30 --output results/pilot
```

Contoh evaluasi setelah tuning selesai, **bukan konfigurasi paper yang sudah tervalidasi**:

```powershell
.\.venv\Scripts\python.exe lab\run.py --seconds 120 --repeats 5 --cooldown 15 --seed 20261106 --legit-rate 10 --load-rate 100 --rate-threshold 30 --pending-high 30 --output results/evaluation
.\.venv\Scripts\python.exe lab\analyze.py results/evaluation
```

Runner mengacak urutan kebijakan/skenario/replikasi memakai seed dan menyimpan urutannya. Server selalu dimulai ulang tiap run; biaya pembuatan sertifikat terjadi sebelum trafik. Runner memeriksa server siap, menyimpan PID miliknya, dan hanya menghentikan proses itu. Jangan menjalankan dua runner bersamaan pada UDP 4433. Bila Ctrl+C ditekan, blok cleanup berusaha menghentikan proses; jika terminal dipaksa tutup, periksa proses tersisa melalui SSH.

## Data yang disimpan

`manifest.json` mencatat parameter, urutan run, platform generator, versi Python, pip freeze, commit lokal jika tersedia, dan informasi VM. Sebelum data untuk paper, pastikan commit tidak kosong dan source lokal tidak mempunyai perubahan yang belum dicatat. Manifest juga merekam hash source lokal, hash binary VM, dan build info Go. Ini belum menjamin VM identik dengan commit lokal: lakukan `push`, build, dan simpan hash source/binary untuk batch final.

Dalam setiap direktori run:

- `legit.csv`: hasil setiap attempt sah, termasuk kegagalan.
- `load.csv`: hasil operasi generator beban bila ada.
- `*.json`: planned attempts, launched, jumlah skip karena concurrency, dan parameter generator.
- `server.csv`: counter cumulative dan sampel controller per detik.
- `process.csv`: CPU, RSS, thread, context switches proses server per detik.
- `server.log`, `generator.log`, `monitor.log`: diagnosis.
- `status.json`: ada dengan `complete=true` hanya jika generator berakhir tanpa error proses. Ini tidak berarti semua koneksi berhasil atau eksperimen lolos kriteria paper.

Arti kolom server:

`unvalidated_callbacks_total` adalah pemanggilan callback untuk alamat belum tervalidasi, bukan jumlah paket, bukan jumlah klien unik. `retry_decisions_total` adalah keputusan callback, bukan pengukuran paket Retry di wire. Paket retransmission dan perilaku stack bisa memengaruhi hitungan.

`admitted_total` menghitung pemanggilan ConnContext sebelum handshake selesai. `pending` adalah admission yang belum tercatat handshake-complete atau context-done oleh instrumentasi. Listener early mengamati handshake-complete dan mengurangi pending satu kali. Nilai ini merupakan ukuran instrumentasi aplikasi, bukan pembacaan queue internal atau jumlah seluruh paket Initial. Untuk klaim pending yang presisi, cocokkan dengan qlog/packet capture dan audit kapan ListenEarly menyerahkan koneksi. Ada jeda scheduler antara event protokol dan pencatatan.

`failed_before_completion_total` berarti context ditutup sebelum instrumentasi mencatat completion. Itu bukan label pasti penyerang dan tidak sama dengan timeout saja. `completed_total` mencakup semua koneksi yang menyelesaikan handshake, bukan hanya pengguna sah. Label sah berasal dari generator.

CPU pada `process.csv` memakai 100% untuk satu core. Pada VM dua vCPU nilainya bisa mendekati 200%. Sampel pertama bernilai nol karena belum ada selisih waktu. RSS adalah memori resident proses, bukan keseluruhan pemakaian VM.

`analyze.py` membuat ringkasan per run untuk `legit.csv` dan tambahan trafik sah dalam `load.csv` pada S1. Success rate memakai semua attempt yang benar-benar diluncurkan sebagai penyebut, termasuk timeout. Planned attempt yang dilewati karena kapasitas generator dilaporkan terpisah di JSON; run semacam itu perlu diperiksa, bukan disembunyikan. Latency quantile dihitung hanya pada koneksi sukses; kegagalan wajib dibaca bersamaan. P99 diberi penanda sampel kecil bila sukses kurang dari 1.000. Ringkasan menggabungkan pengguna tambahan S1, serta menyertakan peak pending, peak RSS, P95 CPU, dan pergantian mode. Confidence interval antar-replikasi belum dihitung otomatis.

## S5: menambah latency/loss secara terkontrol

Selesaikan baseline tanpa gangguan jaringan dulu. Jika butuh S5, contoh berikut membatasi netem pada balasan UDP dengan **source port 4433**, sehingga SSH tidak sengaja dimasukkan ke kelas netem. Jalankan di konsol/SSH VM. Ganti `enp0s8` dengan nama interface host-only hasil `ip -br address`.

```bash
ip -br address
tc qdisc show dev enp0s8
```

Jangan lanjut jika interface sudah mempunyai pengaturan traffic control khusus. Simpan keadaan awal. Pada VM ini, keadaan awal adalah fq_codel default (limit 10240, flows 1024, quantum 1514, target 5 ms, interval 100 ms, memory_limit 32 MB, ecn, drop_batch 64). Contoh pemulihan di bawah khusus untuk keadaan tersebut. Jangan gunakan jika konfigurasi awal berbeda. Untuk mengganti qdisc default selama run, jalankan:

```bash
sudo tc qdisc replace dev enp0s8 root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
sudo tc qdisc add dev enp0s8 parent 1:3 handle 30: netem delay 25ms loss 1%
sudo tc filter add dev enp0s8 protocol ip parent 1: prio 1 u32 match ip protocol 17 0xff match ip sport 4433 0xffff flowid 1:3
tc -s qdisc show dev enp0s8
```

Ini menambah delay pada arah server ke klien saja, bukan 25 ms pada kedua arah. Loss juga hanya pada arah tersebut. Jalankan runner dengan folder output berbeda, catat seluruh konfigurasi netem dan counter, lalu hapus pengaturan setelah selesai:

```bash
sudo tc qdisc replace dev enp0s8 root fq_codel limit 10240 flows 1024 quantum 1514 target 5ms interval 100ms memory_limit 32Mb ecn drop_batch 64
tc qdisc show dev enp0s8
```

Konfigurasi ini sudah diuji pada lab; hasilnya dicatat di `03-status-lab.md`. Jangan mencampur hasil dengan/ tanpa netem dalam batch yang tidak diberi label. Untuk mengulang konfigurasi yang sama, helper berikut memeriksa parameter awal, menyimpan penanda kepemilikan, dan menyediakan pemulihan:

```bash
sudo bash scripts/netem.sh on enp0s8 25 1
bash scripts/netem.sh status enp0s8
# Jalankan runner dari Windows, simpan hasil pada folder khusus S5.
sudo bash scripts/netem.sh off enp0s8
```

Jangan menjalankan contoh manual dan helper bersamaan. Helper hanya mendukung pemulihan fq_codel default yang ditemukan pada VM ini. Sesudah selesai, selalu periksa `tc qdisc show dev enp0s8`.

## Sebelum hasil dipakai untuk paper

Pisahkan sesi tuning dan evaluasi. Periksa baseline statis pada beberapa kombinasi rate/burst dan catat native limits serta versi source quic-go. Uji ablation rate-only, pending-only, smoothing, dan cooldown; flag ablation belum tersedia pada prototipe ini. Ulangi run independen setidaknya lima kali dan laporkan effect size serta confidence interval antar-run. Satu ribu koneksi dalam satu run bukan seribu replikasi independen.

Audit kapasitas generator: jumlah skip, rate aktual dari timestamp attempt, CPU Windows, dan durasi run. Periksa pemulihan server setelah beban berhenti. Selaraskan jam host/guest untuk analisis lintas mesin; pengukuran latency klien sendiri menggunakan jam monotonic sehingga tidak memerlukan sinkronisasi kedua jam.

Jika Adaptive Retry tidak mengungguli baseline yang dituning, laporkan itu dan periksa alasan. Jangan melonggarkan batas native hanya untuk membuat controller tampak lebih baik. Validasi stack lain, pembatasan admission budget, dan serangan HTTP/3 berada di tahap berbeda.

## Pemeriksaan otomatis hasil

```powershell
.\.venv\Scripts\python.exe lab\check_results.py results/pilot
```

Pemeriksaan ini menguji konsistensi counter admission/pending/completion dan bukti A2 pada Always Retry. Counter dibaca secara atomik satu per satu, sehingga selisih sementara hingga dua event ditoleransi. Lolos pemeriksaan bukan pengganti analisis statistik. Kolom `retry_mode` di server.csv hanya menyatakan status mode controller adaptif; pada Always Retry keputusan tetap selalu meminta Retry meskipun kolom ini false. Gunakan kolom keputusan Retry dan label kebijakan untuk menafsirkan run.
