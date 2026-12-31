# Aplikasi Penjadwalan (Jadwal Ajar) — SMAN 1 Jepara

Aplikasi web untuk menyusun, memeriksa, dan mencetak jadwal mengajar mingguan sekolah — dari plot tugas guru (SK) sampai jadwal per kelas, per guru, dan piket — menggantikan jadwal yang semula dikelola di Excel.

> Repositori: `inidekuid/jadwal-sismara`. Database utama: `data/jadwal_ajar_sman1jepara.db` (SQLite, volume Docker).

## Fitur

- **Alur kerja 7 langkah** di dasbor admin: Periode → Guru → Mapel → Kelas → Plot mingguan → Jadwal → Piket, lengkap dengan indikator langkah yang sudah/belum selesai.
- **Multi-periode** (tahun ajaran + semester Gasal/Genap). Plot dari periode lama bisa disalin ke periode baru.
- **Generate jadwal otomatis** (`penjadwal`): pecahan blok pelajaran (mis. 4 JP → 2+2), hari prioritas per mapel, aturan MGMP, jendela PJOK (3 JP utuh, jam 1–6 atau 8–10), penyisipan BK, penanganan upacara Senin jam 1, dan opsi memakai jadwal periode lain sebagai referensi.
- **Pratinjau sebelum diterapkan**: hasil generate disimpan dengan token; admin bisa Terapkan, Batalkan, atau memulihkan jadwal lama (undo, riwayat 10 langkah terakhir).
- **Editor jadwal manual** tiga tampilan: per kelas, Master Grid (per hari, 33 kolom kelas), dan per guru. Tabrakan guru dan pelampauan kuota plot dicek saat menyimpan.
- **Validasi** otomatis 8 pemeriksaan: bentrok guru, sel kosong, kode guru lepas, guru pensiun masih terjadwal, penugasan di luar plot, selisih jam plot vs jadwal, kuota terlampaui, dan piket yang bentrok dengan jam mengajar.
- **Jadwal piket** manual per hari/jam plus generator otomatis (guru yang sedang mengajar tidak dipilih; beban piket dibagi rata).
- **Pengawasan ujian (TES)**: atur daftar ruang, tanggal pelaksanaan, dan sesi ujian, lalu hasilkan penugasan pengawas otomatis (sendiri atau berpasangan per ruang) — satu guru tidak dobel dalam satu sesi; penugasan bisa disunting manual per slot.
- **Halaman cetak** 4 format: semua kelas satu lembar (Master Grid cetak), per kelas, per guru, dan piket.
- **Login guru**: setiap guru masuk dengan kode guru (mis. `A1`) dan melihat jadwal serta rekap jamnya sendiri.
- **API sinkronisasi read-only** (`/api/v1/sinkron/*`) dengan Bearer token untuk integrasi MCKS/Jurnal.
- **Import Excel** di menu admin: data guru (NIP, kode, nama), data kelas, plot guru mengajar mingguan (+ tugas tambahan), dan jadwal pelajaran. **Template Excel siap unduh** tersedia di halaman Import Data (`template_import/`); setiap import membuat backup DB otomatis.
- **Mapel referensi SMA otomatis tersedia** saat instalasi baru (26 mapel standar, termasuk agama, matematika, IPA/IPS, bahasa, seni, PJOK, Informatika, Koding, BK).

## Tech Stack

| Komponen | Teknologi |
|---|---|
| Bahasa | Python 3.12 (minimum 3.10) |
| Framework web | Flask 3.x |
| Server produksi | Gunicorn (1 worker, 4 thread) di Docker |
| Template | Jinja2, CSS/JS vanilla tanpa proses build |
| Database | SQLite 3 (satu file di volume `./data`) |
| Deploy | Docker Compose, GitHub Actions → GHCR → SSH deploy |
| Alat impor | openpyxl (Excel), pdfplumber (PDF) untuk `scripts/` |

## Menjalankan dengan Docker (disarankan)

```bash
git clone https://github.com/inidekuid/jadwal-sismara.git jadwal
cd jadwal

cp .env.example .env
# Edit .env: ganti JADWAL_SECRET_KEY dengan string acak panjang

# Opsional untuk data lama: salin database ke volume data/
mkdir -p data
cp /path/ke/jadwal_ajar_sman1jepara.db data/

docker compose up -d --build
curl http://127.0.0.1:5000/healthz
```

Jika `data/jadwal_ajar_sman1jepara.db` belum ada, entrypoint container membuat skema awal dari `schema.sql`, mengisi `waktu_pelajaran` bawaan, dan menambahkan **26 mapel referensi SMA** secara otomatis. Data guru, kelas, plot, dan jadwal kemudian diimpor lewat menu **Admin → Import Data** menggunakan file Excel (contoh format di `local/sumber/`).

Aplikasi mendengarkan di `127.0.0.1:5000` (dapat diubah lewat `JADWAL_PORT` di `.env`), siap diteruskan oleh reverse proxy Apache/Nginx untuk `jadwal.sismara.id`. Contoh konfigurasi ada di `deploy/`.

