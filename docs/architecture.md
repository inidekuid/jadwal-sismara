# Arsitektur

Dokumen ini untuk **developer**. Panduan pemakaian ada di [user-guide.md](user-guide.md).

## Gambaran Umum

Aplikasi ini adalah **monolit Flask server-rendered**: satu proses Python, HTML dibangun oleh Jinja2 di server, sedikit JavaScript vanilla untuk interaksi grid, dan satu file SQLite sebagai penyimpanan. Tidak ada ORM, tidak ada framework migrasi, tidak ada frontend build (npm/webpack tidak ada di proyek ini).

```
┌─────────────┐     HTTP      ┌──────────────────────────────┐
│  Browser    │ ◄───────────► │ src/jadwal_app/web.py        │
│  admin/guru │   HTML/JSON   │   ├─ rute (Jinja2 render)    │
└─────────────┘               │   ├─ init_db() migrasi ringan│
                              │   └─ panggil penjadwal.py    │
                              └──────────────┬───────────────┘
                                             │ sqlite3 (bawaan)
                              ┌──────────────▼───────────────┐
                              │ data/jadwal_ajar_...db       │
                              └──────────────────────────────┘
```

Modul dan perannya:

| Modul | Peran | Ketergantungan |
|---|---|---|
| `src/jadwal_app/web.py` | Semua rute HTTP, sesi login, migrasi DB, aturan bisnis (plot, validasi, piket) | Flask, Werkzeug, `penjadwal`, `pengawasan` |
| `src/jadwal_app/penjadwal.py` | Mesin generate jadwal KBM — **murni Python tanpa Flask/DB**; menerima list dict, mengembalikan list dict | stdlib (`random`, `time`) |
| `src/jadwal_app/pengawasan.py` | Mesin generate pengawasan TES (2-pass) & penerjemah aturan AI multi-platform (OpenAI-compatible) — **murni Python tanpa Flask/DB** | stdlib (`json`, `random`, `re`, `secrets`, `urllib`) |
| `src/jadwal_app/sinkron_api.py` | Endpoint JSON read-only `/api/v1/sinkron/*` + manajemen token | Flask, `hmac` |
| `src/jadwal_app/impor.py` | Parser & importer Excel data guru, kelas, plot mingguan, jadwal; seed daftar mapel standar SMA | openpyxl, Werkzeug |
| `scripts/konversi_jadwal.py` | Skrip sekali-jalan: Excel SK + PDF jadwal → SQLite | openpyxl, pdfplumber (tidak dipakai server) |
| `scripts/impor_jadwal_tes.py` | Skrip impor: PDF jadwal penilaian sumatif → tabel `tes_jadwal` + parameter hari/sesi pengawasan TES | pdfplumber (tidak dipakai server) |
| `templates/` | 25 halaman Jinja2: dasbor, form admin, grid jadwal, pengawasan, halaman cetak | — |

