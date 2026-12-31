# Panduan Deploy Server Produksi — Debian 12, 1 CPU / 1 GB RAM

Panduan langkah demi langkah memasang Aplikasi Penjadwalan (`jadwal-sismara`) di server baru **Debian 12 (bookworm)** dengan spesifikasi minimal **1 vCPU, 1 GB RAM**.

Aplikasi ini ringan: Flask + Gunicorn 1 worker + SQLite. Dengan swap 2 GB, server 1 GB RAM cukup untuk melayani satu sekolah.

> Asumsi panduan:
> - Anda punya akses SSH dengan user yang bisa `sudo` (contoh user `deploy`; ganti sesuai user Anda).
> - Folder aplikasi: `/opt/jadwal-sismara`.
> - Domain: `jadwal.sismara.id` (bisa diganti domain/IP Anda).
> - Port aplikasi di host: `127.0.0.1:5000` (default; hanya lokal, diakses lewat Nginx).
>
> **Jika reverse proxy sudah ada di server lain:** lewati bagian Nginx + Certbot di server aplikasi (bagian 8–9), lalu ikuti **Bagian 8B** di bawah. Intinya server aplikasi hanya menjalankan container di IP privat/VPN, dan server reverse proxy yang meneruskan domain + HTTPS ke server aplikasi.

---

## 0. Ringkasan Arsitektur

```text
Internet/LAN → Nginx :80/:443 (jadwal.sismara.id)
                    ↓ reverse proxy
             127.0.0.1:5000 (host)
                    ↓
        container jadwal-sismara (Gunicorn 1 worker, 4 thread)
                    ↓ bind mount
        /opt/jadwal-sismara/data/jadwal_ajar_sman1jepara.db
```

Kebutuhan resource perkiraan:

| Komponen | RAM idle | Keterangan |
|---|---|---|
| Container aplikasi | ± 80–200 MB | 1 worker Gunicorn |
| Nginx | ± 10–30 MB | reverse proxy + HTTPS |
| Docker daemon | ± 50–100 MB | |
| OS Debian 12 | ± 100–200 MB | |
| **Sisa** | ± 400–700 MB | gunakan swap 2 GB untuk cadangan |

Jangan menaikkan `GUNICORN_WORKERS` di server 1 GB karena aplikasi memakai SQLite (1 worker menjaga agar penulisan tidak saling mengunci).

---

## 1. Masuk ke Server & Update Sistem

```bash
ssh deploy@IP_SERVER
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl ca-certificates gnupg sqlite3 ufw nginx

# Set timezone (opsional, disarankan)
sudo timedatectl set-timezone Asia/Jakarta
```

Cek resource awal:

```bash
nproc          # harus 1
free -h        # total RAM ~1 GB
df -h /        # pastikan ada ruang kosong minimal 5–10 GB
```

---

## 2. Tambahkan Swap 2 GB (Wajib untuk 1 GB RAM)

Swap mencegah aplikasi atau Docker mati mendadak saat memori penuh (misalnya saat generate jadwal atau import Excel).

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile

echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

sudo tee /etc/sysctl.d/99-jadwal-swap.conf >/dev/null <<'EOF'
vm.swappiness=20
EOF
sudo sysctl --system
```

Verifikasi:

```bash
free -h
swapon --show
```

Seharusnya muncul kolom `Swap` sekitar `2.0Gi`.

---

## 3. Install Docker Engine + Compose Plugin (Debian 12)

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg \
  -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin

sudo systemctl enable --now docker
```

Tambahkan user Anda ke grup `docker` agar tidak perlu `sudo` setiap menjalankan Docker:

```bash
sudo usermod -aG docker $USER
newgrp docker
```

Verifikasi:

```bash
docker --version
docker compose version
docker ps
```

> Jika `docker ps` masih `permission denied`, logout lalu login SSH lagi (atau jalankan `newgrp docker`).

### Batasi ukuran log Docker (hemat disk)

```bash
sudo tee /etc/docker/daemon.json >/dev/null <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "10m",
    "max-file": "3"
  }
}
EOF
sudo systemctl restart docker
```

---

## 4. Ambil Kode Aplikasi ke `/opt/jadwal-sismara`

### Opsi A — Repo public (paling sederhana)

```bash
sudo mkdir -p /opt/jadwal-sismara
sudo chown "$USER":"$USER" /opt/jadwal-sismara
git clone https://github.com/inidekuid/jadwal-sismara.git /opt/jadwal-sismara
cd /opt/jadwal-sismara
```

