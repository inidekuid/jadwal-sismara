-- =====================================================================
-- SKEMA DATABASE: JADWAL AJAR GURU - SMA NEGERI 1 JEPARA
-- Semester Gasal TA 2026/2027
--
-- Sumber data:
--   1. "pembagian plot jam mengajar dikelas.xlsx"  (SK Pembagian Tugas Guru)
--   2. "Jadwa Ajar 2627 Rilis 3 November 2026.pdf" (Jadwal Ajar per kelas)
--
-- Catatan aturan nyata di lapangan (penting saat membandingkan data):
--   * Guru agama non-Islam (A3 Katolik, A6 Kristen) MENGIKUTI slot jam
--     kelas PAK Islam: karena siswanya minoritas, siswa non-Islam keluar
--     dari rombongan belajar menuju kelas agama masing-masing, sehingga
--     mereka TIDAK muncul sebagai baris khusus di jadwal PDF.
--   * BK (Bimbingan Konseling, S1-S5): tatap muka hanya 1 jam saja,
--     selebihnya berupa jam koordinasi/pendampingan yang tidak masuk
--     jadwal PDF.
--   * R5 dan R6 benar mengajar 2 mapel (Informatika dan Koding/KKA)
--     di rombel tingkat X yang sama; di plot_jam KEDUA mapel tetap
--     tersimpan. Untuk tabel jadwal_ajar, satu sel jadwal hanya bisa
--     berisi satu mapel_id (pilihan: Informatika).
--
-- Dialek: SQLite (perbedaan minimal utk MySQL/PostgreSQL: gunakan
--   AUTO_INCREMENT/GENERATED, TEXT -> VARCHAR, dsb.)
-- =====================================================================

-- ---------------------------------------------------------------------
-- info dokumen sumber (SK mata ajar, kepala sekolah, masa berlaku, dst.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta (
    kunci  TEXT PRIMARY KEY,
    nilai  TEXT
);

-- ---------------------------------------------------------------------
-- master guru (72 guru; kode A1..T2 dari SK pembagian tugas)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS guru (
    id              INTEGER PRIMARY KEY,          -- = nomor urut di SK Excel
    kode            TEXT    NOT NULL,             -- kode guru: A1, B2, N4, R5, ... (bisa dipakai ulang pengganti guru pensiun)
    nip             TEXT,                         -- NIP/pegawai: kunci sinkronisasi dgn aplikasi jurnal (PHP/MariaDB)
    nama            TEXT    NOT NULL,
    mapel_utama     TEXT,                         -- mapel pertama pada SK
    jumlah_jam_plot INTEGER,                      -- jam ajar + guru wali + tugas tambahan (hitung ulang)
    jumlah_jam_sk   INTEGER,                      -- kolom "Jumlah" pada file Excel
    uraian          TEXT
);

-- ---------------------------------------------------------------------
-- master mata pelajaran + ajar guru (guru bisa lebih dari 1 mapel)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapel (
    id    INTEGER PRIMARY KEY,
    nama  TEXT    NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS guru_mapel (
    guru_id   INTEGER NOT NULL REFERENCES guru(id),
    mapel_id  INTEGER NOT NULL REFERENCES mapel(id),
    urutan    INTEGER NOT NULL DEFAULT 1,          -- 1 = mapel utama
    PRIMARY KEY (guru_id, mapel_id)
);

-- ---------------------------------------------------------------------
-- rombongan belajar: 33 rombel (X.1..X.11, XI.1..XI.11, XII.1..XII.11)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rombel (
    id      INTEGER PRIMARY KEY,
    tingkat TEXT    NOT NULL,                      -- X / XI / XII
    nomor   INTEGER NOT NULL,
    kode    TEXT    NOT NULL UNIQUE                -- 'X.1', 'XI.4', 'XII.11', ...
);

-- ---------------------------------------------------------------------
-- plot jam ajar dari SK Excel: guru mengajar mapel J jam/minggu di rombel
-- (guru bisa punya >1 mapel untuk 1 rombel, mis. R5/R6)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS plot_jam (
    guru_id   INTEGER NOT NULL REFERENCES guru(id),
    mapel_id  INTEGER NOT NULL REFERENCES mapel(id),
    rombel_id INTEGER NOT NULL REFERENCES rombel(id),
    jam       INTEGER NOT NULL,                    -- jam pertemuan per minggu
    PRIMARY KEY (guru_id, mapel_id, rombel_id)
);
CREATE INDEX IF NOT EXISTS idx_plot_guru ON plot_jam(guru_id);

-- ---------------------------------------------------------------------
-- tugas tambahan / guru wali (Guru Wali, Waka Kesiswaan, Kepala Lab, dst.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tugas_tambahan (
    guru_id  INTEGER NOT NULL REFERENCES guru(id),
    kategori TEXT    NOT NULL,
    jam      INTEGER NOT NULL,
    PRIMARY KEY (guru_id, kategori)
);

-- ---------------------------------------------------------------------
-- waktu pelajaran menurut jam ke (1..10): 07:00..15:30
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS waktu_pelajaran (
    jam_ke      INTEGER PRIMARY KEY,
    jam_mulai   TEXT NOT NULL,                     -- '07:00'
    jam_selesai TEXT NOT NULL                      -- '07:45'
);

-- ---------------------------------------------------------------------
-- jadwal ajar per kelas dari PDF: 5 hari x jam ke x rombel
--   Senin-Kamis: jam 1-10, Jumat: jam 1-8
-- mapel_id: hasil pemetaan (kode_guru, rombel) -> plot_jam;
--   NULL jika kode guru di PDF tidak dikenali di SK.
-- CATATAN: guru agama non-Islam (A3, A6) dan jam BK (S1-S5) tidak
--   berbaris di jadwal PDF - lihat catatan di atas.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS jadwal_ajar (
    id          INTEGER PRIMARY KEY,               -- SQLite rowid
    hari        TEXT    NOT NULL,                  -- Senin..Jumat
    urutan_hari INTEGER NOT NULL,                  -- Senin=1 .. Jumat=5
    jam_ke      INTEGER NOT NULL REFERENCES waktu_pelajaran(jam_ke),
    rombel_id   INTEGER NOT NULL REFERENCES rombel(id),
    guru_id     INTEGER      REFERENCES guru(id),
    kode_guru   TEXT,                              -- kode apa adanya dari PDF
    mapel_id    INTEGER      REFERENCES mapel(id),
    jam_mulai   TEXT,                              -- salinan waktu_pelajaran
    jam_selesai TEXT,
    UNIQUE (hari, jam_ke, rombel_id)
);
CREATE INDEX IF NOT EXISTS idx_jadwal_guru   ON jadwal_ajar(guru_id);
CREATE INDEX IF NOT EXISTS idx_jadwal_rombel ON jadwal_ajar(rombel_id, hari, jam_ke);

-- ---------------------------------------------------------------------
-- kegiatan rutin selain KBM (UPACARA hari Senin per tingkat)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS jadwal_kegiatan (
    id    INTEGER PRIMARY KEY,
    hari  TEXT NOT NULL,                            -- Senin
    scope TEXT,                                     -- 'X'/'XI'/'XII' atau NULL (semua)
    nama  TEXT NOT NULL
);