Pemisahan `penjadwal.py` dari Flask disengaja (lihat [Keputusan Desain](#keputusan-desain)).

## Komponen dan Alur Data

```mermaid
flowchart LR
    subgraph Sumber[Data awal - sekali di awal]
        XLSX[Excel SK\npembagian tugas] --> K[konversi_jadwal.py]
        PDF[PDF jadwal ajar] --> K
    end
    K --> DB[(SQLite\njadwal_ajar_sman1jepara.db)]
    subgraph UI[Admin lewat browser]
        M[Master data\nguru, mapel, kelas] --> P[Plot mingguan\nguru-mapel-kelas]
        P --> G[Generate otomatis]
        G --> E[Editor manual\ngrid sel]
        E --> V[Validasi]
        P --> PK[Piket]
    end
    DB <--> UI
        E --> C[Halaman cetak\n4 format]
```

Alur data utama (sesuai 7 langkah dasbor admin):

1. **Periode** — setiap data mingguan (plot, jadwal, piket, tugas tambahan) terikat pada `periode_id` (tahun ajaran + semester). Tabel `periode` menandai tepat satu baris `aktif=1`; hampir semua query menyaring berdasarkan periode aktif ini.
2. **Master data** — guru (dengan status aktif/pensiun dan peran), mapel, rombel. Statis lintas periode.
3. **Plot mingguan** — kuota `jam` per pasangan (guru, mapel, kelas) dari SK. Plot adalah *rencana*; jadwal adalah *pelaksanaan*. Editor sel menolak melebihi kuota plot.
4. **Jadwal** — satu baris `jadwal_ajar` per sel (hari + jam_ke + kelas), dengan guru dan mapel.
5. **Piket** — penugasan `jadwal_piket` per hari + jam, hanya untuk guru yang tidak sedang mengajar di slot itu.
6. **Pengawasan ujian (TES)** — pengaturan ruang serta daftar sesi per tanggal (JSON di `pengawasan_setting`, jumlah/jam sesi bisa berbeda tiap hari) dan penugasan `pengawasan` per hari × sesi × ruang; jadwal ujian resmi dari PDF diimpor ke `tes_jadwal` dan tampil di papan pengawasan; terpisah dari jadwal KBM tetapi tetap terikat periode.
7. **Cetak** — halaman preview hanya membaca (plus identitas sekolah dari `meta`).

## Alur Generate Otomatis

Generate adalah operasi paling kompleks. Urutannya:

```mermaid
sequenceDiagram
    participant A as Admin
    participant F as app.py
    participant S as penjadwal.py
    participant DB as SQLite

    A->>F: POST /admin/generate/jalankan (opsi: seed, usaha, pola, BK, PJOK)
    F->>DB: simpan opsi ke tabel meta
    F->>F: _pelajaran_efektif() - saring plot (kepsek & agama non-Islam dilewati, BK ditandai)
    alt opsi "pakai referensi" dan ada jadwal periode lain yang identik
        F->>DB: baca jadwal periode lain
        F->>S: perbaiki_hard() - tukar blok agar patuh MGMP/PJOK
    else tanpa referensi
        F->>S: buat_rencana() - greedy + randomized restart
        F->>S: sisipkan_bk() - sisip BK 1 JP ke slot kosong
    end
    F->>S: validasi() - pastikan tidak ada bentrok
    F->>DB: simpan rencana ke generate_rencana (token acak)
    F-->>A: redirect ke halaman pratinjau (token)
    A->>F: Terapkan
    F->>DB: snapshot jadwal lama ke generate_riwayat, timpa jadwal_ajar
    F-->>A: jadwal baru aktif (undo tersedia)
```

Poin penting:

- **Jadwal tidak berubah sampai admin menekan Terapkan.** Rencana hidup di tabel `generate_rencana` dengan token; tombol Batalkan cukup menghapus baris itu.
- **Undo** memulihkan snapshot dari `generate_riwayat` (dipangkas ke 10 terakhir per periode).
- Pencarian di `penjadwal.buat_rencana` adalah *greedy dengan randomized restart*: blok terbesar didahulukan, dicoba berulang dengan seed berbeda dalam batas waktu (`usaha`: cepat/sedang/teliti), dan hasil terbaik (paling banyak terpasang, paling sedikit pelanggaran hari prioritas) yang dipakai. Deterministik untuk seed yang sama.

## Struktur Rute

Semua rute didefinisikan di `src/jadwal_app/web.py` dengan dekorator `@login_required("<peran>")`:

| Kelompok | Rute | Fungsi |
|---|---|---|
| Auth | `/login`, `/logout`, `/` | Sesi dua peran: `admin` dan `guru` |
| Dasbor | `/admin` | Statistik + 7 langkah alur |
| Periode | `/admin/periode*` | Buat/salin/aktifkan/ubah/hapus, identitas sekolah |
| Master | `/admin/guru*`, `/admin/mapel*`, `/admin/kelas*` | CRUD dengan aturan (kode unik antar guru aktif, batas 11 kelas/tingkat) |
| Plot | `/admin/plot`, `/admin/plot/aksi` | Kuota mingguan per guru-mapel-kelas |
| Jadwal | `/admin/jadwal`, `/admin/rombel/<kode>`, `/admin/cell` | Master Grid, grid per kelas, form sel |
| Grid API | `/admin/api/cell` | Endpoint JSON internal Master Grid (lihat bawah) |
| Generate | `/admin/generate*` | Opsi, jalankan, pratinjau, terapkan/batalkan/undo, sisip BK |
| Aturan | `/admin/aturan` | Hari prioritas mapel & MGMP |
| Validasi | `/admin/validasi` | 8 pemeriksaan konsistensi |
| Piket | `/admin/piket*` | Manual, otomatis, hapus slot |
| Pengawasan | `/admin/pengawasan*` | Parameter TES, AI review aturan, generate 2-pass, papan Per Hari & Master Grid, sunting manual, kosongkan |
| Cetak | `/admin/preview*` | 6 format cetak (Master Grid ajar, per kelas, per guru, piket, jadwal pengawas ruang, rekap pengawas per guru) |
| Guru | `/guru`, `/guru/password` | Jadwal sendiri, ganti password |

### Endpoint JSON Internal

Ada **dua** endpoint JSON, keduanya internal untuk halaman admin (bukan API publik): otentikasi memakai sesi cookie admin, bukan token, dan tidak ada kontrak untuk konsumen eksternal.

- `POST /admin/api/cell` — Master Grid: menyimpan/mengosongkan satu sel tanpa reload. Respons `{"ok", "cell", "pesan"}` dengan kode HTTP 200/400/404/409.
- `POST /admin/pengawasan/api` — papan pengawasan: tambah/hapus satu pengawas pada slot (hari, sesi, ruang); menolak slot penuh, guru ganda, atau guru yang sudah bertugas di ruang lain pada sesi yang sama (HTTP 409).

Jika kelak dibutuhkan API publik (mis. untuk aplikasi mobile), buat blueprint terpisah dengan otentikasi token — jangan membuka rute sesi ini.

## Keputusan Desain (dan alasannya)

- **SQLite, bukan MySQL/PostgreSQL.** Skala data kecil (72 guru, 33 kelas, ±3.200 sel), pengguna simultan sedikit (satu admin + guru membaca), dan backup = menyalin satu file. `_cadangkan_db()` menyalin file DB otomatis sebelum tiap migrasi — pola yang tidak semurah ini di server DB.
- **Semua data mingguan dikunci ke `periode_id`.** Tanpa itu, jadwal semester Genap menimpa Gasal karena kunci uniknya sama. Karena menambah `periode_id` mengubah primary key, migrasinya membangun ulang tabel (lihat `_migrasi_periode`) alih-alih sekadar `ALTER`.
- **`kode_guru` disalin ke `jadwal_ajar`.** Kode guru boleh berubah (dan kode guru pensiun boleh dipakai ulang penggantinya); salinan menjaga riwayat jadwal tetap terbaca. Karena itu keunikan kode **tidak** dipaksakan di database, melainkan dicek di rute hanya antar guru berstatus aktif — keputusan yang ditulis di docstring `init_db()`.
- **Kepsek & tim manajemen tidak mengajar dan tidak piket.** Status ini diturunkan dari kategori `tugas_tambahan` ("kepala sekolah", "wakil kepala sekolah", "tim manajemen"), bukan dari kolom peran, karena datanya memang berasal dari SK tugas tambahan dan berlaku per periode (kolom `guru.peran` masih ada sebagai warisan migrasi tetapi tidak lagi menentukan perilaku).
- **Aturan sekolah dikodekan di satu tempat:** `SLOT_MAKS` (Jumat 8 jam), jendela PJOK jam 1–6/8–10, upacara Senin jam 1, BK hanya jenjang terpilih (kelas X sudah 48 JP penuh). Kebijakan ini berasal dari dokumen sekolah; jika berubah, ubah konstanta/halaman Aturan — bukan tersebar di template.
- **Pratinjau token + riwayat undo.** Mengganti jadwal seluruh sekolah adalah operasi yang menakutkan; admin diberi jalan mundur di setiap langkah (batalkan pratinjau, undo hasil terapkan). Ini menjawab pola kegagalan nyata: generate bisa 95% bagus dan 5% perlu disunting manual.
- **`penjadwal.py` tidak tahu Flask/DB.** Modul murni fungsi ini mudah dites lewat `python -i`, bisa dipakai ulang skrip lain, dan kompleksitas algoritma tidak bercampur kode web.
- **Migrasi ringan di `init_db()`, bukan framework migrasi.** Aplikasi dipakai di lingkungan tanpa tim DevOps; menjalankan `python app.py` atau container (lewat `wsgi.py`) sekaligus memutakhirkan database (dengan backup otomatis dulu) lebih aman daripada langkah CLI terpisah yang bisa terlewat.
- **Sisi klien tanpa framework.** Master Grid cukup JavaScript vanila (hover, cari kode, klik sel → panel). Menambah bundler akan menaikkan biaya perawatan untuk sekolah tanpa developer frontend.

## Glosarium Istilah Domain

| Istilah | Arti dalam aplikasi ini |
|---|---|
| **Periode** | Kombinasi tahun ajaran + semester (mis. 2026/2027 — Gasal). Kunci pemilah semua data mingguan. |
| **Rombel** | Rombongan belajar = kelas (X.1 … XII.11). |
| **Plot / plot jam** | Kuota jam mengajar mingguan satu guru untuk satu mapel di satu kelas, bersumber dari SK pembagian tugas. |
| **JP (jam pelajaran)** | Satu slot 45 menit. Kolom "jam" pada plot dihitung dalam JP per minggu. |
| **MGMP** | Musyawarah Guru Mata Pelajaran. Pada hari MGMP suatu mapel, guru penjaranya tidak boleh mengajar setelah jam tertentu (`jam_maks`). |
| **BK** | Bimbingan Konseling — 1 JP per minggu, disisipkan setelah jadwal utama (kelas X tidak mendapat BK karena slotnya penuh). |
| **PJOK** | Pendidikan Jasmani, Olahraga, dan Kesehatan — wajib 3 JP utuh di jam 1–6 atau 8–10. |
| **Upacara** | Kegiatan Senin jam 1; sel Senin jam-1 dikunci bila opsi upacara aktif. |
| **Tugas tambahan** | Tugas non-mengajar dari SK (Guru Wali, Waka, Kepala Lab, …) yang menambah beban jam guru; kategori "kepala sekolah" membuat guru tersebut tidak mengajar. |
| **Pensiun** | Status guru non-aktif. Tidak bisa login/mendapat plot baru, tetapi riwayat jadwalnya dipertahankan dan kodenya bebas dipakai pengganti. |
| **Master Grid** | Tampilan satu hari × 33 kolom kelas di Langkah 6, dengan panel pengisi sel. |
| **Bentrok (konflik)** | Satu guru terjadwal di dua kelas pada hari+jam yang sama. |
| **Sel** | Satu kotak jadwal (kelas + hari + jam_ke); satu baris tabel `jadwal_ajar`. |
| **Gasal/Genap** | Semester ganjil/genap. |
| **Pengawasan TES** | Penugasan pengawas ujian per hari × sesi × ruang; parameter (daftar ruang, serta sesi per tanggal) tersimpan sebagai JSON per periode. |
| **Pool pengawasan** | Calon pengawas: *Reguler* (mengecualikan kepsek/wakil/tim manajemen) atau *Semua guru*. |
