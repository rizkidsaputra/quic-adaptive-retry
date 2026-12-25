# Server Lab QUIC dan HTTP/3

Server uji berbasis Go (`quic-go v0.65.0`) yang melayani HTTP/3 lewat UDP dan HTTP/2 lewat TCP/TLS 1.3 pada endpoint `/payload.txt`. Seluruh kebijakan Retry berada di `cmd/server/main.go`.

## Instalasi dan Build

Di Linux atau macOS (atau Git Bash di Windows):

```bash
bash lab-server/setup.sh
```

Yang dikerjakan `setup.sh`:
1. Jika memakai Ubuntu/Debian, memasang paket pendukung (`git`, `python3`, `iproute2`, `tcpdump`, `openssl`, `ethtool`, `sysstat`). Di distro lain atau macOS, langkah ini dilewati dan memakai paket yang sudah ada.
2. Di Linux dengan akses `sudo`, menaikkan batas buffer UDP menjadi 7.340.032 byte lewat `config/90-quic-lab.conf`.
3. Memakai Go yang sudah terpasang di mesin (atau mengunduh Go 1.27.3 otomatis jika di Linux x86_64).
4. Membangun binary statis ke `lab-server/bin/quic-server` (atau `.exe` di Windows) dan membuat sertifikat awal `127.0.0.1` jika belum ada.

Jika ingin membangun manual di Windows tanpa Bash:

```powershell
cd lab-server
go build -o bin\quic-server.exe .\cmd\server
```

## Membuat Sertifikat TLS untuk IP Tertentu

Saat server dipakai dari komputer lain, buat sertifikat baru dengan IP jaringan server:

```bash
bash lab-server/gen-cert.sh 192.168.1.50
```

Hasilnya adalah `lab-server/lab.crt` (salin ke komputer klien) dan `lab-server/lab.key` (tetap di server, jangan di-commit ke Git).

## Kebijakan yang Bisa Dijalankan

- `off2` (`-retry=false -idle-handshake=2s`) : tanpa Retry, hanya batas tunggu handshake 2 detik.
- `retry2` (`-retry=true -idle-handshake=2s`) : selalu mengirim Retry untuk koneksi baru.
- `rate60` (`-verify-rate=60 -verify-burst=32 -idle-handshake=2s`) : mengaktifkan Retry ketika laju koneksi baru melewati 60/detik.
- `adaptive` (`-adaptive=true -adapt-low=25 -adapt-high=45 -idle-handshake=2s`) : mengatur Retry berdasarkan rasio paket bertoken yang lanjut ke handshake (`pass-through ratio`) dan laju koneksi selesai per 500 ms, dengan pengecekan ulang (re-probe) setiap 6 detik.

Contoh menjalankan server secara manual:

```bash
GOMAXPROCS=2 ./lab-server/bin/quic-server \
  -addr=0.0.0.0:8443 \
  -cert=lab-server/lab.crt \
  -key=lab-server/lab.key \
  -adaptive=true \
  -idle-handshake=2s \
  -metrics=admission.json
```

## Isi Folder

- `cmd/server/main.go` : kode sumber server dan logika 4 kebijakan Retry.
- `setup.sh` : skrip build lintas lingkungan.
- `gen-cert.sh` : pembuat sertifikat TLS ECDSA P-256 dengan SAN IP.
- `config/90-quic-lab.conf` : pengaturan buffer UDP Linux.
- `monitor.py` : pencatat pemakaian CPU dan RAM proses server tiap 250 ms di Linux.
- `netem.sh` : pembantu simulasi delay dan packet loss memakai `tc netem`.
