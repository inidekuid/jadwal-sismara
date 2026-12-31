# -*- coding: utf-8 -*-
"""Buat database awal dari schema.sql dan isi waktu_pelajaran bawaan."""
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("JADWAL_DATA_DIR", ROOT / "data")).resolve()
DB_PATH = Path(os.environ.get(
    "JADWAL_DB", DATA_DIR / "jadwal_ajar_sman1jepara.db")).resolve()

WAKTU_BAWAAN = [
    (1, "07:00", "07:45"), (2, "07:45", "08:30"), (3, "08:30", "09:15"),
    (4, "09:30", "10:15"), (5, "10:15", "11:00"), (6, "11:00", "11:45"),
    (7, "12:30", "13:15"), (8, "13:15", "14:00"), (9, "14:00", "14:45"),
    (10, "14:45", "15:30"),
]


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        print(f"Database sudah ada: {DB_PATH}")
        return 0
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    con = sqlite3.connect(DB_PATH)
    try:
        con.executescript(schema)
        if con.execute("SELECT COUNT(*) FROM waktu_pelajaran").fetchone()[0] == 0:
            con.executemany(
                "INSERT INTO waktu_pelajaran (jam_ke, jam_mulai, jam_selesai) "
                "VALUES (?,?,?)", WAKTU_BAWAAN)
        con.commit()
    finally:
        con.close()
    # Jalankan migrasi ringan + seed mapel bawaan + periode default.
    sys.path.insert(0, str(ROOT / "src"))
    from jadwal_app.web import init_db as init_aplikasi
    init_aplikasi()
    print(f"Database dibuat: {DB_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
