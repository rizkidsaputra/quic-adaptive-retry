# Traffic builder

Klien QUIC untuk mesin pengirim trafik. Jalur utama lab menggunakan Windows langsung agar generator tidak memakai jatah dua vCPU VM. Python 3.11 atau lebih baru diperlukan karena script memakai `asyncio.timeout`.

## Instalasi Windows

Pasang Git dan Python 64-bit terlebih dahulu; aktifkan pilihan penambahan Python ke PATH. Dari root repository pada PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
```

Script membuat `traffic-builder/.venv` dan memasang versi paket pada `requirements-windows.lock`. Execution policy hanya diubah untuk proses PowerShell itu. Interpreter kemudian berada di `traffic-builder\.venv\Scripts\python.exe`. Tidak perlu mengaktifkan venv, memasang Go, atau memakai WSL. Instalasi pertama membutuhkan Internet dan tidak mengirim trafik.

## Alternatif Linux

Pasang `python3` dan `python3-venv`, lalu dari root repo:

```bash
bash traffic-builder/setup.sh
```

Interpreter berada di `traffic-builder/.venv/bin/python`. Lock Linux direkam pada Ubuntu dengan Python 3.12. Mode generator dan server dalam satu VM dapat dipakai untuk pemeriksaan fungsi; keduanya akan berbagi resource.

## Isi folder

| File | Fungsi |
|---|---|
| `traffic.py` | Klien sah dan pembangkit Initial yang tidak menyelesaikan handshake |
| `setup.ps1` | Installer Windows |
| `setup.sh` | Installer Linux |
| `requirements.txt` | Dependensi langsung: aioquic 1.3.0 |
| `requirements-windows.lock` | Dependensi lengkap Windows |
| `requirements-linux.lock` | Dependensi lengkap Linux |

Generator mandiri tidak membutuhkan Paramiko. Dependensi SSH dipisahkan ke `tools`; lingkungan lengkap pengatur run berada di `experiments`.

## Perilaku script

`legit` menyelesaikan handshake, mengirim `ping`, memeriksa echo, dan menutup koneksi. `a1` mengirim Initial tanpa membaca balasan. `a2` membalas Retry dengan Initial bertoken lalu berhenti sebelum memproses flight TLS server. `a3` memakai alur A2 dengan waktu mempertahankan socket yang dapat diatur; belum ada retransmission slow-handshake yang dikendalikan.

`--host` dan `--port` menentukan server; defaultnya `192.168.56.108:4433`. `--rate` mengatur attempt/detik, `--duration` durasi pengiriman, `--concurrency` batas operasi serentak, `--timeout` waktu tunggu klien, `--hold` durasi mempertahankan socket pada mode beban, dan `--output` path CSV.

Target dibatasi ke IPv4 private/loopback tanpa spoofing. Batas alat adalah 1.000 attempt/detik, 1.000 operasi serentak, dan 600 detik per pemanggilan; angka itu bukan jaminan kapasitas mesin.

Keluaran berupa CSV per-attempt dan JSON ringkasan. Path relatif dihitung dari direktori terminal; gunakan root repo sebagai direktori kerja. `success` pada mode beban berarti operasi generator berjalan, bukan handshake server berhasil. `retry_seen` dan `token_initial_sent` merupakan pengamatan klien. Attempt yang dilewati karena concurrency dilaporkan terpisah di JSON.

Klien tidak berbagi token cache atau sesi antarkoneksi. Verifikasi CA sertifikat dinonaktifkan untuk sertifikat lab; pengaturan itu tidak ditujukan untuk klien produksi.
