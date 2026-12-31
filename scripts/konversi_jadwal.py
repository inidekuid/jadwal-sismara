# -*- coding: utf-8 -*-
"""
Konversi dua dokumen SMA Negeri 1 Jepara (semester gasal 2026/2027) ke SQLite:
  1) "pembagian plot jam mengajar dikelas.xlsx" (SK Pembagian Tugas Guru)
  2) "Jadwa Ajar 2627 Rilis 3 November 2026.pdf" (Jadwal Ajar Guru)

Output: jadwal_ajar_sman1jepara.db

Tabel:
  meta              : informasi dokumen
  guru              : guru (kode, nama, mapel utama, jumlah jam)
  mapel             : mata pelajaran
  guru_mapel        : relasi guru <-> mapel
  rombel            : 33 rombongan belajar (X.1..XII.11)
  plot_jam          : plot jam ajar (guru, mapel, rombel, jam) dari Excel
  tugas_tambahan    : guru wali, waka, dsb (dari Excel)
  waktu_pelajaran   : slot jam ke- (mulai/selesai)
  jadwal_kegiatan   : kegiatan khusus, misal UPACARA (dari PDF)
  jadwal_ajar       : sel jadwal (hari, jam_ke, rombel, guru) dari PDF
"""
import os
import re
from collections import defaultdict
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter
import pdfplumber
import sqlite3

ROOT = Path(__file__).resolve().parent.parent
SUMBER = ROOT / "local" / "sumber"
DATA = Path(os.environ.get("JADWAL_DATA_DIR", ROOT / "data"))

def _cari(nama):
    for folder in (SUMBER, ROOT):
        p = folder / nama
        if p.exists():
            return p
    return SUMBER / nama

XLSX = _cari("pembagian plot jam mengajar dikelas.xlsx")
PDF = _cari("Jadwa Ajar 2627 Rilis 3 November 2026.pdf")
DB = Path(os.environ.get(
    "JADWAL_DB", DATA / "jadwal_ajar_sman1jepara.db"))

# ---------------------------------------------------------------- Excel ---
wb = openpyxl.load_workbook(XLSX, data_only=True)
ws = wb.active

def clean(s):
    if s is None:
        return None
    s = str(s).replace("\t", " ").replace("\n", " ").strip()
    return re.sub(r" {2,}", " ", s)

# Deret kolom beban kelas: F..P = X.1..X.11, Q..AA = XI.1..XI.11, AB..AL = XII.1..XII.11
LOAD_COLS = {}
for i, col in enumerate(range(column_index_from_string("F"), column_index_from_string("AL") + 1)):
    letter = get_column_letter(col)
    tingkat = "X" if col <= column_index_from_string("P") else ("XI" if col <= column_index_from_string("AA") else "XII")
    no = i + 1 if tingkat == "X" else i + 1 - (11 if tingkat == "XI" else 22)
    LOAD_COLS[letter] = f"{tingkat}.{no}"

DUTY_COLS = {
    "AN": "Guru Wali",
    "AO": "Wali Kelas",
    "AP": "Piket",
    "AQ": "Ko Kokurikuler",
    "AR": "Kepala Sekolah",
    "AS": "Wakil Kepala Sekolah",
    "AT": "Kepala Lab",
    "AU": "Ka Perpus",
    "AV": "Pembina Ekstrakurikuler",
    "AW": "Wali Kelas (Ekuivalensi)",
}

