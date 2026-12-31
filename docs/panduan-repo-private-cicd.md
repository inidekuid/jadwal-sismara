# Panduan Lengkap: Repo Private + CI/CD Tetap Jalan

Dokumen ini menjelaskan cara menjadikan repositori `inidekuid/jadwal-sismara` **private** dan paket image container GHCR **private**, tanpa memutus CI/CD GitHub Actions maupun deploy ke server produksi.

> Ringkasan singkat: repo boleh private dan image boleh private. Yang berubah hanya server perlu login ke GHCR memakai token (`GHCR_TOKEN`), sedangkan clone/pull source di server memakai Deploy Key SSH.

---

## 1. Arsitektur yang Dipakai

Alur CI/CD saat ini:

```text
push ke branch main
  │
  ▼
GitHub Actions — job test
  ├─ compile check
  └─ unit test (unittest)
  │
  ▼
GitHub Actions — job build
  ├─ docker build .
  ├─ push image ke ghcr.io/inidekuid/jadwal-sismara:latest
  └─ push image ke ghcr.io/inidekuid/jadwal-sismara:sha-<commit>
  │
  ▼
GitHub Actions — job deploy
  ├─ cek secret DEPLOY_HOST / DEPLOY_USER / DEPLOY_SSH_KEY
  ├─ SSH ke server produksi
  ├─ docker login ghcr.io (jika GHCR_TOKEN diisi)
  ├─ docker compose pull jadwal
  └─ docker compose up -d --remove-orphans jadwal
```

Yang penting dipahami:

- **Server produksi tidak perlu akses ke source repo saat deploy.** Server hanya menarik image dari GHCR dan menjalankan `compose.yaml` yang sudah ada di folder deploy.
- **Actions tetap memakai `GITHUB_TOKEN`** untuk push image; token ini otomatis tersedia di workflow dan tidak perlu dibuat manual.
- **Server butuh token terpisah** (`GHCR_TOKEN`, scope `read:packages`) kalau package GHCR dibuat private.
- **Clone atau `git pull` repo private di server** butuh autentikasi Git, misalnya Deploy Key read-only.

---

## 2. Pilihan Visibilitas

| Repo | Package GHCR | Keamanan kode | Kerumitan deploy | Rekomendasi |
|---|---|---|---|---|
| Private | Private | Tinggi — kode & image tertutup | Perlu `GHCR_TOKEN` di server | **Disarankan** |
| Private | Public | Sedang — image bisa di-pull siapa pun | Paling sederhana | Hanya jika tidak masalah kode bisa dibaca dari image |
| Public | Public | Rendah | Sederhana | Tidak disarankan untuk data/internal sekolah |

Panduan ini memakai opsi pertama: **repo private + package GHCR private**.

---

## 3. Daftar Secret & Akses

### Secret GitHub Actions

Atur di **Settings → Secrets and variables → Actions** (atau environment `production`):

| Secret | Wajib | Contoh | Keterangan |
|---|---|---|---|
| `DEPLOY_HOST` | ya | `192.168.13.183` atau IP host produksi | Host SSH server |
| `DEPLOY_USER` | ya | `pakto` | User SSH yang bisa menjalankan `docker` |
| `DEPLOY_SSH_KEY` | ya | isi private key | Private key untuk SSH deploy |
| `DEPLOY_PORT` | tidak | `22` | Default 22 |
| `DEPLOY_PATH` | tidak | `/var/www/html/sismara/jadwal` | Default path tersebut |
| `GHCR_TOKEN` | ya jika package private | `ghp_...` / PAT `read:packages` | Dipakai server untuk `docker login ghcr.io` |
| `GHCR_USERNAME` | tidak | `inidekuid` | Default owner repo |

> `GITHUB_TOKEN` **tidak perlu** diisi manual — dibuat otomatis oleh GitHub Actions.

### Token untuk server (`GHCR_TOKEN`)

Token ini hanya butuh izin membaca package container.

**Cara klasik (paling mudah):**

1. Buka GitHub → foto profil → **Settings → Developer settings → Personal access tokens → Tokens (classic)**.
2. **Generate new token (classic)**.
3. Beri nama misalnya `jadwal-server-ghcr-read`.
4. Pilih scope **`read:packages`** saja.
5. Atur masa berlaku sesuai kebijakan (mis. 90 hari / 1 tahun), lalu generate dan salin token.
6. Simpan sebagai secret:

```bash
cd /var/www/html/sismara/jadwal
gh secret set GHCR_TOKEN
gh secret set GHCR_USERNAME --body "inidekuid"
```

**Cara fine-grained token:** buat token dengan akses ke repositori/package terkait dan izin baca package (jika opsi tersebut tersedia di akun Anda). Jika ragu, gunakan classic token dengan scope `read:packages`.

### Akses tim ke repo private

Tambahkan anggota tim lewat:

- **Settings → Collaborators → Add people**, atau
- jika repo dipindah ke organization: atur lewat **Teams** organization.

Beri level akses sesuai peran:

| Peran | Akses yang disarankan |
|---|---|
| Anda / maintainer | Admin atau Maintain |
| Developer tim | Write |
| Reviewer / guru lain | Read atau tidak perlu akses |
| Server / CI | Deploy Key read-only (bukan collaborator) |

---

## 4. Urutan Aman Mengubah Repo & Package Menjadi Private

Ikuti urutan ini agar deploy tidak putus di tengah jalan.

### Langkah 1 — Cek kondisi sekarang

```bash
gh auth status
gh repo view inidekuid/jadwal-sismara --json visibility,url,defaultBranchRef
gh run list --workflow "CI/CD" --limit 5
docker compose ps
curl -fsS http://127.0.0.1:5000/healthz
```

Pastikan pipeline terakhir hijau dan container sehat sebelum mengubah akses.

### Langkah 2 — Siapkan `GHCR_TOKEN` dan uji login di server

1. Buat token `read:packages` seperti di bagian 3.
2. Set secret `GHCR_TOKEN` di GitHub.
3. Uji manual di server:

```bash
echo "TEMPEL_TOKEN_ANDA" | docker login ghcr.io -u inidekuid --password-stdin
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
curl -fsS http://127.0.0.1:5000/healthz
```

Jika login dan pull berhasil, server sudah siap menghadapi package private.

> Jangan menaruh token di file yang di-commit. Jika ingin login manual permanen di server, Docker menyimpannya di `~/.docker/config.json` (pastikan izin file aman).

### Langkah 3 — Ubah repositori menjadi private

```bash
gh repo edit inidekuid/jadwal-sismara \
  --visibility private \
  --accept-visibility-change-consequences
```

Verifikasi:

```bash
gh repo view inidekuid/jadwal-sismara --json visibility
```

Hasil yang diharapkan: `{"visibility":"PRIVATE"}`.

Setelah langkah ini:

- Repo tidak bisa dibuka publik.
- GitHub Actions, Secrets, Issues, dan branch tetap berfungsi.
- Clone/push anggota tim tetap jalan karena mereka sudah punya akses collaborator/kepemilikan.
- Package GHCR **mungkin masih public** karena visibilitas package diatur terpisah — lanjut ke langkah berikutnya.

### Langkah 4 — Ubah package GHCR menjadi private

1. Buka halaman package: `https://github.com/users/inidekuid/packages/container/package/jadwal-sismara` (atau dari tab **Packages** di profil/repo).
2. Buka **Package settings**.
3. Di bagian **Danger Zone** → **Change visibility** → pilih **Private**.
4. Konfirmasi.

Alternatif cek dari CLI:

```bash
# Membutuhkan token dengan scope read:packages / write:packages
gh auth refresh -s read:packages,write:packages
gh api user/packages/container/jadwal-sismara --jq '{name,visibility}'
```

Uji bahwa package benar-benar private (di komputer/server yang belum login):

```bash
TMPD=$(mktemp -d)
DOCKER_CONFIG=$TMPD docker pull ghcr.io/inidekuid/jadwal-sismara:latest
# Harus gagal: unauthorized / denied
rm -rf "$TMPD"
```

Lalu uji bahwa server yang sudah login token tetap bisa pull:

```bash
docker compose pull jadwal
```

### Langkah 5 — Uji CI/CD otomatis

Buat perubahan kecil (misalnya update dokumentasi) lalu push ke `main`, atau jalankan manual:

```bash
gh workflow run "CI/CD"
gh run list --workflow "CI/CD" --limit 3
```

Cek ketiga job:

1. **Test** — lulus.
2. **Build & push image** — berhasil push ke GHCR dengan `GITHUB_TOKEN`.
3. **Deploy to production server** — berhasil SSH lalu `docker compose pull` sukses dengan `GHCR_TOKEN`.

