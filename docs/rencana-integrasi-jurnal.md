# Rencana Integrasi `sismara/jadwal` ↔ `sismara/jurnal`

Dokumen ini disusun sebagai **blueprint siap eksekusi** untuk menghubungkan aplikasi penjadwalan (`/var/www/html/sismara/jadwal`, Python/Flask + SQLite) dengan aplikasi jurnal mengajar (`/var/www/html/sismara/jurnal`, PHP + MariaDB).

---

## 1. Gambaran Arsitektur & Pilihan Pola

Pola yang direkomendasikan adalah **API JSON Read-Only + Importer (Pull)**:
1. **`sismara/jadwal`** menyediakan endpoint JSON internal/terproteksi *Bearer Token* (read-only) untuk mengekspor data periode aktif (`guru`, `plot_jam`, `jadwal_ajar`, `jadwal_piket`).
2. **`sismara/jurnal`** menarik data dari endpoint tersebut (atau melalui skrip sinkronisasi `sync_jadwal.php` / `sync_ke_jurnal.py` dengan mode `--dry-run`), memvalidasi kecocokan `NIP`, `KDMAPEL`, `KD_KELAS`, dan `IDTP`, lalu memperbarui tabel target dalam satu transaksi (`BEGIN ... COMMIT`).

> **Catatan keamanan:** Jangan pernah menimpa tabel `guru_jadwal` / `guru_mengajar` / `guru_piket_jadwal` tanpa cadangan (*backup*) MariaDB dan validasi pemetaan `NIP` + `KDMAPEL` terlebih dahulu.

---

## 2. Pemetaan Skema Eksak (SQLite ↔ MariaDB)

Sumber skema: `schema.sql` (`jadwal`) dan `/var/www/html/sismara/jurnal/jurnal_sch.sql` (`jurnal`).

### A. Master & Referensi
| Entitas | `sismara/jadwal` (SQLite) | `sismara/jurnal` (MariaDB) | Catatan Pemetaan |
|---|---|---|---|
| **Periode** | `periode (id, tahun_ajaran, semester, aktif)` | `tahun_pelajaran (IDTP, KETERANGAN, AKTIF)` | `IDTP` bertipe `char(5)` — wajib dipetakan eksplisit ke periode aktif (`AKTIF='yes'`). |
| **Guru** | `guru (id, kode, nip, nama, status)` | `guru (KODEGURU, NAMA, KDSIMBOL, AKTIF)` | Kunci utama sinkronisasi adalah **`guru.nip` ↔ `guru.KODEGURU`** (`char(18)`). `guru.kode` ↔ `KDSIMBOL` (`char(2)`). |
| **Hari** | `jadwal_ajar.urutan_hari` (`1..5`) | `ref_hari (IDHARI, HARI)` | `1=Senin .. 5=Jumat` (verifikasi isi `ref_hari` sebelum eksekusi). |
| **Kelas** | `rombel (id, tingkat, nomor, kode)` | `ref_kelas (KD_KELAS, NAMA_KELAS, TINGKAT)` | Cocokkan `rombel.kode` (mis. `X.1`, `XI.4`) dengan `KD_KELAS` / `NAMA_KELAS`. |
| **Mapel** | `mapel (id, nama)` | `ref_mapel (KDMAPEL, NAMA_MAPEL, RINGKAS)` | `KDMAPEL` bertipe `char(5)`; perlu tabel/JSON mapping `mapel.nama` ↔ `KDMAPEL`. |

### B. Tabel Transaksi Target di `sismara/jurnal`
1. **Plot Mengajar (`plot_jam` → `guru_mengajar`)**
   - `KODEGURU` (`guru.nip`)
   - `KDMAPEL` (hasil mapping `mapel.nama → ref_mapel.KDMAPEL`)
   - `KD_KELAS` (`char(5)` — cek format kode kelas di `guru_mengajar` saat ini!)
   - `IDTP` (`char(5)`)
   - `TOTAL_JP` (`plot_jam.jam`)
2. **Jadwal Kelas (`jadwal_ajar` → `guru_jadwal`)**
   - `IDTP` (`char(5)`)
   - `KDKELAS` (`char(10)`)
   - `KODEGURU` (`guru.nip`)
   - `KDMAPEL` (`char(5)`)
   - `IDHARI` (`jadwal_ajar.urutan_hari`)
   - `JAMKE` (`varchar(6)` — cek apakah berisi angka tunggal `'1'` atau rentang `'1-2'`)
