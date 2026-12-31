# -*- coding: utf-8 -*-
"""Parser & importer Excel untuk data referensi dan jadwal.

Format acuan ada di ``local/sumber/``:
- ``Data_guru.xlsx``                 -> guru (NIP, nama, kode, status)
- ``kelas.xlsx``                     -> rombel (kode, tingkat)
- ``plot_mengajar_perminggu.xlsx``   -> plot_jam + tugas_tambahan
- ``jadwal_pelajaran.xlsx``          -> jadwal_ajar (sheet jadwal)

Semua parser murni membaca file (tidak menyentuh DB). Fungsi ``import_*``
melakukan validasi terhadap DB lalu menulis dalam transaksi yang sedang
berjalan; pemanggil bertanggung jawab commit/rollback.
"""
import re
import warnings
from collections import defaultdict

import openpyxl
from werkzeug.security import generate_password_hash


class ImportDataError(ValueError):
    """Kesalahan format/validasi yang layak ditampilkan ke admin."""


HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat")
URUTAN_HARI = {h: i + 1 for i, h in enumerate(HARI)}

MAPEL_BAWAAN = [
    "Pendidikan Agama dan Budi Pekerti (Islam)",
    "Pendidikan Agama dan Budi Pekerti (Katholik)",
    "Pendidikan Agama dan Budi Pekerti (Kristen)",
    "Pendidikan Pancasila",
    "Bahasa Indonesia",
    "Bahasa Indonesia Tingkat Lanjut",
    "Bahasa Inggris",
    "Matematika",
    "Matematika Tingkat Lanjut",
    "Fisika",
    "Biologi",
    "Kimia",
    "Sejarah",
    "Geografi",
    "Ekonomi",
    "Prakarya dan Kewirausahaan (Kerajinan)",
    "Sosiologi",
    "Antropologi",
    "Seni Budaya (Seni Rupa)",
    "Seni Budaya (Seni Tari)",
    "Pendidikan Jasmani, Olahraga dan Kesehatan",
    "Bahasa Perancis",
    "Bahasa Jawa",
    "Informatika",
    "Koding dan Kecerdasan Artifisial",
    "BK",
]


def _norm_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _rapikan(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value).replace("\u00a0", " ")).strip()


