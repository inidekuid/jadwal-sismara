# Database

Dokumen ini untuk **developer**. Database: SQLite tunggal `jadwal_ajar_sman1jepara.db` (lihat [architecture.md](architecture.md) untuk alasannya).

Skema awal didefinisikan di `schema.sql`; kolom/tabel tambahan dibuat otomatis oleh `init_db()` di `src/jadwal_app/web.py` (migrasi ringan dengan backup otomatis). Jadi skema final = `schema.sql` + migrasi. Daftar di bawah adalah **skema final**.

## Diagram Relasi (ERD)

```mermaid
erDiagram
    periode ||--o{ plot_jam : "memiliki"
    periode ||--o{ jadwal_ajar : "memiliki"
    periode ||--o{ jadwal_piket : "memiliki"
    periode ||--o{ tugas_tambahan : "memiliki"
    periode ||--o{ generate_rencana : "pratinjau"
    periode ||--o{ generate_riwayat : "undo"
    periode ||--|| pengawasan_setting : "parameter TES"
    periode ||--o{ pengawasan : "penugasan"
    guru ||--o{ pengawasan : "mengawas"
    guru ||--o{ plot_jam : "mengajar"
    guru ||--o{ jadwal_ajar : "terjadwal"
    guru ||--o{ jadwal_piket : "berpiket"
    guru ||--o{ tugas_tambahan : "memikul"
    guru ||--o{ guru_mapel : "menguasai"
    mapel ||--o{ guru_mapel : ""
    mapel ||--o{ plot_jam : ""
    mapel ||--o{ jadwal_ajar : ""
    mapel ||--o| mapel_hari : "hari prioritas"
    mapel ||--o| mgmp : "aturan MGMP"
    rombel ||--o{ plot_jam : ""
    rombel ||--o{ jadwal_ajar : ""
    waktu_pelajaran ||--o{ jadwal_ajar : "jam_ke"
    pengawasan {
        INTEGER id PK
        INTEGER periode_id
        TEXT hari "tanggal ISO YYYY-MM-DD"
        INTEGER sesi "nomor sesi 1..10"
        TEXT ruang "nama ruang"
        INTEGER guru_id
        INTEGER urutan "1 atau 2 (mode pasangan)"
    }
    pengawasan_setting {
        INTEGER periode_id PK
        TEXT ruang "JSON list nama ruang"
        TEXT sesi "JSON list (nama, mulai, selesai)"
        TEXT hari "JSON list tanggal ISO"
        TEXT mode "single / pasangan"
        TEXT pool "reguler / semua"
        TEXT diperbarui
    }
    guru {
        INTEGER id PK
        TEXT kode "A1..T2, unik antar guru AKTIF"
        TEXT nama
        TEXT mapel_utama
        INTEGER jumlah_jam_plot "dihitung ulang otomatis"
        INTEGER jumlah_jam_sk "dari kolom Jumlah Excel"
        TEXT uraian
        TEXT password_hash
        TEXT status "aktif / pensiun"
        TEXT peran "WARISAN - perilaku kini dari tugas_tambahan"
    }
    periode {
        INTEGER id PK
        TEXT tahun_ajaran "2026/2027"
        TEXT semester "Gasal / Genap"
        INTEGER aktif "tepat satu baris = 1"
    }
    plot_jam {
        INTEGER periode_id PK
        INTEGER guru_id PK
        INTEGER mapel_id PK
        INTEGER rombel_id PK
        INTEGER jam "JP per minggu"
    }
    jadwal_ajar {
        INTEGER id PK
        INTEGER periode_id
        TEXT hari "Senin..Jumat"
        INTEGER urutan_hari "1..5"
        INTEGER jam_ke "1..10"
        INTEGER rombel_id
        INTEGER guru_id "boleh NULL"
        TEXT kode_guru "salinan riwayat"
        INTEGER mapel_id "boleh NULL"
        TEXT jam_mulai
        TEXT jam_selesai
    }
    jadwal_piket {
        INTEGER id PK
        INTEGER periode_id
        TEXT hari
        INTEGER jam_ke
        INTEGER guru_id
        TEXT catatan
    }
    tugas_tambahan {
        INTEGER periode_id PK
        INTEGER guru_id PK
        TEXT kategori "kepala sekolah, Guru Wali, ..."
        INTEGER jam
    }
    rombel {
        INTEGER id PK
        TEXT tingkat "X / XI / XII"
        INTEGER nomor "1..11"
        TEXT kode "X.1, XI.4, ..."
    }
    mapel {
        INTEGER id PK
        TEXT nama "unik"
    }
    waktu_pelajaran {
        INTEGER jam_ke PK "1..10"
        TEXT jam_mulai "07:00"
        TEXT jam_selesai "07:45"
    }
```

