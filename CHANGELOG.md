# Changelog

Semua perubahan penting pada proyek ini didokumentasikan di file ini.

Format mengikuti [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
dan versi mengikuti [Semantic Versioning](https://semver.org/lang/id/).

## [Unreleased]

### Added

- Struktur produksi: kode aplikasi dipindah ke paket `src/jadwal_app/`, skrip ke `scripts/`, data runtime ke `data/`.
- Dukungan environment variable `JADWAL_SECRET_KEY`, `JADWAL_DB`, `JADWAL_DATA_DIR`, `JADWAL_SYNC_TOKEN`, dan endpoint `/healthz`.
- Docker multi-layer dengan Gunicorn (`Dockerfile`, `compose.yaml`, `gunicorn.conf.py`) serta entrypoint inisialisasi database.
- CI/CD GitHub Actions (`.github/workflows/ci-cd.yml`): test otomatis, build & push image ke GHCR, deploy SSH ke server.
- Konfigurasi reverse proxy dan skrip deploy manual di `deploy/`.
- Halaman **Admin → Import Data** (`/admin/import`) untuk impor Excel:
  - Data guru (`Data_guru.xlsx`: NIP, nama, kode, status) — upsert per kode guru.
  - Data kelas (`kelas.xlsx`: kode, tingkat) — upsert per kode kelas.
  - Plot mengajar mingguan (`plot_mengajar_perminggu.xlsx`) — plot_jam + tugas tambahan per periode, mode gabung/ganti.
  - Jadwal pelajaran (`jadwal_pelajaran.xlsx`) — jadwal_ajar per periode, mapel tiap sel dialokasikan dari plot.
- Seed otomatis 26 mapel referensi SMA pada instalasi baru (`init_db()` dan `scripts/init_db.py`).
- Indikator ketersediaan guru per slot di halaman Jadwal Piket (jumlah tersedia, jumlah mengajar, meter, dan daftar guru yang bisa dipasang).
- Perbaikan generate & input piket: mengecualikan Kepala Sekolah, Wakil Kepala Sekolah, dan semua Tim Manajemen (termasuk `Tim Manajemen Bidang ...`).
- Piket menghormati aturan MGMP: guru tidak ditawarkan/dipetakan piket pada hari MGMP setelah batas `jam_maks` mapelnya; indikator slot menampilkan jumlah guru yang sedang MGMP dan generate ulang membersihkan piket lama yang bentrok MGMP.
- Template Excel siap unduh untuk keempat jenis import di `template_import/` (tombol **Unduh Template** di halaman Import Data) beserta skrip pembuat `scripts/buat_template_import.py`.
- Panduan lengkap privatisasi repo + GHCR private tanpa memutus CI/CD di `docs/panduan-repo-private-cicd.md`; permission workflow dipersempit (hanya job build yang boleh menulis package).
- Tutorial deploy server produksi Debian 12 (1 CPU / 1 GB RAM) di `docs/panduan-deploy-debian12-1gb.md`, termasuk skenario reverse proxy di server lain (`JADWAL_BIND`).

- Impor jadwal ujian resmi dari PDF (`impor_jadwal_tes.py "Jadwal TES.pdf"`):
  mapel per tanggal × sesi × tingkat tersimpan di tabel `tes_jadwal`,
  parameter hari & sesi Pengawasan TES terisi otomatis mengikuti PDF,
  dan papan pengawasan menampilkan mapel yang diujikan di tiap sesi.
  Periode sasaran bisa dipilih lewat argumen ketiga (bawaan: periode aktif).
- Pengecualian pengawasan TES: panitia inti (E1, R3, R5, D1, C4) dan kepala
  sekolah (I1) tidak pernah masuk daftar calon pengawas, di mode pool
  Reguler maupun Semua guru.
- Kategori tugas tambahan **Tim Manajemen Bidang Kurikulum / Kesiswaan /
  Sarpras / Humas**. Untuk panitia tes, hanya pemegang Bidang Kurikulum
  yang dikecualikan dari calon pengawas (pool Reguler); penugasan
  pengawasannya ikut terhapus saat kategori ditambahkan.
- Halaman cetak **Rekap Pengawasan TES per Guru** (Preview & Cetak) dan
  laporan lokal `laporan_pengawasan_tes.html` yang ditulis ulang otomatis
  setiap penugasan pengawasan berubah.
- Halaman cetak **Jadwal Pengawas Ruang** (`/admin/preview/pengawasan/jadwal`):
  matriks A4 landscape (Hari, Tanggal × Sesi × Ruang), dukungan mode 1 atau 2
  pengawas per ruang, legenda kode guru, tanda tangan kepala sekolah, serta
  judul ujian yang dapat disunting sebelum dicetak.
- Pemisahan modul **`pengawasan.py`** dari `app.py`:
  - Algoritma generate **2-pass** (Pass 1 mengisi 1 pengawas di seluruh ruang
    terlebih dahulu agar tidak ada ruang kosong; Pass 2 mengisi pengawas ke-2
    pada mode berpasangan) dengan dua pilihan metode: **Pemerataan beban** dan
    **Rotasi siklik (counter-rotating)**.
  - Fitur **Aturan Khusus (AI + Review)** multi-platform OpenAI-compatible
    (`9router`, `DeepSeek`, `Google Gemini`, `OpenAI`, `Groq`, `OpenRouter`,
    `Ollama`, atau `Custom`) lengkap dengan tombol **Tes Koneksi & Cek Combo**
    dan daftar review aturan (`blokir_slot`, `maks_beban`, `ruang_hindari`,
    `ruang_hanya`, `pisah_pasangan`) sebelum generate.
- Papan **Pengawasan TES** kini memiliki toggle tampilan **Per Hari** dan
  **Master Grid (Semua Hari × Ruang)** dengan header/kolom lengket (*sticky*)
  serta kotak **Sorot guru** untuk menyorot penugasan kode guru tertentu.

### Changed

- Memisahkan `KATEGORI_PENGAWASAN_DILARANG` dari `KATEGORI_PIKET_DILARANG`
  agar tim manajemen non-kurikulum (`F3`, `G1`, `R1`) tetap masuk daftar
  pengawas TES reguler, sementara kepala sekolah, tim manajemen bidang
  kurikulum, dan panitia inti tetap dikecualikan.

- Kode guru pensiun otomatis ditag akhiran `-P` (mis. `E1` → `E1-P`):
  kode bertag unik di seluruh guru dan tidak bisa dipakai ulang siapa pun,
  sedangkan kode aslinya bebas dipakai guru pengganti. Keunikan kode kini
  dicek terhadap semua guru (aktif + pensiun).
- Pengawasan TES: sesi kini diatur **per hari** — setiap tanggal punya
  daftar sesinya sendiri (jumlah dan jam bisa berbeda antar hari), menggantikan
  daftar sesi tunggal yang berlaku untuk semua hari. Parameter lama tetap
  terbaca otomatis (migrasi ke format per-hari saat pertama disimpan ulang).

### Added

- Dokumentasi proyek: `README.md`, `docs/` (arsitektur, database, panduan pengguna, deployment), `CONTRIBUTING.md`, template issue & pull request.
- `requirements.txt` dan `.gitignore` agar instalasi dari clone berjalan konsisten.

## [1.0.0] - 2026-11-05

Rilis awal yang dipakai untuk menyusun jadwal semester Gasal
tahun ajaran 2026/2027 (33 kelas, 72 guru).

### Added

- Alur kerja admin 7 langkah: periode, guru, mata pelajaran, kelas,
  plot mingguan, jadwal, piket.
- Multi-periode (tahun ajaran + semester) dengan penyalinan plot
  antar-periode dan arsip periode lama.
- Pengawasan ujian (TES): parameter ruang/tanggal/sesi per periode,
  generate penugasan otomatis (mode sendiri/pasangan, pool reguler/semua),
  dan penyuntingan manual per slot via papan JSON.
- Generate jadwal otomatis (`penjadwal.py`): pecahan blok 3/4/5 JP,
  hari prioritas per mapel, aturan MGMP, jendela PJOK 3 JP utuh,
  penyisipan BK, opsi upacara Senin jam 1, dan jadwal referensi dari
  periode lain.
- Pratinjau hasil generate berbasis token, penerapan, dan undo
  (riwayat 10 langkah terakhir per periode).
- Editor jadwal manual tiga tampilan (per kelas, Master Grid per hari,
  per guru) dengan pengecekan tabrakan guru dan kuota plot.
- Halaman Validasi dengan 8 pemeriksaan konsistensi.
- Jadwal piket manual dan generator otomatis per slot.
- Empat halaman cetak: semua kelas satu lembar, per kelas, per guru,
  dan piket.
- Login dua peran (admin dan guru) dengan password ter-hash;
  guru melihat jadwal dan rekap jamnya sendiri.
- Kelola tugas tambahan guru langsung dari UI (kategori bebas;
  kepala sekolah/wakil/tim manajemen otomatis dikecualikan dari
  mengajar, piket, dan pengawasan reguler).
- Alat impor `konversi_jadwal.py` untuk dokumen resmi
  (Excel SK pembagian tugas + PDF jadwal ajar).

<!-- TODO: setelah repositori GitHub dibuat, tambahkan tautan pembanding versi di sini,
     contoh: [Unreleased]: https://github.com/<akun>/jadwal/compare/v1.0.0...HEAD -->