guru_rows = []      # urut: dict(no, kode, nama, uraian, jumlah_sk, mapel, plot{rombel:jam}, rincian{...})
cur = None
skipped_summary = 0
for r in range(11, 117):
    a = ws.cell(r, 1).value
    if isinstance(a, int):
        kode_b = ws.cell(r, 2).value
        kode_c = ws.cell(r, 3).value
        cur = {
            "no": a,
            "kode": (kode_b or kode_c or "").strip(),
            "nama": clean(ws.cell(r, 4).value),
            "uraian": clean(ws.cell(r, 35).value),
            "jumlah_sk": ws.cell(r, 50).value,
            "mapels": [],
            "plot": {},       # (mapel, rombel) -> jam
            "rincian": {},    # kategori -> jam
        }
        guru_rows.append(cur)
    # baris tambahan selanjutnya (mapel kedua / baris gabungan)
    else:
        e = ws.cell(r, 5).value
        if e is None:
            continue

    # Toggle gabungan (entri kedua guru yang sama, mapel digabung) dilewati.
    e_raw = str(ws.cell(r, 5).value).strip() if ws.cell(r, 5).value is not None else None
    if cur is None or e_raw is None:
        continue
    if "\n" in e_raw or ("," in e_raw and any(
            clean(p) in cur["mapels"] for p in e_raw.split(","))):
        skipped_summary += 1
        continue

    # Kumpulkan plot jam mapel pada baris ini
    mapel = clean(ws.cell(r, 5).value)

    if mapel not in cur["mapels"]:
        cur["mapels"].append(mapel)
    for letter, rombel in LOAD_COLS.items():
        v = ws.cell(r, column_index_from_string(letter)).value
        if isinstance(v, (int, float)) and v > 0:
            cur["plot"][(mapel, rombel)] = cur["plot"].get((mapel, rombel), 0) + int(v)
    for letter, kategori in DUTY_COLS.items():
        v = ws.cell(r, column_index_from_string(letter)).value
        if isinstance(v, (int, float)) and v > 0:
            cur["rincian"][kategori] = cur["rincian"].get(kategori, 0) + int(v)

print(f"[xlsx] guru   : {len(guru_rows)}")
print(f"[xlsx] plot   : {sum(len({k[1] for k in g['plot']}) for g in guru_rows)} (guru,rombel) unik")

# ----------------------------------------------------------------- PDF ---
with pdfplumber.open(PDF) as pdf:
    page = pdf.pages[0]
    pdf_text = page.extract_text() or ""
    table = page.extract_tables()[0]

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
HARI_NO = {h: i + 1 for i, h in enumerate(HARI)}
class_codes = [c for c in table[1][3:] if c]  # X.1 .. XII.11

jadwal_cells = []      # (hari, jam_ke, mulai, selesai, rombel, kode_guru)
kegiatan = []          # (hari, scope, nama) ; scope = X/XI/XII ('UPACARA')
waktu_slot = {}        # jam_ke -> (mulai, selesai)
empty_cells = 0
current_day = None
for row in table[2:]:
    if row[0] and str(row[0]).strip():
        name = str(row[0]).strip()[::-1]  # "nineS" -> "Senin"
        if name in HARI:
            current_day = name
    if current_day is None:
        continue
    # Baris kegiatan khusus (UPACARA) sebelum jam 1
    if row[1] in (None, "") and row[2] in (None, ""):
        for offset, tingkat in ((3, "X"), (14, "XI"), (25, "XII")):
            val = row[offset]
            if val and str(val).strip():
                kegiatan.append((current_day, tingkat, str(val).strip()))
        continue
    jam_ke = int(row[1])
    waktu = (row[2] or "").strip()
    if waktu and " - " in waktu:
        m, s = [x.strip().replace(".", ":") for x in waktu.split(" - ", 1)]
        if jam_ke in waktu_slot and waktu_slot[jam_ke] != (m, s):
            print(f"[pdf] WAKTU tidak konsisten jam {jam_ke}: {waktu_slot[jam_ke]} vs {(m, s)}")
        waktu_slot[jam_ke] = (m, s)
    for i, kode in enumerate(class_codes):
        val = (row[3 + i] or "").strip() if len(row) > 3 + i else ""
        if val:
            jadwal_cells.append((current_day, jam_ke, m, s, val, kode))
        else:
            empty_cells += 1