Jika langkah "Cek kesiapan secret deploy" menampilkan `Deploy dilewati`, berarti `DEPLOY_HOST`, `DEPLOY_USER`, atau `DEPLOY_SSH_KEY` belum terisi.

---

## 5. Menyiapkan Server Baru untuk Repo Private

Server lama yang sudah punya folder deploy tidak perlu clone ulang. Untuk server host baru nanti:

### A. Clone repo private memakai Deploy Key

Di server baru:

```bash
ssh-keygen -t ed25519 -C "deploy-jadwal-server" -f ~/.ssh/id_ed25519_jadwal -N ""
cat ~/.ssh/id_ed25519_jadwal.pub
```

Salin public key tersebut ke GitHub:

- Buka repo → **Settings → Deploy keys → Add deploy key**.
- Beri nama mis. `server-jadwal-produksi`.
- Centang **Allow write access?** tidak perlu (read-only cukup).
- Paste public key, simpan.

Di server:

```bash
cat >> ~/.ssh/config <<'EOF'
Host github-jadwal
  HostName github.com
  User git
  IdentityFile ~/.ssh/id_ed25519_jadwal
  IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config

git clone git@github-jadwal:inidekuid/jadwal-sismara.git /var/www/html/sismara/jadwal
cd /var/www/html/sismara/jadwal
```

### B. Siapkan `.env` dan database

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
# isi JADWAL_SECRET_KEY di .env
nano .env

mkdir -p data
# salin database yang ada:
cp /path/backup/jadwal_ajar_sman1jepara.db data/jadwal_ajar_sman1jepara.db
sudo chown -R 1000:1000 data

docker login ghcr.io -u inidekuid
# masukkan GHCR_TOKEN saat diminta password
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
curl -fsS http://127.0.0.1:5000/healthz
```

### C. Siapkan user SSH untuk deploy dari GitHub Actions

Di server baru (sebagai user deploy, mis. `pakto`):

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
nano ~/.ssh/authorized_keys   # tempel public key dari DEPLOY_SSH_KEY
chmod 600 ~/.ssh/authorized_keys
sudo systemctl enable --now ssh   # pastikan sshd aktif
docker ps                         # pastikan user masuk grup docker
```

Pastikan port 22 (atau `DEPLOY_PORT`) bisa diakses dari runner GitHub Actions. Untuk server di jaringan lokal, runner GitHub-hosted membutuhkan akses masuk ke IP publik/VPN/tunnel; jika server hanya bisa diakses dari LAN, pertimbangkan **self-hosted runner** atau jalankan deploy manual.

### D. Update server saat `compose.yaml` berubah

Perlu diperhatikan: job deploy saat ini hanya melakukan `docker compose pull` dan `up -d`, **tidak** melakukan `git pull`. Artinya:

- Perubahan kode aplikasi → otomatis masuk lewat image baru (selesai).
- Perubahan `compose.yaml`, `.env.example`, atau file konfigurasi server → perlu update file di server:

```bash
cd /var/www/html/sismara/jadwal
git pull --ff-only
# sesuaikan .env bila ada variabel baru
docker compose up -d --remove-orphans jadwal
```

Karena repo private, `git pull` di server memakai Deploy Key SSH (langkah A) atau remote SSH:

```bash
git remote set-url origin git@github-jadwal:inidekuid/jadwal-sismara.git
```

---

## 6. Rekomendasi Hardening Workflow

Workflow `.github/workflows/ci-cd.yml` sudah membatasi izin secara bertahap:

- Semua job hanya punya `contents: read` secara default.
- Hanya job **build** yang mendapat `packages: write` untuk push image.
- Job **test** dan **deploy** tidak bisa menulis package/repo.

Prinsip lain yang sebaiknya dijaga:

1. **Jangan pernah menaruh token di script workflow secara literal** — selalu `${{ secrets.* }}`.
2. Gunakan environment `production` untuk job deploy agar secret produksi terpisah.
3. Batasi deploy hanya dari branch `main` (sudah diterapkan di workflow).
4. Aktifkan **Settings → Actions → General → Require approval for all outside collaborators** bila ada kontribusi eksternal.
5. Aktifkan 2FA pada akun pemilik repo dan akun yang punya akses admin.
6. Rotasi `GHCR_TOKEN` secara berkala; setelah rotasi, update secret `GHCR_TOKEN`, lalu uji `docker compose pull` di server.
7. Token yang tidak dipakai lagi segera **Revoke** di GitHub settings.

