# -*- coding: utf-8 -*-
"""Aplikasi penjadwalan SMA Negeri 1 Jepara (Flask + SQLite).

Jalankan:  python app.py  ->  http://127.0.0.1:5000
Login default:
  admin : username 'admin' / password 'admin123'
  guru  : kode guru sebagai username (contoh A1), password default = kode guru
"""
import os
import re
import random
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import json
import secrets

from . import impor
from . import pengawasan
from . import penjadwal
from . import sinkron_api

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASE = Path(os.environ.get("JADWAL_DATA_DIR", PROJECT_ROOT / "data")).resolve()
BASE.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.environ.get(
    "JADWAL_DB", BASE / "jadwal_ajar_sman1jepara.db")).resolve()
TEMPLATE_IMPORT_DIR = PROJECT_ROOT / "template_import"
TEMPLATE_IMPORT_FILES = {
    "guru": "template_data_guru.xlsx",
    "kelas": "template_kelas.xlsx",
    "plot": "template_plot_mengajar_perminggu.xlsx",
    "jadwal": "template_jadwal_pelajaran.xlsx",
}
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
# Jumlah jam legal per hari. Dipakai untuk grid, validasi, dan piket.
SLOT_MAKS = {"Senin": 10, "Selasa": 10, "Rabu": 10, "Kamis": 10, "Jumat": 8}
SEMESTER = ("Gasal", "Genap")
JUMLAH_LANGKAH = 7
MAKS_KELAS_TINGKAT = 11
MAKS_KELAS_TOTAL = 36


app = Flask(__name__, template_folder=str(PROJECT_ROOT / "templates"))
app.secret_key = os.environ.get(
    "JADWAL_SECRET_KEY", "jadwal-sman1jepara-2026")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024


# ------------------------------------------------------------- database --
def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


# ------------------------------------------------------------- periode --
def _cadangkan_db(label):
    """Salin file database sebelum migrasi struktur."""
    if not DB_PATH.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tujuan = DB_PATH.with_name(
        f"{DB_PATH.stem}.backup-{stamp}-{label}{DB_PATH.suffix}")
    shutil.copy2(DB_PATH, tujuan)
    return tujuan


def _tabel_ada(con, nama):
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (nama,)).fetchone() is not None


def _kolom(con, nama):
    return [r[1] for r in con.execute(f"PRAGMA table_info({nama})")]


def _migrasi_periode(con):
    """Tambahkan konsep periode (tahun ajaran + semester).

    Tabel plot_jam, jadwal_ajar, jadwal_piket, dan tugas_tambahan dibangun
    ulang karena periode_id wajib menjadi bagian kunci unik/PK. Tanpa itu,
    data semester lama akan bertabrakan dengan semester baru.
    """
    transaksi = ("plot_jam", "jadwal_ajar", "jadwal_piket", "tugas_tambahan")
    perlu = not _tabel_ada(con, "periode")
    for t in transaksi:
        if _tabel_ada(con, t) and "periode_id" not in _kolom(con, t):
            perlu = True
    if not perlu:
        return

    _cadangkan_db("sebelum-periode")

    con.execute("""CREATE TABLE IF NOT EXISTS periode (
            id           INTEGER PRIMARY KEY,
            tahun_ajaran TEXT    NOT NULL,
            semester     TEXT    NOT NULL,
            aktif        INTEGER NOT NULL DEFAULT 0,
            dibuat       TEXT    NOT NULL
                             DEFAULT (datetime('now','localtime')),
            UNIQUE (tahun_ajaran, semester)
        )""")

    def meta(kunci, bawaan=None):
        r = con.execute("SELECT nilai FROM meta WHERE kunci=?",
                        (kunci,)).fetchone()
        return r[0] if r and r[0] else bawaan

    baris = con.execute(
        "SELECT id FROM periode ORDER BY id LIMIT 1").fetchone()
    if baris:
        pid = baris[0]
    else:
        pid = con.execute(
            "INSERT INTO periode (tahun_ajaran, semester, aktif) "
            "VALUES (?,?,1)",
            (meta("tahun_ajaran", "2026/2027"),
             meta("semester", "Gasal"))).lastrowid
    if not con.execute("SELECT 1 FROM periode WHERE aktif=1").fetchone():
        con.execute("UPDATE periode SET aktif=1 WHERE id=?", (pid,))

    def rebuild(nama, ddl, kolom):
        lama = f"{nama}_lama"
        con.execute(f"DROP TABLE IF EXISTS {lama}")
        con.execute(f"ALTER TABLE {nama} RENAME TO {lama}")
        con.execute(ddl)
        daftar = ", ".join(kolom)
        pilih = ", ".join(str(pid) if k == "periode_id" else k
                          for k in kolom)
        con.execute(f"INSERT INTO {nama} ({daftar}) "
                    f"SELECT {pilih} FROM {lama}")
        con.execute(f"DROP TABLE {lama}")

    if _tabel_ada(con, "plot_jam") and \
            "periode_id" not in _kolom(con, "plot_jam"):
        rebuild("plot_jam", """CREATE TABLE plot_jam (
                periode_id INTEGER NOT NULL REFERENCES periode(id),
                guru_id    INTEGER NOT NULL REFERENCES guru(id),
                mapel_id   INTEGER NOT NULL REFERENCES mapel(id),
                rombel_id  INTEGER NOT NULL REFERENCES rombel(id),
                jam        INTEGER NOT NULL,
                PRIMARY KEY (periode_id, guru_id, mapel_id, rombel_id)
            )""",
                ("periode_id", "guru_id", "mapel_id", "rombel_id", "jam"))
        con.execute("CREATE INDEX IF NOT EXISTS idx_plot_periode "
                    "ON plot_jam(periode_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_plot_guru "
                    "ON plot_jam(guru_id)")

    if _tabel_ada(con, "jadwal_ajar") and \
            "periode_id" not in _kolom(con, "jadwal_ajar"):
        rebuild("jadwal_ajar", """CREATE TABLE jadwal_ajar (
                id           INTEGER PRIMARY KEY,
                periode_id   INTEGER NOT NULL REFERENCES periode(id),
                hari         TEXT    NOT NULL,
                urutan_hari  INTEGER NOT NULL,
                jam_ke       INTEGER NOT NULL,
                rombel_id    INTEGER NOT NULL REFERENCES rombel(id),
                guru_id      INTEGER REFERENCES guru(id),
                kode_guru    TEXT,
                mapel_id     INTEGER REFERENCES mapel(id),
                jam_mulai    TEXT,
                jam_selesai  TEXT,
                UNIQUE (periode_id, hari, jam_ke, rombel_id)
            )""",
                ("id", "periode_id", "hari", "urutan_hari", "jam_ke",
                 "rombel_id", "guru_id", "kode_guru", "mapel_id",
                 "jam_mulai", "jam_selesai"))
        con.execute("CREATE INDEX IF NOT EXISTS idx_jadwal_periode "
                    "ON jadwal_ajar(periode_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_jadwal_rombel "
                    "ON jadwal_ajar(rombel_id, hari, jam_ke)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_jadwal_guru "
                    "ON jadwal_ajar(guru_id)")

    if _tabel_ada(con, "jadwal_piket") and \
            "periode_id" not in _kolom(con, "jadwal_piket"):
        rebuild("jadwal_piket", """CREATE TABLE jadwal_piket (
                id         INTEGER PRIMARY KEY,
                periode_id INTEGER NOT NULL REFERENCES periode(id),
                hari       TEXT    NOT NULL,
                jam_ke     INTEGER NOT NULL,
                guru_id    INTEGER NOT NULL REFERENCES guru(id),
                catatan    TEXT,
                UNIQUE (periode_id, hari, jam_ke, guru_id)
            )""",
                ("id", "periode_id", "hari", "jam_ke", "guru_id",
                 "catatan"))
        con.execute("CREATE INDEX IF NOT EXISTS idx_piket_periode "
                    "ON jadwal_piket(periode_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_piket_slot "
                    "ON jadwal_piket(hari, jam_ke)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_piket_guru "
                    "ON jadwal_piket(guru_id)")

    if _tabel_ada(con, "tugas_tambahan") and \
            "periode_id" not in _kolom(con, "tugas_tambahan"):
        rebuild("tugas_tambahan", """CREATE TABLE tugas_tambahan (
                periode_id INTEGER NOT NULL REFERENCES periode(id),
                guru_id    INTEGER NOT NULL REFERENCES guru(id),
                kategori   TEXT    NOT NULL,
                jam        INTEGER NOT NULL,
                PRIMARY KEY (periode_id, guru_id, kategori)
            )""",
                ("periode_id", "guru_id", "kategori", "jam"))


def _hari_bawaan(nama):
    """Hari prioritas bawaan berdasarkan nama mapel (sesuai kebijakan sekolah)."""
    n = (nama or "").strip()
    aturan = (
        ("Bahasa Indonesia", "Senin"),
        ("Pendidikan Agama", "Selasa"),
        ("Pendidikan Pancasila", "Selasa"),
        ("Bahasa Inggris", "Selasa"),
        ("Informatika", "Selasa"),
        ("Koding", "Selasa"),
        ("Bahasa Perancis", "Selasa"),
        ("Matematika", "Rabu"),
        ("Fisika", "Rabu"),
        ("Kimia", "Rabu"),
        ("Biologi", "Rabu"),
        ("Pendidikan Jasmani", "Rabu"),
        ("Seni Budaya", "Rabu"),
        ("Sejarah", "Kamis"),
        ("Geografi", "Kamis"),
        ("Sosiologi", "Kamis"),
        ("Antropologi", "Kamis"),
        ("Ekonomi", "Kamis"),
        ("Bahasa Jawa", "Kamis"),
    )
    for awal, hari in aturan:
        if n.startswith(awal):
            return hari
    return ""


def _seed_mapel_bawaan(con):
    """Pastikan mapel standar SMA tersedia otomatis pada instalasi baru."""
    for nama in impor.MAPEL_BAWAAN:
        con.execute("INSERT OR IGNORE INTO mapel (nama) VALUES (?)", (nama,))


def _siapkan_tabel_generate(con):
    """Tabel aturan hari, MGMP, pratinjau generate, dan riwayat/undo."""
    con.execute("""CREATE TABLE IF NOT EXISTS mapel_hari (
            mapel_id INTEGER PRIMARY KEY REFERENCES mapel(id),
            hari     TEXT
        )""")
    con.execute("""CREATE TABLE IF NOT EXISTS mgmp (
            mapel_id INTEGER PRIMARY KEY REFERENCES mapel(id),
            hari     TEXT    NOT NULL,
            jam_maks INTEGER NOT NULL DEFAULT 4
        )""")
    con.execute("""CREATE TABLE IF NOT EXISTS generate_rencana (
            token      TEXT PRIMARY KEY,
            periode_id INTEGER NOT NULL REFERENCES periode(id),
            dibuat     TEXT NOT NULL,
            data       TEXT NOT NULL
        )""")
    con.execute("""CREATE TABLE IF NOT EXISTS generate_riwayat (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            periode_id INTEGER NOT NULL REFERENCES periode(id),
            dibuat     TEXT NOT NULL,
            keterangan TEXT,
            data       TEXT NOT NULL
        )""")
    # isi bawaan untuk mapel yang belum punya aturan hari
    ada = {r[0] for r in con.execute("SELECT mapel_id FROM mapel_hari")}
    for mid, nama in con.execute("SELECT id, nama FROM mapel").fetchall():
        if mid not in ada:
            con.execute("INSERT INTO mapel_hari (mapel_id, hari) VALUES (?,?)",
                        (mid, _hari_bawaan(nama)))


def _siapkan_tabel_pengawasan(con):
    """Tabel pengaturan & penugasan pengawasan TES per periode."""
    con.execute("""CREATE TABLE IF NOT EXISTS pengawasan_setting (
            periode_id INTEGER PRIMARY KEY REFERENCES periode(id),
            ruang      TEXT NOT NULL,
            sesi       TEXT NOT NULL,
            hari       TEXT NOT NULL,
            mode       TEXT NOT NULL DEFAULT 'single',
            pool       TEXT NOT NULL DEFAULT 'reguler',
            catatan_ai TEXT NOT NULL DEFAULT '',
            aturan_ai  TEXT NOT NULL DEFAULT '[]',
            slot_tutup TEXT NOT NULL DEFAULT '[]',
            metode     TEXT NOT NULL DEFAULT 'merata',
            seed       INTEGER NOT NULL DEFAULT 1,
            ganti      INTEGER NOT NULL DEFAULT 0,
            diperbarui TEXT
        )""")
    ps_cols = _kolom(con, "pengawasan_setting")
    if "catatan_ai" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN catatan_ai TEXT NOT NULL DEFAULT ''")
    if "aturan_ai" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN aturan_ai TEXT NOT NULL DEFAULT '[]'")
    if "slot_tutup" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN slot_tutup TEXT NOT NULL DEFAULT '[]'")
    if "metode" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN metode TEXT NOT NULL DEFAULT 'merata'")
    if "seed" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN seed INTEGER NOT NULL DEFAULT 1")
    if "ganti" not in ps_cols:
        con.execute("ALTER TABLE pengawasan_setting "
                    "ADD COLUMN ganti INTEGER NOT NULL DEFAULT 0")
    con.execute("""CREATE TABLE IF NOT EXISTS pengawasan (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            periode_id INTEGER NOT NULL REFERENCES periode(id),
            hari       TEXT    NOT NULL,
            sesi       INTEGER NOT NULL,
            ruang      TEXT    NOT NULL,
            guru_id    INTEGER NOT NULL REFERENCES guru(id),
            urutan     INTEGER NOT NULL DEFAULT 1,
            UNIQUE (periode_id, hari, sesi, ruang, guru_id),
            UNIQUE (periode_id, hari, sesi, ruang, urutan)
        )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_pengawasan_periode "
                "ON pengawasan(periode_id, hari, sesi)")
    # Jadwal ujian (hasil impor PDF, mis. lewat impor_jadwal_tes.py):
    # mapel yang diujikan per tanggal x sesi x tingkat.
    con.execute("""CREATE TABLE IF NOT EXISTS tes_jadwal (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            periode_id INTEGER NOT NULL REFERENCES periode(id),
            tanggal    TEXT    NOT NULL,
            sesi       INTEGER NOT NULL,
            tingkat    TEXT    NOT NULL,
            mapel      TEXT    NOT NULL,
            UNIQUE (periode_id, tanggal, sesi, tingkat, mapel)
        )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tes_jadwal_periode "
                "ON tes_jadwal(periode_id, tanggal, sesi)")


def init_db():
    """Migrasi ringan: kolom password_hash + status (aktif/pensiun).

    Kode guru unik di seluruh guru (aktif + pensiun), dicek di route.
    Kode guru pensiun otomatis ditag akhiran -P sehingga tidak bisa
    dipakai ulang siapa pun, sedangkan kode aslinya bebas dipakai
    guru pengganti.
    """
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = OFF")
    cols = [r[1] for r in con.execute("PRAGMA table_info(guru)")]
    if "password_hash" not in cols:
        con.execute("ALTER TABLE guru ADD COLUMN password_hash TEXT")

    sql_guru = con.execute(
        "SELECT sql FROM sqlite_master WHERE name='guru'").fetchone()[0]
    if "UNIQUE" in sql_guru:
        con.execute("DROP TABLE IF EXISTS guru_baru")
        con.execute("""CREATE TABLE guru_baru (
            id              INTEGER PRIMARY KEY,
            kode            TEXT    NOT NULL,
            nama            TEXT    NOT NULL,
            mapel_utama     TEXT,
            jumlah_jam_plot INTEGER,
            jumlah_jam_sk   INTEGER,
            uraian          TEXT,
            password_hash   TEXT,
            status          TEXT DEFAULT 'aktif',
            peran           TEXT DEFAULT 'guru'
        )""")
        common = [x for x in cols if x in
                  ("id", "kode", "nama", "mapel_utama", "jumlah_jam_plot",
                   "jumlah_jam_sk", "uraian", "password_hash", "peran")]
        daftar = ", ".join(common)
        con.execute(f"INSERT INTO guru_baru ({daftar}) "
                    f"SELECT {daftar} FROM guru")
        con.execute("DROP TABLE guru")
        con.execute("ALTER TABLE guru_baru RENAME TO guru")

    if "status" not in [r[1] for r in con.execute("PRAGMA table_info(guru)")]:
        con.execute("ALTER TABLE guru ADD COLUMN status TEXT DEFAULT 'aktif'")
    con.execute("UPDATE guru SET status='aktif' WHERE status IS NULL")

    if "peran" not in [r[1] for r in con.execute("PRAGMA table_info(guru)")]:
        con.execute("ALTER TABLE guru ADD COLUMN peran TEXT DEFAULT 'guru'")
    con.execute("UPDATE guru SET peran='guru' "
                "WHERE peran IS NULL OR peran=''")

    if "nip" not in [r[1] for r in con.execute("PRAGMA table_info(guru)")]:
        con.execute("ALTER TABLE guru ADD COLUMN nip TEXT")

    kosong = con.execute(
        "SELECT id, kode FROM guru "
        "WHERE password_hash IS NULL OR password_hash = ''").fetchall()
    for gid, kode in kosong:
        # password default guru = kode guru-nya sendiri
        con.execute("UPDATE guru SET password_hash=? WHERE id=?",
                    (generate_password_hash(kode), gid))

    # Tag kode guru pensiun dengan akhiran -P: kode bertag tidak dipakai
    # ulang siapa pun, kode aslinya bebas untuk guru pengganti.
    for gid, kode_lama in con.execute(
            "SELECT id, kode FROM guru WHERE status='pensiun' "
            "AND UPPER(kode) NOT LIKE '%-P'").fetchall():
        baru = _tag_kode_pensiun(con, gid, kode_lama)
        con.execute("UPDATE guru SET kode=? WHERE id=?", (baru, gid))
        con.execute("UPDATE jadwal_ajar SET kode_guru=? WHERE guru_id=?",
                    (baru, gid))
    if not con.execute(
            "SELECT 1 FROM meta WHERE kunci='admin_password_hash'").fetchone():
        con.execute("INSERT INTO meta(kunci, nilai) VALUES "
                    "('admin_password_hash', ?)",
                    (generate_password_hash("admin123"),))
    # Migrasi: tabel jadwal_piket
    existing = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
    if "jadwal_piket" not in existing:
        con.execute("""CREATE TABLE jadwal_piket (
            id       INTEGER PRIMARY KEY,
            hari     TEXT    NOT NULL,
            jam_ke   INTEGER NOT NULL,
            guru_id  INTEGER NOT NULL REFERENCES guru(id),
            catatan  TEXT,
            UNIQUE (hari, jam_ke, guru_id)
        )""")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_piket_guru "
            "ON jadwal_piket(guru_id)")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_piket_slot "
            "ON jadwal_piket(hari, jam_ke)")

    # Migrasi besar: periode (tahun ajaran + semester)
    _migrasi_periode(con)
    _seed_mapel_bawaan(con)
    _siapkan_tabel_generate(con)
    _siapkan_tabel_pengawasan(con)

    con.commit()
    con.execute("PRAGMA foreign_keys = ON")
    con.close()


# ------------------------------------------------------------ pembantu --
def login_required(role):
    def deco(fn):
        from functools import wraps

        @wraps(fn)
        def w(*a, **kw):
            if session.get("role") != role:
                return redirect(url_for("login"))
            return fn(*a, **kw)
        return w
    return deco


def meta_get(kunci):
    row = get_db().execute(
        "SELECT nilai FROM meta WHERE kunci=?", (kunci,)).fetchone()
    return row["nilai"] if row else None


def meta_set(con, kunci, nilai):
    if con.execute("SELECT 1 FROM meta WHERE kunci=?", (kunci,)).fetchone():
        con.execute("UPDATE meta SET nilai=? WHERE kunci=?",
                    (nilai, kunci))
    else:
        con.execute("INSERT INTO meta (kunci, nilai) VALUES (?,?)",
                    (kunci, nilai))


def periode_aktif(con=None):
    """Baris periode yang sedang aktif, sebagai dict."""
    tutup = con is None
    if tutup:
        con = get_db()
    try:
        r = con.execute("SELECT * FROM periode WHERE aktif=1 "
                        "ORDER BY id DESC LIMIT 1").fetchone()
        return dict(r) if r else None
    finally:
        if tutup:
            con.close()


def periode_id(con=None):
    p = periode_aktif(con)
    return p["id"] if p else None


@app.context_processor
def konteks_sekolah():
    """Data periode & identitas sekolah untuk semua template."""
    con = get_db()
    try:
        p = con.execute("SELECT * FROM periode WHERE aktif=1 "
                        "ORDER BY id DESC LIMIT 1").fetchone()
        m = {r["kunci"]: r["nilai"] for r in con.execute(
            "SELECT kunci, nilai FROM meta")}
    except sqlite3.Error:
        p, m = None, {}
    finally:
        con.close()
    return {
        "periode": dict(p) if p else None,
        "sekolah": m.get("sekolah", "SMA Negeri 1 Jepara"),
        "slot_maks": SLOT_MAKS,
        "jumlah_langkah": JUMLAH_LANGKAH,
    }