3. **Jadwal Piket (`jadwal_piket` → `guru_piket_jadwal`)**
   - `IDTP` (`char(5)`)
   - `IDHARI` (`1..5`)
   - `KODEGURU` (`guru.nip`)
   - `JAMKE_MULAI`, `JAMKE_SELESAI` (gabungkan slot berurutan atau simpan per rentang jam piket)

---

## 3. Tahapan Eksekusi (Untuk Agentic Skill)

### Fase 1 — Audit & Pemetaan Data (Read-Only)
- [ ] Baca konfigurasi koneksi DB dari `/var/www/html/sismara/jurnal/config.php`.
- [ ] Bandingkan seluruh guru aktif di `jadwal_ajar_sman1jepara.db` (`guru.nip`, `guru.kode`, `guru.nama`) dengan tabel `guru` di MariaDB (`KODEGURU`, `KDSIMBOL`, `NAMA`, `AKTIF`). Laporkan jika ada guru yang `nip`-nya kosong atau tidak cocok.
- [ ] Ekstrak isi `tahun_pelajaran`, `ref_hari`, `ref_kelas`, dan `ref_mapel` dari MariaDB.
- [ ] Buat file konfigurasi pemetaan mapel & kelas (mis. `sinkron_map.json`) dan minta konfirmasi admin untuk setiap nama mapel yang tidak persis sama.
- [ ] Periksa format kolom `JAMKE` di `guru_jadwal` dan `KD_KELAS` di `guru_mengajar` pada data historis `jurnal` agar format insert 100% identik.

### Fase 2 — Endpoint Ekspor di `sismara/jadwal`
- [ ] Tambahkan konfigurasi token sinkronisasi (`SYNC_API_TOKEN` di `meta` atau `.env`).
- [ ] Buat blueprint/rute API read-only di `app.py` (mis. `GET /api/v1/sinkron/jurnal?periode_id=...`) dengan validasi header `Authorization: Bearer <token>`.
- [ ] Pastikan payload JSON mengembalikan:
  - `periode`: `{tahun_ajaran, semester}`
  - `guru`: `[{kode, nip, nama, status}]`
  - `plot`: `[{nip, kode_guru, mapel, kelas, jam}]`
  - `jadwal`: `[{hari, urutan_hari, jam_ke, kelas, nip, kode_guru, mapel}]`
  - `piket`: `[{hari, urutan_hari, jam_ke, nip, kode_guru}]`
- [ ] Tambahkan tombol uji/salin endpoint di halaman admin `sismara/jadwal`.

### Fase 3 — Importer di `sismara/jurnal` (Dengan Dry-Run & Backup)
- [ ] Buat modul/halaman admin di `/var/www/html/sismara/jurnal` (mis. `pages/sinkron_jadwal.php`) atau skrip CLI `sync_ke_jurnal.py`.
- [ ] Wajib sediakan mode **Preview / Dry-Run** yang menampilkan:
  - Jumlah baris yang akan dihapus & dimasukkan untuk `IDTP` terpilih,
  - Daftar `NIP` / `mapel` / `kelas` yang gagal dipetakan (jika ada, **batalkan** sinkronisasi sebelum menulis ke DB).
- [ ] Jalankan backup MariaDB (`mysqldump`) sebelum `DELETE` + `INSERT` per `IDTP` dalam satu transaksi.
- [ ] Catat log hasil sinkronisasi (waktu, `IDTP`, jumlah baris, operator).

### Fase 4 — Verifikasi Pasca-Integrasi
- [ ] Cek jumlah baris `guru_mengajar`, `guru_jadwal`, dan `guru_piket_jadwal` untuk `IDTP` aktif sama dengan data di `sismara/jadwal`.
- [ ] Login sebagai salah satu guru di aplikasi `sismara/jurnal` dan pastikan jadwal mengajar serta kelas tampil sesuai.
- [ ] Uji skenario edit 1 sel di `sismara/jadwal` lalu jalankan ulang sinkronisasi untuk memastikan pembaruan bersifat *idempotent* (tidak menduplikasi data).

---

## 4. Kriteria Selesai (*Definition of Done*)
- Tidak ada guru aktif yang gagal sinkron karena `nip` kosong/berbeda.
- Pemetaan `mapel.nama ↔ KDMAPEL` dan `rombel.kode ↔ KD_KELAS` tercatat rapi dan tervalidasi.
- Sinkronisasi dapat diulang (*idempotent*) dengan pratinjau *dry-run* dan transaksi atomik.