### Opsi B — Repo private (Deploy Key read-only)

Di server:

```bash
sudo mkdir -p /opt/jadwal-sismara
sudo chown "$USER":"$USER" /opt/jadwal-sismara

ssh-keygen -t ed25519 -C "deploy-jadwal-produksi" \
  -f ~/.ssh/id_ed25519_jadwal -N ""
cat ~/.ssh/id_ed25519_jadwal.pub
```

Salin public key ke GitHub: **repo → Settings → Deploy keys → Add deploy key** (tanpa write access).

Lalu clone:

```bash
cat >> ~/.ssh/config <<'EOF'
Host github-jadwal
  HostName github.com
  User git
  IdentityFile ~/.ssh/id_ed25519_jadwal
  IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config

git clone git@github-jadwal:inidekuid/jadwal-sismara.git /opt/jadwal-sismara
cd /opt/jadwal-sismara
```

Untuk update kode berikutnya: `git pull --ff-only` di folder ini.

---

## 5. Konfigurasi `.env`

```bash
cd /opt/jadwal-sismara
cp .env.example .env
chmod 600 .env
```

Buat kunci rahasia acak:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Edit `.env`:

```bash
nano .env
```

Isi minimal:

```env
JADWAL_SECRET_KEY=<hasil string acak di atas>
JADWAL_SYNC_TOKEN=
JADWAL_PORT=5000
JADWAL_IMAGE_TAG=latest
```

Keterangan:

- `JADWAL_SECRET_KEY` wajib diganti — menandatangani cookie login admin/guru.
- `JADWAL_SYNC_TOKEN` opsional; bisa juga dibuat lewat menu Admin → Integrasi MCKS/Jurnal.
- `JADWAL_PORT=5000` hanya bind ke `127.0.0.1` (tidak terbuka ke internet).

---

## 6. Siapkan Database

### Opsi A — Instalasi baru (data kosong)

Tidak perlu membuat file apa pun. Saat container pertama kali start, entrypoint otomatis:

1. Membuat skema dari `schema.sql`.
2. Mengisi `waktu_pelajaran` bawaan.
3. Menambahkan **26 mapel referensi SMA**.
4. Membuat periode default.

Cukup siapkan folder `data` dengan pemilik UID 1000 (user di dalam container):

```bash
mkdir -p data
sudo chown -R 1000:1000 data
```

Setelah aplikasi hidup, login admin (`admin` / `admin123`), ganti password, lalu buka **Admin → Import Data** dan unggah:

1. Data Guru (`template_data_guru.xlsx`)
2. Data Kelas (`template_kelas.xlsx`)
3. Plot Mingguan (`template_plot_mengajar_perminggu.xlsx`)
4. Jadwal (`template_jadwal_pelajaran.xlsx`)

Template bisa diunduh langsung dari halaman Import Data.

### Opsi B — Migrasi database dari server lama

Lakukan saat aplikasi lama sudah berhenti atau setelah jam kerja:

Di server lama:

```bash
# backup aman menggunakan SQLite backup API
python3 - <<'PY'
import sqlite3
src = sqlite3.connect('/var/www/html/sismara/jadwal/data/jadwal_ajar_sman1jepara.db')
dst = sqlite3.connect('/tmp/jadwal-migrasi.db')
src.backup(dst)
dst.close(); src.close()
print('backup selesai')
PY
```

Salin ke server baru (dari komputer yang bisa akses keduanya, atau `scp` langsung bila memungkinkan):

```bash
scp /tmp/jadwal-migrasi.db deploy@IP_SERVER:/tmp/jadwal-migrasi.db
```

Di server baru:

```bash
cd /opt/jadwal-sismara
mkdir -p data
cp /tmp/jadwal-migrasi.db data/jadwal_ajar_sman1jepara.db
sudo chown -R 1000:1000 data
sqlite3 data/jadwal_ajar_sman1jepara.db "PRAGMA integrity_check;"
# hasil harus: ok
```

> Jangan pernah mengunggah file `.db` ke GitHub atau tempat publik. Isinya data pribadi guru.

---

## 7. Jalankan Container

Jika package GHCR masih public, langsung jalankan:

```bash
cd /opt/jadwal-sismara
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
```

Jika package GHCR sudah **private**, login dulu dengan token `read:packages`:

```bash
echo "TEMPEL_GHCR_TOKEN" | docker login ghcr.io -u inidekuid --password-stdin
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
```

Cek status dan log:

```bash
docker compose ps
docker logs jadwal-sismara --tail 50
curl -fsS http://127.0.0.1:5000/healthz
```

Hasil yang diharapkan:

- `docker compose ps` → status `Up (healthy)`.
- `healthz` → `{"ok":true}`.

Cek memori:

```bash
docker stats --no-stream
```

---

## 8. Pasang Reverse Proxy Nginx

Salin contoh konfigurasi dari repo:

```bash
cd /opt/jadwal-sismara
sudo cp deploy/nginx/jadwal.sismara.id.conf /etc/nginx/sites-available/jadwal
sudo ln -sf /etc/nginx/sites-available/jadwal /etc/nginx/sites-enabled/jadwal
sudo rm -f /etc/nginx/sites-enabled/default
```

Sesuaikan `server_name` jika domain berbeda:

```bash
sudo nano /etc/nginx/sites-available/jadwal
```

Contoh bila memakai domain `jadwal.sismara.id` (sudah sesuai file default):

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name jadwal.sismara.id;

    client_max_body_size 25M;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
```

Jika hanya punya IP tanpa domain, ganti `server_name jadwal.sismara.id;` menjadi `server_name _;`.

Aktifkan:

```bash
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
```

Pastikan DNS domain mengarah ke IP server (A record), lalu uji:

```bash
curl -I -H "Host: jadwal.sismara.id" http://127.0.0.1
```

Atau buka `http://IP_SERVER` / `http://jadwal.sismara.id` dari browser.

---

## 8B. Jika Reverse Proxy Berada di Server Lain

Topologi:

```text
Internet → Reverse Proxy (Nginx/Apache + HTTPS, DNS jadwal.sismara.id)
                │  http://IP_PRIVAT_APLIKASI:5000
                ▼
        Server aplikasi Debian 12 (container Docker :8000)
```

Server aplikasi **tidak perlu** memasang Nginx atau Certbot. Yang perlu dipastikan: server reverse proxy bisa menjangkau `IP_PRIVAT_APLIKASI:5000`.

### 1. Pilih alamat bind yang aman di server aplikasi

Jangan buka port 5000 ke internet publik. Pilihan yang disarankan:

- **Satu jaringan LAN/privat** dengan reverse proxy → pakai IP privat server aplikasi, mis. `10.10.0.15`.
- **Beda jaringan/cloud** → pasang **Tailscale/WireGuard** di kedua server, lalu pakai IP VPN/Tailscale (mis. `100.x.y.z`).
- Jika terpaksa lewat IP publik, batasi port 5000 di firewall cloud/penyedia hanya dari IP reverse proxy, dan sebaiknya tetap pakai VPN.

Di server aplikasi, cek IP yang dipakai:

```bash
hostname -I
# contoh hasil: 10.10.0.15 172.17.0.1
```

Edit `.env` di server aplikasi:

```bash
cd /opt/jadwal-sismara
nano .env
```

Tambahkan/ubah:

```env
JADWAL_BIND=10.10.0.15
JADWAL_PORT=5000
```

Ganti `10.10.0.15` dengan IP privat/VPN server aplikasi. Jangan isi `0.0.0.0` kecuali port 5000 sudah dibatasi ketat oleh firewall jaringan/cloud.

Recreate container agar binding berubah:

```bash
docker compose up -d --force-recreate jadwal
docker compose ps
```

Verifikasi port sekarang bind ke IP privat:

```bash
ss -ltnp | grep 5000
# contoh: 10.10.0.15:5000 -> 8000
```

Dari **server reverse proxy**, uji koneksi ke aplikasi:

```bash
curl -fsS http://10.10.0.15:5000/healthz
# harus: {"ok":true}
```

> **Penting soal firewall Docker:** port yang dipublish Docker dapat melewati aturan UFW bawaan. Karena itu gunakan IP privat/VPN + firewall jaringan/cloud (Security Group), atau tambahkan aturan di chain `DOCKER-USER` untuk membatasi hanya IP reverse proxy. Jangan mengandalkan `ufw deny 5000` saja.

Contoh aturan `DOCKER-USER` di server aplikasi (ganti `IP_PROXY` dan nama interface jika perlu):

```bash
sudo iptables -I DOCKER-USER -p tcp --dport 5000 ! -s IP_PROXY -j DROP
sudo apt install -y iptables-persistent
sudo netfilter-persistent save
```

### 2. Konfigurasi reverse proxy di server lain