def guru_info():
    if session.get("role") != "guru":
        return None
    row = get_db().execute(
        "SELECT * FROM guru WHERE id=?", (session["guru_id"],)).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- auth --
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = request.form["username"].strip()
        pw = request.form["password"]
        con = get_db()
        if user.lower() == "admin":
            h = con.execute("SELECT nilai FROM meta WHERE "
                            "kunci='admin_password_hash'").fetchone()
            if h and check_password_hash(h["nilai"], pw):
                session["role"], session["nama"] = "admin", "Admin"
                return redirect(url_for("admin"))
            flash("Password admin salah.")
        else:
            g = con.execute(
                "SELECT * FROM guru WHERE kode=? COLLATE NOCASE "
                "AND status='aktif'", (user,)).fetchone()
            if g and g["password_hash"] and \
                    check_password_hash(g["password_hash"], pw):
                session["role"], session["guru_id"] = "guru", g["id"]
                session["nama"] = f'{g["nama"]} ({g["kode"]})'
                return redirect(url_for("guru_dash"))
            flash("Kode guru / password salah.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
def index():
    if session.get("role") == "admin":
        return redirect(url_for("admin"))
    if session.get("role") == "guru":
        return redirect(url_for("guru_dash"))
    return redirect(url_for("login"))


@app.route("/healthz")
def healthz():
    try:
        con = get_db()
        con.execute("SELECT 1").fetchone()
        con.close()
        return jsonify(ok=True), 200
    except Exception as exc:  # pragma: no cover - hanya untuk healthcheck
        return jsonify(ok=False, error=str(exc)), 503


# --------------------------------------------------------------- admin --
@app.route("/admin")
@login_required("admin")
def admin():
    con = get_db()
    p = periode_aktif(con)
    pid = p["id"] if p else None
    st = con.execute(
        """SELECT
             (SELECT COUNT(*) FROM guru WHERE status='aktif') AS guru_aktif,
             (SELECT COUNT(*) FROM guru) AS guru_total,
             (SELECT COUNT(*) FROM mapel) AS mapel,
             (SELECT COUNT(*) FROM rombel) AS rombel,
             (SELECT COUNT(*) FROM plot_jam WHERE periode_id=?) AS plot_baris,
             (SELECT COALESCE(SUM(jam),0) FROM plot_jam
               WHERE periode_id=?) AS plot_jam,
             (SELECT COUNT(*) FROM jadwal_ajar
               WHERE periode_id=?) AS jadwal,
             (SELECT COUNT(*) FROM jadwal_piket
               WHERE periode_id=?) AS piket,
             (SELECT COUNT(*) FROM guru
               WHERE status='aktif' AND (nip IS NULL OR TRIM(nip)='')) AS guru_tanpa_nip
        """, (pid, pid, pid, pid)).fetchone()
    sync_token = sinkron_api.get_sync_token(con)
    sync_token_set = bool(sync_token)
    con.close()
    total_slot = st["rombel"] * sum(SLOT_MAKS.values())

    langkah = [
        {"no": 1, "nama": "Periode — tahun ajaran & semester",
         "ket": (f"{p['tahun_ajaran']} — {p['semester']}" if p
                 else "Belum diatur"),
         "status": 2 if p else 0, "buka": url_for("admin_periode")},
        {"no": 2, "nama": "Data guru",
         "ket": f"{st['guru_aktif']} guru aktif",
         "status": 2 if st["guru_aktif"] else 0,
         "buka": url_for("admin_guru")},
        {"no": 3, "nama": "Mata pelajaran",
         "ket": f"{st['mapel']} mapel",
         "status": 2 if st["mapel"] else 0,
         "buka": url_for("admin_mapel")},
        {"no": 4, "nama": "Kelas (rombel)",
         "ket": f"{st['rombel']} kelas",
         "status": 2 if st["rombel"] else 0,
         "buka": url_for("admin_kelas")},
        {"no": 5, "nama": "Plot mingguan guru × mapel × kelas",
         "ket": f"{st['plot_baris']} plot, {st['plot_jam']} jam/minggu",
         "status": 2 if st["plot_baris"] else 0,
         "buka": url_for("admin_plot")},
        {"no": 6, "nama": "Jadwal per jam per hari",
         "ket": f"{st['jadwal']} / {total_slot} sel terisi",
         "status": (2 if total_slot and st["jadwal"] >= total_slot
                    else 1 if st["jadwal"] else 0),
         "buka": url_for("admin_jadwal")},
        {"no": 7, "nama": "Piket per hari per jam",
         "ket": f"{st['piket']} penugasan piket",
         "status": 2 if st["piket"] else 0,
         "buka": url_for("admin_piket")},
    ]
    selesai = sum(1 for l in langkah if l["status"] == 2)
    berikut = next((l for l in langkah if l["status"] != 2), None)
    return render_template("admin.html", langkah=langkah, selesai=selesai,
                           berikut=berikut, statistik=st,
                           total_slot=total_slot,
                           sync_token=sync_token,
                           sync_token_set=sync_token_set,
                           guru_tanpa_nip=st["guru_tanpa_nip"])


# ------------------------------------------ admin: periode (tahun/semester) --
@app.route("/admin/periode")
@login_required("admin")
def admin_periode():
    con = get_db()
    periods = [dict(r) for r in con.execute(
        """SELECT p.*,
                  (SELECT COUNT(*) FROM plot_jam x
                    WHERE x.periode_id=p.id) AS plot_n,
                  (SELECT COUNT(*) FROM jadwal_ajar x
                    WHERE x.periode_id=p.id) AS jadwal_n,
                  (SELECT COUNT(*) FROM jadwal_piket x
                    WHERE x.periode_id=p.id) AS piket_n
             FROM periode p ORDER BY p.id DESC""")]
    identitas = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    sumber_plot = [p for p in periods if p["plot_n"]]
    return render_template("admin_periode.html", periods=periods,
                           identitas=identitas, semester=SEMESTER,
                           sumber_plot=sumber_plot)


def _salin_plot(con, pid_baru, pid_sumber):
    """Salin plot mingguan + tugas tambahan, lalu hitung ulang jam guru."""
    plot = con.execute(
        """INSERT INTO plot_jam
               (periode_id, guru_id, mapel_id, rombel_id, jam)
           SELECT ?, guru_id, mapel_id, rombel_id, jam
             FROM plot_jam WHERE periode_id=?""",
        (pid_baru, pid_sumber)).rowcount
    tugas = con.execute(
        """INSERT INTO tugas_tambahan
               (periode_id, guru_id, kategori, jam)
           SELECT ?, guru_id, kategori, jam
             FROM tugas_tambahan WHERE periode_id=?""",
        (pid_baru, pid_sumber)).rowcount
    for r in con.execute(
            "SELECT DISTINCT guru_id FROM plot_jam WHERE periode_id=?",
            (pid_baru,)):
        hitung_ulang_jam(con, r["guru_id"], pid_baru)
    return plot, tugas


@app.route("/admin/periode/baru", methods=["POST"])
@login_required("admin")
def admin_periode_baru():
    ta = request.form.get("tahun_ajaran", "").strip().replace("-", "/")
    sem = request.form.get("semester", "").strip()
    salin = request.form.get("salin_plot") == "1"
    aktifkan = request.form.get("aktifkan", "1") == "1"

    if not re.fullmatch(r"\d{4}/\d{4}", ta):
        flash("Tahun ajaran harus berformat 2026/2027.")
        return redirect(url_for("admin_periode"))
    if sem not in SEMESTER:
        flash("Semester harus Gasal atau Genap.")
        return redirect(url_for("admin_periode"))

    con = get_db()
    if con.execute("SELECT 1 FROM periode WHERE tahun_ajaran=? "
                   "AND semester=?", (ta, sem)).fetchone():
        flash(f"Periode {ta} — {sem} sudah ada.")
        return redirect(url_for("admin_periode"))

    sumber = periode_aktif(con)
    pid = con.execute(
        "INSERT INTO periode (tahun_ajaran, semester, aktif) "
        "VALUES (?,?,0)", (ta, sem)).lastrowid
    if salin and sumber:
        _salin_plot(con, pid, sumber["id"])
    if aktifkan:
        con.execute("UPDATE periode SET aktif=0")
        con.execute("UPDATE periode SET aktif=1 WHERE id=?", (pid,))
        meta_set(con, "tahun_ajaran", ta)
        meta_set(con, "semester", sem)
    con.commit()

    pesan = f"Periode {ta} — {sem} dibuat"
    if salin and sumber:
        pesan += (f" dengan plot disalin dari {sumber['tahun_ajaran']} "
                  f"— {sumber['semester']}")
    flash(pesan + ".")
    return redirect(url_for("admin_periode"))


@app.route("/admin/periode/<int:pid>/salin", methods=["POST"])
@login_required("admin")
def admin_periode_salin(pid):
    """Salin plot ke periode yang terlanjur dibuat kosong.

    Hanya diizinkan bila periode tujuan belum punya plot maupun jadwal,
    supaya tidak terjadi duplikasi atau pencampuran data.
    """
    con = get_db()
    target = con.execute("SELECT * FROM periode WHERE id=?",
                         (pid,)).fetchone()
    if not target:
        flash("Periode tidak ditemukan.")
        return redirect(url_for("admin_periode"))

    sumber_id = request.form.get("sumber_id", type=int)
    sumber = con.execute("SELECT * FROM periode WHERE id=?",
                         (sumber_id,)).fetchone()
    if not sumber or sumber["id"] == pid:
        flash("Periode sumber tidak valid.")
        return redirect(url_for("admin_periode"))

    ada_plot = con.execute(
        "SELECT COUNT(*) FROM plot_jam WHERE periode_id=?", (pid,)).fetchone()[0]
    ada_jadwal = con.execute(
        "SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=?",
        (pid,)).fetchone()[0]
    if ada_plot or ada_jadwal:
        flash("Periode tujuan sudah punya plot/jadwal. Salin hanya bisa "
              "ke periode yang masih kosong.")
        return redirect(url_for("admin_periode"))

    plot, tugas = _salin_plot(con, pid, sumber["id"])
    if not plot:
        flash(f"Periode sumber {sumber['tahun_ajaran']} — "
              f"{sumber['semester']} tidak punya plot untuk disalin.")
        con.rollback()
        return redirect(url_for("admin_periode"))
    con.commit()
    flash(f"{plot} plot dan {tugas} tugas tambahan disalin dari "
          f"{sumber['tahun_ajaran']} — {sumber['semester']} ke "
          f"{target['tahun_ajaran']} — {target['semester']}.")
    return redirect(url_for("admin_periode"))


@app.route("/admin/periode/<int:pid>/aktif", methods=["POST"])
@login_required("admin")
def admin_periode_aktif(pid):
    con = get_db()
    p = con.execute("SELECT * FROM periode WHERE id=?", (pid,)).fetchone()
    if not p:
        flash("Periode tidak ditemukan.")
        return redirect(url_for("admin_periode"))
    con.execute("UPDATE periode SET aktif=0")
    con.execute("UPDATE periode SET aktif=1 WHERE id=?", (pid,))
    meta_set(con, "tahun_ajaran", p["tahun_ajaran"])
    meta_set(con, "semester", p["semester"])
    con.commit()
    flash(f"Periode aktif sekarang: {p['tahun_ajaran']} — {p['semester']}.")
    return redirect(url_for("admin_periode"))


@app.route("/admin/periode/<int:pid>/ubah", methods=["POST"])
@login_required("admin")
def admin_periode_ubah(pid):
    ta = request.form.get("tahun_ajaran", "").strip().replace("-", "/")
    sem = request.form.get("semester", "").strip()
    if not re.fullmatch(r"\d{4}/\d{4}", ta) or sem not in SEMESTER:
        flash("Tahun ajaran / semester tidak valid.")
        return redirect(url_for("admin_periode"))
    con = get_db()
    bentrok = con.execute(
        "SELECT 1 FROM periode WHERE tahun_ajaran=? AND semester=? "
        "AND id<>?", (ta, sem, pid)).fetchone()
    if bentrok:
        flash(f"Periode {ta} — {sem} sudah ada.")
        return redirect(url_for("admin_periode"))
    con.execute("UPDATE periode SET tahun_ajaran=?, semester=? WHERE id=?",
                (ta, sem, pid))
    if con.execute("SELECT 1 FROM periode WHERE id=? AND aktif=1",
                   (pid,)).fetchone():
        meta_set(con, "tahun_ajaran", ta)
        meta_set(con, "semester", sem)
    con.commit()
    flash("Periode diperbarui.")
    return redirect(url_for("admin_periode"))


@app.route("/admin/periode/<int:pid>/hapus", methods=["POST"])
@login_required("admin")
def admin_periode_hapus(pid):
    con = get_db()
    p = con.execute("SELECT * FROM periode WHERE id=?", (pid,)).fetchone()
    if not p:
        flash("Periode tidak ditemukan.")
        return redirect(url_for("admin_periode"))
    if p["aktif"]:
        flash("Periode yang sedang aktif tidak bisa dihapus. "
              "Aktifkan periode lain dulu.")
        return redirect(url_for("admin_periode"))
    jumlah = con.execute(
        """SELECT (SELECT COUNT(*) FROM plot_jam WHERE periode_id=?) +
                  (SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=?) +
                  (SELECT COUNT(*) FROM jadwal_piket WHERE periode_id=?) +
                  (SELECT COUNT(*) FROM tugas_tambahan WHERE periode_id=?) +
                  (SELECT COUNT(*) FROM pengawasan WHERE periode_id=?)""",
        (pid, pid, pid, pid, pid)).fetchone()[0]
    if jumlah:
        flash("Periode masih punya plot/jadwal/piket/tugas/pengawasan. "
              "Hapus datanya dulu atau biarkan sebagai arsip.")
        return redirect(url_for("admin_periode"))
    con.execute("DELETE FROM pengawasan WHERE periode_id=?", (pid,))
    con.execute("DELETE FROM pengawasan_setting WHERE periode_id=?", (pid,))
    con.execute("DELETE FROM periode WHERE id=?", (pid,))
    con.commit()
    flash(f"Periode {p['tahun_ajaran']} — {p['semester']} dihapus.")
    return redirect(url_for("admin_periode"))


@app.route("/admin/periode/identitas", methods=["POST"])
@login_required("admin")
def admin_periode_identitas():
    con = get_db()
    for k in ("sekolah", "sk_nomor", "sk_tes_nomor", "sk_tes_tanggal",
              "ttd_tanggal", "kepala_sekolah", "nip_kepala_sekolah",
              "jadwal_berlaku_mulai"):
        meta_set(con, k, request.form.get(k, "").strip())
    con.commit()
    flash("Identitas sekolah & SK disimpan.")
    return redirect(url_for("admin_periode"))



@app.route("/admin/rombel/<kode>")
@login_required("admin")
def admin_rombel(kode):
    con = get_db()
    pid = periode_id(con)
    rombel = con.execute("SELECT * FROM rombel WHERE kode=?",
                         (kode,)).fetchone()
    if not rombel:
        flash("Rombel tidak ditemukan.")
        return redirect(url_for("admin"))
    rombel = dict(rombel)
    rows = con.execute(
        """SELECT j.hari, j.jam_ke, g.kode AS kode_guru, g.nama AS guru,
                  m.nama AS mapel
             FROM jadwal_ajar j
             LEFT JOIN guru g ON g.id=j.guru_id
             LEFT JOIN mapel m ON m.id=j.mapel_id
            WHERE j.rombel_id=? AND j.periode_id=?
            ORDER BY j.jam_ke, j.urutan_hari""",
        (rombel["id"], pid)).fetchall()
    grid = {(r["hari"], r["jam_ke"]): dict(r) for r in rows}
    waktu = [dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")]

    # Ringkasan plot kelas ini: kuota mingguan vs yang sudah dijadwalkan.
    plot = [dict(r) for r in con.execute(
        """SELECT p.guru_id, p.mapel_id, p.jam,
                  g.kode AS kode_guru, g.nama AS guru, m.nama AS mapel,
                  (SELECT COUNT(*) FROM jadwal_ajar j
                    WHERE j.periode_id=p.periode_id
                      AND j.rombel_id=p.rombel_id
                      AND j.guru_id=p.guru_id
                      AND j.mapel_id=p.mapel_id) AS terjadwal
             FROM plot_jam p
             JOIN guru g ON g.id=p.guru_id
             JOIN mapel m ON m.id=p.mapel_id
            WHERE p.periode_id=? AND p.rombel_id=?
              AND NOT EXISTS (
                  SELECT 1 FROM tugas_tambahan t
                   WHERE t.periode_id=p.periode_id AND t.guru_id=p.guru_id
                     AND LOWER(TRIM(t.kategori))='kepala sekolah')
            ORDER BY m.nama, g.kode""", (pid, rombel["id"]))]
    plot_total = sum(p["jam"] for p in plot)
    plot_terjadwal = sum(p["terjadwal"] for p in plot)
    semua_kelas = [dict(r) for r in con.execute(
        """SELECT kode FROM rombel ORDER BY CASE tingkat WHEN 'X' THEN 0
                   WHEN 'XI' THEN 1 ELSE 2 END, nomor""")]
    guru_awal = con.execute(
        "SELECT id FROM guru WHERE status='aktif' ORDER BY kode LIMIT 1"
    ).fetchone()
    ada_riwayat = con.execute(
        "SELECT 1 FROM generate_riwayat WHERE periode_id=? LIMIT 1",
        (pid,)).fetchone() is not None
    return render_template(
        "admin_rombel.html", rombel=rombel, hari=HARI, waktu=waktu,
        grid=grid, plot=plot, plot_total=plot_total,
        plot_terjadwal=plot_terjadwal,
        slot_maks=SLOT_MAKS,
        slot_total=sum(SLOT_MAKS.values()), terisi=len(grid),
        semua_kelas=semua_kelas,
        guru_awal=guru_awal["id"] if guru_awal else 0,
        ada_riwayat=ada_riwayat)


@app.route("/admin/cell", methods=["GET", "POST"])
@login_required("admin")
def admin_cell():
    con = get_db()
    pid = periode_id(con)

    def plot_kelas(hari, jam_ke, rombel_id):
        """Plot kelas ini + sisa jam (sel yang sedang diedit tidak dihitung)."""
        return [dict(r) for r in con.execute(
            """SELECT p.guru_id, p.mapel_id, p.jam,
                      g.kode AS kode_guru, m.nama AS mapel,
                      (SELECT COUNT(*) FROM jadwal_ajar j
                        WHERE j.periode_id=p.periode_id
                          AND j.rombel_id=p.rombel_id
                          AND j.guru_id=p.guru_id
                          AND j.mapel_id=p.mapel_id
                          AND NOT (j.hari=? AND j.jam_ke=?)) AS terjadwal
                 FROM plot_jam p
                 JOIN guru g ON g.id=p.guru_id
                 JOIN mapel m ON m.id=p.mapel_id
                WHERE p.periode_id=? AND p.rombel_id=?
                  AND NOT EXISTS (
                      SELECT 1 FROM tugas_tambahan t
                       WHERE t.periode_id=p.periode_id
                         AND t.guru_id=p.guru_id
                         AND LOWER(TRIM(t.kategori))='kepala sekolah')
                ORDER BY m.nama, g.kode""",
            (hari, jam_ke, pid, rombel_id))]

    def konteks(hari, jam_ke, rombel_id, konflik=None, pilih=None,
                paksa=False, pelanggaran=None):
        rombel = con.execute("SELECT * FROM rombel WHERE id=?",
                             (rombel_id,)).fetchone()
        rombel = dict(rombel) if rombel else None
        sel = con.execute(
            """SELECT j.*, g.nama AS guru_nama, m.nama AS mapel_nama
                 FROM jadwal_ajar j
                 LEFT JOIN guru g ON g.id=j.guru_id
                 LEFT JOIN mapel m ON m.id=j.mapel_id
                WHERE j.periode_id=? AND j.hari=? AND j.jam_ke=?
                  AND j.rombel_id=?""",
            (pid, hari, jam_ke, rombel_id)).fetchone()
        gurus = [dict(r) for r in con.execute(
            """SELECT id, kode, nama, status FROM guru
                WHERE id NOT IN
                      (SELECT guru_id FROM tugas_tambahan WHERE periode_id=?
                        AND LOWER(TRIM(kategori))='kepala sekolah')
                ORDER BY CASE status WHEN 'aktif' THEN 0 ELSE 1 END, kode""",
            (pid,))]
        gm = {}
        for r in con.execute(
                """SELECT gm.guru_id, m.id, m.nama
                     FROM guru_mapel gm JOIN mapel m ON m.id=gm.mapel_id
                    ORDER BY gm.guru_id, gm.urutan"""):
            gm.setdefault(r["guru_id"], []).append({"id": r["id"],
                                                   "nama": r["nama"]})
        return render_template(
            "cell.html", hari=hari, jam_ke=jam_ke, rombel=rombel, sel=sel,
            gurus=gurus, guru_mapel_json=gm, konflik=konflik,
            pelanggaran=pelanggaran or [],
            plot_kelas=plot_kelas(hari, jam_ke, rombel_id),
            pilih=pilih or {}, paksa=paksa)

    if request.method == "POST":
        hari = request.form["hari"]
        jam_ke = int(request.form["jam_ke"])
        rombel_id = int(request.form["rombel_id"])
        aksi = request.form["aksi"]
        w = con.execute("SELECT * FROM waktu_pelajaran WHERE jam_ke=?",
                        (jam_ke,)).fetchone()
        rombel = con.execute("SELECT kode FROM rombel WHERE id=?",
                             (rombel_id,)).fetchone()

        if aksi == "hapus":
            con.execute("DELETE FROM jadwal_ajar "
                        "WHERE periode_id=? AND hari=? AND jam_ke=? "
                        "AND rombel_id=?", (pid, hari, jam_ke, rombel_id))
            con.commit()
            flash(f"Sel {rombel['kode']} — {hari} jam {jam_ke} dikosongkan.")
            return redirect(url_for("admin_rombel", kode=rombel["kode"]))

        guru_id = int(request.form["guru_id"]) if request.form["guru_id"] \
            else None
        mapel_id = int(request.form["mapel_id"]) \
            if request.form["mapel_id"] else None

        # Tanpa guru & mapel = kosongkan sel.
        if not guru_id and not mapel_id:
            con.execute("DELETE FROM jadwal_ajar "
                        "WHERE periode_id=? AND hari=? AND jam_ke=? "
                        "AND rombel_id=?", (pid, hari, jam_ke, rombel_id))
            con.commit()
            return redirect(url_for("admin_rombel", kode=rombel["kode"]))

        if guru_id:
            if guru_id in _guru_ids_kategori(con, pid, KATEGORI_KEPSEK):
                flash("Kepala Sekolah tidak mendapat tugas mengajar.")
                return redirect(url_for("admin_rombel", kode=rombel["kode"]))

        # 1) Tabrakan guru: satu guru tidak boleh dua kelas pada slot sama.
        tabrakan = []
        if guru_id:
            tabrakan = con.execute(
                """SELECT r.kode FROM jadwal_ajar j
                     JOIN rombel r ON r.id=j.rombel_id
                    WHERE j.periode_id=? AND j.hari=? AND j.jam_ke=?
                      AND j.guru_id=? AND j.rombel_id<>?""",
                (pid, hari, jam_ke, guru_id, rombel_id)).fetchall()

        # 2) Kuota plot mingguan: jangan melebihi jam plot (guru,mapel,kelas).
        pelanggaran = []
        if guru_id and mapel_id:
            plot = con.execute(
                "SELECT jam FROM plot_jam WHERE periode_id=? AND guru_id=? "
                "AND mapel_id=? AND rombel_id=?",
                (pid, guru_id, mapel_id, rombel_id)).fetchone()
            if not plot:
                pelanggaran.append(
                    "Pasangan guru + mapel ini belum punya plot di kelas ini.")
            else:
                sudah = con.execute(
                    """SELECT COUNT(*) FROM jadwal_ajar
                        WHERE periode_id=? AND guru_id=? AND mapel_id=?
                          AND rombel_id=? AND NOT (hari=? AND jam_ke=?)""",
                    (pid, guru_id, mapel_id, rombel_id, hari, jam_ke)
                ).fetchone()[0]
                if sudah >= plot["jam"]:
                    pelanggaran.append(
                        f"Kuota plot {plot['jam']} jam/minggu sudah "
                        f"terpenuhi ({sudah} jam terjadwal).")

        if (tabrakan or pelanggaran) and not request.form.get("paksa"):
            return konteks(
                hari, jam_ke, rombel_id,
                konflik=[t["kode"] for t in tabrakan],
                pelanggaran=pelanggaran,
                pilih={"guru_id": request.form["guru_id"],
                       "mapel_id": request.form["mapel_id"]})

        kode_guru = None
        if guru_id:
            g = con.execute("SELECT kode FROM guru WHERE id=?",
                            (guru_id,)).fetchone()
            kode_guru = g["kode"] if g else None
        con.execute(
            """INSERT INTO jadwal_ajar
                   (periode_id, hari, urutan_hari, jam_ke, rombel_id,
                    guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai)
               VALUES (?, ?, CASE ? WHEN 'Senin' THEN 1 WHEN 'Selasa' THEN 2
                       WHEN 'Rabu' THEN 3 WHEN 'Kamis' THEN 4
                       ELSE 5 END, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(periode_id, hari, jam_ke, rombel_id) DO UPDATE SET
                   guru_id=excluded.guru_id,
                   kode_guru=excluded.kode_guru,
                   mapel_id=excluded.mapel_id,
                   jam_mulai=excluded.jam_mulai,
                   jam_selesai=excluded.jam_selesai""",
            (pid, hari, hari, jam_ke, rombel_id, guru_id, kode_guru,
             mapel_id, w["jam_mulai"] if w else None,
             w["jam_selesai"] if w else None))
        con.commit()
        catatan = " (disimpan dengan paksa)" if request.form.get("paksa") else ""
        flash(f"Sel {rombel['kode']} — {hari} jam {jam_ke} disimpan{catatan}.")
        return redirect(url_for("admin_rombel", kode=rombel["kode"]))

    # GET: form edit satu sel
    hari = request.args.get("hari", HARI[0])
    jam_ke = int(request.args.get("jam_ke", 1))
    return konteks(hari, jam_ke, int(request.args.get("rombel_id", 0)))


@app.route("/admin/password", methods=["POST"])
@login_required("admin")
def admin_password():
    pw1 = request.form["password"]
    if len(pw1) < 6:
        flash("Password minimal 6 karakter.")
        return redirect(url_for("admin"))
    con = get_db()
    con.execute("UPDATE meta SET nilai=? WHERE kunci='admin_password_hash'",
                (generate_password_hash(pw1),))
    con.commit()
    flash("Password admin sudah diubah.")
    return redirect(url_for("admin"))


# ------------------------------------------------- admin: kelola guru --
@app.route("/admin/guru")
@login_required("admin")
def admin_guru():
    con = get_db()
    pid = periode_id(con)
    gs = [dict(r) for r in con.execute(
        """SELECT g.*,
                  (SELECT COUNT(*) FROM jadwal_ajar j
                    WHERE j.guru_id=g.id AND j.periode_id=?) AS jadwal_n,
                  (SELECT COALESCE(SUM(p.jam),0) FROM plot_jam p
                    WHERE p.guru_id=g.id AND p.periode_id=?) AS plot_jam,
                  (SELECT GROUP_CONCAT(t.kategori, ', ')
                     FROM tugas_tambahan t
                    WHERE t.guru_id=g.id AND t.periode_id=?) AS tugas
             FROM guru g ORDER BY g.status, g.kode""",
        (pid, pid, pid))]
    return render_template("guru_admin.html", gurus=gs)


def _tag_kode_pensiun(con, gid, kode):
    """Kode guru pensiun ditag akhiran -P; unik di seluruh guru sehingga
    tidak bisa dipakai ulang siapa pun, sedangkan kode aslinya bebas
    dipakai guru pengganti."""
    kode = (kode or "").strip()
    if kode.upper().endswith("-P"):
        return kode
    baru = f"{kode}-P"
    n = 1
    while con.execute(
            "SELECT 1 FROM guru WHERE kode=? COLLATE NOCASE AND id<>?",
            (baru, gid)).fetchone():
        n += 1
        baru = f"{kode}-P{n}"
    return baru


@app.route("/admin/guru/tambah", methods=["POST"])
@login_required("admin")
def admin_guru_tambah():
    kode = request.form["kode"].strip().upper()
    nama = request.form["nama"].strip()
    mapel = request.form.get("mapel_utama", "").strip() or None
    nip = request.form.get("nip", "").strip() or None
    if not kode or not nama:
        flash("Kode dan nama guru harus diisi.")
        return redirect(url_for("admin_guru"))
    if kode.endswith("-P"):
        flash("Akhiran -P khusus untuk kode guru pensiun.")
        return redirect(url_for("admin_guru"))
    con = get_db()
    bentrok = con.execute(
        "SELECT COUNT(*) FROM guru WHERE kode=? COLLATE NOCASE",
        (kode,)).fetchone()[0]
    if bentrok:
        flash(f"Kode {kode} sudah dipakai guru lain (aktif maupun pensiun). "
              "Gunakan kode lain.")
        return redirect(url_for("admin_guru"))
    if nip and con.execute("SELECT COUNT(*) FROM guru WHERE nip=?",
                           (nip,)).fetchone()[0]:
        flash(f"NIP {nip} sudah tercatat untuk guru lain.")
        return redirect(url_for("admin_guru"))
    con.execute(
        "INSERT INTO guru (kode, nama, mapel_utama, nip, password_hash, status) "
        "VALUES (?,?,?,?,?, 'aktif')",
        (kode, nama, mapel, nip, generate_password_hash(kode)))
    con.commit()
    flash(f"Guru {nama} ({kode}) ditambahkan. Password awal = {kode}.")
    return redirect(url_for("admin_guru"))


@app.route("/admin/guru/<int:gid>", methods=["GET", "POST"])
@login_required("admin")
def admin_guru_edit(gid):
    con = get_db()
    g = con.execute("SELECT * FROM guru WHERE id=?", (gid,)).fetchone()
    if not g:
        flash("Guru tidak ditemukan.")
        return redirect(url_for("admin_guru"))
    if request.method == "POST":
        kode = request.form["kode"].strip().upper()
        nama = request.form["nama"].strip()
        mapel = request.form.get("mapel_utama", "").strip() or None
        nip = request.form.get("nip", "").strip() or None
        status = request.form["status"]
        if status not in ("aktif", "pensiun"):
            status = "aktif"
        if not kode or not nama:
            flash("Kode dan nama guru harus diisi.")
            return redirect(url_for("admin_guru_edit", gid=gid))
        bentrok = con.execute(
            "SELECT COUNT(*) FROM guru WHERE kode=? COLLATE NOCASE AND id<>?",
            (kode, gid)).fetchone()[0]
        pemakai = con.execute(
            "SELECT nama, status FROM guru WHERE kode=? COLLATE NOCASE "
            "AND id<>?", (kode, gid)).fetchone()
        if bentrok:
            flash(f"Kode {kode} masih dipakai {pemakai['nama']} "
                  f"({pemakai['status']}).")
            return redirect(url_for("admin_guru_edit", gid=gid))
        if status == "aktif" and kode.endswith("-P"):
            flash("Akhiran -P khusus untuk kode guru pensiun.")
            return redirect(url_for("admin_guru_edit", gid=gid))
        if status == "pensiun":
            kode = _tag_kode_pensiun(con, gid, kode)
        if nip:
            pemilik = con.execute(
                "SELECT nama FROM guru WHERE nip=? AND id<>?",
                (nip, gid)).fetchone()
            if pemilik:
                flash(f"NIP {nip} sudah dipakai {pemilik['nama']}.")
                return redirect(url_for("admin_guru_edit", gid=gid))
        con.execute(
            "UPDATE guru SET kode=?, nama=?, mapel_utama=?, status=?, nip=? "
            "WHERE id=?", (kode, nama, mapel, status, nip, gid))
        # ikhtinkan kode_guru pada sel jadwal dipegang guru ini
        con.execute("UPDATE jadwal_ajar SET kode_guru=? WHERE guru_id=?",
                    (kode, gid))
        con.commit()
        flash(f"Data guru {kode} diperbarui. Kode jadwal ikut diperbarui.")
        return redirect(url_for("admin_guru"))
    pid = periode_id(con)
    tugas_rows = [dict(r) for r in con.execute(
        "SELECT kategori, jam FROM tugas_tambahan "
        "WHERE periode_id=? AND guru_id=? ORDER BY kategori", (pid, gid))]
    kategori = {"Guru Wali", "Kepala Lab", "Kepala Sekolah",
                "Ko Kokurikuler", "Tim Manajemen Bidang Kurikulum",
                "Tim Manajemen Bidang Kesiswaan",
                "Tim Manajemen Bidang Sarpras",
                "Tim Manajemen Bidang Humas", "Wakil Kepala Sekolah"}
    kategori.update(r["kategori"] for r in con.execute(
        "SELECT DISTINCT kategori FROM tugas_tambahan"))
    return render_template("guru_edit.html", g=g, tugas_rows=tugas_rows,
                           kategori_list=sorted(kategori))


@app.route("/admin/guru/<int:gid>/tugas", methods=["POST"])
@login_required("admin")
def admin_guru_tugas(gid):
    """Tambah/hapus tugas tambahan guru pada periode aktif."""
    con = get_db()
    pid = periode_id(con)
    g = con.execute("SELECT kode FROM guru WHERE id=?", (gid,)).fetchone()
    if not pid or not g:
        flash("Guru atau periode aktif tidak ditemukan.")
        return redirect(url_for("admin_guru"))
    aksi = request.form.get("aksi", "")
    kategori = request.form.get("kategori", "").strip()
    if aksi == "tambah":
        jam = request.form.get("jam", type=int)
        if not kategori or jam is None or jam < 0 or jam > 40:
            flash("Kategori dan jam tugas tambahan tidak valid.")
        else:
            con.execute(
                "INSERT OR REPLACE INTO tugas_tambahan "
                "(periode_id, guru_id, kategori, jam) VALUES (?,?,?,?)",
                (pid, gid, kategori, jam))
            flash(f"Tugas tambahan {kategori} ({jam} JP) ditambahkan.")
    elif aksi == "hapus":
        if kategori:
            con.execute(
                "DELETE FROM tugas_tambahan WHERE periode_id=? AND guru_id=? "
                "AND kategori=?", (pid, gid, kategori))
            flash(f"Tugas tambahan {kategori} dihapus.")
    if gid in _guru_ids_kategori(con, pid, KATEGORI_PIKET_DILARANG):
        con.execute("DELETE FROM jadwal_piket WHERE periode_id=? AND "
                    "guru_id=?", (pid, gid))
    if gid in _guru_ids_kategori(con, pid, KATEGORI_PENGAWASAN_DILARANG) or \
            g["kode"].strip().upper() in _pengawasan_kecuali_kode():
        con.execute("DELETE FROM pengawasan WHERE periode_id=? AND guru_id=?",
                    (pid, gid))
    hitung_ulang_jam(con, gid, pid)
    con.commit()
    return redirect(url_for("admin_guru_edit", gid=gid))



@app.route("/admin/guru/<int:gid>/pensiun", methods=["POST"])
@login_required("admin")
def admin_guru_pensiun(gid):
    con = get_db()
    g = con.execute("SELECT kode, nama FROM guru WHERE id=?", (gid,)).fetchone()
    if not g:
        flash("Guru tidak ditemukan.")
        return redirect(url_for("admin_guru"))
    kode_lama = g["kode"]
    con.execute("UPDATE guru SET status='pensiun' WHERE id=?", (gid,))
    kode_baru = _tag_kode_pensiun(con, gid, kode_lama)
    if kode_baru != kode_lama:
        con.execute("UPDATE guru SET kode=? WHERE id=?", (kode_baru, gid))
        con.execute("UPDATE jadwal_ajar SET kode_guru=? WHERE guru_id=?",
                    (kode_baru, gid))
    con.commit()
    flash(f"{g['nama']} kini berstatus pensiun, kodenya ditag {kode_baru}. "
          f"Kode {kode_lama} bebas dipakai guru penggantinya.")
    return redirect(url_for("admin_guru"))


# ----------------------------------------- admin: kelola mapel --
@app.route("/admin/mapel")
@login_required("admin")
def admin_mapel():
    con = get_db()
    pid = periode_id(con)
    data = [dict(r) for r in con.execute(
        """SELECT m.id, m.nama,
                  (SELECT COUNT(*) FROM plot_jam p
                    WHERE p.mapel_id=m.id AND p.periode_id=?) AS plot_n,
                  (SELECT COUNT(*) FROM jadwal_ajar j
                    WHERE j.mapel_id=m.id AND j.periode_id=?) AS jadwal_n
             FROM mapel m ORDER BY m.nama""",
        (pid, pid))]
    return render_template("admin_mapel.html", mapels=data)


@app.route("/admin/mapel/tambah", methods=["POST"])
@login_required("admin")
def admin_mapel_tambah():
    nama = request.form["nama"].strip()
    if not nama:
        flash("Nama mapel harus diisi.")
        return redirect(url_for("admin_mapel"))
    con = get_db()
    ada = con.execute("SELECT 1 FROM mapel WHERE nama=? COLLATE NOCASE",
                      (nama,)).fetchone()
    if ada:
        flash(f"Mapel '{nama}' sudah ada.")
    else:
        con.execute("INSERT INTO mapel (nama) VALUES (?)", (nama,))
        con.commit()
        flash(f"Mapel '{nama}' ditambahkan.")
    return redirect(url_for("admin_mapel"))


@app.route("/admin/mapel/<int:mid>/ubah", methods=["POST"])
@login_required("admin")
def admin_mapel_ubah(mid):
    nama = request.form["nama"].strip()
    con = get_db()
    if not nama:
        flash("Nama mapel harus diisi.")
    elif con.execute("SELECT 1 FROM mapel WHERE nama=? COLLATE NOCASE "
                     "AND id<>?", (nama, mid)).fetchone():
        flash(f"Nama '{nama}' sudah dipakai mapel lain.")
    else:
        con.execute("UPDATE mapel SET nama=? WHERE id=?", (nama, mid))
        con.commit()
        flash("Nama mapel diperbarui.")
    return redirect(url_for("admin_mapel"))


@app.route("/admin/mapel/<int:mid>/hapus", methods=["POST"])
@login_required("admin")
def admin_mapel_hapus(mid):
    con = get_db()
    plot_n = con.execute("SELECT COUNT(*) FROM plot_jam WHERE mapel_id=?",
                         (mid,)).fetchone()[0]
    jadwal_n = con.execute("SELECT COUNT(*) FROM jadwal_ajar WHERE mapel_id=?",
                           (mid,)).fetchone()[0]
    if plot_n or jadwal_n:
        flash("Mapel tidak bisa dihapus: masih dipakai "
              f"({plot_n} plot, {jadwal_n} sel jadwal).")
        return redirect(url_for("admin_mapel"))
    nama = con.execute("SELECT nama FROM mapel WHERE id=?", (mid,)).fetchone()
    con.execute("DELETE FROM guru_mapel WHERE mapel_id=?", (mid,))
    con.execute("DELETE FROM mapel WHERE id=?", (mid,))
    con.commit()
    flash(f"Mapel '{nama['nama'] if nama else mid}' dihapus.")
    return redirect(url_for("admin_mapel"))


# -------------------------------------------- admin: kelola kelas/rombel --
@app.route("/admin/kelas")
@login_required("admin")
def admin_kelas():
    con = get_db()
    pid = periode_id(con)
    data = [dict(r) for r in con.execute(
        """SELECT r.id, r.tingkat, r.nomor, r.kode,
                  (SELECT COUNT(*) FROM jadwal_ajar j
                    WHERE j.rombel_id=r.id AND j.periode_id=?) AS jadwal_n,
                  (SELECT COUNT(*) FROM plot_jam p
                    WHERE p.rombel_id=r.id AND p.periode_id=?) AS plot_n
             FROM rombel r ORDER BY r.tingkat, r.nomor""",
        (pid, pid))]
    jumlah = {}
    for k in data:
        jumlah[k["tingkat"]] = jumlah.get(k["tingkat"], 0) + 1
    tersedia = [t for t in ("X", "XI", "XII")
                if jumlah.get(t, 0) < MAKS_KELAS_TINGKAT]
    return render_template("admin_kelas.html", kelas=data,
                           jumlah_tingkat=jumlah, total=len(data),
                           tersedia=tersedia,
                           bisa_tambah=bool(tersedia) and
                           len(data) < MAKS_KELAS_TOTAL,
                           maks_tingkat=MAKS_KELAS_TINGKAT,
                           maks_total=MAKS_KELAS_TOTAL)


@app.route("/admin/kelas/tambah", methods=["POST"])
@login_required("admin")
def admin_kelas_tambah():
    tingkat = request.form.get("tingkat", "")
    if tingkat not in ("X", "XI", "XII"):
        flash("Tingkat harus X, XI, atau XII.")
        return redirect(url_for("admin_kelas"))
    con = get_db()
    total = con.execute("SELECT COUNT(*) FROM rombel").fetchone()[0]
    if total >= MAKS_KELAS_TOTAL:
        flash(f"Total kelas sudah {total}; batas maksimal "
              f"{MAKS_KELAS_TOTAL} kelas.")
        return redirect(url_for("admin_kelas"))

    terpakai = {r[0] for r in con.execute(
        "SELECT nomor FROM rombel WHERE tingkat=?", (tingkat,))}
    nomor = next((n for n in range(1, MAKS_KELAS_TINGKAT + 1)
                  if n not in terpakai), None)
    if nomor is None:
        flash(f"Tingkat {tingkat} sudah mencapai batas "
              f"{MAKS_KELAS_TINGKAT} kelas.")
        return redirect(url_for("admin_kelas"))

    kode = f"{tingkat}.{nomor}"
    con.execute("INSERT INTO rombel (tingkat, nomor, kode) VALUES (?,?,?)",
                (tingkat, nomor, kode))
    con.commit()
    flash(f"Kelas {kode} ditambahkan.")
    return redirect(url_for("admin_kelas"))


@app.route("/admin/kelas/<int:rid>/hapus", methods=["POST"])
@login_required("admin")
def admin_kelas_hapus(rid):
    """Hapus kelas beserta plot dan jadwal terkait di semua periode."""
    con = get_db()
    k = con.execute("SELECT kode FROM rombel WHERE id=?", (rid,)).fetchone()
    if not k:
        flash("Kelas tidak ditemukan.")
        return redirect(url_for("admin_kelas"))
    kode = k["kode"]
    plot_n = con.execute("SELECT COUNT(*) FROM plot_jam WHERE rombel_id=?",
                         (rid,)).fetchone()[0]
    jadwal_n = con.execute("SELECT COUNT(*) FROM jadwal_ajar WHERE rombel_id=?",
                           (rid,)).fetchone()[0]
    guru_ids = {r[0] for r in con.execute(
        """SELECT guru_id FROM plot_jam WHERE rombel_id=?
           UNION
           SELECT guru_id FROM jadwal_ajar
            WHERE rombel_id=? AND guru_id IS NOT NULL""", (rid, rid))}
    pid = periode_id(con)

    con.execute("DELETE FROM jadwal_ajar WHERE rombel_id=?", (rid,))
    con.execute("DELETE FROM plot_jam WHERE rombel_id=?", (rid,))
    con.execute("DELETE FROM rombel WHERE id=?", (rid,))

    # Pratinjau yang mungkin masih memuat kelas ini tidak boleh dipakai.
    con.execute("DELETE FROM generate_rencana")

    # Snapshot undo: buang sel milik kelas yang sudah dihapus.
    for row in con.execute(
            "SELECT id, data FROM generate_riwayat").fetchall():
        data = json.loads(row["data"])
        baru = [c for c in data if c.get("rombel_id") != rid]
        if len(baru) == len(data):
            continue
        if baru:
            con.execute("UPDATE generate_riwayat SET data=? WHERE id=?",
                        (json.dumps(baru), row["id"]))
        else:
            con.execute("DELETE FROM generate_riwayat WHERE id=?",
                        (row["id"],))

    if pid:
        for gid in guru_ids:
            hitung_ulang_jam(con, gid, pid)
    con.commit()
    flash(f"Kelas {kode} dihapus beserta {plot_n} plot dan {jadwal_n} sel "
          "jadwal terkait.")
    return redirect(url_for("admin_kelas"))


# ------------------------------------- admin: jadwal (grid & kegiatan) --
def _data_jadwal(con, pid):
    """Data untuk Master Grid Langkah 6."""
    kelas = [dict(r) for r in con.execute(
        """SELECT id, kode, tingkat, nomor FROM rombel
            ORDER BY CASE tingkat WHEN 'X' THEN 0 WHEN 'XI' THEN 1
                                 ELSE 2 END, nomor""")]
    waktu = [dict(r) for r in con.execute(
        "SELECT jam_ke, jam_mulai, jam_selesai FROM waktu_pelajaran "
        "ORDER BY jam_ke")]
    cells = [dict(r) for r in con.execute(
        """SELECT j.rombel_id AS rid, j.hari, j.jam_ke AS jam,
                  j.guru_id AS gid, j.mapel_id AS mid,
                  COALESCE(g.kode, j.kode_guru, '') AS kode,
                  COALESCE(m.nama, '') AS mapel,
                  COALESCE(j.jam_mulai, w.jam_mulai) AS mulai,
                  COALESCE(j.jam_selesai, w.jam_selesai) AS selesai
             FROM jadwal_ajar j
             LEFT JOIN guru g ON g.id=j.guru_id
             LEFT JOIN mapel m ON m.id=j.mapel_id
             LEFT JOIN waktu_pelajaran w ON w.jam_ke=j.jam_ke
            WHERE j.periode_id=?
            ORDER BY j.hari, j.jam_ke, j.rombel_id""", (pid,))]
    plot = [dict(r) for r in con.execute(
        """SELECT p.rombel_id AS rid, p.guru_id AS gid, p.mapel_id AS mid,
                  p.jam, g.kode, m.nama AS mapel
             FROM plot_jam p
             JOIN guru g ON g.id=p.guru_id
             JOIN mapel m ON m.id=p.mapel_id
            WHERE p.periode_id=? AND NOT EXISTS (
                  SELECT 1 FROM tugas_tambahan t
                   WHERE t.periode_id=p.periode_id AND t.guru_id=p.guru_id
                     AND LOWER(TRIM(t.kategori))='kepala sekolah')
            ORDER BY g.kode, m.nama""", (pid,))]
    guru = [dict(r) for r in con.execute(
        """SELECT g.id, g.kode, g.nama,
                  EXISTS (SELECT 1 FROM tugas_tambahan t
                           WHERE t.periode_id=? AND t.guru_id=g.id
                             AND LOWER(TRIM(t.kategori))='kepala sekolah') AS kepsek
             FROM guru g WHERE g.status='aktif' ORDER BY g.kode""", (pid,))]
    gm = {}
    for r in con.execute("SELECT guru_id, mapel_id FROM guru_mapel"):
        gm.setdefault(r["guru_id"], []).append(r["mapel_id"])
    for g in guru:
        g["mapel"] = gm.get(g["id"], [])
    meta = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    jam1_cells = sum(1 for c in cells if c["hari"] == "Senin" and c["jam"] == 1)
    jam1_aktif = jam1_cells > 0 or meta.get("generate_jam1_senin", "1") != "0"
    st = con.execute(
        """SELECT (SELECT COUNT(*) FROM plot_jam WHERE periode_id=?) plot_n,
                  (SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=?)
                  jadwal_n""", (pid, pid)).fetchone()
    guru_awal = con.execute(
        "SELECT id FROM guru WHERE status='aktif' ORDER BY kode LIMIT 1"
    ).fetchone()
    return {
        "kelas": kelas,
        "waktu": waktu,
        "hari": HARI,
        "slot_maks": SLOT_MAKS,
        "cells": cells,
        "plot": plot,
        "guru": guru,
        "jam1_aktif": jam1_aktif,
        "jam1_meta": meta.get("generate_jam1_senin", "1") == "1",
        "plot_n": st["plot_n"],
        "jadwal_n": st["jadwal_n"],
        "kelas_awal": kelas[0]["kode"] if kelas else "",
        "guru_awal": guru_awal["id"] if guru_awal else 0,
        "ada_riwayat": con.execute(
            "SELECT 1 FROM generate_riwayat WHERE periode_id=? LIMIT 1",
            (pid,)).fetchone() is not None,
    }


@app.route("/admin/jadwal")
@login_required("admin")
def admin_jadwal():
    con = get_db()
    pid = periode_id(con)
    data = _data_jadwal(con, pid)
    return render_template("admin_jadwal.html", data=data,
                           hari=HARI, ada_riwayat=data["ada_riwayat"],
                           plot_n=data["plot_n"], jadwal_n=data["jadwal_n"],
                           kelas_awal=data["kelas_awal"],
                           guru_awal=data["guru_awal"])


@app.route("/admin/api/cell", methods=["POST"])
@login_required("admin")
def admin_api_cell():
    """Simpan/perbarui satu sel dari Master Grid (JSON)."""
    con = get_db()
    pid = periode_id(con)
    data = request.get_json(silent=True) or request.form
    hari = data.get("hari", "")
    try:
        jam = int(data.get("jam_ke") or 0)
        rid = int(data.get("rombel_id") or 0)
    except (TypeError, ValueError):
        return jsonify(ok=False, pesan="Data sel tidak valid."), 400
    if hari not in HARI:
        return jsonify(ok=False, pesan="Hari tidak valid."), 400
    if jam < 1 or jam > SLOT_MAKS[hari]:
        return jsonify(ok=False, pesan="Jam di luar rentang hari ini."), 400
    sampai = jam
    if data.get("sampai_jam") not in (None, ""):
        try:
            sampai = int(data.get("sampai_jam"))
        except (TypeError, ValueError):
            return jsonify(ok=False, pesan="Rentang jam tidak valid."), 400
        if sampai < jam or sampai > SLOT_MAKS[hari]:
            return jsonify(ok=False, pesan="Rentang jam tidak valid."), 400
    paksa = str(data.get("paksa") or "").lower() in ("1", "true")
    if not con.execute("SELECT 1 FROM rombel WHERE id=?", (rid,)).fetchone():
        return jsonify(ok=False, pesan="Kelas tidak ditemukan."), 404

    def angka(nilai):
        try:
            n = int(nilai)
            return n if n > 0 else None
        except (TypeError, ValueError):
            return None

    gid = angka(data.get("guru_id"))
    mid = angka(data.get("mapel_id"))
    if (gid is None) != (mid is None):
        return jsonify(ok=False, pesan="Guru dan mapel harus diisi bersama."), 400
    if gid:
        if gid in _guru_ids_kategori(con, pid, KATEGORI_KEPSEK):
            return jsonify(ok=False,
                           pesan="Kepala Sekolah tidak mendapat tugas "
                                 "mengajar."), 409

    if gid and mid:
        if hari == "Senin" and jam == 1:
            m = con.execute("SELECT nilai FROM meta WHERE "
                            "kunci='generate_jam1_senin'").fetchone()
            ada = con.execute(
                "SELECT 1 FROM jadwal_ajar WHERE periode_id=? AND hari='Senin' "
                "AND jam_ke=1 LIMIT 1", (pid,)).fetchone()
            if (not m or m["nilai"] != "1") and not ada:
                return jsonify(ok=False,
                               pesan="Senin jam 1 dipakai untuk upacara."), 409
        plot = None
        if not paksa:
            plot = con.execute(
                """SELECT jam FROM plot_jam WHERE periode_id=? AND guru_id=?
                      AND mapel_id=? AND rombel_id=?""",
                (pid, gid, mid, rid)).fetchone()
            if not plot:
                return jsonify(ok=False, pesan="Plot guru + mapel + kelas "
                                               "tidak ditemukan."), 400
        bentrok = con.execute(
            """SELECT r.kode FROM jadwal_ajar j
                 JOIN rombel r ON r.id=j.rombel_id
                WHERE j.periode_id=? AND j.hari=? AND j.jam_ke=?
                  AND j.guru_id=? AND j.rombel_id<>?""",
            (pid, hari, jam, gid, rid)).fetchone()
        if bentrok:
            return jsonify(ok=False,
                           pesan=f"Guru bentrok dengan {bentrok['kode']}."), 409
        if not paksa:
            terpakai = con.execute(
                """SELECT COUNT(*) FROM jadwal_ajar
                    WHERE periode_id=? AND guru_id=? AND mapel_id=? AND rombel_id=?
                      AND NOT (hari=? AND jam_ke=?)""",
                (pid, gid, mid, rid, hari, jam)).fetchone()[0]
            if terpakai >= plot["jam"]:
                return jsonify(ok=False,
                               pesan="Kuota plot sudah habis."), 409

    con.execute("DELETE FROM jadwal_ajar WHERE periode_id=? AND hari=? "
                "AND jam_ke BETWEEN ? AND ? AND rombel_id=?",
                (pid, hari, jam, sampai, rid))
    cell = None
    if gid and mid:
        w = con.execute("SELECT jam_mulai, jam_selesai FROM waktu_pelajaran "
                        "WHERE jam_ke=?", (jam,)).fetchone()
        g = con.execute("SELECT kode FROM guru WHERE id=?", (gid,)).fetchone()
        mp = con.execute("SELECT nama FROM mapel WHERE id=?",
                         (mid,)).fetchone()
        con.execute(
            """INSERT INTO jadwal_ajar
                   (periode_id, hari, urutan_hari, jam_ke, rombel_id,
                    guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (pid, hari, HARI.index(hari) + 1, jam, rid, gid,
             g["kode"] if g else "", mid,
             w["jam_mulai"] if w else None,
             w["jam_selesai"] if w else None))
        cell = {"rid": rid, "hari": hari, "jam": jam, "gid": gid, "mid": mid,
                "kode": g["kode"] if g else "", "mapel": mp["nama"] if mp else "",
                "mulai": w["jam_mulai"] if w else "",
                "selesai": w["jam_selesai"] if w else ""}
    con.commit()
    if cell is None:
        pesan = (f"Jam {jam}–{sampai} dikosongkan." if sampai > jam
                 else "Sel dikosongkan.")
    else:
        pesan = "Sel disimpan."
    return jsonify(ok=True, cell=cell, pesan=pesan)



@app.route("/admin/jadwal/guru")
@login_required("admin")
def admin_jadwal_guru_default():
    con = get_db()
    g = con.execute("SELECT id FROM guru WHERE status='aktif' "
                    "ORDER BY kode LIMIT 1").fetchone()
    if not g:
        flash("Belum ada guru aktif.")
        return redirect(url_for("admin_jadwal"))
    return redirect(url_for("admin_jadwal_guru", gid=g["id"]))


@app.route("/admin/jadwal/guru/<int:gid>")
@login_required("admin")
def admin_jadwal_guru(gid):
    con = get_db()
    pid = periode_id(con)
    gurus = [dict(r) for r in con.execute(
        "SELECT id, kode, nama FROM guru ORDER BY kode")]
    guru = con.execute("SELECT * FROM guru WHERE id=?", (gid,)).fetchone()
    if not guru:
        flash("Guru tidak ditemukan.")
        return redirect(url_for("admin_jadwal"))
    guru = dict(guru)
    rows = [dict(r) for r in con.execute(
        """SELECT j.hari, j.jam_ke, r.kode AS rombel, m.nama AS mapel
             FROM jadwal_ajar j
             JOIN rombel r ON r.id=j.rombel_id
             JOIN mapel m ON m.id=j.mapel_id
            WHERE j.periode_id=? AND j.guru_id=?
            ORDER BY j.jam_ke, j.urutan_hari""", (pid, gid))]
    grid = {(r["hari"], r["jam_ke"]): r for r in rows}
    plot = [dict(r) for r in con.execute(
        """SELECT p.mapel_id, p.rombel_id, p.jam, r.kode AS rombel,
                  m.nama AS mapel,
                  (SELECT COUNT(*) FROM jadwal_ajar j
                    WHERE j.periode_id=p.periode_id
                      AND j.guru_id=p.guru_id
                      AND j.mapel_id=p.mapel_id
                      AND j.rombel_id=p.rombel_id) AS terjadwal
             FROM plot_jam p
             JOIN rombel r ON r.id=p.rombel_id
             JOIN mapel m ON m.id=p.mapel_id
            WHERE p.periode_id=? AND p.guru_id=?
            ORDER BY r.tingkat, r.nomor, m.nama""", (pid, gid))]
    kelas_awal = con.execute(
        "SELECT kode FROM rombel ORDER BY CASE tingkat WHEN 'X' THEN 0 "
        "WHEN 'XI' THEN 1 ELSE 2 END, nomor LIMIT 1").fetchone()
    ada_riwayat = con.execute(
        "SELECT 1 FROM generate_riwayat WHERE periode_id=? LIMIT 1",
        (pid,)).fetchone() is not None
    return render_template(
        "admin_jadwal_guru.html", guru=guru, gurus=gurus, grid=grid,
        plot=plot, hari=HARI, waktu=[dict(r) for r in con.execute(
            "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")],
        slot_maks=SLOT_MAKS,
        plot_total=sum(p["jam"] for p in plot),
        plot_terjadwal=sum(p["terjadwal"] for p in plot),
        terisi=len(rows),
        kelas_awal=kelas_awal["kode"] if kelas_awal else "",
        guru_awal=gid, ada_riwayat=ada_riwayat)


def _aturan_hari(con):
    """{mapel_id: hari prioritas atau None}."""
    return {r["mapel_id"]: (r["hari"] or None)
            for r in con.execute("SELECT mapel_id, hari FROM mapel_hari")}


def _aturan_mgmp(con):
    """{mapel_id: {"hari": ..., "jam_maks": n}}.

    BK tidak terkena MGMP: guru BK bukan guru mapel akademik.
    """
    return {r["mapel_id"]: {"hari": r["hari"],
                            "jam_maks": int(r["jam_maks"] or 4)}
            for r in con.execute(
                """SELECT g.mapel_id, g.hari, g.jam_maks
                     FROM mgmp g JOIN mapel m ON m.id=g.mapel_id
                    WHERE m.nama NOT LIKE 'BK%'""")}


def _mgmp_guru(con, pid):
    """{guru_id: {hari: jam_maks}} dari mapel yang diampu pada periode.

    Dipakai untuk mengecualikan guru dari piket pada hari MGMP setelah
    batas ``jam_maks`` (sama seperti aturan mengajar).
    """
    aturan = _aturan_mgmp(con)
    if not aturan:
        return {}
    hasil = {}
    rows = con.execute(
        """SELECT DISTINCT guru_id, mapel_id FROM plot_jam
            WHERE periode_id=?""", (pid,)).fetchall()
    for r in rows:
        at = aturan.get(r["mapel_id"])
        if not at or at["hari"] not in HARI:
            continue
        gid = r["guru_id"]
        hari = at["hari"]
        jam = at["jam_maks"]
        per_hari = hasil.setdefault(gid, {})
        # Bila guru mengampu beberapa mapel dengan MGMP di hari yang sama,
        # pakai batas paling ketat (paling awal).
        if hari not in per_hari or jam < per_hari[hari]:
            per_hari[hari] = jam
    return hasil


def _mgmp_maks_hari(mgmp_guru, gid, hari):
    return mgmp_guru.get(gid, {}).get(hari)


def _terkena_mgmp(mgmp_guru, gid, hari, jam_ke):
    """True bila slot hari+jam berada setelah batas MGMP guru."""
    maks = _mgmp_maks_hari(mgmp_guru, gid, hari)
    return maks is not None and jam_ke > maks


def _mapel_pjok(con):
    """ID mapel PJOK (Pendidikan Jasmani, Olahraga dan Kesehatan)."""
    return {r["id"] for r in con.execute(
        """SELECT id, nama FROM mapel
            WHERE nama LIKE 'Pendidikan Jasmani%'
               OR nama LIKE '%Olahraga%'""")}


def _jendela_pjok():
    """Jam yang boleh dipakai PJOK: 1–6 lalu 8–10 (jam 7 dilewati)."""
    return [(1, 6), (8, 10)]


def _pola_generate(con):
    """Pola pecahan blok 3/4/5 JP dari pengaturan (default sesuai kebijakan)."""
    meta = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta WHERE kunci LIKE 'generate_pola_%'")}
    pola = dict(penjadwal.POLA_BAWAAN)
    pilihan = {
        3: ("2+1", "3"),
        4: ("2+2", "4"),
        5: ("2+3", "3+2", "5"),
    }
    for jam, opsi in pilihan.items():
        nilai = meta.get(f"generate_pola_{jam}", opsi[0])
        if nilai not in opsi:
            nilai = opsi[0]
        pola[jam] = tuple(int(x) for x in nilai.split("+"))
    return pola


TINGKAT = ("X", "XI", "XII")


def _bk_tingkat(con):
    """Jenjang yang plot BK-nya ikut dijadwalkan.

    Bawaan: XI dan XII saja. Kelas X sudah 48 JP tanpa BK, sehingga BK di X
    akan membuat beban 49 JP dan tidak muat.
    """
    row = con.execute("SELECT nilai FROM meta WHERE "
                      "kunci='generate_bk_tingkat'").fetchone()
    if row is None:
        return {"XI", "XII"}
    nilai = (row["nilai"] or "").split(",")
    return {t for t in TINGKAT if t in [x.strip() for x in nilai]}


def _nama_bk(nama):
    n = (nama or "").strip().upper()
    return n == "BK" or n.startswith("BK ") or n.startswith("BIMBINGAN")


def _nama_agama(nama):
    return (nama or "").startswith("Pendidikan Agama")


def _nama_islam(nama):
    return "islam" in (nama or "").lower()


KATEGORI_KEPSEK = ("kepala sekolah",)
KATEGORI_MANAJEMEN = ("wakil kepala sekolah", "tim manajemen")
KATEGORI_PIKET_DILARANG = KATEGORI_KEPSEK + KATEGORI_MANAJEMEN
# Panitia tes: hanya kepala sekolah dan tim manajemen BIDANG KURIKULUM
# yang dikecualikan dari pengawasan (pool Reguler) — bidang lain
# (kesiswaan/sarpras/humas seperti F3, G1, R1) tetap ikut mengawas.
KATEGORI_PENGAWASAN_DILARANG = KATEGORI_KEPSEK + (
    "tim manajemen bidang kurikulum",
)
# Panitia inti TES saat ini: dikecualikan flat di semua mode pool.
PENGAWASAN_KECUALI_KODE = ("E1", "R3", "R5", "D1", "C4", "I1")


def _pengawasan_kecuali_kode():
    return {k.strip().upper() for k in PENGAWASAN_KECUALI_KODE if k}


def _guru_ids_kategori(con, pid, kategori):
    """Guru yang punya tugas tambahan tertentu pada periode aktif.

    Kategori dicocokkan persis atau berawalan (mis. ``tim manajemen`` juga
    mencakup ``Tim Manajemen Bidang Kurikulum/Kesiswaan/Sarpras/Humas``).
    """
    if not pid:
        return set()
    kat = [str(k).lower().strip() for k in kategori if str(k).strip()]
    if not kat:
        return set()
    syarat = []
    params = [pid]
    for k in kat:
        syarat.append(
            "(LOWER(TRIM(kategori)) = ? OR LOWER(TRIM(kategori)) LIKE ?)")
        params.extend([k, f"{k} %"])
    return {r[0] for r in con.execute(
        f"""SELECT DISTINCT guru_id FROM tugas_tambahan
             WHERE periode_id=? AND ({' OR '.join(syarat)})""",
        tuple(params))}


def _kondisi_piket_dilarang(alias=""):
    """Kondisi SQL guru yang tidak boleh mendapat piket.

    Mencakup Kepala Sekolah, Wakil Kepala Sekolah, dan semua Tim Manajemen
    (``Tim Manajemen Bidang ...``).
    """
    kol = f"{alias}.kategori" if alias else "kategori"
    return (
        f"(LOWER(TRIM({kol})) IN ('kepala sekolah','wakil kepala sekolah') "
        f"OR LOWER(TRIM({kol})) LIKE 'tim manajemen%')"
    )


def _pelajaran_efektif(con, pid, bk_tingkat=None):
    """Plot yang benar-benar dijadwalkan.

    - BK hanya masuk grid pada jenjang yang dipilih (bawaan XI & XII) dan
      ditandai ``bk`` agar disisipkan setelah jadwal utama terbentuk.
    - Bila satu kelas punya beberapa agama, hanya plot Islam yang dipakai;
      agama lain mengikuti jadwal Islam sehingga plotnya diabaikan.
    - Bila kelas tidak punya plot Islam, satu plot agama terbesar dipakai.
    """
    if bk_tingkat is None:
        bk_tingkat = _bk_tingkat(con)
    kepsek_ids = _guru_ids_kategori(con, pid, KATEGORI_KEPSEK)
    rows = [dict(r) for r in con.execute(
        """SELECT p.rombel_id, r.kode AS kelas_kode, r.tingkat,
                  p.guru_id, g.kode AS guru,
                  p.mapel_id, m.nama AS mapel, p.jam
             FROM plot_jam p
             JOIN rombel r ON r.id=p.rombel_id
             JOIN guru g ON g.id=p.guru_id
             JOIN mapel m ON m.id=p.mapel_id
            WHERE p.periode_id=?
            ORDER BY r.tingkat, r.nomor, m.nama""", (pid,))]

    lain, agama, info = [], {}, {"bk": 0, "bk_dijadwalkan": 0,
                                 "kepsek": 0, "kepsek_guru": [],
                                 "agama_diabaikan": 0,
                                 "agama_guru_diabaikan": [],
                                 "agama_tanpa_islam": 0}
    for r in rows:
        item = {
            "kelas_id": r["rombel_id"], "kelas_kode": r["kelas_kode"],
            "tingkat": r["tingkat"],
            "guru_id": r["guru_id"], "guru": r["guru"],
            "mapel_id": r["mapel_id"], "mapel": r["mapel"],
            "jam": r["jam"],
        }
        if _nama_bk(r["mapel"]):
            if r["tingkat"] in bk_tingkat:
                item["bk"] = True
                lain.append(item)
            else:
                info["bk"] += 1
        elif _nama_agama(r["mapel"]):
            agama.setdefault(r["rombel_id"], []).append(item)
        else:
            lain.append(item)

    pilih = []
    for rid, daftar in agama.items():
        islam = [r for r in daftar if _nama_islam(r["mapel"])]
        if islam:
            pilih.extend(islam)
            for r in daftar:
                if r not in islam:
                    info["agama_diabaikan"] += 1
                    info["agama_guru_diabaikan"].append(r["guru"])
        else:
            terbaik = sorted(
                daftar,
                key=lambda r: (r["guru_id"] in kepsek_ids, -r["jam"],
                               r["mapel"]))[0]
            pilih.append(terbaik)
            info["agama_tanpa_islam"] += 1
            for r in daftar:
                if r is not terbaik:
                    info["agama_diabaikan"] += 1
                    info["agama_guru_diabaikan"].append(r["guru"])

    terpilih = lain + pilih
    kepsek = [p for p in terpilih if p["guru_id"] in kepsek_ids]
    info["kepsek"] = len(kepsek)
    info["kepsek_guru"] = sorted({p["guru"] for p in kepsek})
    terpilih = [p for p in terpilih if p["guru_id"] not in kepsek_ids]
    info["bk_dijadwalkan"] = sum(1 for p in terpilih if p.get("bk"))

    info["agama_guru_diabaikan"] = sorted(set(info["agama_guru_diabaikan"]))
    info["bk_tingkat"] = [t for t in TINGKAT if t in bk_tingkat]
    return terpilih, info


def _ringkas_kelas(pelajaran, cells, jam1_senin):
    """Ringkasan per kelas: kebutuhan, terisi, sisa slot."""
    kapasitas = sum(SLOT_MAKS.values()) - (0 if jam1_senin else 1)
    butuh, isi, kode = {}, {}, {}
    for p in pelajaran:
        kid = p["kelas_id"]
        butuh[kid] = butuh.get(kid, 0) + p["jam"]
        kode[kid] = p["kelas_kode"]
    for c in cells:
        isi[c["kelas_id"]] = isi.get(c["kelas_id"], 0) + 1
    hasil = []
    for kid, jp in butuh.items():
        hasil.append({
            "kelas_id": kid,
            "kelas": kode.get(kid, ""),
            "butuh": jp,
            "terisi": isi.get(kid, 0),
            "sisa_slot": kapasitas - isi.get(kid, 0),
        })
    return sorted(hasil, key=lambda x: x["kelas"])


def _cocokkan_target(cells, target):
    """Cocokkan sel referensi ke target; izinkan relabel mapel bila gurunya sama."""
    ref = {}
    for c in cells:
        if not c["gid"] or not c["mid"]:
            return None
        key = (c["kelas_id"], c["gid"], c["mid"])
        ref[key] = ref.get(key, 0) + 1
    ref_rg = {}
    target_rg = {}
    for (rid, gid, mid), n in ref.items():
        ref_rg[(rid, gid)] = ref_rg.get((rid, gid), 0) + n
    for (rid, gid, mid), n in target.items():
        target_rg[(rid, gid)] = target_rg.get((rid, gid), 0) + n
    if ref_rg != target_rg:
        return None
    hasil = [dict(c) for c in cells]
    for rg in target_rg:
        rid, gid = rg
        tm = {mid: n for (r, g, mid), n in target.items()
              if (r, g) == rg}
        rm = {mid: n for (r, g, mid), n in ref.items() if (r, g) == rg}
        if rm == tm:
            continue
        sub = [c for c in hasil
               if (c["kelas_id"], c["gid"]) == rg]
        blok = penjadwal._blok_dari_cells(sub)
        blok.sort(key=lambda b: -b["size"])
        sisa = dict(tm)
        pilihan = []

        def susun(i):
            if i == len(blok):
                return all(v == 0 for v in sisa.values())
            b = blok[i]
            for mid in list(sisa):
                if sisa[mid] >= b["size"]:
                    sisa[mid] -= b["size"]
                    pilihan.append((b, mid))
                    if susun(i + 1):
                        return True
                    pilihan.pop()
                    sisa[mid] += b["size"]
            return False

        if not susun(0):
            return None
        for b, mid in pilihan:
            for c in b["cells"]:
                c["mid"] = mid
    hitung = {}
    for c in hasil:
        key = (c["kelas_id"], c["gid"], c["mid"])
        hitung[key] = hitung.get(key, 0) + 1
    if hitung != target:
        return None
    if len({(c["kelas_id"], c["hari"], c["jam"]) for c in hasil}) != len(hasil):
        return None
    if len({(c["gid"], c["hari"], c["jam"]) for c in hasil}) != len(hasil):
        return None
    return hasil


def _referensi_penuh(con, pid, pelajaran_all):
    """Cari jadwal penuh periode lain dengan plot efektif yang identik."""
    target = {}
    for p in pelajaran_all:
        key = (p["kelas_id"], p["guru_id"], p["mapel_id"])
        target[key] = target.get(key, 0) + p["jam"]
    total = sum(target.values())
    if not total:
        return None
    for per in con.execute(
            "SELECT id, tahun_ajaran, semester FROM periode WHERE id<>? "
            "ORDER BY id DESC", (pid,)):
        cells = [dict(r) for r in con.execute(
            """SELECT rombel_id AS kelas_id, hari, jam_ke AS jam,
                      guru_id AS gid, mapel_id AS mid
                 FROM jadwal_ajar WHERE periode_id=?""", (per["id"],))]
        if len(cells) != total:
            continue
        hasil = _cocokkan_target(cells, target)
        if hasil is not None:
            return {"cells": hasil, "periode": dict(per), "total": total}
    return None



def _stat_cells(cells, pelajaran, prior, bk_ids):
    """Statistik blok untuk jadwal referensi."""
    blok = penjadwal._blok_dari_cells(cells)
    per_lesson = {}
    for b in blok:
        per_lesson.setdefault(
            (b["kelas_id"], b["gid"], b["mid"]), []).append(b)
    prioritas = 0
    longgar = 0
    for (rid, gid, mid), daftar in per_lesson.items():
        hari = {b["hari"] for b in daftar}
        p = prior.get(mid)
        if p and p not in hari:
            prioritas += 1
        per_hari = {}
        for b in daftar:
            per_hari[b["hari"]] = per_hari.get(b["hari"], 0) + 1
        longgar += sum(max(0, n - 1) for n in per_hari.values())
    bk_total = sum(1 for p in pelajaran if p.get("bk"))
    bk_placed = sum(1 for (rid, gid, mid) in per_lesson if mid in bk_ids)
    return {
        "blok": len(blok), "terpasang": len(blok),
        "prioritas": prioritas, "longgar": longgar, "dipecah": 0,
        "percobaan": 0, "bk": bk_total, "bk_terpasang": bk_placed,
    }


def _konflik_cells(cells):
    guru, kelas = set(), set()
    for c in cells:
        kg = (c["gid"], c["hari"], c["jam"])
        kk = (c["kelas_id"], c["hari"], c["jam"])
        if kg in guru or kk in kelas:
            return True
        guru.add(kg)
        kelas.add(kk)
    return False


def _opsi_blok(rid, gid, mid, size, occ_kelas, occ_guru, mgmp, jendela):
    hasil = []
    for hari in HARI:
        for start in range(1, SLOT_MAKS[hari] - size + 2):
            if any((rid, hari, start + k) in occ_kelas
                   for k in range(size)):
                continue
            if any((gid, hari, start + k) in occ_guru
                   for k in range(size)):
                continue
            if not all(penjadwal._boleh_slot(
                    gid, mid, hari, start + k, mgmp, SLOT_MAKS, jendela,
                    start, size) for k in range(size)):
                continue
            hasil.append((hari, start))
    return hasil


def _rekomendasi(con, cells, pelanggaran, unscheduled, mgmp, jendela,
                 prior):
    """Saran celah untuk blok yang melanggar atau belum tertempatkan."""
    kelas = {r["id"]: r["kode"] for r in con.execute(
        "SELECT id, kode FROM rombel")}
    guru = {r["id"]: r["kode"] for r in con.execute(
        "SELECT id, kode FROM guru")}
    mapel = {r["id"]: r["nama"] for r in con.execute(
        "SELECT id, nama FROM mapel")}
    occ_kelas = {(c["kelas_id"], c["hari"], c.get("jam", c.get("jam_ke")))
                 for c in cells}
    occ_guru = {(c.get("gid", c.get("guru_id")), c["hari"],
                 c.get("jam", c.get("jam_ke"))) for c in cells}
    hasil = []
    for b in pelanggaran:
        rid = b["kelas_id"]
        size = b["size"]
        opsi = _opsi_blok(rid, b["gid"], b["mid"], size, occ_kelas,
                          occ_guru, mgmp, jendela)
        at = mgmp.get(b["mid"])
        alasan = []
        saran = ""
        if at:
            alasan.append(f"MGMP {mapel.get(b['mid'])} hari {at['hari']} "
                          f"maks jam {at['jam_maks']}")
        if b["mid"] in jendela:
            alasan.append("PJOK harus 3 JP utuh di jam 1–6 atau 8–10")
        if opsi:
            saran = ("Pindahkan ke " + ", ".join(
                f"{h} jam {j}" for h, j in opsi[:4]))
        elif at:
            butuh = max(at["jam_maks"],
                        b["start"] + b["size"] - 1)
            saran = (f"Kelas penuh. Naikkan MGMP "
                     f"{mapel.get(b['mid'])} menjadi maks jam {butuh}, "
                     "kosongkan MGMP mapel itu, atau tukar blok dengan "
                     "kelas lain.")
        else:
            saran = ("Kelas penuh; longgarkan aturan MGMP/PJOK atau tukar "
                     "blok lain.")
        hasil.append({
            "kelas": kelas.get(rid, str(rid)),
            "mapel": mapel.get(b["mid"], str(b["mid"])),
            "guru": guru.get(b["gid"], str(b["gid"])),
            "ukuran": size,
            "masalah": "; ".join(alasan) or "Di luar aturan",
            "opsi": [{"hari": h, "jam": j} for h, j in opsi[:6]],
            "saran": saran,
        })
    for u in unscheduled:
        rid = u.get("kelas_id")
        size = u.get("size", 1)
        gid = u.get("gid") or u.get("guru_id")
        mid = u.get("mid") or u.get("mapel_id")
        opsi = _opsi_blok(rid, gid, mid, size, occ_kelas, occ_guru, mgmp,
                          jendela)
        hasil.append({
            "kelas": u.get("kelas") or kelas.get(rid, ""),
            "mapel": u.get("mapel") or mapel.get(mid, ""),
            "guru": u.get("guru") or guru.get(gid, ""),
            "ukuran": size,
            "masalah": "Belum tertempatkan",
            "opsi": [{"hari": h, "jam": j} for h, j in opsi[:6]],
            "saran": ("Tempatkan di " + ", ".join(
                f"{h} jam {j}" for h, j in opsi[:4])
                if opsi else
                "Tidak ada slot bebas; longgarkan MGMP/prioritas atau "
                "tukar blok."),
        })
    return hasil



def _pengaturan_pengawasan_bawaan():
    return {
        "ruang": ["R1", "R2", "R3", "R4"],
        "hari": [],
        "mode": "pasangan",
        "pool": "reguler",
        "catatan_ai": "",
        "aturan_ai": [],
        "slot_tutup": [],
        "metode": "merata",
        "seed": 1,
        "ganti": False,
    }


def _normalisasi_hari_pengawasan(h):
    """Satu entri hari: {tanggal, sesi: [{nama, mulai, selesai}, ...]}."""
    sesi = []
    for s in h.get("sesi") or []:
        if not isinstance(s, dict):
            continue
        nama = str(s.get("nama") or "").strip()
        sesi.append({"nama": nama or f"Sesi {len(sesi) + 1}",
                     "mulai": str(s.get("mulai") or ""),
                     "selesai": str(s.get("selesai") or "")})
    return {"tanggal": str(h.get("tanggal") or "").strip(), "sesi": sesi}


def _baca_pengaturan_pengawasan(con, pid):
    row = con.execute("SELECT * FROM pengawasan_setting WHERE periode_id=?",
                      (pid,)).fetchone()
    if not row:
        data = _pengaturan_pengawasan_bawaan()
        data["tersimpan"] = False
        return data
    data = _pengaturan_pengawasan_bawaan()
    try:
        ruang = json.loads(row["ruang"])
        if isinstance(ruang, list) and ruang:
            data["ruang"] = ruang
    except (TypeError, ValueError):
        pass
    try:
        raw_hari = json.loads(row["hari"])
    except (TypeError, ValueError):
        raw_hari = None
    if isinstance(raw_hari, list) and raw_hari and \
            all(isinstance(h, dict) for h in raw_hari):
        # Format baru: sesi disimpan per hari (jumlah & jam bisa berbeda).
        data["hari"] = [_normalisasi_hari_pengawasan(h) for h in raw_hari]
    elif isinstance(raw_hari, list) and raw_hari:
        # Format lama: daftar tanggal + satu daftar sesi untuk semua hari.
        sesi = []
        try:
            lama = json.loads(row["sesi"])
            if isinstance(lama, list):
                sesi = [s for s in lama if isinstance(s, dict)]
        except (TypeError, ValueError):
            pass
        if not sesi:
            sesi = [{"nama": "Sesi 1", "mulai": "07:30", "selesai": "09:30"},
                    {"nama": "Sesi 2", "mulai": "10:00", "selesai": "12:00"}]
        data["hari"] = [{"tanggal": str(t), "sesi": [dict(s) for s in sesi]}
                        for t in raw_hari if isinstance(t, str) and t]
    data["mode"] = row["mode"] if row["mode"] in ("single", "pasangan") \
        else "pasangan"
    data["pool"] = row["pool"] if row["pool"] in ("reguler", "semua") \
        else "reguler"
    keys = row.keys()
    data["catatan_ai"] = (row["catatan_ai"] if "catatan_ai" in keys else "") or ""
    try:
        raw_aturan = json.loads(row["aturan_ai"]) if "aturan_ai" in keys else []
    except (TypeError, ValueError):
        raw_aturan = []
    data["aturan_ai"] = pengawasan.normalisasi_aturan_ai(raw_aturan)
    try:
        raw_tutup = json.loads(row["slot_tutup"]) if "slot_tutup" in keys else []
    except (TypeError, ValueError):
        raw_tutup = []
    data["slot_tutup"] = pengawasan.normalisasi_slot_tutup(raw_tutup)
    metode = row["metode"] if "metode" in keys else "merata"
    data["metode"] = metode if metode in ("merata", "siklik") else "merata"
    try:
        seed = int(row["seed"]) if "seed" in keys else 1
    except (TypeError, ValueError):
        seed = 1
    data["seed"] = max(1, seed)
    data["ganti"] = bool(row["ganti"]) if "ganti" in keys else False
    data["tersimpan"] = True
    return data


def _label_hari(iso):
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
    except ValueError:
        return iso
    hari = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
    bulan = ("Januari", "Februari", "Maret", "April", "Mei", "Juni",
             "Juli", "Agustus", "September", "Oktober", "November",
             "Desember")
    return f"{hari[d.weekday()]}, {d.day} {bulan[d.month - 1]} {d.year}"


def _menit_jam(jam):
    return int(jam.split(":")[0]) * 60 + int(jam.split(":")[1])


def _parse_jam_pengawasan(teks, keterangan):
    jam = str(teks or "").strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}", jam):
        raise ValueError(f"Jam '{jam or '-'}' tidak valid untuk {keterangan}. "
                         "Gunakan format HH:MM.")
    return f"{int(jam.split(':')[0]):02d}:{jam.split(':')[1]}"


def _parse_tanggal_iso(teks):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(teks, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def _parse_pengaturan_pengawasan(form):
    ruang = []
    for x in re.split(r"[,\n;]+", form.get("ruang", "")):
        x = x.strip()
        if x and x not in ruang:
            ruang.append(x)
    if not ruang:
        raise ValueError("Ruang tersedia harus diisi minimal satu.")
    ruang = ruang[:50]

    mentah = (form.get("hari_json") or "").strip()
    if not mentah:
        raise ValueError("Hari pelaksanaan harus diisi minimal satu.")
    try:
        daftar_hari = json.loads(mentah)
    except ValueError:
        raise ValueError("Data hari & sesi tidak valid.")
    if not isinstance(daftar_hari, list):
        raise ValueError("Data hari & sesi tidak valid.")

    hari = []
    for entri in daftar_hari:
        if not isinstance(entri, dict):
            raise ValueError("Data hari pelaksanaan tidak valid.")
        tanggal = str(entri.get("tanggal") or "").strip()
        iso = _parse_tanggal_iso(tanggal)
        if not iso:
            raise ValueError(
                f"Tanggal '{tanggal or '-'}' tidak valid. Gunakan YYYY-MM-DD.")
        if any(h["tanggal"] == iso for h in hari):
            raise ValueError(f"Tanggal {iso} muncul lebih dari sekali.")
        sesi = []
        for it in (entri.get("sesi") or [])[:10]:
            if not isinstance(it, dict):
                raise ValueError(f"Sesi pada {iso} tidak valid.")
            nama = str(it.get("nama") or "").strip() or f"Sesi {len(sesi) + 1}"
            mulai = _parse_jam_pengawasan(it.get("mulai"),
                                          f"jam mulai '{nama}' ({iso})")
            selesai = _parse_jam_pengawasan(it.get("selesai"),
                                            f"jam selesai '{nama}' ({iso})")
            if _menit_jam(mulai) >= _menit_jam(selesai):
                raise ValueError(f"Jam mulai sesi '{nama}' ({iso}) harus "
                                 "lebih awal dari jam selesai.")
            sesi.append({"nama": nama, "mulai": mulai, "selesai": selesai})
        if not sesi:
            raise ValueError(f"Tanggal {iso} harus punya minimal satu sesi.")
        hari.append({"tanggal": iso, "sesi": sesi})
    hari.sort(key=lambda h: h["tanggal"])

    mode = form.get("mode", "pasangan")
    if mode not in ("single", "pasangan"):
        mode = "pasangan"
    pool = form.get("pool", "reguler")
    if pool not in ("reguler", "semua"):
        pool = "reguler"
    metode = form.get("metode", "merata")
    if metode not in ("merata", "siklik"):
        metode = "merata"
    try:
        seed = max(1, int(form.get("seed") or 1))
    except ValueError:
        seed = 1
    ganti = form.get("ganti") == "1"
    return {
        "ruang": ruang, "hari": hari, "mode": mode, "pool": pool,
        "metode": metode, "seed": seed, "ganti": ganti,
    }


def _guru_pengawasan(con, pid, pool):
    """Guru aktif yang boleh bertugas pengawasan."""
    rows = [dict(r) for r in con.execute(
        """SELECT g.id, g.kode, g.nama,
                  (SELECT GROUP_CONCAT(t.kategori, ', ')
                     FROM tugas_tambahan t
                    WHERE t.guru_id=g.id AND t.periode_id=?) AS tugas
             FROM guru g WHERE g.status='aktif' ORDER BY g.kode""", (pid,))]
    if pool == "reguler":
        dilarang = _guru_ids_kategori(con, pid, KATEGORI_PENGAWASAN_DILARANG)
        rows = [r for r in rows if r["id"] not in dilarang]
    kecuali = _pengawasan_kecuali_kode()
    return [r for r in rows if str(r["kode"]).upper() not in kecuali]



@app.route("/admin/aturan", methods=["GET", "POST"])
@login_required("admin")
def admin_aturan():
    con = get_db()
    mapels = [dict(r) for r in con.execute(
        """SELECT m.id, m.nama,
                  COALESCE(h.hari, '') AS hari,
                  g.hari      AS mgmp_hari,
                  COALESCE(g.jam_maks, 4) AS jam_maks
             FROM mapel m
             LEFT JOIN mapel_hari h ON h.mapel_id=m.id
             LEFT JOIN mgmp g ON g.mapel_id=m.id
            ORDER BY m.nama""")]

    if request.method == "POST":
        for m in mapels:
            kunci_hari = f"hari_{m['id']}"
            if kunci_hari in request.form:
                hari = request.form.get(kunci_hari, "")
                if hari not in HARI:
                    hari = ""
                con.execute("UPDATE mapel_hari SET hari=? WHERE mapel_id=?",
                            (hari, m["id"]))
                if not con.execute(
                        "SELECT 1 FROM mapel_hari WHERE mapel_id=?",
                        (m["id"],)).fetchone():
                    con.execute("INSERT INTO mapel_hari (mapel_id, hari) "
                                "VALUES (?,?)", (m["id"], hari))

            kunci_mgmp = f"mgmp_{m['id']}"
            if kunci_mgmp not in request.form:
                continue
            mgmp_hari = request.form.get(kunci_mgmp, "")
            if mgmp_hari in HARI:
                try:
                    jam = int(request.form.get(f"jam_{m['id']}", 4))
                except (TypeError, ValueError):
                    jam = 4
                jam = max(1, min(max(SLOT_MAKS.values()), jam))
                con.execute("DELETE FROM mgmp WHERE mapel_id=?", (m["id"],))
                con.execute("INSERT INTO mgmp (mapel_id, hari, jam_maks) "
                            "VALUES (?,?,?)", (m["id"], mgmp_hari, jam))
            else:
                con.execute("DELETE FROM mgmp WHERE mapel_id=?", (m["id"],))
        con.commit()
        flash("Aturan hari dan MGMP disimpan.")
        return redirect(url_for("admin_aturan"))

    return render_template("admin_aturan.html", mapels=mapels, hari=HARI)


def _baca_pengaturan_ai(con):
    meta = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta WHERE kunci IN "
        "('ai_provider', 'ai_base_url', 'ai_model', 'ai_api_key')")}
    provider = (meta.get("ai_provider") or "9router").strip()
    if provider not in pengawasan.AI_PROVIDER_PRESETS:
        provider = "custom"
    return {
        "provider": provider,
        "base_url": (meta.get("ai_base_url")
                     or pengawasan.AI_URL_BAWAAN).strip(),
        "model": (meta.get("ai_model") or pengawasan.AI_MODEL_BAWAAN).strip(),
        "api_key": (meta.get("ai_api_key") or "").strip(),
    }


def _simpan_pengaturan_ai(con, provider, base_url, model, api_key):
    if provider not in pengawasan.AI_PROVIDER_PRESETS:
        provider = "custom"
    pasangan = (
        ("ai_provider", provider),
        ("ai_base_url", (base_url or pengawasan.AI_URL_BAWAAN).strip()),
        ("ai_model", (model or pengawasan.AI_MODEL_BAWAAN).strip()),
        ("ai_api_key", (api_key or "").strip()),
    )
    con.executemany(
        "INSERT INTO meta (kunci, nilai) VALUES (?, ?) "
        "ON CONFLICT(kunci) DO UPDATE SET nilai=excluded.nilai",
        pasangan)
    con.commit()


def _siapkan_cfg_ai(con, body):
    """Simpan & validasi konfigurasi provider AI dari payload JSON/form."""
    provider = str(body.get("provider") or "9router").strip()
    if provider not in pengawasan.AI_PROVIDER_PRESETS:
        provider = "custom"
    preset = pengawasan.AI_PROVIDER_PRESETS[provider]
    base_url = str(body.get("base_url") or preset["base_url"]
                   or pengawasan.AI_URL_BAWAAN).strip()
    model = str(body.get("model") or preset["model"]
                or pengawasan.AI_MODEL_BAWAAN).strip()
    api_key = str(body.get("api_key") or "").strip()
    _simpan_pengaturan_ai(con, provider, base_url, model, api_key)
    if preset["butuh_key"] and not api_key:
        raise ValueError(f"API Key wajib diisi untuk {preset['label']}.")
    return _baca_pengaturan_ai(con)


def _simpan_pengaturan_pengawasan(con, pid, data):
    con.execute(
        """INSERT INTO pengawasan_setting
               (periode_id, ruang, sesi, hari, mode, pool,
                metode, seed, ganti, diperbarui)
           VALUES (?,?,?,?,?,?,?,?,?,datetime('now','localtime'))
           ON CONFLICT(periode_id) DO UPDATE SET
               ruang=excluded.ruang, sesi=excluded.sesi,
               hari=excluded.hari, mode=excluded.mode,
               pool=excluded.pool, metode=excluded.metode,
               seed=excluded.seed, ganti=excluded.ganti,
               diperbarui=excluded.diperbarui""",
        (pid, json.dumps(data["ruang"]), "[]", json.dumps(data["hari"]),
         data["mode"], data["pool"], data.get("metode", "merata"),
         int(data.get("seed") or 1), 1 if data.get("ganti") else 0))
    if "catatan_ai" in data or "aturan_ai" in data or "slot_tutup" in data:
        con.execute(
            """UPDATE pengawasan_setting
                  SET catatan_ai=COALESCE(?, catatan_ai),
                      aturan_ai=COALESCE(?, aturan_ai),
                      slot_tutup=COALESCE(?, slot_tutup),
                      diperbarui=datetime('now','localtime')
                WHERE periode_id=?""",
            (data.get("catatan_ai"),
             json.dumps(data["aturan_ai"]) if "aturan_ai" in data else None,
             json.dumps(data["slot_tutup"]) if "slot_tutup" in data else None,
             pid))
    jumlah_sesi = {h["tanggal"]: len(h["sesi"]) for h in data["hari"]}
    valid_ruang = set(data["ruang"])
    for r in con.execute(
            "SELECT id, hari, ruang, sesi FROM pengawasan WHERE periode_id=?",
            (pid,)).fetchall():
        if r["hari"] not in jumlah_sesi or r["ruang"] not in valid_ruang \
                or int(r["sesi"]) > jumlah_sesi[r["hari"]]:
            con.execute("DELETE FROM pengawasan WHERE id=?", (r["id"],))
    if data["mode"] == "single":
        con.execute("DELETE FROM pengawasan WHERE periode_id=? AND urutan>1",
                    (pid,))
    con.commit()


@app.route("/admin/pengawasan")
@login_required("admin")
def admin_pengawasan():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))
    setting = _baca_pengaturan_pengawasan(con, pid)
    ai_cfg = _baca_pengaturan_ai(con)
    assign = [dict(r) for r in con.execute(
        """SELECT p.id, p.hari, p.sesi, p.ruang, p.guru_id, p.urutan,
                  g.kode, g.nama
             FROM pengawasan p JOIN guru g ON g.id=p.guru_id
            WHERE p.periode_id=?
            ORDER BY p.hari, p.sesi, p.ruang, p.urutan""", (pid,))]
    guru = _guru_pengawasan(con, pid, setting["pool"])
    ujian = {}
    for r in con.execute(
            """SELECT tanggal, sesi, tingkat, mapel FROM tes_jadwal
                WHERE periode_id=? ORDER BY tanggal, sesi, tingkat""",
            (pid,)):
        ujian.setdefault(r["tanggal"], {}).setdefault(str(r["sesi"]), []) \
             .append({"tingkat": r["tingkat"], "mapel": r["mapel"]})
    data = {
        "setting": setting,
        "assign": assign,
        "guru": guru,
        "ujian": ujian,
        "hari_label": {h["tanggal"]: _label_hari(h["tanggal"])
                       for h in setting["hari"]},
        "mode": setting["mode"],
        "pool": setting["pool"],
    }
    teks = {"ruang": ", ".join(setting["ruang"])}
    return render_template("admin_pengawasan.html", setting=setting,
                           setting_teks=teks, data=data, ai_cfg=ai_cfg,
                           ai_presets=pengawasan.AI_PROVIDER_PRESETS,
                           admin_pengawasan=True)


@app.route("/admin/pengawasan/ai/tes", methods=["POST"])
@login_required("admin")
def admin_pengawasan_ai_tes():
    """Uji koneksi ke provider AI, ambil daftar model/combo, dan ping."""
    con = get_db()
    body = request.get_json(silent=True) or request.form
    try:
        ai_cfg = _siapkan_cfg_ai(con, body)
    except ValueError as exc:
        return jsonify(ok=False, pesan=str(exc)), 400

    base = ai_cfg["base_url"].rstrip("/")
    try:
        daftar = pengawasan.panggil_ai_json(
            base + "/models", payload=None, api_key=ai_cfg["api_key"],
            method="GET", timeout=10)
    except RuntimeError as exc:
        return jsonify(ok=False, pesan=str(exc)), 502

    raw_models = daftar.get("data") or []
    combos = [m["id"] for m in raw_models
              if isinstance(m, dict) and m.get("owned_by") == "combo"
              and m.get("id")]
    models = [m["id"] for m in raw_models
              if isinstance(m, dict) and m.get("id")]

    ping_ok = False
    model_dipakai = ""
    ping_err = ""
    if body.get("ping", True):
        try:
            resp = pengawasan.panggil_ai_json(
                base + "/chat/completions",
                payload={
                    "model": ai_cfg["model"] or pengawasan.AI_MODEL_BAWAAN,
                    "max_tokens": 12,
                    "temperature": 0,
                    "messages": [{"role": "user", "content": "Balas: OK"}],
                },
                api_key=ai_cfg["api_key"], method="POST", timeout=15)
            ping_ok = True
            model_dipakai = str(resp.get("model") or ai_cfg["model"])
        except RuntimeError as exc:
            ping_err = str(exc)

    return jsonify(
        ok=True,
        combos=combos,
        models=models,
        ping_ok=ping_ok,
        model_dipakai=model_dipakai,
        ping_err=ping_err,
    )


@app.route("/admin/pengawasan/ai/analisis", methods=["POST"])
@login_required("admin")
def admin_pengawasan_ai_analisis():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        return jsonify(ok=False, pesan="Belum ada periode aktif."), 400
    body = request.get_json(silent=True) or request.form
    catatan = str(body.get("catatan") or "").strip()
    if not catatan:
        return jsonify(ok=False, pesan="Isi catatan permintaan terlebih dahulu."), 400
    try:
        ai_cfg = _siapkan_cfg_ai(con, body)
    except ValueError as exc:
        return jsonify(ok=False, pesan=str(exc)), 400
    setting = _baca_pengaturan_pengawasan(con, pid)
    guru = _guru_pengawasan(con, pid, setting["pool"])
    try:
        aturan, peringatan = pengawasan.terjemahkan_aturan_ai(
            setting["hari"], setting["ruang"], setting["mode"], guru,
            catatan, ai_cfg, label_hari_fn=_label_hari)
    except RuntimeError as exc:
        return jsonify(ok=False, pesan=str(exc)), 502
    return jsonify(ok=True, aturan=aturan, peringatan=peringatan)


@app.route("/admin/pengawasan/ai/simpan", methods=["POST"])
@login_required("admin")
def admin_pengawasan_ai_simpan():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        return jsonify(ok=False, pesan="Belum ada periode aktif."), 400
    body = request.get_json(silent=True) or request.form
    catatan = str(body.get("catatan") or "")
    raw = body.get("aturan")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    aturan = pengawasan.normalisasi_aturan_ai(raw)
    setting = _baca_pengaturan_pengawasan(con, pid)
    setting["catatan_ai"] = catatan
    setting["aturan_ai"] = aturan
    _simpan_pengaturan_pengawasan(con, pid, setting)
    aktif = sum(1 for r in aturan if r["aktif"])
    return jsonify(ok=True, aturan=aturan,
                   pesan=f"{len(aturan)} aturan tersimpan ({aktif} aktif).")


@app.route("/admin/pengawasan/simpan", methods=["POST"])
@login_required("admin")
def admin_pengawasan_simpan():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))
    try:
        data = _parse_pengaturan_pengawasan(request.form)
    except ValueError as exc:
        flash(str(exc))
        return redirect(url_for("admin_pengawasan"))
    if "catatan_ai" in request.form:
        data["catatan_ai"] = request.form.get("catatan_ai", "")
    if "aturan_ai_json" in request.form:
        try:
            data["aturan_ai"] = pengawasan.normalisasi_aturan_ai(
                json.loads(request.form.get("aturan_ai_json") or "[]"))
        except ValueError:
            pass
    _simpan_pengaturan_pengawasan(con, pid, data)
    _tulis_laporan_pengawasan(con, pid)
    flash("Parameter pengawasan TES disimpan.")
    return redirect(url_for("admin_pengawasan"))


@app.route("/admin/pengawasan/generate", methods=["POST"])
@login_required("admin")
def admin_pengawasan_generate():
    con = get_db()
    pid = periode_id(con)
    if request.form.get("ruang") is not None:
        try:
            data = _parse_pengaturan_pengawasan(request.form)
        except ValueError as exc:
            flash(str(exc))
            return redirect(url_for("admin_pengawasan"))
        if "catatan_ai" in request.form:
            data["catatan_ai"] = request.form.get("catatan_ai", "")
        if "aturan_ai_json" in request.form:
            try:
                data["aturan_ai"] = pengawasan.normalisasi_aturan_ai(
                    json.loads(request.form.get("aturan_ai_json") or "[]"))
            except ValueError:
                pass
        _simpan_pengaturan_pengawasan(con, pid, data)
    setting = _baca_pengaturan_pengawasan(con, pid)
    if not pid or not setting["hari"] or not setting["ruang"]:
        flash("Atur ruang, hari, dan sesi terlebih dahulu.")
        return redirect(url_for("admin_pengawasan"))
    ganti = request.form.get("ganti") == "1"
    metode = request.form.get("metode") or "merata"
    if metode not in ("merata", "siklik"):
        metode = "merata"
    try:
        seed = int(request.form.get("seed") or 1)
    except ValueError:
        seed = 1
    if ganti:
        con.execute("DELETE FROM pengawasan WHERE periode_id=?", (pid,))
    guru = _guru_pengawasan(con, pid, setting["pool"])
    if not guru:
        flash("Tidak ada guru yang bisa ditugaskan.")
        return redirect(url_for("admin_pengawasan"))
    tutup_set = set(pengawasan.indeks_aturan_ai(
        setting.get("aturan_ai"))["slot_tutup"])
    for x in setting.get("slot_tutup") or []:
        tutup_set.add((x["hari"], int(x["sesi"]), x["ruang"]))
    for h_t, s_t, r_t in tutup_set:
        con.execute(
            """DELETE FROM pengawasan
                WHERE periode_id=? AND hari=? AND sesi=? AND ruang=?""",
            (pid, h_t, s_t, r_t))
    existing_rows = [dict(r) for r in con.execute(
        """SELECT id, hari, sesi, ruang, guru_id, urutan
             FROM pengawasan WHERE periode_id=?""", (pid,))]
    tambahan, kurang = pengawasan.generate_penugasan(
        setting["hari"], setting["ruang"], guru, existing_rows,
        mode=setting["mode"], seed=seed,
        aturan_ai=setting.get("aturan_ai"), metode=metode,
        slot_tutup=setting.get("slot_tutup"))
    for hari, sesi, ruang, gid, urutan in tambahan:
        con.execute(
            """INSERT OR IGNORE INTO pengawasan
                   (periode_id, hari, sesi, ruang, guru_id, urutan)
               VALUES (?,?,?,?,?,?)""",
            (pid, hari, sesi, ruang, gid, urutan))
    con.commit()
    _tulis_laporan_pengawasan(con, pid)
    label_metode = "Rotasi Siklik" if metode == "siklik" else "Pemerataan Beban"
    pesan = f"Pengawasan TES ({label_metode}): {len(tambahan)} penugasan ditambahkan."
    aktif_ai = sum(1 for r in setting.get("aturan_ai", []) if r.get("aktif"))
    if aktif_ai:
        pesan += f" ({aktif_ai} aturan khusus aktif diterapkan.)"
    if kurang:
        pesan += f" {kurang} slot belum terisi karena guru tidak cukup."
    flash(pesan)
    return redirect(url_for("admin_pengawasan"))


@app.route("/admin/pengawasan/kosongkan", methods=["POST"])
@login_required("admin")
def admin_pengawasan_kosongkan():
    con = get_db()
    pid = periode_id(con)
    n = con.execute("DELETE FROM pengawasan WHERE periode_id=?",
                    (pid,)).rowcount
    con.commit()
    _tulis_laporan_pengawasan(con, pid)
    flash(f"Semua penugasan pengawasan dihapus ({n} baris).")
    return redirect(url_for("admin_pengawasan"))


HARI_PENDEK = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")


def _label_hari_pendek(iso):
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
    except ValueError:
        return iso
    return f"{HARI_PENDEK[d.weekday()]} {d.day}/{d.month}"


def _pengawasan_per_guru(con, pid):
    """Data rekap penugasan pengawasan TES per guru (untuk cetak & laporan).

    Minimal beban mengikuti jumlah hari pelaksanaan (8 hari -> minimal 8x).
    """
    setting = _baca_pengaturan_pengawasan(con, pid)
    hari_list = setting["hari"]
    pool = _guru_pengawasan(con, pid, setting["pool"])
    rows = [dict(r) for r in con.execute(
        "SELECT hari, sesi, ruang, guru_id FROM pengawasan "
        "WHERE periode_id=?", (pid,))]
    tugas = {}
    for r in rows:
        tugas.setdefault(r["guru_id"], []).append(r)
    baris = []
    for g in sorted(pool, key=lambda g: g["kode"]):
        daftar = sorted(tugas.get(g["id"], []),
                        key=lambda r: (r["hari"], r["sesi"]))
        sel = {}
        for r in daftar:
            sel.setdefault(r["hari"], []).append(f"S{r['sesi']}·{r['ruang']}")
        baris.append({"kode": g["kode"], "nama": g["nama"],
                      "total": len(daftar), "sel": sel})
    dist = {}
    for b in baris:
        dist[b["total"]] = dist.get(b["total"], 0) + 1
    minimal = len(hari_list)
    kurang = [b["kode"] for b in baris if b["total"] < minimal]
    return {
        "judul": "Rekap Penugasan Pengawasan TES — per Guru",
        "hari_list": [{"tanggal": h["tanggal"],
                       "label": _label_hari_pendek(h["tanggal"]),
                       "sesi": h["sesi"]} for h in hari_list],
        "baris": baris,
        "n_sesi": sum(len(h["sesi"]) for h in hari_list),
        "n_ruang": len(setting["ruang"]),
        "total": len(rows),
        "minimal": minimal,
        "distribusi": ", ".join(f"{v} guru {k}×"
                                for k, v in sorted(dist.items(),
                                                   reverse=True)),
        "kurang": kurang,
    }


def _tulis_laporan_pengawasan(con, pid):
    """Tulis ulang laporan pengawasan per guru di samping database.

    Dipanggil setiap data penugasan berubah (simpan, generate, sunting
    manual, kosongkan) agar file lokal selalu sinkron.
    """
    if not pid:
        return
    html = render_template("preview_pengawasan.html", statis=True,
                           **_pengawasan_per_guru(con, pid))
    Path(DB_PATH).with_name("laporan_pengawasan_tes.html").write_text(
        html, encoding="utf-8")


@app.route("/admin/preview/pengawasan")
@login_required("admin")
def preview_pengawasan():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))
    return render_template("preview_pengawasan.html",
                           **_pengawasan_per_guru(con, pid))


def _jadwal_pengawasan_matriks(con, pid):
    """Susun matriks jadwal pengawas ruang (hari × sesi × ruang) untuk cetak."""
    setting = _baca_pengaturan_pengawasan(con, pid)
    ruang_list = setting["ruang"]
    per_ruang = 2 if setting["mode"] == "pasangan" else 1

    grid = {}
    guru_terpakai = set()
    for r in con.execute(
            """SELECT p.hari, p.sesi, p.ruang, g.id AS guru_id, g.kode
                 FROM pengawasan p
                 JOIN guru g ON g.id = p.guru_id
                WHERE p.periode_id=?
                ORDER BY p.hari, p.sesi, p.ruang, g.kode""", (pid,)):
        grid.setdefault((r["hari"], r["sesi"], r["ruang"]), []).append(r["kode"])
        guru_terpakai.add(r["guru_id"])

    hari_rows = []
    for h in setting["hari"]:
        label = _label_hari(h["tanggal"])
        if ", " in label:
            nama_hari, tgl_label = label.split(", ", 1)
            nama_hari += ","
        else:
            nama_hari, tgl_label = label, ""
        sesi_rows = []
        for idx, s in enumerate(h["sesi"], 1):
            mulai = (s.get("mulai") or "").replace(":", ".")
            selesai = (s.get("selesai") or "").replace(":", ".")
            waktu = f"{mulai}–{selesai}" if (mulai or selesai) else ""
            ruang_sel = [grid.get((h["tanggal"], idx, rm), [])
                         for rm in ruang_list]
            sesi_rows.append({
                "sesi_no": idx,
                "nama": s.get("nama") or f"Sesi {idx}",
                "waktu": waktu,
                "ruang_sel": ruang_sel,
            })
        if sesi_rows:
            hari_rows.append({
                "tanggal": h["tanggal"],
                "hari": nama_hari,
                "tanggal_label": tgl_label,
                "sesi": sesi_rows,
            })

    pool_ids = {g["id"] for g in _guru_pengawasan(con, pid, setting["pool"])}
    semua_id = pool_ids | guru_terpakai
    if semua_id:
        tanda = ",".join("?" for _ in semua_id)
        gurus = [dict(r) for r in con.execute(
            f"SELECT kode, nama FROM guru WHERE id IN ({tanda}) ORDER BY kode",
            tuple(semua_id))]
    else:
        gurus = [dict(r) for r in con.execute(
            "SELECT kode, nama FROM guru WHERE COALESCE(aktif, 1)=1 "
            "ORDER BY kode")]

    identitas = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    tutup_set = set(pengawasan.indeks_aturan_ai(
        setting.get("aturan_ai"))["slot_tutup"])
    for x in setting.get("slot_tutup") or []:
        tutup_set.add((x["hari"], int(x["sesi"]), x["ruang"]))
    return {
        "hari_rows": hari_rows,
        "ruang_list": ruang_list,
        "per_ruang": per_ruang,
        "gurus": gurus,
        "identitas": identitas,
        "slot_tutup": tutup_set,
    }


@app.route("/admin/preview/pengawasan/jadwal")
@login_required("admin")
def preview_pengawasan_jadwal():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))
    data = _jadwal_pengawasan_matriks(con, pid)
    if not data["hari_rows"]:
        flash("Belum ada hari & sesi pengawasan untuk dicetak.")
        return redirect(url_for("admin_pengawasan"))
    return render_template("preview_pengawasan_jadwal.html", **data)


def _parse_daftar_ruang(teks, ruang_list):
    """Parse 'R22' atau 'R12-R33, R5' menjadi daftar ruang valid."""
    if not teks:
        return []
    hasil = []
    pos = {r: i for i, r in enumerate(ruang_list)}
    for bagian in str(teks).split(","):
        bagian = bagian.strip()
        if not bagian:
            continue
        if "-" in bagian and bagian not in pos:
            kiri, kanan = [x.strip() for x in bagian.split("-", 1)]
            if kiri in pos and kanan in pos:
                a, b = pos[kiri], pos[kanan]
                if a <= b:
                    hasil.extend(ruang_list[a:b + 1])
                else:
                    hasil.extend(ruang_list[b:a + 1])
                continue
        if bagian in pos:
            hasil.append(bagian)
    # Jaga urutan sesuai ruang_list tanpa duplikat
    terpilih = set(hasil)
    return [r for r in ruang_list if r in terpilih]


@app.route("/admin/pengawasan/api", methods=["POST"])
@login_required("admin")
def admin_pengawasan_api():
    con = get_db()
    pid = periode_id(con)
    data = request.get_json(silent=True) or request.form
    setting = _baca_pengaturan_pengawasan(con, pid)
    hari = str(data.get("hari", ""))
    ruang = str(data.get("ruang", ""))
    try:
        sesi = int(data.get("sesi") or 0)
    except (TypeError, ValueError):
        sesi = 0
    entri_hari = next((h for h in setting["hari"]
                       if h["tanggal"] == hari), None)
    aksi = data.get("aksi", "")
    if aksi in ("tutup_banyak", "buka_banyak"):
        if entri_hari is None or sesi < 1 or sesi > len(entri_hari["sesi"]):
            return jsonify(ok=False, pesan="Hari atau sesi tidak valid."), 400
        daftar_r = _parse_daftar_ruang(data.get("ruang_teks", ""), setting["ruang"])
        if not daftar_r:
            return jsonify(ok=False,
                           pesan="Tidak ada ruang valid yang cocok."), 400
        tutup = {(x["hari"], int(x["sesi"]), x["ruang"])
                 for x in setting.get("slot_tutup") or []}
        if aksi == "tutup_banyak":
            for rm in daftar_r:
                tutup.add((hari, sesi, rm))
                con.execute(
                    """DELETE FROM pengawasan
                        WHERE periode_id=? AND hari=? AND sesi=? AND ruang=?""",
                    (pid, hari, sesi, rm))
        else:
            for rm in daftar_r:
                tutup.discard((hari, sesi, rm))
        setting["slot_tutup"] = pengawasan.normalisasi_slot_tutup(
            [{"hari": h, "sesi": s, "ruang": r} for h, s, r in tutup])
        _simpan_pengaturan_pengawasan(con, pid, setting)
        _tulis_laporan_pengawasan(con, pid)
        return jsonify(ok=True, slot_tutup=setting["slot_tutup"],
                       jumlah=len(daftar_r))

    if entri_hari is None or ruang not in setting["ruang"] \
            or sesi < 1 or sesi > len(entri_hari["sesi"]):
        return jsonify(ok=False, pesan="Slot pengawasan tidak valid."), 400
    per = 2 if setting["mode"] == "pasangan" else 1
    if aksi in ("tutup", "buka"):
        tutup = {(x["hari"], int(x["sesi"]), x["ruang"])
                 for x in setting.get("slot_tutup") or []}
        if aksi == "tutup":
            tutup.add((hari, sesi, ruang))
            con.execute(
                """DELETE FROM pengawasan
                    WHERE periode_id=? AND hari=? AND sesi=? AND ruang=?""",
                (pid, hari, sesi, ruang))
        else:
            tutup.discard((hari, sesi, ruang))
        setting["slot_tutup"] = pengawasan.normalisasi_slot_tutup(
            [{"hari": h, "sesi": s, "ruang": r} for h, s, r in tutup])
        _simpan_pengaturan_pengawasan(con, pid, setting)
        _tulis_laporan_pengawasan(con, pid)
        return jsonify(ok=True, slot_tutup=setting["slot_tutup"])
    if aksi == "hapus":
        try:
            idp = int(data.get("id") or 0)
        except (TypeError, ValueError):
            idp = 0
        con.execute("DELETE FROM pengawasan WHERE id=? AND periode_id=?",
                    (idp, pid))
        con.commit()
        _tulis_laporan_pengawasan(con, pid)
        return jsonify(ok=True, pesan="Pengawas dihapus.")
    if aksi == "tambah":
        try:
            gid = int(data.get("guru_id") or 0)
        except (TypeError, ValueError):
            gid = 0
        guru = _guru_pengawasan(con, pid, setting["pool"])
        if gid not in {g["id"] for g in guru}:
            return jsonify(ok=False,
                           pesan="Guru tidak termasuk peserta pengawasan."), 409
        current = con.execute(
            """SELECT id, guru_id, urutan FROM pengawasan
                WHERE periode_id=? AND hari=? AND sesi=? AND ruang=?""",
            (pid, hari, sesi, ruang)).fetchall()
        if len(current) >= per:
            return jsonify(ok=False,
                           pesan="Slot pengawasan sudah penuh."), 409
        if gid in {r["guru_id"] for r in current}:
            return jsonify(ok=False, pesan="Guru sudah ada di sel ini."), 409
        bentrok = con.execute(
            """SELECT ruang FROM pengawasan WHERE periode_id=? AND hari=?
                  AND sesi=? AND guru_id=? AND ruang<>?""",
            (pid, hari, sesi, gid, ruang)).fetchone()
        if bentrok:
            return jsonify(ok=False,
                           pesan=f"Guru sudah bertugas di {bentrok['ruang']} "
                                 "pada sesi ini."), 409
        urutan = next(n for n in range(1, per + 1)
                      if n not in {r["urutan"] for r in current})
        cur = con.execute(
            """INSERT INTO pengawasan
                   (periode_id, hari, sesi, ruang, guru_id, urutan)
               VALUES (?,?,?,?,?,?)""",
            (pid, hari, sesi, ruang, gid, urutan))
        con.commit()
        _tulis_laporan_pengawasan(con, pid)
        return jsonify(ok=True, id=cur.lastrowid, urutan=urutan,
                       guru_id=gid, pesan="Pengawas ditambahkan.")
    return jsonify(ok=False, pesan="Aksi tidak dikenal."), 400



@app.route("/admin/generate")
@login_required("admin")
def admin_generate():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))
    bk = _bk_tingkat(con)
    pelajaran, info = _pelajaran_efektif(con, pid, bk)
    jam1 = meta_get("generate_jam1_senin") != "0"
    pjok_penuh = meta_get("generate_pjok_penuh") != "0"
    pakai_referensi = meta_get("generate_pakai_referensi") != "0"
    kelas = con.execute("SELECT COUNT(*) FROM rombel").fetchone()[0]
    pola = _pola_generate(con)
    return render_template(
        "admin_generate.html", info=info, jam1=jam1,
        pjok_penuh=pjok_penuh, pakai_referensi=pakai_referensi,
        jumlah_kelas=kelas,
        bk_tingkat=bk, bk_semua=(bk == set(TINGKAT)),
        pola_3="+".join(map(str, pola[3])),
        pola_4="+".join(map(str, pola[4])),
        pola_5="+".join(map(str, pola[5])),
        jumlah_pelajaran=len(pelajaran),
        total_jam=sum(p["jam"] for p in pelajaran),
        jadwal_n=con.execute("SELECT COUNT(*) FROM jadwal_ajar "
                             "WHERE periode_id=?", (pid,)).fetchone()[0],
        aturan_hari=sum(1 for v in _aturan_hari(con).values() if v),
        aturan_mgmp=con.execute("SELECT COUNT(*) FROM mgmp").fetchone()[0])


@app.route("/admin/generate/jalankan", methods=["POST"])
@login_required("admin")
def admin_generate_jalankan():
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))

    try:
        seed = int(request.form.get("seed") or 1)
    except ValueError:
        seed = 1
    usaha = request.form.get("usaha", "sedang")
    batas, maks = {"cepat": (5, 150), "sedang": (12, 250),
                   "teliti": (30, 600)}.get(usaha, (12, 250))
    jam1 = request.form.get("jam1_senin") == "1"
    meta_set(con, "generate_jam1_senin", "1" if jam1 else "0")
    pilihan_pola = {3: ("2+1", "3"), 4: ("2+2", "4"),
                    5: ("2+3", "3+2", "5")}
    for jam, opsi in pilihan_pola.items():
        nilai = request.form.get(f"pola_{jam}", opsi[0])
        if nilai not in opsi:
            nilai = opsi[0]
        meta_set(con, f"generate_pola_{jam}", nilai)

    if request.form.get("bk_semua") == "1":
        bk = set(TINGKAT)
    else:
        bk = {v for v in request.form.getlist("bk_tingkat") if v in TINGKAT}
    meta_set(con, "generate_bk_tingkat",
             ",".join(t for t in TINGKAT if t in bk))

    pjok_penuh = request.form.get("pjok_penuh") == "1"
    meta_set(con, "generate_pjok_penuh", "1" if pjok_penuh else "0")
    pakai_referensi = request.form.get("pakai_referensi") == "1"
    meta_set(con, "generate_pakai_referensi",
             "1" if pakai_referensi else "0")
    pola_mapel, jendela, jangan_pecah = {}, {}, set()
    if pjok_penuh:
        for mid in _mapel_pjok(con):
            pola_mapel[mid] = {3: (3,)}
            jendela[mid] = _jendela_pjok()
            jangan_pecah.add(mid)

    pelajaran_semua, info = _pelajaran_efektif(con, pid, bk)
    pelajaran = [p for p in pelajaran_semua if not p.get("bk")]
    bk_pelajaran = [p for p in pelajaran_semua if p.get("bk")]
    if not pelajaran:
        con.commit()
        flash("Belum ada plot efektif. Isi plot mingguan dulu.")
        return redirect(url_for("admin_generate"))

    kelas = [dict(r) for r in con.execute(
        "SELECT id, kode FROM rombel ORDER BY tingkat, nomor")]
    mgmp = _aturan_mgmp(con)
    prior = _aturan_hari(con)
    sumber = None
    catatan = []
    pelanggaran = []
    rekomendasi = []
    hasil = None

    if pakai_referensi:
        ref = _referensi_penuh(con, pid, pelajaran_semua)
        if ref:
            ref_cells, ref_sisa, ref_catatan = penjadwal.perbaiki_hard(
                ref["cells"], mgmp, SLOT_MAKS, jendela)
            if not _konflik_cells(ref_cells) and len(ref_sisa) <= 5:
                sumber = (f"{ref['periode']['tahun_ajaran']} — "
                          f"{ref['periode']['semester']}")
                catatan = ref_catatan
                pelanggaran = ref_sisa
                stats = _stat_cells(
                    ref_cells, pelajaran_semua, prior,
                    {p["mapel_id"] for p in bk_pelajaran})
                hasil = {
                    "cells": [{"kelas_id": c["kelas_id"],
                               "hari": c["hari"], "jam_ke": c["jam"],
                               "guru_id": c["gid"], "mapel_id": c["mid"]}
                              for c in ref_cells],
                    "unscheduled": [],
                    "stats": stats,
                }
                rekomendasi = _rekomendasi(
                    con, ref_cells, pelanggaran, [], mgmp, jendela, prior)

    if hasil is None:
        hasil = penjadwal.buat_rencana(
            kelas, pelajaran, SLOT_MAKS, prior, mgmp,
            {"seed": seed, "batas_detik": batas, "maks_percobaan": maks,
             "jam1_senin": jam1, "urutan": "besar",
             "pola": _pola_generate(con),
             "pola_mapel": pola_mapel,
             "jendela": jendela,
             "jangan_pecah": jangan_pecah})
        cells, bk_sisa = penjadwal.sisipkan_bk(
            hasil["cells"], bk_pelajaran, SLOT_MAKS, mgmp, seed=seed)
        hasil["cells"] = cells
        st = hasil["stats"]
        st["bk"] = len(bk_pelajaran)
        st["bk_terpasang"] = len(bk_pelajaran) - len(bk_sisa)
        st["blok"] += len(bk_pelajaran)
        st["terpasang"] += st["bk_terpasang"]
        for p in bk_sisa:
            hasil["unscheduled"].append({
                "kelas": p["kelas_kode"], "kelas_id": p["kelas_id"],
                "guru": p["guru"], "guru_id": p["guru_id"],
                "mapel": p["mapel"], "mapel_id": p["mapel_id"],
                "size": 1, "prior": None,
            })
        rekomendasi = _rekomendasi(
            con, hasil["cells"], [], hasil["unscheduled"], mgmp, jendela,
            prior)

    bentrok = penjadwal.validasi(hasil["cells"])

    kode_kelas = {k["id"]: k["kode"] for k in kelas}
    for c in hasil["cells"]:
        c["kelas_kode"] = kode_kelas.get(c["kelas_id"], "")
    sisa_per_kelas = {}
    for u in hasil["unscheduled"]:
        sisa_per_kelas.setdefault(u["kelas"], []).append(u)

    data = {
        "cells": hasil["cells"],
        "unscheduled": hasil["unscheduled"],
        "stats": hasil["stats"],
        "bentrok": bentrok,
        "info": info,
        "jam1_senin": jam1,
        "pjok_penuh": pjok_penuh,
        "sumber": sumber,
        "catatan": catatan,
        "pelanggaran": len(pelanggaran),
        "rekomendasi": rekomendasi,
        "bk_tingkat": [t for t in TINGKAT if t in bk],
        "opsi": {"seed": seed, "usaha": usaha},
        "ringkas": _ringkas_kelas(pelajaran_semua, hasil["cells"], jam1),
        "sisa_per_kelas": sisa_per_kelas,
    }
    token = secrets.token_urlsafe(12)
    con.execute("DELETE FROM generate_rencana WHERE periode_id=?", (pid,))
    con.execute("INSERT INTO generate_rencana "
                "(token, periode_id, dibuat, data) VALUES (?,?,?,?)",
                (token, pid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 json.dumps(data)))
    con.commit()
    return redirect(url_for("admin_generate_hasil", token=token))


@app.route("/admin/generate/hasil/<token>")
@login_required("admin")
def admin_generate_hasil(token):
    con = get_db()
    pid = periode_id(con)
    row = con.execute("SELECT * FROM generate_rencana WHERE token=?",
                      (token,)).fetchone()
    if not row or row["periode_id"] != pid:
        flash("Pratinjau tidak ditemukan atau sudah kedaluwarsa.")
        return redirect(url_for("admin_generate"))
    data = json.loads(row["data"])
    mapel = {r["id"]: r["nama"] for r in con.execute(
        "SELECT id, nama FROM mapel")}
    guru = {r["id"]: r["kode"] for r in con.execute(
        "SELECT id, kode FROM guru")}
    for u in data["unscheduled"]:
        u["mapel_nama"] = mapel.get(u["mapel_id"], u["mapel"])
        u["guru_kode"] = guru.get(u["guru_id"], u["guru"])
    return render_template("admin_generate_hasil.html", token=token,
                           data=data, dibuat=row["dibuat"])


@app.route("/admin/generate/batal", methods=["POST"])
@login_required("admin")
def admin_generate_batal():
    token = request.form.get("token", "")
    con = get_db()
    con.execute("DELETE FROM generate_rencana WHERE token=?", (token,))
    con.commit()
    flash("Pratinjau dibatalkan. Jadwal tidak diubah.")
    return redirect(url_for("admin_generate"))


def _tulis_jadwal(con, pid, cells):
    """Ganti seluruh jadwal periode dengan daftar sel (dipakai apply/sisip BK)."""
    con.execute("DELETE FROM jadwal_ajar WHERE periode_id=?", (pid,))
    waktu = {r["jam_ke"]: r for r in con.execute(
        "SELECT jam_ke, jam_mulai, jam_selesai FROM waktu_pelajaran")}
    kode_guru = {r["id"]: r["kode"] for r in con.execute(
        "SELECT id, kode FROM guru")}
    urutan = {h: i + 1 for i, h in enumerate(HARI)}
    for c in cells:
        w = waktu.get(c["jam_ke"])
        con.execute(
            """INSERT INTO jadwal_ajar
                   (periode_id, hari, urutan_hari, jam_ke, rombel_id,
                    guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (pid, c["hari"], urutan.get(c["hari"], 1), c["jam_ke"],
             c["kelas_id"], c["guru_id"],
             kode_guru.get(c["guru_id"], ""), c["mapel_id"],
             w["jam_mulai"] if w else None,
             w["jam_selesai"] if w else None))


@app.route("/admin/generate/terapkan", methods=["POST"])
@login_required("admin")
def admin_generate_terapkan():
    token = request.form.get("token", "")
    con = get_db()
    pid = periode_id(con)
    row = con.execute("SELECT * FROM generate_rencana WHERE token=?",
                      (token,)).fetchone()
    if not row or row["periode_id"] != pid:
        flash("Pratinjau tidak ditemukan atau sudah kedaluwarsa.")
        return redirect(url_for("admin_generate"))
    data = json.loads(row["data"])
    bentrok = penjadwal.validasi(data["cells"])
    if bentrok["guru"] or bentrok["kelas"]:
        flash("Hasil generate masih mengandung bentrok; penerapan dibatalkan.")
        return redirect(url_for("admin_generate"))

    lama = [dict(r) for r in con.execute(
        """SELECT hari, urutan_hari, jam_ke, rombel_id, guru_id, kode_guru,
                  mapel_id, jam_mulai, jam_selesai
             FROM jadwal_ajar WHERE periode_id=?""", (pid,))]
    con.execute("INSERT INTO generate_riwayat "
                "(periode_id, dibuat, keterangan, data) VALUES (?,?,?,?)",
                (pid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 f"Sebelum generate otomatis: {len(lama)} sel",
                 json.dumps(lama)))

    _tulis_jadwal(con, pid, data["cells"])
    con.execute("DELETE FROM generate_rencana WHERE token=?", (token,))
    con.execute(
        """DELETE FROM generate_riwayat
            WHERE periode_id=? AND id NOT IN
                  (SELECT id FROM generate_riwayat WHERE periode_id=?
                    ORDER BY id DESC LIMIT 10)""", (pid, pid))
    con.commit()
    pesan = f"Jadwal diterapkan: {len(data['cells'])} sel."
    if data.get("pelanggaran"):
        pesan += (f" {data['pelanggaran']} sel di luar MGMP/PJOK; "
                  "lihat rekomendasi di pratinjau sebelumnya.")
    flash(pesan + " Gunakan tombol Batalkan Hasil Generate bila perlu.")
    return redirect(url_for("admin_jadwal"))


@app.route("/admin/generate/sisipkan-bk", methods=["POST"])
@login_required("admin")
def admin_sisipkan_bk():
    """Tambahkan BK ke jadwal yang sudah ada tanpa generate ulang."""
    con = get_db()
    pid = periode_id(con)
    if not pid:
        flash("Belum ada periode aktif.")
        return redirect(url_for("admin_periode"))

    if request.form.get("bk_semua") == "1":
        bk_set = set(TINGKAT)
    else:
        bk_set = {v for v in request.form.getlist("bk_tingkat")
                  if v in TINGKAT}
    meta_set(con, "generate_bk_tingkat",
             ",".join(t for t in TINGKAT if t in bk_set))

    pelajaran_semua, info = _pelajaran_efektif(con, pid, bk_set)
    bk = [p for p in pelajaran_semua if p.get("bk")]
    if not bk:
        con.commit()
        flash("Tidak ada plot BK untuk jenjang yang dipilih.")
        return redirect(url_for("admin_generate"))

    cells = [dict(r) for r in con.execute(
        """SELECT rombel_id AS kelas_id, hari, jam_ke, guru_id, mapel_id
             FROM jadwal_ajar WHERE periode_id=?""", (pid,))]
    if not cells:
        con.commit()
        flash("Jadwal periode ini masih kosong; gunakan Generate Otomatis.")
        return redirect(url_for("admin_generate"))

    mapel_bk = {p["mapel_id"] for p in bk}
    ada = {(c["kelas_id"], c["mapel_id"]) for c in cells
           if c["mapel_id"] in mapel_bk}
    bk_baru = [p for p in bk if (p["kelas_id"], p["mapel_id"]) not in ada]
    if not bk_baru:
        con.commit()
        flash("Semua BK untuk jenjang terpilih sudah ada di jadwal.")
        return redirect(url_for("admin_jadwal"))

    lama = [dict(r) for r in con.execute(
        """SELECT hari, urutan_hari, jam_ke, rombel_id, guru_id, kode_guru,
                  mapel_id, jam_mulai, jam_selesai
             FROM jadwal_ajar WHERE periode_id=?""", (pid,))]
    con.execute("INSERT INTO generate_riwayat "
                "(periode_id, dibuat, keterangan, data) VALUES (?,?,?,?)",
                (pid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 f"Sebelum sisip BK: {len(lama)} sel", json.dumps(lama)))

    cells2, sisa = penjadwal.sisipkan_bk(
        cells, bk_baru, SLOT_MAKS, _aturan_mgmp(con), seed=1)
    bentrok = penjadwal.validasi(cells2)
    if bentrok["guru"] or bentrok["kelas"]:
        con.rollback()
        flash("Penyisipan BK menghasilkan bentrok; perubahan dibatalkan.")
        return redirect(url_for("admin_generate"))
    if len(bk_baru) - len(sisa) <= 0:
        con.rollback()
        flash(f"Tidak ada BK yang bisa disisipkan: {len(sisa)} slot kelas "
              "penuh atau gurunya bentrok. Coba generate ulang dengan seed "
              "lain, atau isi manual lewat grid kelas.")
        return redirect(url_for("admin_generate"))

    _tulis_jadwal(con, pid, cells2)
    con.execute(
        """DELETE FROM generate_riwayat
            WHERE periode_id=? AND id NOT IN
                  (SELECT id FROM generate_riwayat WHERE periode_id=?
                    ORDER BY id DESC LIMIT 10)""", (pid, pid))
    con.commit()

    n_bk = sum(1 for c in cells2 if c["mapel_id"] in mapel_bk)
    pesan = (f"{len(bk_baru) - len(sisa)} BK baru disisipkan "
             f"(total BK di jadwal: {n_bk} sel).")
    if sisa:
        pesan += (f" {len(sisa)} BK belum tertempatkan karena slot kelas "
                  "penuh atau guru bentrok.")
    flash(pesan)
    return redirect(url_for("admin_jadwal"))


@app.route("/admin/generate/undo", methods=["POST"])
@login_required("admin")
def admin_generate_undo():
    con = get_db()
    pid = periode_id(con)
    row = con.execute("SELECT * FROM generate_riwayat WHERE periode_id=? "
                      "ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
    if not row:
        flash("Tidak ada riwayat generate untuk dibatalkan.")
        return redirect(url_for("admin_jadwal"))
    data = json.loads(row["data"])
    con.execute("DELETE FROM jadwal_ajar WHERE periode_id=?", (pid,))
    for c in data:
        con.execute(
            """INSERT INTO jadwal_ajar
                   (periode_id, hari, urutan_hari, jam_ke, rombel_id,
                    guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (pid, c["hari"], c["urutan_hari"], c["jam_ke"], c["rombel_id"],
             c["guru_id"], c["kode_guru"], c["mapel_id"],
             c["jam_mulai"], c["jam_selesai"]))
    con.execute("DELETE FROM generate_riwayat WHERE id=?", (row["id"],))
    con.commit()
    flash(f"Hasil generate dibatalkan; {len(data)} sel jadwal sebelumnya "
          "dipulihkan.")
    return redirect(url_for("admin_jadwal"))


# ------------------------------------------------ admin: import data --
def _file_excel_upload():
    f = request.files.get("file")
    if not f or not f.filename:
        raise impor.ImportDataError("Pilih file Excel (.xlsx) terlebih dahulu.")
    if not f.filename.lower().endswith(".xlsx"):
        raise impor.ImportDataError("File harus berformat .xlsx.")
    return f


def _periode_tujuan_dari_form(con):
    raw = (request.form.get("periode_id") or "").strip()
    if raw:
        try:
            pid = int(raw)
        except ValueError:
            raise impor.ImportDataError("Periode tujuan tidak valid.")
        if not con.execute("SELECT 1 FROM periode WHERE id=?",
                           (pid,)).fetchone():
            raise impor.ImportDataError("Periode tujuan tidak ditemukan.")
        return pid
    pid = periode_id(con)
    if not pid:
        raise impor.ImportDataError(
            "Belum ada periode aktif. Buat periode terlebih dahulu.")
    return pid


def _ringkas_warning(stats, limit=4):
    ws = stats.get("warnings") or []
    if not ws:
        return ""
    teks = "; ".join(ws[:limit])
    if len(ws) > limit:
        teks += f"; ... (+{len(ws) - limit} peringatan lain)"
    return f" Catatan: {teks}"


@app.route("/admin/import")
@login_required("admin")
def admin_import():
    con = get_db()
    periods = [dict(r) for r in con.execute(
        """SELECT p.id, p.tahun_ajaran, p.semester, p.aktif,
                  (SELECT COUNT(*) FROM plot_jam x
                    WHERE x.periode_id=p.id) AS plot_n,
                  (SELECT COALESCE(SUM(x.jam),0) FROM plot_jam x
                    WHERE x.periode_id=p.id) AS plot_jam,
                  (SELECT COUNT(*) FROM tugas_tambahan x
                    WHERE x.periode_id=p.id) AS tugas_n,
                  (SELECT COUNT(*) FROM jadwal_ajar x
                    WHERE x.periode_id=p.id) AS jadwal_n
             FROM periode p ORDER BY p.aktif DESC, p.id DESC""")]
    ringkas = {
        "guru": con.execute("SELECT COUNT(*) FROM guru").fetchone()[0],
        "mapel": con.execute("SELECT COUNT(*) FROM mapel").fetchone()[0],
        "rombel": con.execute("SELECT COUNT(*) FROM rombel").fetchone()[0],
        "mapel_bawaan": len(impor.MAPEL_BAWAAN),
    }
    pid_aktif = periode_id(con)
    con.close()
    return render_template("admin_import.html", periods=periods,
                           periode_aktif_id=pid_aktif,
                           ringkas=ringkas)


@app.route("/admin/import/template/<jenis>")
@login_required("admin")
def admin_import_template(jenis):
    nama = TEMPLATE_IMPORT_FILES.get(jenis)
    if not nama:
        abort(404)
    path = TEMPLATE_IMPORT_DIR / nama
    if not path.exists():
        abort(404)
    return send_file(
        path, as_attachment=True, download_name=nama,
        mimetype="application/vnd.openxmlformats-officedocument."
                 "spreadsheetml.sheet")


@app.route("/admin/import/guru", methods=["POST"])
@login_required("admin")
def admin_import_guru():
    try:
        rows = impor.parse_guru_xlsx(_file_excel_upload())
        _cadangkan_db("sebelum-import-guru")
        con = get_db()
        try:
            stats = impor.import_guru(con, rows)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    except impor.ImportDataError as exc:
        flash(f"Import data guru gagal: {exc}")
        return redirect(url_for("admin_import") + "#guru")
    flash(f"Import data guru selesai: {stats['ditambah']} ditambah, "
          f"{stats['diperbarui']} diperbarui, {stats['tetap']} tetap. "
          "Password awal guru baru = kode guru.")
    return redirect(url_for("admin_import") + "#guru")


@app.route("/admin/import/kelas", methods=["POST"])
@login_required("admin")
def admin_import_kelas():
    try:
        rows = impor.parse_kelas_xlsx(_file_excel_upload())
        _cadangkan_db("sebelum-import-kelas")
        con = get_db()
        try:
            stats = impor.import_kelas(con, rows)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    except impor.ImportDataError as exc:
        flash(f"Import data kelas gagal: {exc}")
        return redirect(url_for("admin_import") + "#kelas")
    flash(f"Import data kelas selesai: {stats['ditambah']} ditambah, "
          f"{stats['diperbarui']} diperbarui, {stats['tetap']} tetap.")
    return redirect(url_for("admin_import") + "#kelas")


@app.route("/admin/import/plot", methods=["POST"])
@login_required("admin")
def admin_import_plot():
    try:
        data = impor.parse_plot_xlsx(_file_excel_upload())
        con = get_db()
        try:
            pid = _periode_tujuan_dari_form(con)
            mode = "ganti" if request.form.get("mode") == "ganti" else "gabung"
            _cadangkan_db("sebelum-import-plot")
            stats = impor.import_plot(con, pid, data, mode=mode)
            _siapkan_tabel_generate(con)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    except impor.ImportDataError as exc:
        flash(f"Import plot mingguan gagal: {exc}")
        return redirect(url_for("admin_import") + "#plot")
    flash(f"Import plot mingguan selesai ke periode #{pid}: "
          f"{stats['plot_ditambah']} plot ditambah, "
          f"{stats['plot_diubah']} diubah, "
          f"{stats['plot_dihapus']} plot lama dihapus; "
          f"{stats['tugas_diproses']} tugas tambahan diproses, "
          f"{stats['tugas_dihapus']} tugas lama dihapus; "
          f"{stats['mapel_baru']} mapel baru ditambahkan."
          + _ringkas_warning(stats))
    return redirect(url_for("admin_import") + "#plot")


@app.route("/admin/import/jadwal", methods=["POST"])
@login_required("admin")
def admin_import_jadwal():
    try:
        data = impor.parse_jadwal_xlsx(_file_excel_upload())
        con = get_db()
        try:
            pid = _periode_tujuan_dari_form(con)
            mode = "ganti" if request.form.get("mode") == "ganti" else "gabung"
            _cadangkan_db("sebelum-import-jadwal")
            stats = impor.import_jadwal(con, pid, data, mode=mode)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    except impor.ImportDataError as exc:
        flash(f"Import jadwal gagal: {exc}")
        return redirect(url_for("admin_import") + "#jadwal")
    flash(f"Import jadwal selesai ke periode #{pid}: "
          f"{stats['sel_diproses']} sel diproses, "
          f"{stats['sel_dihapus']} sel lama dihapus."
          + _ringkas_warning(stats))
    return redirect(url_for("admin_import") + "#jadwal")


# ------------------------------------- admin: plot mengajar mingguan --
def hitung_ulang_jam(con, gid, pid=None):
    """jumlah_jam_plot = total plot mingguan + tugas tambahan (periode)."""
    pid = pid or periode_id(con)
    plot = con.execute("SELECT COALESCE(SUM(jam),0) FROM plot_jam "
                       "WHERE guru_id=? AND periode_id=?",
                       (gid, pid)).fetchone()[0]
    tugas = con.execute("SELECT COALESCE(SUM(jam),0) FROM tugas_tambahan "
                        "WHERE guru_id=? AND periode_id=?",
                        (gid, pid)).fetchone()[0]
    con.execute("UPDATE guru SET jumlah_jam_plot=? WHERE id=?",
                (plot + tugas, gid))


@app.route("/admin/plot")
@login_required("admin")
def admin_plot():
    con = get_db()
    pid = periode_id(con)
    gurus = [dict(r) for r in con.execute(
        "SELECT id, kode, nama, status FROM guru "
        "ORDER BY CASE status WHEN 'aktif' THEN 0 ELSE 1 END, kode")]
    mapels = [dict(r) for r in con.execute(
        "SELECT id, nama FROM mapel ORDER BY nama")]
    rombels = [dict(r) for r in con.execute(
        "SELECT id, kode, tingkat, nomor FROM rombel "
        "ORDER BY tingkat, nomor")]

    gid = request.args.get("guru_id", type=int)
    guru = plots = total_plot = None
    sk = tugas_rows = None
    # data untuk tabel Excel-style
    tabel_mapels = []   # list nama mapel unik (baris)
    tabel_rombels = []  # list rombel (kolom)
    tabel_data = {}     # {(nama_mapel, kode_rombel): {"jam":n,"mid":x,"rid":y}}
    tingkat_span = {}   # {tingkat: jumlah kolom} untuk header grup
    row_totals = {}
    col_totals = {}
    grand_total = 0

    if gid:
        gr = con.execute("SELECT * FROM guru WHERE id=?", (gid,)).fetchone()
        guru = dict(gr) if gr else None
        plots = [dict(r) for r in con.execute(
            """SELECT p.jam, m.nama AS mapel, r.kode AS rombel,
                      r.tingkat, r.nomor,
                      p.mapel_id, p.rombel_id, m.id AS mid, r.id AS rid
                 FROM plot_jam p
                 JOIN mapel m ON m.id=p.mapel_id
                 JOIN rombel r ON r.id=p.rombel_id
                WHERE p.guru_id=? AND p.periode_id=?
                ORDER BY r.tingkat, r.nomor, m.nama""",
            (gid, pid))]
        total_plot = sum(p["jam"] for p in plots)
        sk = con.execute(
            "SELECT COALESCE(SUM(jam),0) FROM tugas_tambahan "
            "WHERE guru_id=? AND periode_id=?", (gid, pid)).fetchone()[0]
        tugas_rows = [dict(r) for r in con.execute(
            "SELECT kategori, jam FROM tugas_tambahan "
            "WHERE guru_id=? AND periode_id=? ORDER BY kategori",
            (gid, pid))]

        # Kumpulkan mapel unik (urut abjad) & rombel yang relevan dengan guru ini
        _mapel_set = []
        _rombel_set = []
        _rombel_seen = set()
        for p in plots:
            if p["mapel"] not in _mapel_set:
                _mapel_set.append(p["mapel"])
            if p["rombel"] not in _rombel_seen:
                _rombel_seen.add(p["rombel"])
                _rombel_set.append({"kode": p["rombel"], "tingkat": p["tingkat"],
                                    "nomor": p["nomor"], "rid": p["rid"]})
            tabel_data[(p["mapel"], p["rombel"])] = {
                "jam": p["jam"], "mid": p["mid"], "rid": p["rid"]
            }

        # Urutkan rombel: tingkat X→XI→XII, lalu nomor
        _tingkat_order = {"X": 0, "XI": 1, "XII": 2}
        _rombel_set.sort(key=lambda r: (_tingkat_order.get(r["tingkat"], 9), r["nomor"]))
        tabel_mapels = sorted(_mapel_set)
        tabel_rombels = _rombel_set

        # Hitung span per tingkat untuk header
        from collections import OrderedDict
        _span = OrderedDict()
        for rb in tabel_rombels:
            _span[rb["tingkat"]] = _span.get(rb["tingkat"], 0) + 1
        tingkat_span = _span

        # Hitung total baris (per mapel) & total kolom (per rombel) di Python
        # row_totals[mapel_nama] = jumlah jam semua kelas
        row_totals = {}
        for mapel_nama in tabel_mapels:
            row_totals[mapel_nama] = sum(
                tabel_data[(mapel_nama, rb["kode"])]["jam"]
                for rb in tabel_rombels
                if (mapel_nama, rb["kode"]) in tabel_data
            )
        # col_totals[kode_rombel] = jumlah jam semua mapel
        col_totals = {}
        for rb in tabel_rombels:
            col_totals[rb["kode"]] = sum(
                tabel_data[(m, rb["kode"])]["jam"]
                for m in tabel_mapels
                if (m, rb["kode"]) in tabel_data
            )
        grand_total = sum(row_totals.values())

    guru_kepsek = bool(gid and gid in _guru_ids_kategori(
        con, pid, KATEGORI_KEPSEK))
    guru_manajemen = bool(gid and gid in _guru_ids_kategori(
        con, pid, KATEGORI_MANAJEMEN))
    return render_template("admin_plot.html", gurus=gurus, guru=guru,
                           guru_kepsek=guru_kepsek,
                           guru_manajemen=guru_manajemen,
                           plots=plots or [], total_plot=total_plot,
                           tugas_total=sk, tugas_rows=tugas_rows or [],
                           mapels=mapels, rombels=rombels,
                           ada_guru=bool(gurus), ada_mapel=bool(mapels),
                           ada_kelas=bool(rombels),
                           tabel_mapels=tabel_mapels,
                           tabel_rombels=tabel_rombels,
                           tabel_data=tabel_data,
                           tingkat_span=tingkat_span,
                           row_totals=row_totals,
                           col_totals=col_totals,
                           grand_total=grand_total)


@app.route("/admin/plot/aksi", methods=["POST"])
@login_required("admin")
def admin_plot_aksi():
    con = get_db()
    pid = periode_id(con)
    gid = request.form.get("guru_id", type=int)
    aksi = request.form.get("aksi", "")
    if not gid or not con.execute("SELECT 1 FROM guru WHERE id=?",
                                  (gid,)).fetchone():
        flash("Guru tidak ditemukan.")
        return redirect(url_for("admin_plot"))

    if aksi in ("tambah", "ubah"):
        if gid in _guru_ids_kategori(con, pid, KATEGORI_KEPSEK):
            flash("Kepala Sekolah tidak mendapat tugas mengajar; plot "
                  "mengajar tidak bisa ditambahkan.")
            return redirect(url_for("admin_plot", guru_id=gid))

    if aksi in ("tambah", "ubah"):
        mid = request.form.get("mapel_id", type=int)
        rid = request.form.get("rombel_id", type=int)
        jam = request.form.get("jam", type=int)
        m = con.execute("SELECT nama FROM mapel WHERE id=?", (mid,)).fetchone()
        r = con.execute("SELECT kode FROM rombel WHERE id=?", (rid,)).fetchone()
        if not m or not r or not jam or jam < 1 or jam > 20:
            flash("Mapel, kelas, dan jam (1-20) harus valid.")
            return redirect(url_for("admin_plot", guru_id=gid))
        if aksi == "tambah":
            ada = con.execute(
                "SELECT 1 FROM plot_jam WHERE periode_id=? AND guru_id=? "
                "AND mapel_id=? AND rombel_id=?",
                (pid, gid, mid, rid)).fetchone()
            if ada:
                flash(f"Plot {m['nama']} untuk kelas {r['kode']} "
                      "sudah ada — edit baris yang ada atau ubah jamnya saja.")
                return redirect(url_for("admin_plot", guru_id=gid))
            con.execute(
                "INSERT INTO plot_jam "
                "(periode_id, guru_id, mapel_id, rombel_id, jam) "
                "VALUES (?,?,?,?,?)", (pid, gid, mid, rid, jam))
            if not con.execute(
                    "SELECT 1 FROM guru_mapel WHERE guru_id=? AND mapel_id=?",
                    (gid, mid)).fetchone():
                urut = con.execute(
                    "SELECT COALESCE(MAX(urutan),0)+1 FROM guru_mapel "
                    "WHERE guru_id=?", (gid,)).fetchone()[0]
                con.execute("INSERT INTO guru_mapel (guru_id, mapel_id, urutan) "
                            "VALUES (?,?,?)", (gid, mid, urut))
            hitung_ulang_jam(con, gid)
            con.commit()
            flash(f"Plot {m['nama']} kelas {r['kode']} ({jam} jam) "
                  "ditambahkan & jumlah jam guru dihitung ulang.")
        else:
            con.execute(
                "UPDATE plot_jam SET jam=? WHERE periode_id=? AND guru_id=? "
                "AND mapel_id=? AND rombel_id=?",
                (jam, pid, gid, mid, rid))
            hitung_ulang_jam(con, gid)
            con.commit()
            flash(f"Plot {m['nama']} kelas {r['kode']} diubah menjadi "
                  f"{jam} jam.")
    elif aksi == "hapus":
        mid = request.form.get("mapel_id", type=int)
        rid = request.form.get("rombel_id", type=int)
        con.execute("DELETE FROM plot_jam WHERE periode_id=? AND guru_id=? "
                    "AND mapel_id=? AND rombel_id=?",
                    (pid, gid, mid, rid))
        hitung_ulang_jam(con, gid)
        con.commit()
        flash("Plot dihapus & jumlah jam guru dihitung ulang.")
    return redirect(url_for("admin_plot", guru_id=gid))


# ---------------------------------------------- admin: preview jadwal --
@app.route("/admin/preview")
@login_required("admin")
def admin_preview():
    con = get_db()
    rombels = [dict(r) for r in con.execute(
        "SELECT kode FROM rombel ORDER BY tingkat, nomor")]
    gurus = [dict(r) for r in con.execute(
        "SELECT id, kode, nama FROM guru "
        "ORDER BY CASE status WHEN 'aktif' THEN 0 ELSE 1 END, kode")]
    return render_template("admin_preview.html", rombels=rombels, gurus=gurus)


@app.route("/admin/preview/rombel/<kode>")
@login_required("admin")
def preview_rombel(kode):
    con = get_db()
    pid = periode_id(con)
    rombel = con.execute("SELECT * FROM rombel WHERE kode=?",
                         (kode,)).fetchone()
    if not rombel:
        flash("Rombel tidak ditemukan.")
        return redirect(url_for("admin_preview"))
    grid = {}
    for r in con.execute(
            """SELECT j.hari, j.jam_ke, g.kode AS kode_guru, g.nama AS guru,
                      m.nama AS mapel
                 FROM jadwal_ajar j
                 LEFT JOIN guru g ON g.id=j.guru_id
                 LEFT JOIN mapel m ON m.id=j.mapel_id
                WHERE j.rombel_id=? AND j.periode_id=?""",
                (rombel["id"], pid)):
        grid[(r["hari"], r["jam_ke"])] = dict(r)
    waktu = [dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")]
    return render_template("preview.html", pas="rombel", judul=rombel["kode"],
                           grid=grid, waktu=waktu, hari=HARI)


@app.route("/admin/preview/guru/<int:gid>")
@login_required("admin")
def preview_guru(gid):
    con = get_db()
    pid = periode_id(con)
    g = con.execute("SELECT * FROM guru WHERE id=?", (gid,)).fetchone()
    if not g:
        flash("Guru tidak ditemukan.")
        return redirect(url_for("admin_preview"))
    grid = {}
    for r in con.execute(
            """SELECT j.hari, j.jam_ke, r.kode AS rombel, m.nama AS mapel,
                      w.jam_mulai, w.jam_selesai
                 FROM jadwal_ajar j
                 JOIN rombel r ON r.id=j.rombel_id
                 LEFT JOIN mapel m ON m.id=j.mapel_id
                 LEFT JOIN waktu_pelajaran w ON w.jam_ke=j.jam_ke
                WHERE j.guru_id=? AND j.periode_id=?""", (gid, pid)):
        grid[(r["hari"], r["jam_ke"])] = dict(r)
    waktu = [dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")]
    return render_template("preview.html", pas="guru",
                           judul=f"{g['kode']} — {g['nama']}", grid=grid,
                           waktu=waktu, hari=HARI)


@app.route("/admin/preview/piket")
@login_required("admin")
def preview_piket():
    con = get_db()
    pid = periode_id(con)
    waktu = {r["jam_ke"]: dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")}
    grid = {}
    for r in con.execute(
            """SELECT p.hari, p.jam_ke, g.kode
                 FROM jadwal_piket p
                 JOIN guru g ON g.id = p.guru_id
                WHERE p.periode_id=?
                ORDER BY p.hari, p.jam_ke, g.kode""", (pid,)):
        grid.setdefault((r["hari"], r["jam_ke"]), []).append(r["kode"])
    gurus = [dict(r) for r in con.execute(
        "SELECT kode, nama FROM guru ORDER BY kode")]
    identitas = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    return render_template("preview_piket.html", grid=grid, waktu=waktu,
                           hari=HARI, slot_maks=SLOT_MAKS_PIKET,
                           gurus=gurus, identitas=identitas)


@app.route("/admin/preview/ajar")
@login_required("admin")
def preview_ajar():
    con = get_db()
    pid = periode_id(con)
    rombels = [dict(r) for r in con.execute(
        "SELECT id, kode, tingkat FROM rombel ORDER BY tingkat, nomor")]
    if not rombels:
        flash("Belum ada kelas untuk dicetak.")
        return redirect(url_for("admin_preview"))
    grid = {}
    for r in con.execute(
            """SELECT j.hari, j.jam_ke, j.rombel_id,
                      COALESCE(g.kode, j.kode_guru, '') AS kode
                 FROM jadwal_ajar j
                 LEFT JOIN guru g ON g.id=j.guru_id
                WHERE j.periode_id=?""", (pid,)):
        grid[(r["hari"], r["jam_ke"], r["rombel_id"])] = r["kode"]
    waktu = {r["jam_ke"]: dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")}
    meta = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    jam1_cells = sum(1 for k in grid if k[0] == "Senin" and k[1] == 1)
    jam1_aktif = meta.get("generate_jam1_senin", "1") != "0" or jam1_cells > 0

    tiers = []
    for t in ("X", "XI", "XII"):
        n = sum(1 for rb in rombels if rb["tingkat"] == t)
        if n:
            tiers.append({"tingkat": t, "n": n})

    def fmt_waktu(jam_ke):
        w = waktu.get(jam_ke) or {}
        mulai = (w.get("jam_mulai") or "").replace(":", ".")
        selesai = (w.get("jam_selesai") or "").replace(":", ".")
        return (mulai + " - " + selesai).strip(" -")

    bands = []
    for day in HARI:
        maks = SLOT_MAKS[day]
        rows = []
        for jam in range(1, maks + 1):
            codes = [grid.get((day, jam, rb["id"])) or "" for rb in rombels]
            rows.append({
                "jam": jam,
                "waktu": fmt_waktu(jam),
                "codes": codes,
                "merged": (day == "Senin" and jam == 1 and not jam1_aktif),
            })
        bands.append({"day": day, "span": maks, "rows": rows})

    gurus = [dict(r) for r in con.execute(
        """SELECT DISTINCT g.kode, g.nama
             FROM jadwal_ajar j JOIN guru g ON g.id=j.guru_id
            WHERE j.periode_id=? ORDER BY g.kode""", (pid,))]
    identitas = {r["kunci"]: r["nilai"] for r in con.execute(
        "SELECT kunci, nilai FROM meta")}
    return render_template("preview_ajar.html", bands=bands, tiers=tiers,
                           rombels=rombels, gurus=gurus,
                           identitas=identitas)


# --------------------------------------------- admin: validasi jadwal --
@app.route("/admin/validasi")
@login_required("admin")
def admin_validasi():
    con = get_db()
    pid = periode_id(con)
    hasil = {}

    # 1) guru terjadwal di dua rombel pada hari+jam yang sama
    hasil["konflik"] = [dict(r) for r in con.execute(
        """SELECT a.hari, a.jam_ke, g.kode, g.nama,
                  GROUP_CONCAT(r.kode) AS rombel_set
             FROM jadwal_ajar a
             JOIN guru g ON g.id=a.guru_id
             JOIN rombel r ON r.id=a.rombel_id
            WHERE a.periode_id=?
            GROUP BY a.hari, a.jam_ke, a.guru_id
           HAVING COUNT(*) > 1""", (pid,))]

    # 2) sel yang seharusnya ada tapi kosong
    rombels = [dict(r) for r in con.execute(
        "SELECT id, kode FROM rombel ORDER BY tingkat, nomor")]
    terisi = {(r["rombel_id"], r["hari"], r["jam_ke"]) for r in con.execute(
        "SELECT rombel_id, hari, jam_ke FROM jadwal_ajar "
        "WHERE periode_id=?", (pid,))}
    kosong = []
    for rb in rombels:
        for hari, maks in SLOT_MAKS.items():
            for jam in range(1, maks + 1):
                if (rb["id"], hari, jam) not in terisi:
                    kosong.append(f"{rb['kode']} — {hari} jam {jam}")
    hasil["kosong"] = sorted(kosong)

    # 3) sel jadwal tanpa guru dikenal (guru_id NULL / bukan row guru)
    hasil["kode_lepas"] = [dict(r) for r in con.execute(
        """SELECT hari, jam_ke, kode_guru, r.kode AS rombel
             FROM jadwal_ajar j JOIN rombel r ON r.id=j.rombel_id
            WHERE j.periode_id=? AND (j.guru_id IS NULL OR NOT EXISTS
                  (SELECT 1 FROM guru g WHERE g.id=j.guru_id))""", (pid,))]

    # 4) guru pensiun yang masih terjadwal (perlu penggantian)
    hasil["pensiun_terjadwal"] = [dict(r) for r in con.execute(
        """SELECT DISTINCT g.kode, g.nama, COUNT(*) AS n_sel
             FROM jadwal_ajar j JOIN guru g ON g.id=j.guru_id
            WHERE j.periode_id=? AND g.status='pensiun'
            GROUP BY g.id""", (pid,))]

    # 5) guru terjadwal di rombel yang tidak ada di plot SK
    hasil["bukan_plot"] = [dict(r) for r in con.execute(
        """SELECT DISTINCT g.kode, g.nama, r.kode AS rombel
             FROM jadwal_ajar j
             JOIN guru g ON g.id=j.guru_id
             JOIN rombel r ON r.id=j.rombel_id
            WHERE j.periode_id=?
              AND NOT EXISTS (SELECT 1 FROM plot_jam p
                               WHERE p.periode_id=j.periode_id
                                 AND p.guru_id=j.guru_id
                                 AND p.rombel_id=j.rombel_id)""", (pid,))]

    # 6) selisih jumlah jam terjadwal vs plot SK per guru
    hasil["selisih"] = [dict(r) for r in con.execute(
        """WITH jad AS (SELECT guru_id, COUNT(*) n FROM jadwal_ajar
                        WHERE periode_id=? AND guru_id IS NOT NULL
                        GROUP BY guru_id),
              plt AS (SELECT guru_id, SUM(jam) n FROM plot_jam
                       WHERE periode_id=? GROUP BY guru_id)
           SELECT g.kode, g.nama, COALESCE(plt.n,0) AS plot,
                  COALESCE(jad.n,0) AS jadwal, g.status
             FROM guru g
             LEFT JOIN jad ON jad.guru_id = g.id
             LEFT JOIN plt ON plt.guru_id = g.id
            WHERE COALESCE(plt.n,0) <> COALESCE(jad.n,0)
            ORDER BY g.kode""", (pid, pid))]

    # 7) kuota plot terlampaui: jam terjadwal > jam plot per (guru,mapel,kelas)
    hasil["lebih"] = [dict(r) for r in con.execute(
        """SELECT g.kode, g.nama, m.nama AS mapel, r.kode AS rombel,
                  p.jam AS plot, COUNT(j.id) AS jadwal
             FROM plot_jam p
             JOIN guru g ON g.id=p.guru_id
             JOIN mapel m ON m.id=p.mapel_id
             JOIN rombel r ON r.id=p.rombel_id
             JOIN jadwal_ajar j ON j.periode_id=p.periode_id
                               AND j.guru_id=p.guru_id
                               AND j.mapel_id=p.mapel_id
                               AND j.rombel_id=p.rombel_id
            WHERE p.periode_id=?
            GROUP BY p.periode_id, p.guru_id, p.mapel_id, p.rombel_id
           HAVING COUNT(j.id) > p.jam
            ORDER BY g.kode, m.nama""", (pid,))]

    # 8) piket yang bentrok dengan jam mengajar (misal jadwal diubah setelahnya)
    hasil["piket_bentrok"] = [dict(r) for r in con.execute(
        """SELECT p.hari, p.jam_ke, g.kode, g.nama, r.kode AS rombel
             FROM jadwal_piket p
             JOIN guru g ON g.id=p.guru_id
             JOIN jadwal_ajar j ON j.periode_id=p.periode_id
                               AND j.guru_id=p.guru_id
                               AND j.hari=p.hari
                               AND j.jam_ke=p.jam_ke
             JOIN rombel r ON r.id=j.rombel_id
            WHERE p.periode_id=?""", (pid,))]

    return render_template("validasi.html", hasil=hasil, hari=HARI,
                           slot_maks=SLOT_MAKS)


# --------------------------------------------- admin: jadwal piket ------
SLOT_MAKS_PIKET = SLOT_MAKS


@app.route("/admin/piket")
@login_required("admin")
def admin_piket():
    con = get_db()
    pid = periode_id(con)
    # Konversi sqlite3.Row -> dict agar Jinja2 dapat akses via .attr
    waktu = {r["jam_ke"]: dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")}

    # Grid piket saat ini: {(hari, jam_ke): [dict, ...]}
    grid_piket = {}
    for r in con.execute(
            f"""SELECT p.hari, p.jam_ke, p.id AS piket_id, p.catatan,
                      g.id AS gid, g.kode, g.nama
                 FROM jadwal_piket p
                 JOIN guru g ON g.id = p.guru_id
                WHERE p.periode_id=? AND NOT EXISTS (
                      SELECT 1 FROM tugas_tambahan t
                       WHERE t.periode_id=p.periode_id AND t.guru_id=g.id
                         AND {_kondisi_piket_dilarang('t')})
                ORDER BY p.hari, p.jam_ke, g.kode""", (pid,)):
        grid_piket.setdefault((r["hari"], r["jam_ke"]), []).append(dict(r))

    # Busy slots per guru dari jadwal_ajar: {guru_id: {(hari, jam_ke)}}
    busy = {}
    for r in con.execute(
            "SELECT guru_id, hari, jam_ke FROM jadwal_ajar "
            "WHERE periode_id=? AND guru_id IS NOT NULL", (pid,)):
        busy.setdefault(r["guru_id"], set()).add((r["hari"], r["jam_ke"]))

    # Guru tersedia per slot: list of dict agar Jinja2 bisa pakai .id .kode .nama
    gurus_all = [dict(r) for r in con.execute(
        f"""SELECT id, kode, nama FROM guru
            WHERE status='aktif' AND id NOT IN
                  (SELECT guru_id FROM tugas_tambahan
                    WHERE periode_id=?
                      AND {_kondisi_piket_dilarang()})
            ORDER BY kode""", (pid,))]

    mgmp_guru = _mgmp_guru(con, pid)

    # Ringkasan beban piket per guru (jumlah slot)
    beban = {}
    for (hari, jam_ke), rows in grid_piket.items():
        for r in rows:
            beban[r["kode"]] = beban.get(r["kode"], 0) + 1

    # Untuk masing-masing slot tampilkan daftar guru yang bisa ditambah piket
    # beserta indikator berapa guru yang tersedia / sedang mengajar / MGMP.
    tersedia = {}
    mengajar_n = {}
    mgmp_n = {}
    for hari, maks in SLOT_MAKS_PIKET.items():
        for jam_ke in range(1, maks + 1):
            piket_gids = {
                r["gid"]
                for r in grid_piket.get((hari, jam_ke), [])
            }
            avail = []
            n_mengajar = 0
            n_mgmp = 0
            for g in gurus_all:
                if (hari, jam_ke) in busy.get(g["id"], set()):
                    n_mengajar += 1
                elif g["id"] in piket_gids:
                    continue
                elif _terkena_mgmp(mgmp_guru, g["id"], hari, jam_ke):
                    n_mgmp += 1
                else:
                    avail.append(g)
            tersedia[(hari, jam_ke)] = avail
            mengajar_n[(hari, jam_ke)] = n_mengajar
            mgmp_n[(hari, jam_ke)] = n_mgmp

    jadwal_n = con.execute(
        "SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=?",
        (pid,)).fetchone()[0]

    return render_template(
        "admin_piket.html",
        hari=HARI,
        slot_maks=SLOT_MAKS_PIKET,
        waktu=waktu,
        grid_piket=grid_piket,
        tersedia=tersedia,
        mengajar_n=mengajar_n,
        mgmp_n=mgmp_n,
        total_guru=len(gurus_all),
        beban=beban,
        jadwal_n=jadwal_n,
    )


@app.route("/admin/piket/aksi", methods=["POST"])
@login_required("admin")
def admin_piket_aksi():
    con = get_db()
    pid = periode_id(con)
    aksi = request.form.get("aksi")
    hari = request.form.get("hari")
    jam_ke = request.form.get("jam_ke", type=int)

    if aksi == "tambah":
        guru_id = request.form.get("guru_id", type=int)
        catatan = request.form.get("catatan", "").strip() or None
        if not guru_id or hari not in HARI or not jam_ke:
            flash("Data tidak lengkap.")
            return redirect(url_for("admin_piket"))

        gp = con.execute("SELECT kode FROM guru WHERE id=?",
                         (guru_id,)).fetchone()
        if not gp or guru_id in _guru_ids_kategori(
                con, pid, KATEGORI_PIKET_DILARANG):
            flash("Kepala Sekolah dan Tim Manajemen tidak mendapat tugas "
                  "piket.")
            return redirect(url_for("admin_piket"))

        # Cek konflik: guru sedang mengajar pada slot ini
        konflik = con.execute(
            "SELECT r.kode FROM jadwal_ajar j "
            "JOIN rombel r ON r.id = j.rombel_id "
            "WHERE j.periode_id=? AND j.guru_id=? AND j.hari=? "
            "AND j.jam_ke=?",
            (pid, guru_id, hari, jam_ke)).fetchall()
        if konflik:
            kls = ", ".join(r["kode"] for r in konflik)
            g = con.execute("SELECT kode FROM guru WHERE id=?",
                            (guru_id,)).fetchone()
            flash(f"Tidak bisa: {g['kode']} sedang mengajar di kelas {kls} "
                  f"pada {hari} jam {jam_ke}.")
            return redirect(url_for("admin_piket"))

        # Cek konflik MGMP: pada hari MGMP guru tidak boleh piket setelah
        # batas jam mengajar MGMP mapelnya.
        mgmp_guru = _mgmp_guru(con, pid)
        maks_mgmp = _mgmp_maks_hari(mgmp_guru, guru_id, hari)
        if maks_mgmp is not None and jam_ke > maks_mgmp:
            g = con.execute("SELECT kode FROM guru WHERE id=?",
                            (guru_id,)).fetchone()
            flash(f"Tidak bisa: {g['kode']} mengikuti MGMP pada hari {hari} "
                  f"setelah jam {maks_mgmp}.")
            return redirect(url_for("admin_piket"))

        # Cek sudah terdaftar piket slot ini
        ada = con.execute(
            "SELECT 1 FROM jadwal_piket WHERE periode_id=? AND hari=? "
            "AND jam_ke=? AND guru_id=?",
            (pid, hari, jam_ke, guru_id)).fetchone()
        if ada:
            g = con.execute("SELECT kode FROM guru WHERE id=?",
                            (guru_id,)).fetchone()
            flash(f"{g['kode']} sudah terdaftar piket {hari} jam {jam_ke}.")
            return redirect(url_for("admin_piket"))

        con.execute(
            "INSERT INTO jadwal_piket "
            "(periode_id, hari, jam_ke, guru_id, catatan) "
            "VALUES (?,?,?,?,?)", (pid, hari, jam_ke, guru_id, catatan))
        con.commit()
        g = con.execute("SELECT kode, nama FROM guru WHERE id=?",
                        (guru_id,)).fetchone()
        flash(f"{g['kode']} — {g['nama']} ditambahkan piket {hari} jam {jam_ke}.")

    elif aksi == "hapus":
        piket_id = request.form.get("piket_id", type=int)
        if not piket_id:
            flash("ID piket tidak valid.")
            return redirect(url_for("admin_piket"))
        row = con.execute(
            "SELECT p.hari, p.jam_ke, g.kode FROM jadwal_piket p "
            "JOIN guru g ON g.id=p.guru_id "
            "WHERE p.id=? AND p.periode_id=?",
            (piket_id, pid)).fetchone()
        con.execute("DELETE FROM jadwal_piket WHERE id=? AND periode_id=?",
                    (piket_id, pid))
        con.commit()
        if row:
            flash(f"{row['kode']} dihapus dari piket {row['hari']} jam {row['jam_ke']}.")

    elif aksi == "hapus_slot":
        # Hapus semua guru piket pada satu slot
        if hari not in HARI or not jam_ke:
            flash("Slot tidak valid.")
            return redirect(url_for("admin_piket"))
        n = con.execute(
            "SELECT COUNT(*) FROM jadwal_piket "
            "WHERE periode_id=? AND hari=? AND jam_ke=?",
            (pid, hari, jam_ke)).fetchone()[0]
        con.execute("DELETE FROM jadwal_piket "
                    "WHERE periode_id=? AND hari=? AND jam_ke=?",
                    (pid, hari, jam_ke))
        con.commit()
        flash(f"Slot {hari} jam {jam_ke} dikosongkan ({n} guru dihapus).")

    return redirect(url_for("admin_piket"))


@app.route("/admin/piket/auto", methods=["POST"])
@login_required("admin")
def admin_piket_auto():
    """Generate jadwal piket otomatis per hari.

    Strategi:
    - Untuk tiap slot (hari, jam_ke), pilih guru aktif yang tidak mengajar
      & belum punya piket di slot tersebut, prioritaskan guru dengan beban
      piket paling sedikit.
    - Jumlah guru piket per slot = target dari form (default 2).
    - Slot yang sudah terisi cukup dilewati.
    """
    con = get_db()
    pid = periode_id(con)
    target = request.form.get("target_per_slot", type=int, default=2)
    target = max(1, min(target, 10))
    ganti = request.form.get("ganti_semua") == "1"

    if ganti:
        con.execute("DELETE FROM jadwal_piket WHERE periode_id=?", (pid,))
        con.commit()

    # Kepsek, wakil kepsek, & semua tim manajemen tidak boleh bertugas piket.
    kondisi = _kondisi_piket_dilarang()
    con.execute(
        f"""DELETE FROM jadwal_piket WHERE periode_id=? AND guru_id IN
               (SELECT guru_id FROM tugas_tambahan WHERE periode_id=?
                 AND {kondisi})""",
        (pid, pid))

    # Guru yang seharusnya MGMP pada hari+jam tertentu juga tidak boleh piket.
    mgmp_guru = _mgmp_guru(con, pid)
    dihapus_mgmp = 0
    for r in con.execute(
            "SELECT id, guru_id, hari, jam_ke FROM jadwal_piket "
            "WHERE periode_id=?", (pid,)).fetchall():
        if _terkena_mgmp(mgmp_guru, r["guru_id"], r["hari"], r["jam_ke"]):
            con.execute("DELETE FROM jadwal_piket WHERE id=?", (r["id"],))
            dihapus_mgmp += 1
    con.commit()

    gurus_aktif = con.execute(
        f"""SELECT id, kode FROM guru WHERE status='aktif' AND id NOT IN
               (SELECT guru_id FROM tugas_tambahan WHERE periode_id=?
                 AND {kondisi})
            ORDER BY kode""", (pid,)
    ).fetchall()

    # busy: {guru_id: {(hari, jam_ke)}} dari jadwal_ajar
    busy = {}
    for r in con.execute(
            "SELECT guru_id, hari, jam_ke FROM jadwal_ajar "
            "WHERE periode_id=? AND guru_id IS NOT NULL", (pid,)):
        busy.setdefault(r["guru_id"], set()).add((r["hari"], r["jam_ke"]))

    # beban piket saat ini
    beban = {g["id"]: 0 for g in gurus_aktif}
    for r in con.execute(
            "SELECT guru_id, COUNT(*) n FROM jadwal_piket "
            "WHERE periode_id=? GROUP BY guru_id", (pid,)):
        if r["guru_id"] in beban:
            beban[r["guru_id"]] = r["n"]

    added = 0
    for hari, maks in SLOT_MAKS_PIKET.items():
        for jam_ke in range(1, maks + 1):
            # sudah ada berapa piket di slot ini?
            sudah = con.execute(
                "SELECT guru_id FROM jadwal_piket "
                "WHERE periode_id=? AND hari=? AND jam_ke=?",
                (pid, hari, jam_ke)).fetchall()
            sudah_ids = {r["guru_id"] for r in sudah}
            butuh = target - len(sudah_ids)
            if butuh <= 0:
                continue

            # kandidat: tidak mengajar di slot ini, belum piket di slot ini,
            # dan tidak sedang MGMP pada hari+jam tersebut
            kandidat = [
                g for g in gurus_aktif
                if g["id"] not in sudah_ids
                and (hari, jam_ke) not in busy.get(g["id"], set())
                and not _terkena_mgmp(mgmp_guru, g["id"], hari, jam_ke)
            ]
            # urutkan: beban piket paling sedikit dulu
            kandidat.sort(key=lambda g: beban[g["id"]])

            for g in kandidat[:butuh]:
                con.execute(
                    "INSERT OR IGNORE INTO jadwal_piket "
                    "(periode_id, hari, jam_ke, guru_id) VALUES (?,?,?,?)",
                    (pid, hari, jam_ke, g["id"]))
                beban[g["id"]] += 1
                added += 1

    con.commit()
    pesan = (f"Generate otomatis selesai: {added} slot piket ditambahkan "
             f"(target {target} guru/slot).")
    if dihapus_mgmp:
        pesan += (f" {dihapus_mgmp} piket lama dibersihkan karena bentrok "
                  "dengan jadwal MGMP.")
    flash(pesan)
    return redirect(url_for("admin_piket"))


# ---------------------------------------------------------------- guru --
@app.route("/guru")
@login_required("guru")
def guru_dash():
    g = guru_info()
    con = get_db()
    pid = periode_id(con)
    rows = con.execute(
        """SELECT j.hari, j.jam_ke, w.jam_mulai, w.jam_selesai,
                  r.kode AS rombel, m.nama AS mapel
             FROM jadwal_ajar j
             JOIN rombel r ON r.id=j.rombel_id
             LEFT JOIN mapel m ON m.id=j.mapel_id
             LEFT JOIN waktu_pelajaran w ON w.jam_ke=j.jam_ke
            WHERE j.guru_id=? AND j.periode_id=?
            ORDER BY j.urutan_hari, j.jam_ke""", (g["id"], pid)).fetchall()
    grid = {(r["hari"], r["jam_ke"]): dict(r) for r in rows}
    waktu = [dict(r) for r in con.execute(
        "SELECT * FROM waktu_pelajaran ORDER BY jam_ke")]
    plot = [dict(r) for r in con.execute(
        """SELECT p.jam, m.nama AS mapel, r.kode AS rombel
             FROM plot_jam p
             JOIN mapel m ON m.id=p.mapel_id
             JOIN rombel r ON r.id=p.rombel_id
            WHERE p.guru_id=? AND p.periode_id=?
            ORDER BY r.tingkat, r.nomor, m.nama""", (g["id"], pid))]
    total_plot = sum(p["jam"] for p in plot)
    tugas = [dict(r) for r in con.execute(
        "SELECT kategori, jam FROM tugas_tambahan "
        "WHERE guru_id=? AND periode_id=? ORDER BY kategori",
        (g["id"], pid))]
    return render_template("guru.html", guru=g, hari=HARI, waktu=waktu,
                           grid=grid, plot=plot, total_plot=total_plot,
                           tugas=tugas)


@app.route("/guru/password", methods=["POST"])
@login_required("guru")
def guru_password():
    pw1 = request.form["password"]
    pw2 = request.form["password2"]
    if len(pw1) < 6:
        flash("Password minimal 6 karakter.")
    elif pw1 != pw2:
        flash("Konfirmasi password tidak sama.")
    else:
        con = get_db()
        con.execute("UPDATE guru SET password_hash=? WHERE id=?",
                    (generate_password_hash(pw1), session["guru_id"]))
        con.commit()
        flash("Password sudah diubah.")
    return redirect(url_for("guru_dash"))


sinkron_api.register_sync_routes(app, get_db, login_required("admin"))


if __name__ == "__main__":
    init_db()
    app.run(debug=False, use_reloader=False)