---

## 7. Troubleshooting

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| `unauthorized` / `denied: requested access to resource is denied` saat `docker compose pull` | Package GHCR private tapi server belum login atau token salah/kedaluwarsa | Login ulang: `echo "$GHCR_TOKEN" \| docker login ghcr.io -u inidekuid --password-stdin`; cek scope `read:packages` |
| Actions build gagal `403 Forbidden` saat push GHCR | Permission job kurang atau workflow membaca package lain | Pastikan job build punya `permissions: packages: write`; cek pengaturan Actions repo/organization |
| Job deploy dilewati (`Deploy dilewati`) | Secret `DEPLOY_HOST` / `DEPLOY_USER` / `DEPLOY_SSH_KEY` kosong | Isi ketiga secret di GitHub; jalankan ulang workflow |
| SSH `Permission denied (publickey)` | Public key deploy belum ada di `~/.ssh/authorized_keys` server atau user salah | Pasang public key di server; cek `ssh -i key user@host` manual |
| `ssh: connect to host ... port 22: Connection refused/timeout` | `sshd` mati atau firewall menutup port | `sudo systemctl enable --now ssh`; buka firewall; atau pakai self-hosted runner jika server hanya LAN |
| `git pull` minta username/password | Remote masih HTTPS dan repo private | Pakai Deploy Key + remote SSH (`git@github-jadwal:...`) |
| Pull masih memakai image lama | Docker cache lokal | `docker compose pull jadwal`; cek tag `JADWAL_IMAGE_TAG` di `.env`; `docker image prune -f` |
| Deploy berhasil tapi aplikasi error | Volume/data atau env bermasalah | `docker compose logs jadwal --tail 100`; cek `.env`, kepemilikan `data/` UID 1000 |
| Actions gagal karena kuota menit | Kuota private repo Free habis | Cek **Settings → Billing / Actions**; workflow normalnya < 1 menit per run |

---

## 8. Rollback

Jika terjadi masalah setelah perubahan visibilitas:

### Kembalikan repo menjadi public

```bash
gh repo edit inidekuid/jadwal-sismara \
  --visibility public \
  --accept-visibility-change-consequences
```

### Kembalikan package GHCR menjadi public

Buka **Package settings → Change visibility → Public**, atau via UI Packages. Setelah public, server tidak wajib login untuk pull.

### Kembalikan deploy manual

```bash
cd /var/www/html/sismara/jadwal
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
docker compose logs jadwal --tail 100
curl -fsS http://127.0.0.1:5000/healthz
```

Jika token bocor: revoke token di GitHub, buat token baru, update secret `GHCR_TOKEN` dan login ulang di server.

---

## 9. Checklist Akhir

- [ ] `gh repo view ... --json visibility` menunjukkan `PRIVATE`.
- [ ] Collaborator tim sudah ditambahkan dengan akses sesuai peran.
- [ ] Package `ghcr.io/inidekuid/jadwal-sismara` sudah **Private**.
- [ ] Secret `GHCR_TOKEN` dan `GHCR_USERNAME` sudah diisi.
- [ ] Secret `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` sudah diisi.
- [ ] `docker compose pull jadwal` di server berhasil memakai token.
- [ ] Push ke `main` menjalankan Test → Build & push → Deploy dengan status hijau.
- [ ] `/healthz` mengembalikan `{"ok":true}` setelah deploy.
- [ ] Deploy Key read-only terpasang untuk server yang perlu `git pull`.
- [ ] Token lama yang tidak dipakai sudah di-revoke.

---

## 10. Perintah Ringkas

```bash
# Cek repo & workflow
gh repo view inidekuid/jadwal-sismara --json visibility
gh run list --workflow "CI/CD" --limit 5

# Set secret deploy & registry
gh secret set GHCR_TOKEN
gh secret set GHCR_USERNAME --body "inidekuid"
gh secret set DEPLOY_HOST
gh secret set DEPLOY_USER
gh secret set DEPLOY_SSH_KEY

# Jadikan repo private
gh repo edit inidekuid/jadwal-sismara \
  --visibility private \
  --accept-visibility-change-consequences

# Uji deploy manual di server
cd /var/www/html/sismara/jadwal
docker compose pull jadwal
docker compose up -d --remove-orphans jadwal
curl -fsS http://127.0.0.1:5000/healthz
```
