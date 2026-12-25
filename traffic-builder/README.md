# Traffic Builder

Komponen klien QUIC/HTTP/3/HTTP/2 untuk mesin pengirim trafik (Windows 64-bit dengan Python 3.11+ sebagai jalur utama agar generator terisolasi dari CPU server Linux).

## Instalasi Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\traffic-builder\setup.ps1
.\traffic-builder\.venv\Scripts\python.exe -m pip install -r .\traffic-builder\requirements.txt
```

## Alternatif Linux

```bash
bash traffic-builder/setup.sh
./traffic-builder/.venv/bin/python -m pip install -r traffic-builder/requirements.txt
```

## Isi Folder

| File | Fungsi |
|---|---|
| `traffic.py` | Klien mandiri (tahap awal echo lab) untuk pengujian cepat `legit`, `a1`, `a2`, `a3` |
| `setup.ps1`, `setup.sh` | Installer virtual environment Windows dan Linux |
| `requirements.txt` | Dependensi langsung: `aioquic==1.3.0`, `h2==4.3.0` |
| `requirements-windows.lock`, `requirements-linux.lock` | Lock dependensi platform |

Untuk eksperimen HTTP/3 + HTTP/2 + fallback berimbang 5 proses (A1, A2, mix 50:50, flash crowd, transisi maju & balik), gunakan [experiments/runner_http3.py](../experiments/runner_http3.py).
