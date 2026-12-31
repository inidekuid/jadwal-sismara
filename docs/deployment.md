# Deployment Produksi (Docker + CI/CD)

Dokumen ini untuk **pengelola server**. Aplikasi berjalan sebagai container Gunicorn di belakang reverse proxy Apache/Nginx, dengan database SQLite di volume `./data`.

## Ringkasan Arsitektur

```
Internet/LAN → Apache/Nginx (jadwal.sismara.id:80/443)
                    ↓ reverse proxy
             127.0.0.1:5000 (host)
                    ↓
              [container jadwal-sismara]  gunicorn wsgi:app (1 worker, 4 thread)
                    ↓ bind mount
             ./data/jadwal_ajar_sman1jepara.db
```

- Hanya 1 worker Gunicorn agar penulisan SQLite tidak saling mengunci; concurrency ditangani thread.
- Database **tidak** masuk image Docker; selalu di volume `./data`.
- Container berjalan sebagai UID/GID `1000:1000`; pastikan folder `data/` dapat ditulis user tersebut (`chown -R 1000:1000 data`).

## 1. Siapkan Server

Prasyarat: Docker Engine + Docker Compose plugin (`docker compose version`), Git, dan reverse proxy (Apache/Nginx) yang sudah melayani domain.

```bash
sudo git clone https://github.com/inidekuid/jadwal-sismara.git /var/www/html/sismara/jadwal
cd /var/www/html/sismara/jadwal
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
# tempel hasilnya ke JADWAL_SECRET_KEY di .env
nano .env
```

Migrasi database lama (jika ada):

```bash
# hentikan layanan lama dulu (systemd/python app.py) agar tidak ada penulisan
mkdir -p data
cp /lokasi/lama/jadwal_ajar_sman1jepara.db data/jadwal_ajar_sman1jepara.db
sudo chown -R 1000:1000 data
```

Jalankan:

```bash
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:5000/healthz
```

Jika database belum ada, entrypoint container otomatis membuat skema dari `schema.sql` beserta jam pelajaran dan 26 mapel referensi SMA. Untuk sekolah baru, masuk sebagai admin lalu buka **Menu Admin → Import Data** dan unggah file Excel (format acuan di `local/sumber/`): Data Guru → Kelas → Plot Mingguan → Jadwal.

## 2. Reverse Proxy

Contoh konfigurasi siap pakai:

- Nginx: `deploy/nginx/jadwal.sismara.id.conf`
- Apache: `deploy/apache/jadwal.sismara.id.conf`

Keduanya meneruskan `jadwal.sismara.id` ke `http://127.0.0.1:5000`. Setelah HTTPS aktif (Certbot), pastikan header `X-Forwarded-Proto` tetap diteruskan.