Tabel pendukung yang tidak digambar: `meta` (key–value konfigurasi), `guru_mapel` (relasi guru↔mapel dengan `urutan`), `mapel_hari` (hari prioritas per mapel), `mgmp` (hari + `jam_maks` MGMP per mapel), `jadwal_kegiatan` (kegiatan non-KBM seperti UPACARA), `generate_rencana` (pratinjau hasil generate, `data` JSON + token), `generate_riwayat` (snapshot jadwal lama untuk undo, `data` JSON).

## Daftar Tabel dan Kolom Penting

| Tabel | Fungsi | Kolom/kunci penting |
|---|---|---|
| `meta` | Konfigurasi key–value | `admin_password_hash`, `sekolah`, `sk_nomor`, `kepala_sekolah`, `nip_kepala_sekolah`, `ttd_tanggal`, `jadwal_berlaku_mulai`, `tahun_ajaran`, `semester`, `generate_pola_3/4/5`, `generate_bk_tingkat`, `generate_jam1_senin`, `generate_pjok_penuh`, `generate_pakai_referensi` |
| `periode` | Tahun ajaran + semester | `UNIQUE(tahun_ajaran, semester)`; `aktif` |
| `guru` | Master guru | `kode` (`A1`…`T2`), `status`, `peran` (warisan — perilaku kini dari kategori `tugas_tambahan`), `password_hash`; `jumlah_jam_plot` = plot + tugas tambahan, dihitung ulang oleh `hitung_ulang_jam()` |
| `mapel` | Master mata pelajaran | `nama` unik |
| `guru_mapel` | Guru menguasai mapel apa saja | PK `(guru_id, mapel_id)`, `urutan` (1 = mapel utama) |
| `rombel` | Kelas | `UNIQUE(kode)`; maksimum ditekan aplikasi: 11/tingkat, 36 total |
| `plot_jam` | Kuota mingguan (rencana) | PK `(periode_id, guru_id, mapel_id, rombel_id)` |
| `tugas_tambahan` | Beban non-mengajar (SK) | PK `(periode_id, guru_id, kategori)`; kategori `kepala sekolah` / `wakil kepala sekolah` mengubah perilaku (tidak mengajar/tidak piket) |
| `waktu_pelajaran` | Jam mulai–selesai per `jam_ke` | 10 baris; `jadwal_ajar.jam_mulai/selesai` disalin dari sini |
| `jadwal_ajar` | Sel jadwal (pelaksanaan) | `UNIQUE(periode_id, hari, jam_ke, rombel_id)` |
| `jadwal_piket` | Penugasan piket | `UNIQUE(periode_id, hari, jam_ke, guru_id)` |
| `jadwal_kegiatan` | Kegiatan non-KBM | `scope` = `X`/`XI`/`XII` atau NULL (semua) |
| `mapel_hari` | Hari prioritas mapel | PK `mapel_id`; nilai kosong = tanpa prioritas |
| `mgmp` | Aturan MGMP mapel | PK `mapel_id`; `jam_maks` (guru tak mengajar setelah jam itu di hari MGMP) |
| `generate_rencana` | Pratinjau generate | PK `token` acak; `data` JSON; dihapus saat diterapkan/dibatalkan |
| `generate_riwayat` | Snapshot undo | `data` JSON jadwal lama; dipangkas ke 10 baris terbaru per periode |
| `pengawasan_setting` | Parameter pengawasan ujian per periode | PK `periode_id`; `ruang` JSON; `hari` JSON berisi daftar `{tanggal, sesi[]}` sehingga jumlah & jam sesi bisa berbeda tiap hari (kolom `sesi` lama tidak lagi dipakai); `mode` = single/pasangan; `pool` = reguler/semua |
| `pengawasan` | Penugasan pengawas | `UNIQUE(periode_id, hari, sesi, ruang, guru_id)` dan `UNIQUE(periode_id, hari, sesi, ruang, urutan)`; `hari` = tanggal ISO |
| `tes_jadwal` | Mapel ujian per tanggal × sesi × tingkat (X/XI/XII), hasil impor PDF jadwal penilaian sumatif (`impor_jadwal_tes.py`) | `UNIQUE(periode_id, tanggal, sesi, tingkat, mapel)`; dibaca papan Pengawasan TES untuk menampilkan mapel di tiap sesi |