m_berlaku = re.search(r"Jadwal berlaku mulai ([^\r\n]+)", pdf_text)
berlaku_mulai = clean(m_berlaku.group(1)) if m_berlaku else None
m_kepsek = re.search(r"Kepala Sekolah,\s*(?:\r?\n)+(.+?)\s*(?:\r?\n)+NIP (\d+)", pdf_text)
kepsek_nama, kepsek_nip = (clean(m_kepsek.group(1)), m_kepsek.group(2)) if m_kepsek else (None, None)
m_ttd = re.search(r"(Jepara, \d+ [A-Za-z]+ \d{4})", pdf_text)
ttd_tanggal = clean(m_ttd.group(1)) if m_ttd else None

sk_nomor = clean(ws.cell(3, 4).value or "")
sk_nomor = sk_nomor.lstrip(":").strip() if sk_nomor else None

print(f"[pdf] sel jadwal: {len(jadwal_cells)} (kosong: {empty_cells})," 
      f" slot waktu: {len(waktu_slot)}, kegiatan: {len(kegiatan)}")

# ------------------------------------------------------- penyelesaian mapel
rombel_plot = defaultdict(list)   # (kode_guru, rombel) -> [(mapel, jam, urutan_mapel)]
for g in guru_rows:
    for (mapel, rombel), jam in g["plot"].items():
        rombel_plot[(g["kode"], rombel)].append((mapel, jam, g["mapels"].index(mapel)))

ambiguous = defaultdict(int)      # (kode, rombel) -> jumlah sel jadwal
guru_unknown = defaultdict(int)
cell_mapel_null = 0
for (hari, jam_ke, m, s, kode, rombel) in jadwal_cells:
    opts = rombel_plot.get((kode, rombel))
    if kode not in {g["kode"] for g in guru_rows}:
        guru_unknown[kode] += 1
        cell_mapel_null += 1
    elif not opts:
        cell_mapel_null += 1
    elif len(opts) > 1:
        ambiguous[(kode, rombel)] += 1