Jika reverse proxy berada di **server lain**, atur `JADWAL_BIND` di `.env` ke IP privat/VPN server aplikasi (mis. `JADWAL_BIND=10.10.0.15`, default tetap `127.0.0.1`), lalu arahkan `proxy_pass` di server reverse proxy ke `http://10.10.0.15:5000`. Jangan buka port 5000 ke publik; lihat langkah lengkap di [panduan-deploy-debian12-1gb.md](panduan-deploy-debian12-1gb.md#8b-jika-reverse-proxy-berada-di-server-lain).

## 3. Migrasi dari systemd ke Docker (cutover)

Layanan lama berjalan sebagai `sismara-jadwal.service` di `/var/www/html/sismara/jadwal` dan memakai port `127.0.0.1:5000`. Urutan aman:

```bash
cd /var/www/html/sismara/jadwal

# 1. Backup database live (sqlite backup API, aman saat aplikasi berjalan)
mkdir -p data
python3 - <<'PY'
import sqlite3
src = sqlite3.connect('jadwal_ajar_sman1jepara.db')
dst = sqlite3.connect('data/jadwal_ajar_sman1jepara.db')
src.backup(dst)
dst.close(); src.close()
PY
sudo chown -R 1000:1000 data

# 2. Hentikan layanan lama (wajib agar port 5000 bebas)
sudo systemctl disable --now sismara-jadwal.service

# 3. Jalankan container
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:5000/healthz
```

Atau jalankan skrip otomatis (butuh sudo untuk menghentikan systemd):

```bash
./deploy/cutover-from-systemd.sh
```

Konfigurasi systemd lama diarsipkan di `deploy/legacy/sismara-jadwal.service` dan tidak boleh aktif bersamaan dengan container.

## 4. CI/CD GitHub Actions

Panduan lengkap untuk repo private + package GHCR private ada di
[panduan-repo-private-cicd.md](panduan-repo-private-cicd.md).
Untuk server baru Debian 12 dengan 1 CPU / 1 GB RAM, ikuti
[panduan-deploy-debian12-1gb.md](panduan-deploy-debian12-1gb.md).

Workflow: `.github/workflows/ci-cd.yml`

1. **Test** — setiap push/PR: compile check + `python -m unittest discover -s tests -v`.
2. **Build & push** — push ke `main`: build `Dockerfile`, push image ke `ghcr.io/inidekuid/jadwal-sismara` dengan tag `latest` dan `sha-<commit>`.
3. **Deploy** — push ke `main` atau manual `workflow_dispatch`: SSH ke server, `docker compose pull`, `docker compose up -d`, prune image lama.

### Secret yang wajib diisi di GitHub

Buka **Settings → Environments → production** (atau **Settings → Secrets and variables → Actions**) lalu tambahkan:

| Secret | Contoh | Wajib | Keterangan |
|---|---|---|---|
| `DEPLOY_HOST` | `192.168.13.183` | ya | Host SSH server produksi |
| `DEPLOY_USER` | `pakto` | ya | User SSH yang masuk grup `docker` |
| `DEPLOY_SSH_KEY` | isi private key | ya | Private key SSH untuk user deploy |
| `DEPLOY_PORT` | `22` | tidak | Default 22 |
| `DEPLOY_PATH` | `/var/www/html/sismara/jadwal` | tidak | Default path tersebut |
| `GHCR_TOKEN` | PAT `read:packages` | opsional | Wajib jika package GHCR privat |
| `GHCR_USERNAME` | `inidekuid` | tidak | Default owner repo |

Persiapan server untuk deploy SSH:

```bash
# di server: pasang public key ke authorized_keys user deploy
mkdir -p ~/.ssh && chmod 700 ~/.ssh
nano ~/.ssh/authorized_keys   # tempel public key deploy
chmod 600 ~/.ssh/authorized_keys

# pastikan user bisa menjalankan docker tanpa sudo
docker ps
```

Deploy manual dari server (tanpa Actions):

```bash
cd /var/www/html/sismara/jadwal
GHCR_TOKEN=... ./deploy/deploy-local.sh
# atau:
JADWAL_IMAGE_TAG=sha-<commit> docker compose pull jadwal
JADWAL_IMAGE_TAG=sha-<commit> docker compose up -d --remove-orphans jadwal
```

## 5. Backup

Database adalah satu file di `data/jadwal_ajar_sman1jepara.db`:

1. **Backup manual/terjadwal** (disarankan cron harian atau setelah perubahan besar):

```bash
cd /var/www/html/sismara/jadwal
python3 - <<'PY'
import sqlite3, datetime, pathlib
src = sqlite3.connect('data/jadwal_ajar_sman1jepara.db')
stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
dst_path = pathlib.Path('data/backups') / f'jadwal_ajar_sman1jepara.backup-{stamp}-manual.db'
dst_path.parent.mkdir(exist_ok=True)
dst = sqlite3.connect(dst_path)
src.backup(dst)
dst.close(); src.close()
print(dst_path)
PY
```

2. **Backup otomatis aplikasi**: sebelum migrasi struktur, aplikasi menyalin database ke `data/jadwal_ajar_sman1jepara.backup-<waktu>-<label>.db`. Pantau ruang disk dan arsipkan file lama.
3. **Pulihkan**: `docker compose stop`, timpa `data/jadwal_ajar_sman1jepara.db` dengan file backup, chown `1000:1000`, lalu `docker compose start`.
4. **Jangan pernah** mengunggah file `.db` ke GitHub/email publik — berisi data pribadi guru.

## 6. Impor Data Awal (khusus SMAN 1 Jepara)

Dokumen sumber disimpan lokal di `local/sumber/` (tidak ikut repo): `pembagian plot jam mengajar dikelas.xlsx` dan PDF jadwal ajar. Untuk membangun database baru:

```bash
pip install -r requirements.txt
python scripts/konversi_jadwal.py          # menulis ke data/jadwal_ajar_sman1jepara.db
python scripts/impor_jadwal_tes.py        # opsional: impor jadwal ujian TES
docker compose restart
```

Untuk sekolah lain, bangun data lewat UI admin sesuai [user-guide.md](user-guide.md).

## 7. Konfigurasi & Pemecahan Masalah

| Gejala | Kemungkinan | Solusi |
|---|---|---|
| Container restart / `no such table` | volume `data/` kosong tapi skema belum dibuat | hapus file 0 byte lalu `docker compose up -d --force-recreate` agar entrypoint membuat skema |
| `PermissionError` database | `data/` bukan milik UID 1000 | `sudo chown -R 1000:1000 data` |
| `port is already allocated` | layanan systemd lama masih aktif | `sudo systemctl disable --now sismara-jadwal` |
| Komputer lain tidak bisa akses | port hanya bind `127.0.0.1` | akses lewat reverse proxy Apache/Nginx, atau ubah binding bila perlu |
| Login admin ditolak setelah restore | password di backup berbeda | gunakan password yang berlaku saat backup dibuat |
| Error `database is locked` | skrip impor berjalan bersamaan | hentikan proses lain, jalankan ulang container |
| Deploy Actions gagal SSH | secret/host/key salah atau sshd mati | cek `DEPLOY_*`, `docker ps` di server, log job Actions |
| Image GHCR gagal di-pull | package privat | isi secret `GHCR_TOKEN` atau ubah visibility package menjadi public |

Lihat juga [CHANGELOG.md](../CHANGELOG.md) sebelum pembaruan versi.
