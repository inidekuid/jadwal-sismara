# -*- coding: utf-8 -*-
"""Impor "Jadwal TES.pdf" (Penilaian Sumatif Akhir Semester) ke database.

Yang ditulis untuk periode aktif:
  - tabel tes_jadwal   : mapel yang diujikan per tanggal x sesi x tingkat
                         (X / XI / XII), sesuai tabel di PDF.
  - pengawasan_setting : daftar hari + sesi per hari (jam dari PDF), sehingga
                         fitur Pengawasan TES langsung mengikuti jadwal resmi.
                         Ruang, mode, dan pool yang sudah diatur tidak diubah.

Pemakaian:
  python impor_jadwal_tes.py [jadwal_tes.pdf] [jadwal.db] [id_periode]

Tanpa id_periode, data masuk ke periode AKTIF. Berikan id periode (kolom id
di tabel periode, lihat halaman Periode) untuk menyasar periode tertentu —
mis. jadwal ujian semester Gasal saat periode aktif sedang Genap.

Database dibackup otomatis (backup-<stempel>-sebelum-impor-tes.db) sebelum
ditulis. Aman dijalankan berulang: data tes_jadwal periode sasaran diganti ulang.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pdfplumber

BULAN = {"Januari": 1, "Februari": 2, "Maret": 3, "April": 4, "Mei": 5,
         "Juni": 6, "Juli": 7, "Agustus": 8, "September": 9, "Oktober": 10,
         "November": 11, "Desember": 12}

SQL_TES_JADWAL = """CREATE TABLE IF NOT EXISTS tes_jadwal (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        periode_id INTEGER NOT NULL REFERENCES periode(id),
        tanggal    TEXT    NOT NULL,
        sesi       INTEGER NOT NULL,
        tingkat    TEXT    NOT NULL,
        mapel      TEXT    NOT NULL,
        UNIQUE (periode_id, tanggal, sesi, tingkat, mapel)
    )"""


def bersih(s):
    if s is None:
        return ""
    return re.sub(r" {2,}", " ", str(s).replace("\n", " ")).strip()


def parse_tanggal(teks):
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", teks)
    if not m or m.group(2).capitalize() not in BULAN:
        return None
    return f"{int(m.group(3)):04d}-{BULAN[m.group(2).capitalize()]:02d}-" \
           f"{int(m.group(1)):02d}"


def parse_waktu(teks):
    m = re.search(r"(\d{1,2})\.(\d{2})\s*-\s*(\d{1,2})\.(\d{2})", teks)
    if not m:
        return None
    mulai = f"{int(m.group(1)):02d}:{m.group(2)}"
    selesai = f"{int(m.group(3)):02d}:{m.group(4)}"
    if int(m.group(1)) * 60 + int(m.group(2)) >= \
            int(m.group(3)) * 60 + int(m.group(4)):
        raise ValueError(f"Jam sesi '{teks}' tidak masuk akal "
                         "(mulai >= selesai).")
    return mulai, selesai


def baca_pdf(path):
    """Baca tabel PDF -> (hari, ujian).

    hari   : [{tanggal: ISO, sesi: [{nama, mulai, selesai}]}]
    ujian  : [(tanggal, sesi, tingkat, mapel)]
    """
    hari, ujian = [], {}
    aktif = None    # blok hari berjalan: {"nama": ..., "tanggal": ..., "sesi": [...]}
    pending = []    # sesi yang menunggu tanggal blok hari muncul

    def kumpul(tanggal, sesi, cells):
        for tingkat, cell in zip(("X", "XI", "XII"), cells):
            if cell:
                ujian.setdefault(tanggal, {}).setdefault(sesi, []) \
                     .append((tingkat, cell))

    with pdfplumber.open(path) as pdf:
        tabel = pdf.pages[0].extract_table() or []
    for baris in tabel:
        kolom = [bersih(c) for c in (list(baris) + [""] * 7)[:7]]
        no, hari_tgl, waktu, jam_ke = kolom[0], kolom[1], kolom[2], kolom[3]
        if not waktu or not jam_ke.isdigit():
            continue    # baris judul/header/pemisah
        if not aktif or (no.isdigit() and hari_tgl and
                         parse_tanggal(hari_tgl) is None and
                         hari_tgl.replace(".", "").isalpha()):
            nama_hari = hari_tgl.rstrip(".")
            aktif = {"nama": nama_hari, "tanggal": None, "sesi": []}
            hari.append(aktif)
            pending = []
        tanggal = parse_tanggal(hari_tgl)
        if tanggal:
            if aktif["tanggal"] and aktif["tanggal"] != tanggal:
                raise ValueError(f"Tanggal tidak konsisten di hari "
                                 f"{aktif['nama']}.")
            aktif["tanggal"] = tanggal
            for s_lama, cells in pending:
                kumpul(tanggal, s_lama, cells)
            pending = []
        sesi = int(jam_ke)
        waktu_pair = parse_waktu(waktu)
        if not waktu_pair:
            raise ValueError(f"Waktu '{waktu}' tidak terbaca "
                             f"(baris {no or aktif['nama']}).")
        if any(s["nama"] == f"Sesi {sesi}" for s in aktif["sesi"]):
            raise ValueError(f"Sesi {sesi} muncul dua kali di "
                             f"{aktif['nama']}.")
        aktif["sesi"].append({"nama": f"Sesi {sesi}",
                              "mulai": waktu_pair[0],
                              "selesai": waktu_pair[1]})
        if aktif["tanggal"]:
            kumpul(aktif["tanggal"], sesi, kolom[4:7])
        else:
            pending.append((sesi, kolom[4:7]))

    hasil = []
    for h in hari:
        if not h["tanggal"]:
            raise ValueError(f"Hari '{h['nama']}' tidak punya tanggal.")
        if not h["sesi"]:
            raise ValueError(f"Hari '{h['nama']}' tidak punya sesi.")
        hasil.append({"tanggal": h["tanggal"], "sesi": h["sesi"]})
    daftar_ujian = [(t, s, tk, mp)
                    for t, per_sesi in sorted(ujian.items())
                    for s, daftar in sorted(per_sesi.items())
                    for tk, mp in daftar]
    return hasil, daftar_ujian


def impor(path_pdf, path_db, periode=None):
    hari, ujian = baca_pdf(path_pdf)
    pdf_db = Path(path_db)
    if not pdf_db.exists():
        raise ValueError(f"Database '{path_db}' tidak ditemukan.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = pdf_db.with_name(
        f"{pdf_db.stem}.backup-{stamp}-sebelum-impor-tes{pdf_db.suffix}")
    shutil.copy2(pdf_db, backup)

    con = sqlite3.connect(path_db)
    con.row_factory = sqlite3.Row
    try:
        if periode:
            baris = con.execute("SELECT id FROM periode WHERE id=?",
                                (periode,)).fetchone()
            if not baris:
                raise ValueError(f"Periode id {periode} tidak ditemukan.")
        else:
            baris = con.execute(
                "SELECT id FROM periode WHERE aktif=1 "
                "ORDER BY id DESC LIMIT 1").fetchone()
            if not baris:
                raise ValueError("Tidak ada periode aktif di database.")
        pid = baris["id"]
        con.execute(SQL_TES_JADWAL)
        con.execute("CREATE INDEX IF NOT EXISTS idx_tes_jadwal_periode "
                    "ON tes_jadwal(periode_id, tanggal, sesi)")
        con.execute("DELETE FROM tes_jadwal WHERE periode_id=?", (pid,))
        con.executemany(
            """INSERT INTO tes_jadwal (periode_id, tanggal, sesi, tingkat, mapel)
               VALUES (?,?,?,?,?)""",
            [(pid, t, s, tk, mp) for t, s, tk, mp in ujian])

        lama = con.execute(
            "SELECT ruang, mode, pool FROM pengawasan_setting "
            "WHERE periode_id=?", (pid,)).fetchone()
        ruang = json.loads(lama["ruang"]) if lama else \
            ["R1", "R2", "R3", "R4"]
        mode = lama["mode"] if lama else "pasangan"
        pool = lama["pool"] if lama else "reguler"
        con.execute(
            """INSERT INTO pengawasan_setting
                   (periode_id, ruang, sesi, hari, mode, pool, diperbarui)
               VALUES (?,?,?,?,?,?,datetime('now','localtime'))
               ON CONFLICT(periode_id) DO UPDATE SET
                   ruang=excluded.ruang, sesi=excluded.sesi,
                   hari=excluded.hari, mode=excluded.mode,
                   pool=excluded.pool, diperbarui=excluded.diperbarui""",
            (pid, json.dumps(ruang), "[]", json.dumps(hari), mode, pool))

        # Penugasan yang jatuh di luar hari/sesi hasil PDF ikut dibersihkan.
        jumlah_sesi = {h["tanggal"]: len(h["sesi"]) for h in hari}
        dihapus = 0
        for r in con.execute(
                "SELECT id, hari, sesi FROM pengawasan WHERE periode_id=?",
                (pid,)).fetchall():
            if r["hari"] not in jumlah_sesi or \
                    int(r["sesi"]) > jumlah_sesi[r["hari"]]:
                con.execute("DELETE FROM pengawasan WHERE id=?", (r["id"],))
                dihapus += 1
        con.commit()
    finally:
        con.close()

    print(f"Impor '{path_pdf}' ke '{path_db}' (periode {pid}):")
    print(f"  - {len(hari)} hari, "
          f"{sum(len(h['sesi']) for h in hari)} sesi, "
          f"{len(ujian)} baris mapel ujian -> tes_jadwal")
    print(f"  - pengawasan_setting: " +
          ", ".join(f"{h['tanggal']} ({len(h['sesi'])} sesi)" for h in hari))
    print(f"  - ruang/mode/pool tetap: {len(ruang)} ruang, {mode}, {pool}")
    if dihapus:
        print(f"  - {dihapus} penugasan dihapus (di luar jadwal baru)")
    print(f"  - backup: {backup.name}")


def main():
    root = Path(__file__).resolve().parent.parent
    pdf_default = root / "local" / "sumber" / "Jadwal TES.pdf"
    if not pdf_default.exists():
        pdf_default = root / "Jadwal TES.pdf"
    db_default = Path(os.environ.get(
        "JADWAL_DB", root / "data" / "jadwal_ajar_sman1jepara.db"))
    pdf = sys.argv[1] if len(sys.argv) > 1 else str(pdf_default)
    db = sys.argv[2] if len(sys.argv) > 2 else str(db_default)
    periode = None
    if len(sys.argv) > 3:
        try:
            periode = int(sys.argv[3])
        except ValueError:
            sys.exit(f"GAGAL: id periode '{sys.argv[3]}' bukan angka.")
    try:
        impor(pdf, db, periode)
    except (ValueError, sqlite3.Error) as exc:
        print(f"GAGAL: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
