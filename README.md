# QUIC Adaptive Retry

Repository untuk server QUIC Ubuntu dan pembangkit trafik Windows. Keduanya berkomunikasi melalui jaringan host-only VirtualBox. QUIC adalah protokol transport di atas UDP yang menggunakan TLS 1.3; lab ini berfokus pada handshake dan Retry, dengan layanan echo sederhana tanpa HTTP/3.

## Struktur repository

| Folder | Isi | Mesin |
|---|---|---|
| [lab-server](lab-server/README.md) | Server quic-go, instalasi Go, konfigurasi buffer, monitor, alat jaringan | Ubuntu VM |
| [traffic-builder](traffic-builder/README.md) | Klien/generator Python dan installer Windows/Linux | Windows; Linux untuk alternatif satu VM |
| [experiments](experiments/README.md) | Pengatur run, analisis, dan pemeriksaan hasil | Disiapkan ketika masuk tahap eksperimen |
| [tools](tools/README.md) | Bantuan SSH dan pemindahan source/hasil | Laptop pengelola, opsional |

## Instalasi server Ubuntu

Pada Ubuntu 24.04 LTS x86-64 dengan akses sudo, Git, dan OpenSSH Server:

```bash
git clone https://github.com/rizkidsaputra/quic-adaptive-retry.git
cd quic-adaptive-retry
bash lab-server/setup.sh
```

## Instalasi traffic builder Windows

Pada PowerShell Windows dengan Git dan Python 3.11 atau lebih baru:

```powershell
git clone https://github.com/rizkidsaputra/quic-adaptive-retry.git
Set-Location quic-adaptive-retry
powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
```

Perintah clone mengasumsikan repo sudah diunggah dan akun tim memiliki akses. Installer menyiapkan lingkungan tanpa memulai eksperimen. Penjelasan script, parameter, serta lokasi keluaran ada pada README masing-masing folder.

Raw results, binary, dan virtual environment tidak masuk Git. Password SSH tidak disimpan dalam source. Kode eksperimen dipertahankan untuk tahap berikutnya; penyiapan lab hanya membutuhkan dua installer di atas.