def _teks_sel(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return _rapikan(value)


def _angka(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    teks = str(value).strip().replace(",", ".")
    try:
        return float(teks)
    except ValueError:
        return None


_MAPEL_ALIAS = {
    _norm_key("Bimbingan dan Konseling"): "BK",
    _norm_key("Koding dan Kecerdasan Artifisial (KKA)"):
        "Koding dan Kecerdasan Artifisial",
    _norm_key("Pendidikan Agama dan Budi Pekerti (Katolik)"):
        "Pendidikan Agama dan Budi Pekerti (Katholik)",
    _norm_key("Prakarya dan Kewirausahaan"): 
        "Prakarya dan Kewirausahaan (Kerajinan)",
    _norm_key("PJOK"): "Pendidikan Jasmani, Olahraga dan Kesehatan",
}


def kanonik_mapel(nama):
    teks = _rapikan(nama)
    if not teks:
        return ""
    kunci = _norm_key(teks)
    if kunci in _MAPEL_ALIAS:
        return _MAPEL_ALIAS[kunci]
    for bawaan in MAPEL_BAWAAN:
        if _norm_key(bawaan) == kunci:
            return bawaan
    return teks


def _buka_workbook(sumber):
    """Buka workbook dari path atau FileStorage/stream."""
    try:
        if hasattr(sumber, "seek"):
            sumber.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return openpyxl.load_workbook(sumber, data_only=True)
    except Exception as exc:
        raise ImportDataError(
            "File tidak bisa dibaca sebagai workbook Excel (.xlsx). "
            "Pastikan format file benar."
        ) from exc


# --------------------------------------------------------------- guru --
def parse_guru_xlsx(sumber):
    wb = _buka_workbook(sumber)
    ws = None
    header_row = None
    kolom = {}
    for lembar in wb.worksheets:
        for r in range(1, min(30, lembar.max_row or 0) + 1):
            norms = {}
            for c in range(1, (lembar.max_column or 0) + 1):
                k = _norm_key(lembar.cell(r, c).value)
                if k and k not in norms:
                    norms[k] = c
            if "nip" in norms and "nama" in norms and (
                    "kodeguru" in norms or "kode" in norms):
                ws = lembar
                header_row = r
                kolom = {
                    "no": norms.get("no"),
                    "nip": norms["nip"],
                    "nama": norms["nama"],
                    "kode": norms.get("kodeguru") or norms.get("kode"),
                    "status": norms.get("status"),
                }
                break
        if ws is not None:
            break
    if ws is None:
        raise ImportDataError(
            "Format sheet guru tidak dikenali. Kolom yang dibutuhkan: "
            "NO, NIP, Nama, Kodeguru, Status.")

    hasil = []
    kode_terpakai = {}
    nip_terpakai = {}
    for r in range(header_row + 1, (ws.max_row or 0) + 1):
        kode = _teks_sel(ws.cell(r, kolom["kode"]).value).upper()
        nama = _teks_sel(ws.cell(r, kolom["nama"]).value)
        nip = _teks_sel(ws.cell(r, kolom["nip"]).value)
        status_raw = (_teks_sel(ws.cell(r, kolom["status"]).value)
                      if kolom.get("status") else "")
        if not kode and not nama and not nip:
            continue
        if not kode or not nama:
            raise ImportDataError(
                f"Baris {r}: kode guru dan nama wajib diisi "
                f"(kode='{kode}', nama='{nama}').")
        if kode in kode_terpakai:
            raise ImportDataError(
                f"Kode guru {kode} muncul lebih dari sekali di file "
                f"(baris {kode_terpakai[kode]} dan {r}).")
        if nip and nip in nip_terpakai:
            raise ImportDataError(
                f"NIP {nip} muncul lebih dari sekali di file "
                f"(baris {nip_terpakai[nip]} dan {r}).")
        kode_terpakai[kode] = r
        if nip:
            nip_terpakai[nip] = r
        status = "pensiun" if "pensiun" in status_raw.lower() else "aktif"
        no = _angka(ws.cell(r, kolom["no"]).value) if kolom.get("no") else None
        hasil.append({
            "no": int(no) if no is not None and float(no).is_integer() else None,
            "kode": kode,
            "nip": nip or None,
            "nama": nama,
            "status": status,
            "status_asli": status_raw,
        })
    if not hasil:
        raise ImportDataError("Tidak ada baris data guru yang terbaca di file.")
    return hasil


def import_guru(con, rows):
    """Upsert guru berdasarkan kode; NIP tidak boleh dimiliki guru lain."""
    existing = [dict(r) for r in con.execute(
        "SELECT id, kode, nip, nama, status, mapel_utama, password_hash "
        "FROM guru")]
    by_kode = {str(g["kode"] or "").strip().upper(): g for g in existing}
    by_nip = {str(g["nip"] or "").strip(): g for g in existing if g["nip"]}
    stats = {"ditambah": 0, "diperbarui": 0, "tetap": 0, "peringatan": []}

    for item in rows:
        kode = item["kode"].strip().upper()
        nip = item["nip"]
        nama = item["nama"]
        status = item["status"]
        if status == "pensiun" and not kode.endswith("-P"):
            kode = f"{kode}-P"
        g = by_kode.get(kode)
        if g is None and nip and nip in by_nip:
            pemilik = by_nip[nip]
            raise ImportDataError(
                f"NIP {nip} untuk {nama} sudah dipakai guru {pemilik['kode']} "
                f"({pemilik['nama']}).")
        if g is None:
            pw = generate_password_hash(kode)
            gid = con.execute(
                "INSERT INTO guru (kode, nama, nip, status, password_hash, peran) "
                "VALUES (?,?,?,?,?, 'guru')",
                (kode, nama, nip, status, pw)).lastrowid
            baru = {"id": gid, "kode": kode, "nip": nip, "nama": nama,
                    "status": status, "mapel_utama": None,
                    "password_hash": pw}
            by_kode[kode] = baru
            if nip:
                by_nip[nip] = baru
            stats["ditambah"] += 1
            continue
        perubahan = {}
        if (g["nama"] or "") != nama:
            perubahan["nama"] = nama
        if (g["nip"] or None) != nip:
            perubahan["nip"] = nip
        if (g["status"] or "aktif") != status:
            perubahan["status"] = status
        if perubahan:
            sets = ", ".join(f"{k}=?" for k in perubahan)
            con.execute(f"UPDATE guru SET {sets} WHERE id=?",
                        (*perubahan.values(), g["id"]))
            if perubahan.get("nip") is not None:
                by_nip[nip] = g
            g.update(perubahan)
            stats["diperbarui"] += 1
        else:
            stats["tetap"] += 1
    return stats


# -------------------------------------------------------------- kelas --
def parse_kelas_xlsx(sumber):
    wb = _buka_workbook(sumber)
    ws = None
    header_row = None
    kolom = {}
    for lembar in wb.worksheets:
        for r in range(1, min(30, lembar.max_row or 0) + 1):
            norms = {}
            for c in range(1, (lembar.max_column or 0) + 1):
                k = _norm_key(lembar.cell(r, c).value)
                if k and k not in norms:
                    norms[k] = c
            if "kode" in norms and "tingkat" in norms:
                ws = lembar
                header_row = r
                kolom = {"kode": norms["kode"], "tingkat": norms["tingkat"]}
                break
        if ws is not None:
            break
    if ws is None:
        raise ImportDataError(
            "Format sheet kelas tidak dikenali. Kolom yang dibutuhkan: "
            "Kode, Tingkat.")

    hasil = []
    terpakai = {}
    pola = re.compile(r"^(X|XI|XII)\.(\d+)$", re.I)
    for r in range(header_row + 1, (ws.max_row or 0) + 1):
        kode = _teks_sel(ws.cell(r, kolom["kode"]).value).upper()
        tingkat = _teks_sel(ws.cell(r, kolom["tingkat"]).value).upper()
        if not kode and not tingkat:
            continue
        m = pola.match(kode)
        if not m:
            raise ImportDataError(
                f"Baris {r}: kode kelas '{kode}' tidak valid "
                "(contoh yang benar: X.1, XI.2, XII.11).")
        tingkat_kode, nomor = m.group(1).upper(), int(m.group(2))
        if tingkat and tingkat not in ("X", "XI", "XII"):
            raise ImportDataError(
                f"Baris {r}: tingkat '{tingkat}' harus X, XI, atau XII.")
        if tingkat and tingkat != tingkat_kode:
            raise ImportDataError(
                f"Baris {r}: kode {kode} tidak cocok dengan tingkat {tingkat}.")
        if kode in terpakai:
            raise ImportDataError(
                f"Kode kelas {kode} muncul lebih dari sekali "
                f"(baris {terpakai[kode]} dan {r}).")
        terpakai[kode] = r
        hasil.append({"kode": kode, "tingkat": tingkat_kode, "nomor": nomor})
    if not hasil:
        raise ImportDataError("Tidak ada baris data kelas yang terbaca di file.")
    return hasil


def import_kelas(con, rows):
    existing = {str(r["kode"]).strip().upper(): dict(r) for r in con.execute(
        "SELECT id, kode, tingkat, nomor FROM rombel")}
    stats = {"ditambah": 0, "diperbarui": 0, "tetap": 0}
    for item in rows:
        kode = item["kode"]
        g = existing.get(kode)
        if g is None:
            con.execute(
                "INSERT INTO rombel (tingkat, nomor, kode) VALUES (?,?,?)",
                (item["tingkat"], item["nomor"], kode))
            stats["ditambah"] += 1
        elif (g["tingkat"] != item["tingkat"]
              or g["nomor"] != item["nomor"]):
            con.execute(
                "UPDATE rombel SET tingkat=?, nomor=? WHERE id=?",
                (item["tingkat"], item["nomor"], g["id"]))
            stats["diperbarui"] += 1
        else:
            stats["tetap"] += 1
    return stats


# --------------------------------------------------------------- plot --
_DUTY_MAP = {
    "guruwali": "Guru Wali",
    "walikelas": "Wali Kelas",
    "piket": "Piket",
    "kokokurikuler": "Ko Kokurikuler",
    "kepalasekolah": "Kepala Sekolah",
    "wakilkepalasekolah": "Wakil Kepala Sekolah",
    "kepalalab": "Kepala Lab",
    "kaperpus": "Ka Perpus",
    "pembinaekstrakurikuler": "Pembina Ekstrakurikuler",
}
_POLA_KELAS = re.compile(r"^(X|XI|XII)\.(\d+)$", re.I)


def _cari_sheet_plot(wb):
    for lembar in wb.worksheets:
        maks = min(40, lembar.max_row or 0)
        for r in range(1, maks + 1):
            norms = {}
            for c in range(1, (lembar.max_column or 0) + 1):
                k = _norm_key(lembar.cell(r, c).value)
                if k and k not in norms:
                    norms[k] = c
            if "matapelajaran" not in norms or "nama" not in norms:
                continue
            kode_cols = [norms[k] for k in ("kodeguru", "kode") if k in norms]
            if not kode_cols:
                continue
            # Baris berisi kode kelas biasanya 1-3 baris di bawah header.
            for r2 in range(r + 1, min(r + 5, lembar.max_row or 0) + 1):
                kelas_cols = {}
                for c in range(1, (lembar.max_column or 0) + 1):
                    teks = _teks_sel(lembar.cell(r2, c).value).upper()
                    if _POLA_KELAS.match(teks):
                        kelas_cols[c] = teks
                if len(kelas_cols) >= 3:
                    return lembar, r, r2, kode_cols, kelas_cols
    return None


def parse_plot_xlsx(sumber):
    wb = _buka_workbook(sumber)
    ketemu = _cari_sheet_plot(wb)
    if not ketemu:
        raise ImportDataError(
            "Format sheet plot tidak dikenali. Diharapkan kolom No., Kode, "
            "Nama, Mata Pelajaran, kolom kode kelas (X.1..XII.11), dan "
            "kolom tugas tambahan.")
    ws, header_row, class_row, kode_cols, kelas_cols = ketemu
    max_col = ws.max_column or 0
    mapel_col = None
    for c in range(1, max_col + 1):
        if _norm_key(ws.cell(header_row, c).value) == "matapelajaran":
            mapel_col = c
            break
    if mapel_col is None:
        raise ImportDataError("Kolom 'Mata Pelajaran' tidak ditemukan.")

    duty_cols = {}
    jumlah_col = None
    jam_col = None
    for c in range(1, max_col + 1):
        label_sub = _teks_sel(ws.cell(class_row, c).value)
        label_atas = _teks_sel(ws.cell(header_row, c).value)
        kunci = _norm_key(label_sub) or _norm_key(label_atas)
        if c not in kelas_cols:
            if kunci in _DUTY_MAP:
                duty_cols[c] = _DUTY_MAP[kunci]
            elif kunci == "jumlah" and jumlah_col is None:
                jumlah_col = c
            elif kunci == "jamtatapmuka" and jam_col is None:
                jam_col = c

    judul = []
    for r in range(1, header_row):
        teks = _rapikan(ws.cell(r, 1).value)
        if teks:
            judul.append(teks)

    plots = {}
    tugas = {}
    mapel_utama = {}
    jumlah_sk = {}
    last_mapel = {}
    warnings_list = []
    mapel_ditemukan = []
    mapel_seen = set()

    for r in range(class_row + 1, (ws.max_row or 0) + 1):
        kode = ""
        for c in kode_cols:
            kode = _teks_sel(ws.cell(r, c).value).upper()
            if kode:
                break
        mentah_mapel = ws.cell(r, mapel_col).value
        if not kode or mentah_mapel is None or not _rapikan(mentah_mapel):
            continue
        parts = [_rapikan(x).strip(",; ") for x in re.split(
            r"[\n;]+", str(mentah_mapel)) if _rapikan(x).strip(",; ")]
        kandidat = [kanonik_mapel(x) for x in parts if kanonik_mapel(x)]
        if not kandidat:
            warnings_list.append(f"Baris {r}: nama mapel kosong, dilewati.")
            continue
        if len(kandidat) > 1:
            terakhir = last_mapel.get(kode)
            pilihan = [x for x in kandidat if x != terakhir]
            mapel = pilihan[-1] if pilihan else kandidat[0]
            warnings_list.append(
                f"Baris {r}: sel mapel berisi gabungan ({', '.join(kandidat)}); "
                f"dipakai '{mapel}'.")
        else:
            mapel = kandidat[0]
        last_mapel[kode] = mapel
        if mapel not in mapel_seen:
            mapel_seen.add(mapel)
            mapel_ditemukan.append(mapel)
        mapel_utama.setdefault(kode, mapel)

        ada_jam = False
        for c, kelas in kelas_cols.items():
            v = _angka(ws.cell(r, c).value)
            if v is not None and v > 0:
                jam = int(round(v))
                kunci = (kode, kelas, mapel)
                if kunci in plots and plots[kunci] != jam:
                    warnings_list.append(
                        f"Baris {r}: plot {kode} {mapel} {kelas} ganda "
                        f"({plots[kunci]} vs {jam}); dipakai {jam}.")
                plots[kunci] = jam
                ada_jam = True
        if not ada_jam and r == class_row + 1:
            warnings_list.append(
                f"Baris {r}: {kode} {mapel} tidak memiliki jam kelas.")

        for c, kategori in duty_cols.items():
            v = _angka(ws.cell(r, c).value)
            if v is not None and v > 0:
                jam = int(round(v))
                kunci = (kode, kategori)
                if kunci not in tugas or jam > tugas[kunci]:
                    tugas[kunci] = jam

        if jumlah_col:
            v = _angka(ws.cell(r, jumlah_col).value)
            if v is not None and v > 0 and kode not in jumlah_sk:
                jumlah_sk[kode] = int(round(v))

    if not plots:
        raise ImportDataError("Tidak ada plot jam mengajar yang terbaca di file.")

    return {
        "judul": judul,
        "plots": [
            {"kode": k, "kelas": kelas, "mapel": mapel, "jam": jam}
            for (k, kelas, mapel), jam in plots.items()
        ],
        "tugas": [
            {"kode": k, "kategori": kategori, "jam": jam}
            for (k, kategori), jam in tugas.items()
        ],
        "mapel_utama": mapel_utama,
        "jumlah_sk": jumlah_sk,
        "mapel_ditemukan": mapel_ditemukan,
        "warnings": warnings_list,
    }


def _resolve_mapel(con, nama):
    row = con.execute(
        "SELECT id, nama FROM mapel WHERE nama=? COLLATE NOCASE",
        (nama,)).fetchone()
    if row:
        return row["id"], row["nama"], False
    mid = con.execute("INSERT INTO mapel (nama) VALUES (?)",
                      (nama,)).lastrowid
    return mid, nama, True


def import_plot(con, pid, data, mode="gabung"):
    if not con.execute("SELECT 1 FROM periode WHERE id=?",
                       (pid,)).fetchone():
        raise ImportDataError("Periode tujuan tidak ditemukan.")
    gurus = {str(r["kode"]).strip().upper(): r["id"]
             for r in con.execute("SELECT id, kode FROM guru")}
    rombels = {str(r["kode"]).strip().upper(): r["id"]
               for r in con.execute("SELECT id, kode FROM rombel")}
    hilang_guru = sorted({p["kode"] for p in data["plots"]
                          if p["kode"].upper() not in gurus})
    hilang_kelas = sorted({p["kelas"] for p in data["plots"]
                           if p["kelas"].upper() not in rombels})
    if hilang_guru:
        raise ImportDataError(
            "Kode guru belum ada di database: " + ", ".join(hilang_guru[:15])
            + (" ..." if len(hilang_guru) > 15 else "")
            + ". Import data guru terlebih dahulu.")
    if hilang_kelas:
        raise ImportDataError(
            "Kelas belum ada di database: " + ", ".join(hilang_kelas[:15])
            + ". Import data kelas terlebih dahulu.")

    mapel_id = {}
    mapel_baru = 0
    for nama in data["mapel_ditemukan"] + [
            p["mapel"] for p in data["plots"]]:
        if nama not in mapel_id:
            mid, _, baru = _resolve_mapel(con, nama)
            mapel_id[nama] = mid
            mapel_baru += int(baru)
    mapel_id = {nama: _resolve_mapel(con, nama)[0]
                for nama in {p["mapel"] for p in data["plots"]}
                | {kanonik_mapel(p["mapel"]) for p in data["plots"]}}

    if mode == "ganti":
        lama_plot = con.execute(
            "SELECT COUNT(*) FROM plot_jam WHERE periode_id=?",
            (pid,)).fetchone()[0]
        lama_tugas = con.execute(
            "SELECT COUNT(*) FROM tugas_tambahan WHERE periode_id=?",
            (pid,)).fetchone()[0]
        con.execute("DELETE FROM plot_jam WHERE periode_id=?", (pid,))
        con.execute("DELETE FROM tugas_tambahan WHERE periode_id=?", (pid,))
    else:
        lama_plot = lama_tugas = 0

    plot_ditambah = plot_diubah = 0
    for p in data["plots"]:
        gid = gurus[p["kode"].upper()]
        rid = rombels[p["kelas"].upper()]
        mid = mapel_id[p["mapel"]]
        lama = con.execute(
            "SELECT jam FROM plot_jam WHERE periode_id=? AND guru_id=? "
            "AND mapel_id=? AND rombel_id=?",
            (pid, gid, mid, rid)).fetchone()
        if lama is None:
            con.execute(
                "INSERT INTO plot_jam "
                "(periode_id, guru_id, mapel_id, rombel_id, jam) "
                "VALUES (?,?,?,?,?)", (pid, gid, mid, rid, p["jam"]))
            plot_ditambah += 1
        elif lama["jam"] != p["jam"]:
            con.execute(
                "UPDATE plot_jam SET jam=? WHERE periode_id=? AND guru_id=? "
                "AND mapel_id=? AND rombel_id=?",
                (p["jam"], pid, gid, mid, rid))
            plot_diubah += 1
        if not con.execute(
                "SELECT 1 FROM guru_mapel WHERE guru_id=? AND mapel_id=?",
                (gid, mid)).fetchone():
            urut = con.execute(
                "SELECT COALESCE(MAX(urutan),0)+1 FROM guru_mapel "
                "WHERE guru_id=?", (gid,)).fetchone()[0]
            con.execute(
                "INSERT INTO guru_mapel (guru_id, mapel_id, urutan) "
                "VALUES (?,?,?)", (gid, mid, urut))

    tugas_ditambah = 0
    for t in data["tugas"]:
        if t["kode"].upper() not in gurus:
            continue
        gid = gurus[t["kode"].upper()]
        con.execute(
            "INSERT INTO tugas_tambahan "
            "(periode_id, guru_id, kategori, jam) VALUES (?,?,?,?) "
            "ON CONFLICT(periode_id, guru_id, kategori) "
            "DO UPDATE SET jam=excluded.jam",
            (pid, gid, t["kategori"], t["jam"]))
        tugas_ditambah += 1

    for kode, nama in data["mapel_utama"].items():
        gid = gurus.get(kode.upper())
        if gid and nama:
            con.execute("UPDATE guru SET mapel_utama=? WHERE id=?",
                        (nama, gid))
    for kode, jam in data["jumlah_sk"].items():
        gid = gurus.get(kode.upper())
        if gid:
            con.execute("UPDATE guru SET jumlah_jam_sk=? WHERE id=?",
                        (jam, gid))

    con.execute(
        """UPDATE guru SET jumlah_jam_plot =
               (SELECT COALESCE(SUM(p.jam),0) FROM plot_jam p
                 WHERE p.guru_id=guru.id AND p.periode_id=?)
             + (SELECT COALESCE(SUM(t.jam),0) FROM tugas_tambahan t
                 WHERE t.guru_id=guru.id AND t.periode_id=?)""",
        (pid, pid))
    return {
        "plot_ditambah": plot_ditambah,
        "plot_diubah": plot_diubah,
        "plot_dihapus": lama_plot if mode == "ganti" else 0,
        "tugas_diproses": tugas_ditambah,
        "tugas_dihapus": lama_tugas if mode == "ganti" else 0,
        "mapel_baru": mapel_baru,
        "mapel": sorted(mapel_id.keys()),
        "warnings": list(data.get("warnings") or []),
    }


# ------------------------------------------------------------- jadwal --
def _cari_sheet_jadwal(wb):
    for lembar in wb.worksheets:
        maks = min(35, lembar.max_row or 0)
        for r in range(1, maks + 1):
            norms = {}
            for c in range(1, (lembar.max_column or 0) + 1):
                k = _norm_key(lembar.cell(r, c).value)
                if k and k not in norms:
                    norms[k] = c
            if "hari" not in norms or "jamke" not in norms:
                continue
            for r2 in range(r + 1, min(r + 5, lembar.max_row or 0) + 1):
                kelas_cols = {}
                for c in range(1, (lembar.max_column or 0) + 1):
                    teks = _teks_sel(lembar.cell(r2, c).value).upper()
                    if _POLA_KELAS.match(teks):
                        kelas_cols[c] = teks
                if len(kelas_cols) >= 3:
                    return lembar, r, r2, kelas_cols, norms
    return None


def parse_jadwal_xlsx(sumber):
    wb = _buka_workbook(sumber)
    ketemu = _cari_sheet_jadwal(wb)
    if not ketemu:
        raise ImportDataError(
            "Format sheet jadwal tidak dikenali. Diharapkan kolom Hari, "
            "Jam ke-, Waktu, dan kolom kode kelas (X.1..XII.11).")
    ws, header_row, class_row, kelas_cols, norms = ketemu
    kolom_hari = norms["hari"]
    kolom_jam = norms["jamke"]
    kolom_waktu = norms.get("waktu")

    judul = []
    for r in range(1, header_row):
        teks = _rapikan(ws.cell(r, 1).value)
        if teks:
            judul.append(teks)

    cells = []
    waktu = {}
    warnings_list = []
    current_day = None
    pola_kode = re.compile(r"^[A-Z]{1,2}\d{1,2}$")
    for r in range(class_row + 1, (ws.max_row or 0) + 1):
        teks_hari = _teks_sel(ws.cell(r, kolom_hari).value)
        if teks_hari:
            for h in HARI:
                if teks_hari.lower() == h.lower():
                    current_day = h
                    break
        jam_raw = ws.cell(r, kolom_jam).value
        jam_val = _angka(jam_raw)
        if current_day is None or jam_val is None:
            continue
        if not float(jam_val).is_integer():
            continue
        jam_ke = int(jam_val)
        if jam_ke < 1 or jam_ke > 10:
            continue

        teks_waktu = ""
        if kolom_waktu:
            teks_waktu = _teks_sel(ws.cell(r, kolom_waktu).value)
        if not teks_waktu:
            for c in range(kolom_jam + 1, min(kelas_cols) if kelas_cols else 6):
                kandidat = _teks_sel(ws.cell(r, c).value)
                if "-" in kandidat and re.search(r"\d", kandidat):
                    teks_waktu = kandidat
                    break
        mulai = selesai = None
        m = re.search(
            r"(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})",
            teks_waktu)
        if m:
            mulai = f"{int(m.group(1)):02d}:{m.group(2)}"
            selesai = f"{int(m.group(3)):02d}:{m.group(4)}"
            waktu[jam_ke] = (mulai, selesai)

        for c, kelas in kelas_cols.items():
            mentah = ws.cell(r, c).value
            if mentah is None:
                continue
            teks = _teks_sel(mentah).upper().strip()
            if not teks or teks in ("UPACARA", "LIBUR", "-"):
                continue
            if not pola_kode.match(teks):
                warnings_list.append(
                    f"Baris {r}, kolom {kelas}: nilai '{teks}' bukan kode guru, "
                    "dilewati.")
                continue
            cells.append({
                "hari": current_day,
                "jam_ke": jam_ke,
                "kelas": kelas,
                "kode": teks,
                "mulai": mulai,
                "selesai": selesai,
            })
    if not cells:
        raise ImportDataError("Tidak ada sel jadwal yang terbaca di file.")
    return {
        "judul": judul,
        "cells": cells,
        "waktu": waktu,
        "warnings": warnings_list,
    }


def import_jadwal(con, pid, data, mode="ganti"):
    if not con.execute("SELECT 1 FROM periode WHERE id=?",
                       (pid,)).fetchone():
        raise ImportDataError("Periode tujuan tidak ditemukan.")
    gurus = {str(r["kode"]).strip().upper(): dict(r) for r in con.execute(
        "SELECT id, kode FROM guru")}
    rombels = {str(r["kode"]).strip().upper(): r["id"]
               for r in con.execute("SELECT id, kode FROM rombel")}
    hilang_guru = sorted({c["kode"] for c in data["cells"]
                          if c["kode"].upper() not in gurus})
    hilang_kelas = sorted({c["kelas"] for c in data["cells"]
                           if c["kelas"].upper() not in rombels})
    if hilang_guru:
        raise ImportDataError(
            "Kode guru di jadwal belum ada di database: "
            + ", ".join(hilang_guru[:15])
            + (f" (dan {len(hilang_guru) - 15} lainnya)"
               if len(hilang_guru) > 15 else "")
            + ". Import data guru terlebih dahulu.")
    if hilang_kelas:
        raise ImportDataError(
            "Kelas di jadwal belum ada di database: "
            + ", ".join(hilang_kelas[:15])
            + ". Import data kelas terlebih dahulu.")

    # Waktu pelajaran mengikuti file jadwal.
    for jam, (mulai, selesai) in data.get("waktu", {}).items():
        con.execute(
            "INSERT INTO waktu_pelajaran (jam_ke, jam_mulai, jam_selesai) "
            "VALUES (?,?,?) ON CONFLICT(jam_ke) DO UPDATE SET "
            "jam_mulai=excluded.jam_mulai, jam_selesai=excluded.jam_selesai",
            (jam, mulai, selesai))
    waktu = {r["jam_ke"]: dict(r) for r in con.execute(
        "SELECT jam_ke, jam_mulai, jam_selesai FROM waktu_pelajaran")}

    # Alokasikan mapel per (guru, kelas) berdasarkan kuota plot.
    kuota = defaultdict(list)
    plot_rows = con.execute(
        """SELECT p.guru_id, p.rombel_id, p.mapel_id, p.jam
             FROM plot_jam p
            WHERE p.periode_id=?
            ORDER BY p.mapel_id, p.jam DESC""", (pid,)).fetchall()
    for r in plot_rows:
        kuota[(r["guru_id"], r["rombel_id"])].extend(
            [r["mapel_id"]] * int(r["jam"] or 0))
    antrean = {k: list(v) for k, v in kuota.items()}
    posisi = defaultdict(int)

    if mode == "ganti":
        lama = con.execute(
            "SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=?",
            (pid,)).fetchone()[0]
        con.execute("DELETE FROM jadwal_ajar WHERE periode_id=?", (pid,))
    else:
        lama = 0

    # Hindari bentrok sel yang sama di file.
    sel_terpakai = set()
    ditambah = 0
    mapel_kosong = 0
    for c in data["cells"]:
        hari = c["hari"]
        jam = int(c["jam_ke"])
        kelas = c["kelas"].upper()
        kode = c["kode"].upper()
        rid = rombels[kelas]
        if (hari, jam, rid) in sel_terpakai:
            raise ImportDataError(
                f"Sel ganda di file jadwal: {hari} jam {jam} kelas {kelas}.")
        sel_terpakai.add((hari, jam, rid))
        guru = gurus[kode]
        gid = guru["id"]
        daftar = antrean.get((gid, rid), [])
        idx = posisi[(gid, rid)]
        mid = daftar[idx] if idx < len(daftar) else None
        posisi[(gid, rid)] = idx + 1
        if mid is None:
            mapel_kosong += 1
        w = waktu.get(jam) or {}
        mulai = c.get("mulai") or (w.get("jam_mulai") if w else None)
        selesai = c.get("selesai") or (w.get("jam_selesai") if w else None)
        con.execute(
            """INSERT INTO jadwal_ajar
                   (periode_id, hari, urutan_hari, jam_ke, rombel_id,
                    guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(periode_id, hari, jam_ke, rombel_id)
               DO UPDATE SET
                   urutan_hari=excluded.urutan_hari,
                   guru_id=excluded.guru_id,
                   kode_guru=excluded.kode_guru,
                   mapel_id=excluded.mapel_id,
                   jam_mulai=excluded.jam_mulai,
                   jam_selesai=excluded.jam_selesai""",
            (pid, hari, URUTAN_HARI.get(hari, 1), jam, rid, gid,
             guru["kode"], mid, mulai, selesai))
        ditambah += 1

    # Pratinjau generate lama tidak relevan setelah jadwal diganti.
    con.execute("DELETE FROM generate_rencana WHERE periode_id=?", (pid,))

    warnings_list = list(data.get("warnings") or [])
    if mapel_kosong:
        warnings_list.append(
            f"{mapel_kosong} sel jadwal tidak menemukan plot yang cocok; "
            "mapel sel dibiarkan kosong. Periksa/import ulang plot mingguan.")
    return {
        "sel_diproses": ditambah,
        "sel_dihapus": lama if mode == "ganti" else 0,
        "mapel_kosong": mapel_kosong,
        "waktu": sorted(data.get("waktu", {}).keys()),
        "warnings": warnings_list,
    }