## Aturan dan Constraint

Constraint yang dipaksakan **database**:

- Kunci unik di atas (`plot_jam`, `jadwal_ajar`, `jadwal_piket`, `periode`, `mapel`, `rombel`).
- Foreign key `REFERENCES` didefinisikan di skema, tetapi SQLite hanya menegakkannya bila `PRAGMA foreign_keys = ON` — aplikasi mengaktifkannya per koneksi di `get_db()`. Skrip eksternal (mis. `sqlite3` CLI) tidak otomatis.
- `jadwal_ajar.guru_id` dan `mapel_id` boleh NULL: sel warisan dari PDF bisa berisi kode guru yang tidak dikenal (kolom `kode_guru` menyimpan kode aslinya).

Constraint yang dipaksakan **di kode `src/jadwal_app/web.py`** (bukan di database) dan alasannya:

- **Kode guru unik hanya antar guru aktif** — kode pensiun harus bisa dipakai ulang penggantinya, sehingga `UNIQUE` dilepas dari tabel.
- **Tepat satu periode aktif** — diatur berurutan: `UPDATE periode SET aktif=0` lalu `aktif=1` untuk periode target.
- **Kuota plot**: sel jadwal ditolak bila jumlah sel (guru, mapel, kelas) sudah menyamai `plot_jam.jam` — plot adalah kontrak dari SK.
- **Bentrok guru**: satu guru tidak boleh dua kelas pada `hari+jam_ke` yang sama; editor Master Grid menolak (HTTP 409), editor per kelas meminta konfirmasi "paksa".
- **Peran**: guru dengan tugas tambahan berkategori `kepala sekolah` tidak bisa diberi plot/piket; kepala sekolah, wakil kepala sekolah, dan tim manajemen tidak bisa piket (kategori dicek case-insensitive di kode).
- **Jumlah jam**: `SLOT_MAKS` di `src/jadwal_app/web.py` (Senin–Kamis 10, Jumat 8); API grid menolak `jam_ke` di luar rentang.
- **Piket vs mengajar**: penugasan piket ditolak bila guru terjadwal mengajar di slot itu (`jadwal_ajar`).

## Praktik yang Harus Dijaga

1. **Jangan pernah commit file `.db`** — berisi nama dan NIP guru asli. `.gitignore` sudah mengunci `*.db`.
2. Setiap perubahan skema = **migrasi di `init_db()` + sinkronisasi `schema.sql`**, lengkap dengan `_cadangkan_db("label")` sebelum membangun ulang tabel. Backup otomatis bernama `jadwal_ajar_sman1jepara.backup-<timestamp>-<label>.db`.
3. Saat query manual di DB produksi, buka read-only (mis. `sqlite3 "file:data/jadwal_ajar_sman1jepara.db?mode=ro"`) agar tidak mengunci penulisan aplikasi.
4. Data JSON di `generate_rencana`/`generate_riwayat` mengikuti bentuk internal `penjadwal` — jangan diandalkan sebagai format interoperabilitas; bisa berubah antar versi.
