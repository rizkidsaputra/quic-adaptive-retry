# Membuat lab dari awal

## 1. QUIC yang perlu dipahami

QUIC adalah protokol transport di atas UDP. Keandalan pengiriman, enkripsi TLS 1.3, dan pengaturan koneksi dikerjakan oleh QUIC. Karena memakai UDP, `ping` atau tes port TCP tidak membuktikan server QUIC dapat diakses.

Sebelum mengirim data aplikasi, klien dan server melakukan handshake. Paket pertama klien disebut Initial. Walaupun dienkripsi, kunci perlindungan Initial dapat diturunkan dari informasi pada paket; Initial bukan bukti bahwa pengirim sudah dipercaya.

Server boleh membalas dengan Retry, yang membawa token. Klien mengirim Initial baru dengan token itu. Bila token valid, server mendapat bukti bahwa alamat klien bisa menerima balasan. Ada tambahan satu perjalanan pulang-pergi jaringan. Token valid tidak membuktikan klien akan menyelesaikan handshake atau memakai layanan secara baik.

Eksperimen memeriksa pertukaran ini: kapan tambahan biaya Retry layak dibayar, berapa resource yang dihemat, dan apakah pengguna sah ikut terganggu.

## 2. Arsitektur

```mermaid
flowchart LR
  subgraph Laptop["Laptop Windows"]
    R["run.py: urutan run dan pengambilan hasil"]
    L["traffic.py legit: handshake dan echo"]
    A["traffic.py a1/a2/a3: beban handshake"]
  end
  subgraph VM["Ubuntu VM, 2 vCPU, RAM 5.7 GiB"]
    S["quic-go server, UDP 4433"]
    C["controller Retry"]
    M["monitor.py: CPU dan RSS"]
    D["results: CSV dan log"]
    C --> S
    S --> D
    M --> D
  end
  L -->|"QUIC melalui host-only"| S
  A -->|"QUIC melalui host-only"| S
  R -->|"SSH TCP 22"| VM
```

Adapter NAT VM menyediakan akses Internet untuk instalasi. Adapter host-only menyediakan jalur Windows ke VM, pada setup ini `192.168.56.108`. Trafik eksperimen diarahkan ke alamat host-only. Tidak dibutuhkan port forwarding NAT.

Windows dan VM tetap memakai satu komputer fisik. Pemisahan proses ini menghindari generator memakai jatah 2 vCPU VM, tetapi belum memisahkan CPU fisik, memori host, dan scheduler hypervisor. Jangan menjalankan permainan, rendering, update besar, atau workload lain selama pengambilan data. WSL tidak diperlukan untuk jalur utama.

## 3. Siapkan VirtualBox dan Ubuntu

Gunakan Ubuntu Server 24.04 LTS, 2 vCPU, sekitar 6 GB RAM, disk virtual sekitar 55 GB. Aktifkan NAT pada adapter 1 dan host-only pada adapter 2. Install OpenSSH server. Alamat IP bisa berbeda pada VM baru.

Di terminal VM:

```bash
ip -br address
nproc
free -h
df -h /
lsblk
sudo systemctl enable --now ssh
sudo systemctl status ssh --no-pager
```

Pada mesin yang diperiksa, root filesystem hanya 26 GB, bukan seluruh disk virtual 55 GB. Ruang kosong sekitar 18 GB cukup untuk pilot, sehingga partisi tidak diubah. Periksa `df -h /` sebelum menyimpan capture besar.

Di PowerShell Windows:

```powershell
Test-NetConnection 192.168.56.108 -Port 22
ssh quic@192.168.56.108
```

Login menggunakan akun VM tim. Password dimasukkan saat diminta; tidak disimpan dalam repository. Perintah `exit` mengakhiri sesi SSH.

## 4. Siapkan folder Windows

Folder kerja mesin ini:

```powershell
Set-Location D:\Foresty\intern\quic-adaptive-retry
python --version
git --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.lock
```

Untuk mesin lain, salin/clone repo ke folder pilihan lalu jalankan perintah dari root repo. `requirements-windows.lock` merekam seluruh versi Python yang digunakan saat penyiapan. `requirements.txt` mencatat dependensi langsung. Gunakan lock untuk mengulang lingkungan Windows yang sama; dependensi platform Linux perlu direkam sendiri.

## 5. Siapkan paket Ubuntu

