# Server Lab QUIC / HTTP/3 (`server_phys_v2`)

Komponen server Linux x86-64 (teruji pada **Linux Mint 22.2 Zara / Ubuntu 24.04 noble** di mesin fisik terpisah maupun VM Ubuntu 24.04 LTS). Menggunakan `quic-go v0.65.0` upstream dengan `Go 1.27.3` (`CGO_ENABLED=0`), melayani **HTTP/3 (UDP)** dan **HTTP/2 (TCP/TLS 1.3)** pada endpoint `/payload.txt`, serta dilengkapi pengendali **Pass-Through-Aware Adaptive Retry v2**.

## Instalasi

Dari root repository:

```bash
bash lab-server/setup.sh
```

Urutan kerja `setup.sh`:
1. Memasang `git`, `python3`, `python3-venv`, `sysstat`, `iproute2`, `tcpdump`, `curl`, `ca-certificates`, `openssl`, dan `ethtool`.
2. Menerapkan `config/90-quic-lab.conf` ke `/etc/sysctl.d/90-quic-lab.conf` (batas maksimum buffer receive/send UDP `7.340.032` byte).
3. Memasang `Go 1.27.3` di `~/opt/go` dengan pemeriksaan SHA-256.
4. Menjalankan `go mod download`, `go mod verify`, dan membangun binary statis `lab-server/bin/quic-server`.

## Membuat sertifikat TLS ECDSA P-256 (SAN IP)

Server membutuhkan pasangan sertifikat `lab.crt` dan `lab.key` dengan Subject Alternative Name (SAN) sesuai IP server (ganti `<SERVER_IP>` dengan IP jaringan lab Anda):

```bash
openssl ecparam -name prime256v1 -genkey -noout -out lab.key
openssl req -new -x509 -key lab.key -out lab.crt -days 30 \
  -subj "/CN=quic-lab" \
  -addext "subjectAltName=IP:<SERVER_IP>"
```

Jangan commit `lab.key` ke Git (`.gitignore` mengecualikan `*.key` dan `*.pem`).

## Kebijakan Pertahanan (`cmd/server/main.go`)

| Kebijakan | Flag Utama | Perilaku |
|---|---|---|
| `off2` (Baseline Retry Off) | `-retry=false -idle-handshake=2s` | Tidak mengirim Retry; hanya mengandalkan `HandshakeIdleTimeout=2s` bawaan. |
| `retry2` (Always Retry) | `-retry=true -idle-handshake=2s` | Selalu meminta validasi alamat Retry sebelum admit TLS handshake. |
| `rate60` (Static Rate-Triggered) | `-verify-rate=60 -verify-burst=32 -idle-handshake=2s` | Mengirim Retry hanya ketika laju percobaan belum tervalidasi melebihi token bucket `60/s`. |
| `adaptive` (Adaptive Retry v2) | `-adaptive=true -adapt-low=25 -adapt-high=45 -idle-handshake=2s` | Menggunakan **rasio instan *token pass-through* (`admit_rate / verify_rate`)** dan `complete_rate` (tick 500 ms) untuk membedakan A1, A2, dan *Flash Crowd* sah tanpa *delayed-feedback lag* EWMA. |

### Mesin Status Adaptive Retry v2

- `normal` → `retry_a1` ketika `verify_rate >= 45/s` (atau langsung `flash_ok` jika `complete_rate >= 30/s` dan `compOfAdmit >= 0,55`).
- `retry_a1` → `bypass_a2` (matikan Retry) jika `pass_through >= 0,55` dan `complete_rate < 25/s` (penyerang lolos token tanpa menyelesaikan handshake).
- `retry_a1` → `flash_ok` (matikan Retry) jika `complete_rate >= 30/s` dan `compOfAdmit >= 0,55`.
- `bypass_a2` → `retry_a1` (*re-probe* tiap 6 s / 12 tick) untuk menangkap transisi balik `A2 → A1`.

## Parameter CLI Utama

| Parameter | Default | Arti |
|---|---|---|
| `-addr` | `0.0.0.0:8443` | Alamat bind UDP (HTTP/3) dan TCP (HTTP/2) |
| `-cert`, `-key` | `lab.crt`, `lab.key` | Sertifikat & private key TLS 1.3 |
| `-retry` | `false` | Aktifkan Always Retry |
| `-verify-rate`, `-verify-burst` | `0`, `32` | Ambang laju static Retry (0 = nonaktif) |
| `-adaptive` | `false` | Aktifkan Pass-Through-Aware Adaptive Retry v2 |
| `-adapt-low`, `-adapt-high` | `25`, `45` | Ambang laju rendah/tinggi (attempt/s) |
| `-idle-handshake` | `2s` | `HandshakeIdleTimeout` native `quic-go` |
| `-metrics` | `""` | Path JSON ringkasan & telemetri saat proses berhenti (`SIGTERM`/`SIGINT`) |
| `-cpuprofile` | `""` | Path opsional keluaran `go tool pprof` CPU profile |

Disarankan menjalankan dengan `GOMAXPROCS=2` agar hasil CPU sebanding dengan eksperimen terverifikasi.

## Isi Folder

| File | Fungsi |
|---|---|
| `setup.sh` | Instalasi paket, Go 1.27.3, sysctl buffer UDP, dan build statis |
| `cmd/server/main.go` | Server HTTP/3 + HTTP/2 + Pass-Through-Aware Adaptive Retry v2 (`server_phys_v2`) |
| `go.mod`, `go.sum` | Modul Go (`quic-go v0.65.0`, `golang.org/x/time v0.16.0`) dan checksum |
| `config/90-quic-lab.conf` | Buffer receive/send UDP persisten `7.340.032` byte |
| `monitor.py` | Sampler CPU (`utime+stime`) dan RSS (`/proc/<pid>/stat`) tiap 250 ms |
| `netem.sh` | Helper `tc netem` untuk emulasi impairment WAN |
