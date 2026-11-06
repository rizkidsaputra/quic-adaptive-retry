# Alat pengelolaan VM

Opsional untuk laptop pengelola. Pembuatan lab dapat memakai Git clone dan SSH biasa tanpa folder ini.

`vm.py` membantu menjalankan perintah SSH, mengirim source, dan mengambil hasil. Dependensinya Paramiko 3.5.1. Dari root repo pada Windows:

```powershell
python -m venv tools/.venv
.\tools\.venv\Scripts\python.exe -m pip install -r tools/requirements.txt
```

## Operasi script

- `run '<perintah>'`: menjalankan perintah di VM dan meneruskan exit status.
- `push`: mengirim file dari root repo ke `/home/<user>/quic-adaptive-retry`; direktori `.git`, `.venv`, `bin`, `results`, dan `__pycache__` dilewati. File lama di VM tidak dihapus.
- `pull`: mengambil hasil VM ke `results/vm` pada laptop.

Default host `192.168.56.108` dan user `quic` dapat diganti dengan `--host` dan `--user`. Password diminta saat berjalan atau dibaca dari `QUIC_LAB_PASSWORD`. Jangan menyimpannya di source.

Script memuat known_hosts OpenSSH. Pada host baru, fingerprint ditampilkan dan key disimpan di `~/.ssh/quic-lab-known-hosts`; cocokkan fingerprint dengan konsol VM. Koneksi berikutnya menolak key yang berubah.

GitHub menjadi jalur utama distribusi source tim. Operasi `push` helper adalah sinkronisasi file, bukan `git push`: commit dan riwayat Git tidak ikut dikirim. Setelah source Go berubah, bangun ulang server dari folder `lab-server`.

Jangan menyimpan file pribadi, password, atau private key di root repo. Helper mengirim file di luar direktori pengecualiannya, termasuk file yang belum dicatat Git.