Masuk dengan SSH, lalu:

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-venv sysstat iproute2 tcpdump curl ca-certificates
mkdir -p ~/opt
curl -fL https://go.dev/dl/go1.27.3.linux-amd64.tar.gz -o /tmp/quic-lab-go.tar.gz
echo '65efbc80fdc1fa2cd2631cad5b481777a68e8725f34e89f50fc6ac714e379b40  /tmp/quic-lab-go.tar.gz' | sha256sum -c -
tar -C ~/opt -xzf /tmp/quic-lab-go.tar.gz
export PATH="$HOME/opt/go/bin:$PATH"
go version
```

Tar hanya diekstrak setelah checksum cocok. Instalasi Go berada di direktori akun, tidak mengganti Go sistem. Pada terminal SSH baru, jalankan kembali `export PATH=...`, atau gunakan `~/opt/go/bin/go` secara langsung. Versi ini dikunci untuk lab, bukan instruksi untuk selalu memakai versi terbaru.

## 6. Kirim kode dan build

Kembali ke PowerShell Windows:

```powershell
.\.venv\Scripts\python.exe tools\vm.py push
.\.venv\Scripts\python.exe tools\vm.py run 'cd ~/quic-adaptive-retry && export PATH=$HOME/opt/go/bin:$PATH && go mod download && go build -o bin/quic-server ./cmd/server'
```

`push` mengirim source ke `/home/quic/quic-adaptive-retry`, tanpa virtual environment, binary, hasil, atau riwayat Git. Ini sinkronisasi file, bukan clone Git; ia tidak menghapus file lama di VM. Setelah repo dipublikasikan, tim dapat memakai `git clone <URL-repo-tim>` dan checkout commit yang sama di kedua mesin. URL remote belum ditentukan pada penyiapan ini.

Pada koneksi pertama, helper menyimpan host key VM di `%USERPROFILE%\.ssh\quic-lab-known-hosts`. Runner menolak host key yang belum dikenal atau berubah. Fingerprint dapat dicek di konsol VM dengan:

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Jangan menghapus key yang berubah tanpa memeriksa apakah VM memang diinstall ulang.

## 7. Tes manual

Sebelum menjalankan server, pasang batas buffer UDP yang sama untuk semua kebijakan. Dari folder repo pada VM:

```bash
sudo install -m 644 config/90-quic-lab.conf /etc/sysctl.d/90-quic-lab.conf
sudo sysctl -p /etc/sysctl.d/90-quic-lab.conf
sysctl net.core.rmem_max net.core.wmem_max
```

Nilainya 7.340.032 byte sesuai [panduan quic-go](https://quic-go.net/docs/quic/optimizations/#udp-buffer-sizes). Ini menaikkan batas maksimum yang boleh diminta socket, bukan langsung mencadangkan RAM sebesar itu untuk setiap koneksi. Nilai awal VM adalah 212.992 byte. Untuk membatalkan konfigurasi lab, hapus file konfigurasi tersebut lalu jalankan `sudo sysctl -w net.core.rmem_max=212992 net.core.wmem_max=212992`. Jangan mengganti buffer di tengah batch; mulai batch baru dan catat perubahannya.

Terminal SSH VM, dari folder repo:

```bash
mkdir -p results/manual
./bin/quic-server -listen 192.168.56.108:4433 -policy always -metrics results/manual/server.csv
```

Biarkan terminal itu terbuka. Di PowerShell:

```powershell
.\.venv\Scripts\python.exe lab\traffic.py --kind legit --rate 2 --duration 5 --output results\manual\legit.csv
.\.venv\Scripts\python.exe lab\traffic.py --kind a2 --rate 2 --duration 5 --output results\manual\a2.csv
```

Klien sah harus berhasil melakukan echo. Pada A2 dengan Always Retry, `retry_seen` dan `token_initial_sent` harus bertambah, sedangkan koneksi tersebut tidak boleh dihitung sebagai handshake selesai. Hentikan server dengan Ctrl+C. Server manual harus berhenti sebelum runner memakai port yang sama.

Jika gagal, periksa:

```bash
ss -lunp | grep 4433
ip -br address
sudo ufw status
tail -n 20 results/manual/server.csv
```

Jika UFW aktif, tambahkan aturan UDP 4433 hanya dari IP host-only laptop: `sudo ufw allow from <IP-laptop> to any port 4433 proto udp`. Jangan menonaktifkan seluruh firewall. `Test-NetConnection -Port 4433` menguji TCP sehingga bukan tes yang tepat untuk layanan ini.

## 8. Mode seluruhnya satu VM, bila diperlukan

Di VM, buat lingkungan Python setelah source dikirim:

```bash
cd ~/quic-adaptive-retry
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip freeze > requirements-linux.lock
mkdir -p results/loopback
./bin/quic-server -listen 127.0.0.1:4433 -policy always -metrics results/loopback/server.csv
```

Di terminal SSH kedua:

```bash
cd ~/quic-adaptive-retry
.venv/bin/python lab/traffic.py --host 127.0.0.1 --kind legit --rate 5 --duration 10 --output results/loopback/legit.csv
```

Mode ini untuk pemeriksaan fungsi. Catat bahwa server dan generator bersaing pada dua vCPU yang sama; jangan mencampur hasilnya dengan hasil generator Windows.

Referensi dasar: [RFC 9000](https://www.rfc-editor.org/rfc/rfc9000.html), [API quic-go yang dikunci](https://pkg.go.dev/github.com/quic-go/quic-go@v0.64.1), [arsip rilis Go](https://go.dev/dl/).