# ------------------------------------------------------------- SQLite -----
conn = sqlite3.connect(DB)
conn.execute("PRAGMA foreign_keys = ON")
c = conn.cursor()
c.executescript("""
DROP TABLE IF EXISTS jadwal_ajar;
DROP TABLE IF EXISTS jadwal_kegiatan;
DROP TABLE IF EXISTS waktu_pelajaran;
DROP TABLE IF EXISTS tugas_tambahan;
DROP TABLE IF EXISTS plot_jam;
DROP TABLE IF EXISTS guru_mapel;
DROP TABLE IF EXISTS mapel;
DROP TABLE IF EXISTS rombel;
DROP TABLE IF EXISTS guru;
DROP TABLE IF EXISTS meta;

CREATE TABLE meta (
    kunci  TEXT PRIMARY KEY,
    nilai  TEXT
);
CREATE TABLE guru (
    id           INTEGER PRIMARY KEY,
    kode         TEXT NOT NULL UNIQUE,
    nama         TEXT NOT NULL,
    mapel_utama  TEXT,
    jumlah_jam_plot INTEGER,     -- jumlah jam ajar + guru wali + tugas tambahan (dihitung ulang)
    jumlah_jam_sk   INTEGER,     -- kolom "Jumlah" pada file Excel
    uraian       TEXT
);
CREATE TABLE mapel (
    id    INTEGER PRIMARY KEY,
    nama  TEXT NOT NULL UNIQUE
);
CREATE TABLE guru_mapel (
    guru_id   INTEGER NOT NULL REFERENCES guru(id),
    mapel_id  INTEGER NOT NULL REFERENCES mapel(id),
    urutan    INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guru_id, mapel_id)
);
CREATE TABLE rombel (
    id       INTEGER PRIMARY KEY,
    tingkat  TEXT NOT NULL,
    nomor    INTEGER NOT NULL,
    kode     TEXT NOT NULL UNIQUE
);
CREATE TABLE plot_jam (
    guru_id   INTEGER NOT NULL REFERENCES guru(id),
    mapel_id  INTEGER NOT NULL REFERENCES mapel(id),
    rombel_id INTEGER NOT NULL REFERENCES rombel(id),
    jam       INTEGER NOT NULL,
    PRIMARY KEY (guru_id, mapel_id, rombel_id)
);
CREATE TABLE tugas_tambahan (
    guru_id   INTEGER NOT NULL REFERENCES guru(id),
    kategori  TEXT NOT NULL,
    jam       INTEGER NOT NULL,
    PRIMARY KEY (guru_id, kategori)
);
CREATE TABLE waktu_pelajaran (
    jam_ke      INTEGER PRIMARY KEY,
    jam_mulai   TEXT NOT NULL,
    jam_selesai TEXT NOT NULL
);
CREATE TABLE jadwal_kegiatan (
    id      INTEGER PRIMARY KEY,
    hari    TEXT NOT NULL,
    scope   TEXT,               -- tingkat 'X'/'XI'/'XII' atau NULL (semua)
    nama    TEXT NOT NULL
);
CREATE TABLE jadwal_ajar (
    id        INTEGER PRIMARY KEY,
    hari      TEXT NOT NULL,
    urutan_hari INTEGER NOT NULL,
    jam_ke    INTEGER NOT NULL,
    rombel_id INTEGER NOT NULL REFERENCES rombel(id),
    guru_id   INTEGER REFERENCES guru(id),
    kode_guru TEXT,             -- kode apa adanya dari PDF (jaga jika tak cocok)
    mapel_id  INTEGER REFERENCES mapel(id),
    jam_mulai   TEXT,
    jam_selesai TEXT,
    UNIQUE (hari, jam_ke, rombel_id)
);
CREATE INDEX idx_jadwal_guru   ON jadwal_ajar(guru_id);
CREATE INDEX idx_jadwal_rombel ON jadwal_ajar(rombel_id, hari, jam_ke);
CREATE INDEX idx_plot_guru     ON plot_jam(guru_id);
""")

meta_rows = {
    "sekolah": "SMA Negeri 1 Jepara",
    "dokumen_excel": "PEMBAGIAN TUGAS GURU DALAM KEGIATAN BELAJAR MENGAJAR",
    "sk_nomor": sk_nomor,
    "tahun_ajaran": "2026/2027",
    "semester": "Gasal",
    "ttd_tanggal": ttd_tanggal,
    "kepala_sekolah": kepsek_nama,
    "nip_kepala_sekolah": kepsek_nip,
    "sumber_excel": XLSX.name,
    "sumber_pdf": PDF.name,
    "sumber_pdf_judul": "JADWAL AJAR GURU",
    "jadwal_berlaku_mulai": berlaku_mulai,
}
c.executemany("INSERT INTO meta (kunci, nilai) VALUES (?, ?)", meta_rows.items())

# guru
id_guru = {}
id_mapel = {}
def mapel_id(nama):
    if nama not in id_mapel:
        c.execute("INSERT INTO mapel (nama) VALUES (?)", (nama,))
        id_mapel[nama] = c.lastrowid
    return id_mapel[nama]

for g in guru_rows:
    total = sum(g["plot"].values()) + (g["rincian"].get("Guru Wali", 0)) + \
            sum(j for k, j in g["rincian"].items() if k != "Guru Wali")
    c.execute(
        "INSERT INTO guru (id, kode, nama, mapel_utama, jumlah_jam_plot, jumlah_jam_sk, uraian)"
        " VALUES (?,?,?,?,?,?,?)",
        (g["no"], g["kode"], g["nama"], g["mapels"][0] if g["mapels"] else None,
         total, g["jumlah_sk"] if isinstance(g["jumlah_sk"], (int, float)) else None, g["uraian"]),
    )
    id_guru[g["kode"]] = g["no"]
    for i, nm in enumerate(g["mapels"], 1):
        c.execute("INSERT INTO guru_mapel (guru_id, mapel_id, urutan) VALUES (?,?,?)",
                  (g["no"], mapel_id(nm), i))
    for kategori, jam in g["rincian"].items():
        c.execute("INSERT INTO tugas_tambahan (guru_id, kategori, jam) VALUES (?,?,?)",
                  (g["no"], kategori, jam))