Asumsi: reverse proxy memakai Nginx dan sudah menangani HTTPS/Certbot untuk domain `jadwal.sismara.id`. Tambahkan/ubah upstream ke IP aplikasi.

**Contoh Nginx di server reverse proxy:**

```nginx
upstream jadwal_app {
    server 10.10.0.15:5000;
}

server {
    listen 80;
    listen [::]:80;
    server_name jadwal.sismara.id;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name jadwal.sismara.id;

    # sesuaikan path sertifikat dengan yang dipakai server proxy Anda
    ssl_certificate     /etc/letsencrypt/live/jadwal.sismara.id/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/jadwal.sismara.id/privkey.pem;

    client_max_body_size 25M;

    location / {
        proxy_pass http://jadwal_app;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }

    access_log /var/log/nginx/jadwal-access.log;
    error_log  /var/log/nginx/jadwal-error.log;
}
```

Lalu di server reverse proxy:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

**Contoh Apache di server reverse proxy:**

```apache
<VirtualHost *:443>
    ServerName jadwal.sismara.id

    SSLEngine on
    SSLCertificateFile    /etc/letsencrypt/live/jadwal.sismara.id/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/jadwal.sismara.id/privkey.pem

    ProxyPreserveHost On
    ProxyRequests Off
    ProxyPass / http://10.10.0.15:5000/
    ProxyPassReverse / http://10.10.0.15:5000/

    RequestHeader set X-Forwarded-Proto "https"
    RequestHeader set X-Forwarded-Host "%{HTTP_HOST}s"

    ErrorLog ${APACHE_LOG_DIR}/jadwal-error.log
    CustomLog ${APACHE_LOG_DIR}/jadwal-access.log combined
</VirtualHost>
```

Modul yang dibutuhkan Apache: `a2enmod proxy proxy_http headers ssl rewrite`, lalu `sudo systemctl reload apache2`.

### 3. DNS & HTTPS

- DNS `jadwal.sismara.id` **cukup diarahkan ke IP server reverse proxy**, bukan ke server aplikasi.
- Sertifikat HTTPS (Certbot) dijalankan di server reverse proxy.
- Di server aplikasi **tidak perlu** membuka port 80/443 dan tidak perlu Certbot.

Uji dari luar:

```bash
curl -I https://jadwal.sismara.id
curl -fsS https://jadwal.sismara.id/healthz
```

### 4. Firewall server aplikasi (tanpa Nginx)

Karena reverse proxy di server lain, di server aplikasi cukup:

```bash
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status
```

Untuk akses dari proxy ke port 5000 gunakan jaringan privat/VPN atau aturan `DOCKER-USER`/firewall cloud seperti di atas.

### 5. CI/CD tetap ke server aplikasi

Job deploy GitHub Actions tetap SSH ke **server aplikasi** (`DEPLOY_HOST` = IP/hostname SSH server aplikasi), bukan ke server reverse proxy. Server reverse proxy tidak perlu diubah saat deploy aplikasi, selama upstream `10.10.0.15:5000` tetap sama.

---

## 9. Firewall & HTTPS (Jika Nginx di Server Aplikasi)

### Firewall UFW

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status
```

Pastikan port 5000 **tidak** dibuka ke publik — container hanya bind ke `127.0.0.1`. Cek:

```bash
ss -ltnp | grep 5000
# seharusnya 127.0.0.1:5000, bukan 0.0.0.0:5000
```

### HTTPS gratis dengan Certbot (disarankan)

Pastikan DNS `jadwal.sismara.id` sudah mengarah ke IP server, lalu:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d jadwal.sismara.id
```

Ikuti wizard (pilih redirect HTTP → HTTPS). Certbot otomatis memasang timer renew; cek:

```bash
sudo systemctl status certbot.timer
sudo certbot renew --dry-run
```

---

## 10. Login Pertama & Setup Data

Buka `https://jadwal.sismara.id` (atau `http://IP_SERVER`).

Login awal:

| Peran | Username | Password awal |
|---|---|---|
| Admin | `admin` | `admin123` |
| Guru | kode guru (mis. `A1`) | sama dengan kode guru |

Langkah wajib setelah login:

1. **Ganti password admin** di dasbor admin.
2. Buka **Admin → Import Data** bila instalasi baru:
   - Import Data Guru
   - Import Data Kelas
   - Import Plot Mingguan (pilih periode)
   - Import Jadwal (pilih periode, mode Ganti)
3. Buka **Validasi Jadwal** untuk memastikan data konsisten.
4. Minta guru mengganti password masing-masing.

Cek halaman penting:

- `/healthz` → `{"ok":true}`
- `/login` → 200
- `/admin` → setelah login admin

---

## 11. Backup Otomatis (Wajib)

Database SQLite ada di `data/jadwal_ajar_sman1jepara.db`. Aplikasi sudah membuat backup otomatis saat migrasi/import, tetapi tetap siapkan backup harian.

Buat skrip:

```bash
sudo tee /usr/local/bin/backup-jadwal.sh >/dev/null <<'EOF'
#!/bin/sh
set -e
cd /opt/jadwal-sismara
python3 - <<'PY'
import sqlite3, datetime, pathlib
src = sqlite3.connect('data/jadwal_ajar_sman1jepara.db')
stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
tujuan = pathlib.Path('data/backups') / f'jadwal_ajar_sman1jepara.backup-{stamp}-harian.db'
tujuan.parent.mkdir(parents=True, exist_ok=True)
dst = sqlite3.connect(tujuan)
src.backup(dst)
dst.close(); src.close()
print('backup:', tujuan)
PY
# simpan 14 hari terakhir
find /opt/jadwal-sismara/data/backups -name 'jadwal_ajar_sman1jepara.backup-*-harian.db' -mtime +14 -delete
EOF
sudo chmod +x /usr/local/bin/backup-jadwal.sh
```

Jalankan manual untuk mencoba:

```bash
/usr/local/bin/backup-jadwal.sh
ls -lh /opt/jadwal-sismara/data/backups | tail
```

Tambahkan ke cron harian jam 23.30:

```bash
sudo crontab -e
```

Tambahkan baris:

```cron
30 23 * * * /usr/local/bin/backup-jadwal.sh >> /var/log/backup-jadwal.log 2>&1
```

Salin backup secara berkala ke luar server (Google Drive/USB/server lain), terutama setiap selesai menyusun jadwal.

---

## 12. Hubungkan CI/CD GitHub Actions (Opsional tapi Disarankan)

Setelah server berjalan stabil, deploy berikutnya bisa otomatis dari push ke `main`.

### A. Siapkan SSH key untuk deploy

Di komputer admin (atau di server) buat key pair khusus deploy:

```bash
ssh-keygen -t ed25519 -C "github-actions-jadwal" -f ~/.ssh/jadwal_deploy -N ""
cat ~/.ssh/jadwal_deploy.pub
```

Salin public key ke server baru:

```bash
# di server baru sebagai user deploy
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo "ISI_PUBLIC_KEY_DI_SINI" >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

Pastikan user deploy bisa docker tanpa sudo:

```bash
ssh deploy@IP_SERVER "docker ps"
```

### B. Isi secret di GitHub

Buka **repo → Settings → Secrets and variables → Actions**:

| Secret | Nilai |
|---|---|
| `DEPLOY_HOST` | IP publik / hostname server baru |
| `DEPLOY_USER` | user SSH (mis. `deploy`) |
| `DEPLOY_SSH_KEY` | isi lengkap private key `~/.ssh/jadwal_deploy` |
| `DEPLOY_PORT` | `22` (opsional) |
| `DEPLOY_PATH` | `/opt/jadwal-sismara` |
| `GHCR_TOKEN` | PAT `read:packages` (wajib jika package GHCR private) |
| `GHCR_USERNAME` | `inidekuid` |

Atau lewat `gh` CLI:

```bash
gh secret set DEPLOY_HOST --body "IP_ATAU_HOST_SERVER"
gh secret set DEPLOY_USER --body "deploy"
gh secret set DEPLOY_SSH_KEY < ~/.ssh/jadwal_deploy
gh secret set DEPLOY_PORT --body "22"
gh secret set DEPLOY_PATH --body "/opt/jadwal-sismara"
gh secret set GHCR_TOKEN
gh secret set GHCR_USERNAME --body "inidekuid"
```

> Catatan: GitHub Actions runner hosted butuh akses SSH ke server. Jika server hanya berada di jaringan lokal/NAT tanpa IP publik, job SSH deploy tidak bisa menjangkau server; pilih self-hosted runner atau deploy manual dari server.

### C. Uji pipeline

```bash
gh workflow run "CI/CD"
gh run list --workflow "CI/CD" --limit 3
gh run watch
```

Atau push perubahan kecil ke `main` dan pastikan job **Test → Build & push image → Deploy to production server** hijau.

### D. Update manual jika tidak memakai CD

```bash
cd /opt/jadwal-sismara
git pull --ff-only                    # update compose/config (private repo perlu Deploy Key)
docker compose pull jadwal            # ambil image terbaru dari GHCR
docker compose up -d --remove-orphans jadwal
curl -fsS http://127.0.0.1:5000/healthz
```

---

## 13. Monitoring & Perawatan di 1 GB RAM

```bash
# pemakaian memori & CPU container
docker stats --no-stream

