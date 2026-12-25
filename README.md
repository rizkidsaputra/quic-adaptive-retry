# QUIC Adaptive Retry

Kode server QUIC/HTTP/3, generator trafik, dan skrip eksperimen untuk menguji mekanisme Retry adaptif terhadap serangan handshake flood.

Server dibangun dengan Go (`quic-go v0.65.0`), sedangkan generator trafik memakai Python (`aioquic` dan `h2`). Pengujian bisa dijalankan di satu komputer saja (mode lokal) untuk coba cepat, atau dipisah di dua komputer berbeda lewat LAN/SSH agar hasil pengukuran CPU dan jaringan lebih bersih.

## Kebutuhan Dasar

- **Untuk server:** Go 1.24+ (otomatis terpasang lewat skrip pada Linux x86_64) dan `openssl` untuk membuat sertifikat uji lokal.
- **Untuk generator trafik:** Python 3.11+ (jalan di Windows, Linux, maupun macOS).
- **Khusus mode 2 komputer (opsional):** akses SSH ke komputer server Linux, plus `tcpdump` dan `iproute2` jika ingin menangkap paket jaringan atau menyimulasikan delay/loss.

## Struktur Folder

- `lab-server/` : kode server QUIC/HTTP/3 (`cmd/server/main.go`), skrip build, pembuat sertifikat, monitor CPU/RAM, dan helper `netem`.
- `traffic-builder/` : klien pengujian mandiri (`traffic.py`) untuk uji cepat serta skrip pasang virtualenv Windows/Linux/macOS.
- `experiments/` : runner eksperimen terpadu (`runner_http3.py`), validator hasil (`analyze_http3.py`), contoh jadwal JSON (`schedules/`), dan laporan hasil pengujian (`reports/`).
- `tools/` : skrip bantu SSH opsional untuk pengelolaan VM.

## Cara Pakai Cepat (1 Komputer / Mode Lokal)

Cocok jika hanya ingin mencoba jalan atau memeriksa skenario tanpa menyiapkan dua mesin.

1. **Bangun server dan buat sertifikat lokal (`127.0.0.1`):**

   Di Linux / macOS / Git Bash:
   ```bash
   bash lab-server/setup.sh
   ```

   Jika di Windows tanpa Bash, jalankan dari folder `lab-server`:
   ```powershell
   go build -o bin\quic-server.exe .\cmd\server
   ```
   Lalu buat sertifikat TLS lokal (`lab.crt` dan `lab.key` dengan SAN `IP:127.0.0.1`).

2. **Siapkan environment Python untuk generator:**

   Di Windows (PowerShell):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
   ```
   Di Linux / macOS:
   ```bash
   bash traffic-builder/setup.sh
   ```

3. **Salin konfigurasi contoh dan jalankan skenario:**

   ```bash
   cp .env.example .env
   ```
   Jalankan salah satu jadwal uji dalam mode lokal:
   ```bash
   # Linux / macOS
   ./traffic-builder/.venv/bin/python experiments/runner_http3.py --local demo-lokal experiments/schedules/sample-transition-fwd.json
   ./traffic-builder/.venv/bin/python experiments/analyze_http3.py results/http3/demo-lokal
   ```
   ```powershell
   # Windows PowerShell
   .\traffic-builder\.venv\Scripts\python.exe experiments\runner_http3.py --local demo-lokal experiments\schedules\sample-transition-fwd.json
   .\traffic-builder\.venv\Scripts\python.exe experiments\analyze_http3.py results\http3\demo-lokal
   ```

## Cara Pakai di 2 Komputer Berbeda (Mode Remote / SSH)

Untuk pengukuran riset yang tidak terganggu perebutan CPU antara pengirim dan server, pisahkan server ke komputer Linux tersendiri.

1. **Di komputer server (Linux):**
   ```bash
   git clone https://github.com/rizkidsaputra/quic-adaptive-retry.git
   cd quic-adaptive-retry
   bash lab-server/setup.sh
   bash lab-server/gen-cert.sh <IP_SERVER_ANDA>
   ```
   Salin `lab-server/lab.crt` ke komputer klien (jangan bagikan `lab.key`).

2. **Di komputer klien (Windows / Linux / macOS):**
   Pasang dependensi runner (termasuk `paramiko` untuk SSH):
   ```bash
   # Linux / macOS
   bash traffic-builder/setup.sh
   ./traffic-builder/.venv/bin/python -m pip install -r experiments/requirements.txt
   ```
   ```powershell
   # Windows PowerShell
   powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
   .\traffic-builder\.venv\Scripts\python.exe -m pip install -r experiments\requirements.txt
   ```

3. **Atur file `.env` di root repo:**
   Salin `.env.example` menjadi `.env`, ubah `QUIC_LAB_MODE=remote`, lalu isi `QUIC_LAB_HOST`, `QUIC_LAB_SOURCE`, `QUIC_LAB_USER`, path `QUIC_LAB_CERT`, serta `QUIC_LAB_SSH_KEY` (atau `QUIC_LAB_PASSWORD`). Jika `QUIC_LAB_IFACE` dikosongkan, runner akan mendeteksi interface jaringan server secara otomatis.

4. **Jalankan eksperimen dan analisis:**
   ```bash
   python experiments/runner_http3.py uji-fisik experiments/schedules/sample-transition-fwd.json
   python experiments/analyze_http3.py results/http3/uji-fisik
   ```

## Ringkasan Hasil Pengujian Lab

Laporan lengkap dari pengujian dua mesin fisik (total 253 dari 276 sesi valid, 1.244 berkas mentah terverifikasi SHA-256, nol packet drop di kernel) tersimpan di `experiments/reports/`:

- `2026-11-24-physical-wifi/` : pembandingan VM vs mesin fisik (Wi-Fi 5 GHz, 143/144 valid), profil CPU, dan uji transisi maju.
- `2026-11-27-stress-mix-rev/` : uji campuran simultan 50:50 A1+A2 dan transisi balik A2 ke A1 ke Flash (62/64 valid).
- `2026-12-15-ethernet-confirmation/` : konfirmasi ulang memakai kabel Ethernet langsung Cat.6 100 Mb/s (48/68 valid).

Catatan keamanan: semua pengujian hanya boleh dijalankan di jaringan lokal atau alamat IP privat. File `.env`, private key (`*.key`), hasil mentah (`results/`, `*.pcap`, `*.csv`), dan binary kompilasi (`bin/`) sudah dikecualikan di `.gitignore`.