# rombel (33 rombongan belajar, urutan mengikuti header PDF)
id_rombel = {}
for kode in class_codes:
    tingkat, nomor = kode.split(".")
    c.execute("INSERT INTO rombel (id, tingkat, nomor, kode) VALUES (?,?,?,?)",
              (len(id_rombel) + 1, tingkat, int(nomor), kode))
    id_rombel[kode] = len(id_rombel) + 1

# plot_jam
for (kode_g, rombel_k), opts in rombel_plot.items():
    for mapel, jam, _ in opts:
        c.execute("INSERT INTO plot_jam (guru_id, mapel_id, rombel_id, jam) VALUES (?,?,?,?)",
                  (id_guru[kode_g], mapel_id(mapel), id_rombel[rombel_k], jam))

# waktu
for jam_ke in sorted(waktu_slot):
    m, s = waktu_slot[jam_ke]
    c.execute("INSERT INTO waktu_pelajaran (jam_ke, jam_mulai, jam_selesai) VALUES (?,?,?)",
              (jam_ke, m, s))

# kegiatan
for hari, scope, nama in kegiatan:
    c.execute("INSERT INTO jadwal_kegiatan (hari, scope, nama) VALUES (?,?,?)", (hari, scope, nama))

# jadwal sel
for (hari, jam_ke, m, s, kode, rombel_k) in jadwal_cells:
    gid = id_guru.get(kode)
    mid = None
    opts = rombel_plot.get((kode, rombel_k))
    if opts:
        best = max(opts, key=lambda t: t[1])
        mid = mapel_id(best[0])
    c.execute(
        "INSERT INTO jadwal_ajar (hari, urutan_hari, jam_ke, rombel_id, guru_id, kode_guru, mapel_id,"
        " jam_mulai, jam_selesai) VALUES (?,?,?,?,?,?,?,?,?)",
        (hari, HARI_NO[hari], jam_ke, id_rombel[rombel_k], gid, kode,
         mid if gid else None, m, s),
    )

conn.commit()

# ------------------------------------------------------------ validasi ---
print("\n=== VALIDASI ===")
q = lambda sql, p=(): c.execute(sql, p).fetchall()
print("guru            :", q("SELECT COUNT(*) FROM guru")[0][0])
print("mapel           :", q("SELECT COUNT(*) FROM mapel")[0][0])
print("rombel          :", q("SELECT COUNT(*) FROM rombel")[0][0])
print("plot_jam        :", q("SELECT COUNT(*) FROM plot_jam")[0][0])
print("tugas_tambahan  :", q("SELECT COUNT(*) FROM tugas_tambahan")[0][0])
print("waktu           :", q("SELECT COUNT(*) FROM waktu_pelajaran")[0][0])
print("jadwal_ajar     :", q("SELECT COUNT(*) FROM jadwal_ajar")[0][0])
print("jadwal_kegiatan :", q("SELECT COUNT(*) FROM jadwal_kegiatan")[0][0])

fk = q("PRAGMA foreign_key_check")
print("foreign_key_check:", "OK" if not fk else fk)

