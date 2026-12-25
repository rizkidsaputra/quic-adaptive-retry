# Traffic Builder

Program klien Python (`aioquic` dan `h2`) untuk membangkitkan trafik normal maupun simulasi handshake tidak selesai ke server lab. Dapat dipasang di Windows, Linux, maupun macOS dengan Python 3.11+.

## Instalasi

Di Windows (PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
```

Di Linux atau macOS:

```bash
bash traffic-builder/setup.sh
```

Skrip di atas akan membuat `.venv` di dalam folder `traffic-builder/` dan memasang `aioquic` serta `h2` dari `requirements.txt`.

## Uji Cepat Mandiri (`traffic.py`)

`traffic.py` dipakai untuk pemeriksaan singkat terhadap server echo/lab. Target dibatasi hanya alamat IPv4 lokal (`127.0.0.1`) atau jaringan privat (`10.x`, `172.16-31.x`, `192.168.x`) tanpa spoofing.

Contoh menjalankan dari root repo:

```bash
# Trafik normal
./traffic-builder/.venv/bin/python traffic-builder/traffic.py --host 127.0.0.1 --port 8443 --kind legit --rate 10 --duration 10

# Simulasi pengirim tidak membalas Retry (a1) atau membalas token lalu berhenti (a2)
./traffic-builder/.venv/bin/python traffic-builder/traffic.py --host 127.0.0.1 --port 8443 --kind a2 --rate 10 --duration 10
```

Di Windows, ganti `./traffic-builder/.venv/bin/python` menjadi `.\traffic-builder\.venv\Scripts\python.exe`.

Untuk menjalankan skenario penuh HTTP/3, HTTP/2, fallback, lonjakan pengguna sah, dan transisi beban dengan 5 proses berimbang, gunakan `experiments/runner_http3.py`.