# memori & swap server
free -h

# disk
df -h /

# log aplikasi
docker logs jadwal-sismara --tail 100
docker compose logs -f jadwal

# status container
docker compose ps
```

Bersihkan image lama sesekali:

```bash
docker image prune -f
# jangan jalankan `docker system prune -a --volumes` karena bisa menghapus data/volume
```

Jika container dibunuh karena OOM (cek `dmesg -T | grep -i oom`), pastikan swap aktif dan pertimbangkan batas memori di `compose.override.yaml`:

```yaml
services:
  jadwal:
    mem_limit: 512m
```

---

## 14. Pemecahan Masalah

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| `permission denied` menjalankan `docker` | user belum masuk grup docker | `sudo usermod -aG docker $USER`, logout/login SSH |
| `port is already allocated` | port 5000 terpakai proses lain | `sudo ss -ltnp \| grep :5000`; hentikan proses atau ubah `JADWAL_PORT` |
| Container restart terus | error database/izin folder `data` | `docker logs jadwal-sismara --tail 100`; `sudo chown -R 1000:1000 data` |
| Nginx `502 Bad Gateway` | container belum siap / port salah / proxy server lain tidak bisa menjangkau IP aplikasi | cek `docker compose ps`; dari server proxy jalankan `curl http://IP_APLIKASI:5000/healthz`; cek `JADWAL_BIND` dan firewall/VPN |
| Proxy server lain tidak bisa connect ke `:5000` | `JADWAL_BIND` masih `127.0.0.1` atau port diblokir | set `JADWAL_BIND=IP_PRIVAT_APLIKASI` di `.env`, lalu `docker compose up -d --force-recreate jadwal` |
| Pull image `unauthorized` / `denied` | package GHCR private dan belum login/token salah | `docker login ghcr.io -u inidekuid`, gunakan PAT `read:packages` |
| Aplikasi sangat lambat / OOM | RAM 1 GB tanpa swap atau worker terlalu banyak | aktifkan swap 2 GB, pastikan 1 worker Gunicorn, cek `docker stats` |
| Data hilang setelah recreate container | folder `data/` tidak ter-mount atau terhapus | pastikan `compose.yaml` mount `./data:/app/data`; restore dari backup |
| HTTPS gagal / Certbot gagal | DNS belum mengarah ke IP server / port 80 tertutup | cek `dig +short jadwal.sismara.id`; buka `ufw allow 'Nginx Full'` |
| `database is locked` | ada skrip impor/backup lain menulis bersamaan | hentikan proses lain, jalankan ulang container |
| Deploy Actions timeout SSH | server di belakang NAT / firewall menutup port 22 | buka port SSH atau gunakan self-hosted runner / deploy manual |

---

## 15. Checklist Go-Live

- [ ] Swap 2 GB aktif (`free -h`).
- [ ] Docker + Compose plugin terpasang dan user masuk grup `docker`.
- [ ] Repo ada di `/opt/jadwal-sismara`.
- [ ] `.env` berisi `JADWAL_SECRET_KEY` acak, izin `600`.
- [ ] Database ada di `data/` milik UID 1000; `integrity_check` = `ok` (jika migrasi).
- [ ] Container `Up (healthy)` dan `/healthz` = `{"ok":true}`.
- [ ] Reverse proxy aktif (di server ini atau server lain) dan `/healthz` bisa diakses lewat domain.
- [ ] Port 5000 hanya bind ke `127.0.0.1` (proxy satu server) atau IP privat/VPN (proxy server lain) — tidak terbuka publik.
- [ ] HTTPS Certbot aktif dan auto-renew dicek di server yang menjalankan reverse proxy.
- [ ] Firewall mengizinkan SSH (+ Nginx Full hanya jika Nginx dipasang di server aplikasi).
- [ ] Password admin diganti dari `admin123`.
- [ ] Data guru/kelas/plot/jadwal terisi dan halaman Validasi bersih.
- [ ] Backup harian cron berjalan dan backup disalin ke luar server.
- [ ] Secret CI/CD diisi dan pipeline hijau (jika memakai auto deploy).
- [ ] Log Docker dibatasi agar disk tidak penuh.