uniq = q("SELECT COUNT(DISTINCT kode_guru) FROM jadwal_ajar")[0][0]
print("kode guru unik di jadwal:", uniq)
bad_codes = sorted(guru_unknown.keys())
print("kode di jadwal yang tidak ada di Excel:", bad_codes if bad_codes else "-")
print("sel jadwal tanpa pemetaan mapel:", cell_mapel_null)
print("rombel berkonflik mapel (guru>1 mapel):", len(ambiguous),
      "| sel jadwal terdampak:", sum(ambiguous.values()))

# jumlah jam: hitung ulang vs kolom Jumlah
diff = q("""
  SELECT g.kode, g.nama, g.jumlah_jam_plot, g.jumlah_jam_sk
  FROM guru g
  WHERE g.jumlah_jam_sk IS NOT NULL AND g.jumlah_jam_plot != g.jumlah_jam_sk
""")
if diff:
    print("\nMISMATCH jumlah jam (hitung ulang vs kolom Jumlah Excel):")
    for d in diff:
        print("  ", d)

# cek konsistensi antar dokumen: guru jadwal pada rombel yang tak diplot
extra = q("""
  SELECT DISTINCT g.kode, r.kode
  FROM jadwal_ajar j
  JOIN guru g  ON g.id = j.guru_id
  JOIN rombel r ON r.id = j.rombel_id
  LEFT JOIN plot_jam p ON p.guru_id = j.guru_id AND p.rombel_id = j.rombel_id
  WHERE p.guru_id IS NULL
""")
print("\n(guru,rombel) di jadwal yang tidak ada di plot Excel:",
      len(extra), "| contoh:", [f"{a}@{b}" for a, b in extra[:12]])

# konsistensi mingguan: jam plot Excel vs jumlah sel jadwal PDF per guru
minggu = q("""
  SELECT p.guru_id, SUM(p.jam), jn.n
  FROM plot_jam p
  JOIN guru g2 ON g2.id = p.guru_id
  LEFT JOIN (SELECT guru_id, COUNT(*) n FROM jadwal_ajar GROUP BY guru_id) jn
         ON jn.guru_id = p.guru_id
  GROUP BY p.guru_id
""")
selisih = [(x[0], x[1], x[2] or 0) for x in minggu if x[1] != (x[2] or 0)]
if selisih:
    print(f"\nGuru dengan jumlah jam plot != sel jadwal ({len(selisih)} guru):")
    for gid, plot_n, jad_n in selisih:
        kg, nm = q("SELECT kode, nama FROM guru WHERE id=?", (gid,))[0]
        print(f"   {kg:3} plot={plot_n:3}  jadwal={jad_n:3}  ({nm})")

# total jam/minggu per dokumen
tot_plot = q("SELECT SUM(jam) FROM plot_jam")[0][0]
tot_jadwal = q("SELECT COUNT(*) FROM jadwal_ajar")[0][0]
print(f"\ntotal jam plot Excel (semua mapel): {tot_plot}")
print(f"total sel jadwal PDF: {tot_jadwal} + kosong {empty_cells}")

print("\n=== SAMPEL QUERY ===")
for r in q("""SELECT j.hari, j.jam_ke, w.jam_mulai, r.kode, g.kode, g.nama, COALESCE(mp.nama,'-')
              FROM jadwal_ajar j
              JOIN rombel r ON r.id=j.rombel_id
              LEFT JOIN guru g ON g.id=j.guru_id
              LEFT JOIN waktu_pelajaran w ON w.jam_ke=j.jam_ke
              LEFT JOIN mapel mp ON mp.id=j.mapel_id
              WHERE j.hari='Senin' AND r.kode='X.1'
              ORDER BY j.jam_ke"""):
    print("  ", r)
for r in q("""SELECT emp.kode, emp.nama, COALESCE(SUM(p.jam),0) AS jam
              FROM guru emp LEFT JOIN plot_jam p ON p.guru_id=emp.id
              GROUP BY emp.id ORDER BY jam DESC LIMIT 5"""):
    print("  jam terbanyak:", r)

conn.commit()
conn.close()
print(f"\nSELESAI -> {DB}")
