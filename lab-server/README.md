# Server lab

Komponen untuk Ubuntu Server 24.04 LTS x86-64. Alokasi awal lab tim: 2 vCPU, RAM 6 GB, disk virtual 55 GB. Akun instalasi membutuhkan sudo dan Internet.

## Instalasi

Dari root repository:

```bash
bash lab-server/setup.sh
```

Script berpindah ke direktori tempatnya disimpan, sehingga boleh dipanggil dari direktori lain. Urutan pekerjaannya:

1. Memasang Git, Python 3, venv, sysstat, iproute2, tcpdump, curl, dan CA certificates melalui apt. Python digunakan monitor. Paket pengukuran jaringan disediakan untuk tahap eksperimen berikutnya.
2. Menyalin `config/90-quic-lab.conf` ke `/etc/sysctl.d/90-quic-lab.conf`, lalu menerapkannya. Batas maksimum buffer receive/send UDP menjadi 7.340.032 byte, agar permintaan buffer quic-go tidak terhalang batas Ubuntu bawaan.
3. Memasang Go 1.27.3 pada `~/opt/go`, dengan pemeriksaan SHA-256 sebelum ekstraksi. Go sistem tidak diganti. Jika lokasi itu sudah berisi versi lain, script berhenti agar versi lab tidak berubah tanpa disengaja.
4. Mengambil modul berdasarkan `go.mod` dan `go.sum`, kemudian membangun `lab-server/bin/quic-server`.

Script tidak menjalankan server, mengirim trafik, mengatur firewall, mengubah IP, atau menyesuaikan partisi disk. Menjalankannya kembali akan menerapkan konfigurasi buffer dan membangun ulang binary. Instalasi pertama membutuhkan Internet.

## Isi folder

| File | Fungsi |
|---|---|
| `setup.sh` | Instalasi paket, Go, buffer UDP, dan build server |
| `cmd/server/main.go` | Server QUIC v1 dan kebijakan Retry |
| `go.mod`, `go.sum` | Versi modul Go dan checksum dependensi |
| `config/90-quic-lab.conf` | Batas maksimum buffer UDP yang persisten |
| `monitor.py` | CPU, RSS, thread, dan context switch proses Linux ke CSV |
| `netem.sh` | Pengaturan delay/loss pada egress UDP source port 4433; belum perlu dijalankan untuk membuat lab |

## Server

Server memakai QUIC v1, TLS 1.3, key exchange X25519, sertifikat RSA sementara yang dibuat saat proses dimulai, dan ALPN `quic-lab-v1`. Server mengembalikan data stream yang dikirim klien sebagai echo. Ini bukan server HTTP/3: transport dan handshake dipisahkan dari pemrosesan HTTP/QPACK.

Kebijakan `never` tidak meminta Retry; `always` meminta Retry untuk alamat belum tervalidasi; `static` memakai token bucket; `adaptive` memakai EWMA rate dan jumlah pending handshake, dengan hysteresis/cooldown. Batas internal quic-go tetap berlaku. ListenEarly digunakan untuk mengamati completion sesudah admission.

| Parameter | Default | Arti |
|---|---|---|
| `-listen` | `0.0.0.0:4433` | Alamat bind UDP; gunakan IP host-only untuk membatasi ke jaringan lab |
| `-policy` | `never` | `never`, `always`, `static`, atau `adaptive` |
| `-rate` | `100` | Rate token bucket statis atau ambang rate EWMA adaptif |
| `-pending-high` | `100` | Ambang pending untuk controller adaptif |
| `-handshake-timeout` | `5s` | Handshake idle timeout, bukan deadline absolut seluruh attempt |
| `-metrics` | `server.csv` | Path CSV; direktori induk harus sudah tersedia |

Nilai default belum dituning sebagai konfigurasi paper. Untuk build manual setelah mengubah source, jalankan dari root repo:

```bash
cd lab-server
~/opt/go/bin/go build -o bin/quic-server ./cmd/server
```

## Jaringan dan konfigurasi sistem

NAT menyediakan Internet untuk instalasi. Host-only menyediakan jalur Windows ke VM. SSH menggunakan TCP 22, sedangkan QUIC memakai UDP 4433. Jika UFW aktif, izinkan kedua layanan hanya dari IP traffic builder pada jaringan lab.

Konfigurasi buffer tetap berlaku setelah reboot. Nilai awal VM tim adalah 212.992 byte. Untuk membatalkannya pada VM tersebut, hapus `/etc/sysctl.d/90-quic-lab.conf`, lalu jalankan `sudo sysctl -w net.core.rmem_max=212992 net.core.wmem_max=212992`. Catat nilai awal sendiri bila memakai mesin lain.

`netem.sh` mendukung aksi `on`, `off`, dan `status`, diikuti nama interface, delay milidetik, serta persentase loss. Ia hanya menerima keadaan awal fq_codel dengan parameter default VM tim. Penanda kepemilikan berada di `/run/quic-lab-netem-<interface>` dan parameter dipulihkan saat `off`; nomor handle dapat berubah. Jangan dipakai pada interface dengan traffic control khusus. Instalasi lab tidak mengaktifkan netem.