### Masuk pertama kali

| Peran | Username | Password awal |
|---|---|---|
| Admin | `admin` | `admin123` |
| Guru | kode guru (mis. `A1`) | sama dengan kode guru |

**Segera ganti password admin** lewat halaman dasbor admin dan minta guru mengganti passwordnya.

## Menjalankan Lokal (tanpa Docker)

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Buat database awal di data/
python scripts/init_db.py

# Jalankan server pengembangan
python app.py
```

Buka <http://127.0.0.1:5000>. Untuk produksi gunakan Gunicorn:

```bash
PYTHONPATH=src gunicorn --config gunicorn.conf.py wsgi:app
```

## Konfigurasi

Konfigurasi server dibaca dari environment variable (lihat [.env.example](.env.example)):

| Variabel | Default | Keterangan |
|---|---|---|
| `JADWAL_SECRET_KEY` | nilai contoh (ganti!) | Kunci sesi Flask; wajib acak panjang di produksi |
| `JADWAL_DB` | `/app/data/jadwal_ajar_sman1jepara.db` | Jalur file SQLite |
| `JADWAL_DATA_DIR` | `/app/data` | Folder data/backup di dalam container |
| `JADWAL_SYNC_TOKEN` | kosong | Fallback token Bearer sinkronisasi (bisa juga lewat menu admin) |
| `JADWAL_BIND` | `127.0.0.1` | Alamat bind host; isi IP privat/VPN bila reverse proxy di server lain |
| `JADWAL_PORT` | `5000` | Port host untuk reverse proxy |
| `JADWAL_IMAGE_TAG` | `latest` | Tag image GHCR saat deploy |

Aturan sekolah (daftar hari, `SLOT_MAKS`, batas kelas) tetap berupa konstanta di `src/jadwal_app/web.py`. Identitas sekolah dan preferensi generate disimpan di tabel `meta` lewat UI admin.

## Struktur Proyek

```
jadwal/
├── src/jadwal_app/
│   ├── web.py              # Aplikasi Flask: rute, migrasi DB, logika bisnis
│   ├── penjadwal.py        # Mesin penjadwal otomatis (murni Python)
│   ├── pengawasan.py       # Mesin pengawasan TES + aturan AI
│   ├── sinkron_api.py      # Endpoint sinkronisasi read-only
│   └── impor.py            # Parser & importer Excel (guru, kelas, plot, jadwal)
├── templates/              # Template Jinja2
├── template_import/        # Template Excel (.xlsx) untuk fitur Import Data
├── scripts/
│   ├── init_db.py          # Buat database awal dari schema.sql
│   ├── konversi_jadwal.py  # Impor Excel SK + PDF jadwal → SQLite
│   ├── impor_jadwal_tes.py # Impor PDF jadwal TES → tes_jadwal
│   └── docker-entrypoint.sh
├── tests/                  # Unit test (unittest)
├── deploy/                 # Konfigurasi Nginx/Apache, deploy manual, arsip systemd
├── docs/                   # Dokumentasi
├── data/                   # Runtime: database SQLite + backup (TIDAK di-commit)
├── local/                  # Dokumen sumber sekolah & arsip lokal (TIDAK di-commit)
├── app.py                  # Shim kompatibilitas `python app.py`
├── wsgi.py                 # Entry point Gunicorn
├── gunicorn.conf.py
├── schema.sql
├── Dockerfile
├── compose.yaml
├── .github/workflows/ci-cd.yml
└── requirements.txt
```

## Dokumentasi

| Dokumen | Untuk siapa | Isi |
|---|---|---|
| [docs/user-guide.md](docs/user-guide.md) | Pengguna (admin, guru) | Panduan tugas: membuat jadwal, generate, piket, cetak, FAQ |
| [docs/architecture.md](docs/architecture.md) | Developer | Arsitektur, alur data, keputusan desain, glosarium |
| [docs/database.md](docs/database.md) | Developer | Tabel, relasi (ERD), constraint |
| [docs/deployment.md](docs/deployment.md) | Admin server | Docker, CI/CD GitHub Actions, backup, pembaruan versi |
| [docs/panduan-repo-private-cicd.md](docs/panduan-repo-private-cicd.md) | Admin repo/server | Panduan lengkap menjadikan repo & GHCR private sambil tetap CI/CD |
| [docs/panduan-deploy-debian12-1gb.md](docs/panduan-deploy-debian12-1gb.md) | Admin server baru | Tutorial deploy lengkap Debian 12 / 1 CPU / 1 GB RAM (Docker, Nginx, HTTPS, backup, CI/CD) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Kontributor | Branch, commit, gaya kode, alur PR |
| [CHANGELOG.md](CHANGELOG.md) | Semua | Riwayat versi |
| [LICENSE](LICENSE) | Semua | Lisensi MIT |

## Lisensi

Proyek ini dilisensikan di bawah [MIT License](LICENSE).
