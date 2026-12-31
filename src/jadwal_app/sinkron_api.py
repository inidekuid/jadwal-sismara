# -*- coding: utf-8 -*-
"""Endpoint JSON read-only & manajemen token untuk sinkronisasi ke MCKS / Jurnal."""

import hmac
import json
import os
import re
import secrets

from flask import flash, jsonify, redirect, request, url_for

URUTAN_HARI = {
    "senin": 1,
    "selasa": 2,
    "rabu": 3,
    "kamis": 4,
    "jumat": 5,
    "sabtu": 6,
    "minggu": 7,
}


def suggested_idtp(tahun_ajaran: str, semester: str) -> str:
    """Konversi (tahun_ajaran, semester) jadwal ke format IDTP jurnaldb (YYYY1/YYYY2)."""
    match = re.search(r"(\d{4})", str(tahun_ajaran or ""))
    if not match:
        return ""
    tahun_awal = match.group(1)
    sem = (semester or "").strip().lower()
    kode_sem = "2" if sem in ("genap", "2") else "1"
    return f"{tahun_awal}{kode_sem}"


def get_sync_token(db) -> str:
    """Ambil token sinkronisasi dari meta['sync_api_token'] atau env JADWAL_SYNC_TOKEN."""
    row = db.execute(
        "SELECT nilai FROM meta WHERE kunci='sync_api_token'"
    ).fetchone()
    if row and row["nilai"] and str(row["nilai"]).strip():
        return str(row["nilai"]).strip()
    return os.environ.get("JADWAL_SYNC_TOKEN", "").strip()


def verify_bearer_token(db, auth_header: str) -> bool:
    """Verifikasi header Authorization: Bearer <token> secara constant-time."""
    if not auth_header:
        return False
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    provided = parts[1].strip()
    expected = get_sync_token(db)
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def _format_periode_row(row) -> dict:
    return {
        "id": row["id"],
        "tahun_ajaran": row["tahun_ajaran"],
        "semester": row["semester"],
        "aktif": bool(row["aktif"]),
        "suggested_idtp": suggested_idtp(row["tahun_ajaran"], row["semester"]),
    }


def build_sync_periode_list(db) -> list[dict]:
    """Daftar seluruh periode jadwal beserta suggested_idtp."""
    rows = db.execute(
        "SELECT id, tahun_ajaran, semester, aktif "
        "FROM periode ORDER BY aktif DESC, id DESC"
    ).fetchall()
    return [_format_periode_row(r) for r in rows]


def _parse_ujian_sesi(hari_raw: str) -> list[dict]:
    """Ubah JSON pengawasan_setting.hari menjadi daftar sesi datar terindeks 1."""
    if not hari_raw:
        return []
    try:
        parsed = json.loads(hari_raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    hasil = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        tanggal = str(item.get("tanggal") or "").strip()
        sesi_list = item.get("sesi") or []
        if not tanggal or not isinstance(sesi_list, list):
            continue
        for idx, s in enumerate(sesi_list, start=1):
            if not isinstance(s, dict):
                continue
            nama = str(s.get("nama") or f"Sesi {idx}").strip()
            jam_mulai = str(s.get("mulai") or s.get("jam_mulai") or "").strip()
            jam_selesai = str(s.get("selesai") or s.get("jam_selesai") or "").strip()
            hasil.append({
                "tanggal": tanggal,
                "sesi_no": idx,
                "nama_sesi": nama,
                "jam_mulai": jam_mulai,
                "jam_selesai": jam_selesai,
            })
    return hasil


def build_sync_paket(db, periode_id: int | None) -> dict | None:
    """Bangun paket sinkronisasi lengkap untuk periode tertentu (atau periode aktif)."""
    if periode_id is None:
        p_row = db.execute(
            "SELECT id, tahun_ajaran, semester, aktif "
            "FROM periode WHERE aktif=1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
    else:
        p_row = db.execute(
            "SELECT id, tahun_ajaran, semester, aktif FROM periode WHERE id=?",
            (periode_id,),
        ).fetchone()
    if p_row is None:
        return None

    pid = p_row["id"]

    waktu_pelajaran = [
        {
            "jam_ke": r["jam_ke"],
            "jam_mulai": r["jam_mulai"],
            "jam_selesai": r["jam_selesai"],
        }
        for r in db.execute(
            "SELECT jam_ke, jam_mulai, jam_selesai "
            "FROM waktu_pelajaran ORDER BY jam_ke"
        ).fetchall()
    ]

    guru = [
        {
            "id": r["id"],
            "kode": r["kode"],
            "nip": (r["nip"] or "").strip(),
            "nama": r["nama"],
            "status": r["status"],
        }
        for r in db.execute(
            "SELECT id, kode, nip, nama, status "
            "FROM guru ORDER BY status, kode, id"
        ).fetchall()
    ]

    mapel = [
        {"id": r["id"], "nama": r["nama"]}
        for r in db.execute("SELECT id, nama FROM mapel ORDER BY nama, id").fetchall()
    ]

    rombel = [
        {
            "id": r["id"],
            "tingkat": r["tingkat"],
            "nomor": r["nomor"],
            "kode": r["kode"],
        }
        for r in db.execute(
            "SELECT id, tingkat, nomor, kode FROM rombel ORDER BY tingkat, nomor, id"
        ).fetchall()
    ]

    plot_jam = [
        {
            "guru_id": r["guru_id"],
            "nip": (r["nip"] or "").strip(),
            "kode_guru": r["kode_guru"],
            "nama_guru": r["nama_guru"] or "",
            "mapel_id": r["mapel_id"],
            "mapel_nama": r["mapel_nama"],
            "rombel_id": r["rombel_id"],
            "rombel_kode": r["rombel_kode"],
            "jam": r["jam"],
        }
        for r in db.execute(
            """SELECT p.guru_id, g.nip, g.kode AS kode_guru,
                      g.nama AS nama_guru,
                      p.mapel_id, m.nama AS mapel_nama,
                      p.rombel_id, r.kode AS rombel_kode, p.jam
                 FROM plot_jam p
                 JOIN guru g ON g.id = p.guru_id
                 JOIN mapel m ON m.id = p.mapel_id
                 JOIN rombel r ON r.id = p.rombel_id
                WHERE p.periode_id = ?
                ORDER BY r.tingkat, r.nomor, m.nama, g.kode""",
            (pid,),
        ).fetchall()
    ]

    jadwal_ajar = [
        {
            "hari": r["hari"],
            "urutan_hari": r["urutan_hari"],
            "jam_ke": r["jam_ke"],
            "rombel_kode": r["rombel_kode"],
            "nip": (r["nip"] or "").strip(),
            "kode_guru": r["kode_guru"],
            "nama_guru": r["nama_guru"] or "",
            "mapel_nama": r["mapel_nama"],
            "jam_mulai": r["jam_mulai"],
            "jam_selesai": r["jam_selesai"],
        }
        for r in db.execute(
            """SELECT j.hari, j.urutan_hari, j.jam_ke,
                      r.kode AS rombel_kode,
                      g.nip,
                      COALESCE(NULLIF(j.kode_guru, ''), g.kode) AS kode_guru,
                      g.nama AS nama_guru,
                      m.nama AS mapel_nama,
                      COALESCE(NULLIF(j.jam_mulai, ''), w.jam_mulai) AS jam_mulai,
                      COALESCE(NULLIF(j.jam_selesai, ''), w.jam_selesai) AS jam_selesai
                 FROM jadwal_ajar j
                 JOIN rombel r ON r.id = j.rombel_id
                 LEFT JOIN guru g ON g.id = j.guru_id
                 LEFT JOIN mapel m ON m.id = j.mapel_id
                 LEFT JOIN waktu_pelajaran w ON w.jam_ke = j.jam_ke
                WHERE j.periode_id = ?
                ORDER BY j.urutan_hari, j.jam_ke, r.tingkat, r.nomor""",
            (pid,),
        ).fetchall()
    ]

    piket_rows = db.execute(
        """SELECT jp.hari, jp.jam_ke, g.nip, g.kode AS kode_guru,
                  g.nama AS nama_guru, jp.catatan
             FROM jadwal_piket jp
             JOIN guru g ON g.id = jp.guru_id
            WHERE jp.periode_id = ?""",
        (pid,),
    ).fetchall()
    jadwal_piket = [
        {
            "hari": r["hari"],
            "urutan_hari": URUTAN_HARI.get((r["hari"] or "").strip().lower(), 0),
            "jam_ke": r["jam_ke"],
            "nip": (r["nip"] or "").strip(),
            "kode_guru": r["kode_guru"],
            "nama_guru": r["nama_guru"] or "",
            "catatan": r["catatan"],
        }
        for r in piket_rows
    ]
    jadwal_piket.sort(
        key=lambda x: (x["urutan_hari"], x["jam_ke"], x["kode_guru"] or "")
    )

    ps_row = db.execute(
        "SELECT mode, hari FROM pengawasan_setting WHERE periode_id=?",
        (pid,),
    ).fetchone()
    ujian_mode = (ps_row["mode"] if ps_row and ps_row["mode"] else "single")
    ujian_sesi = _parse_ujian_sesi(ps_row["hari"]) if ps_row else []

    jadwal_tes = [
        {
            "tanggal": r["tanggal"],
            "sesi_no": r["sesi"],
            "tingkat": r["tingkat"],
            "mapel": r["mapel"],
        }
        for r in db.execute(
            """SELECT tanggal, sesi, tingkat, mapel
                 FROM tes_jadwal
                WHERE periode_id = ?
                ORDER BY tanggal, sesi, tingkat, mapel""",
            (pid,),
        ).fetchall()
    ]

    pengawasan_rows = [
        {
            "tanggal": r["hari"],
            "sesi_no": r["sesi"],
            "ruang": r["ruang"],
            "urutan": r["urutan"],
            "nip": (r["nip"] or "").strip(),
            "kode_guru": r["kode_guru"],
            "nama_guru": r["nama_guru"],
        }
        for r in db.execute(
            """SELECT pw.hari, pw.sesi, pw.ruang, pw.urutan,
                      g.nip, g.kode AS kode_guru, g.nama AS nama_guru
                 FROM pengawasan pw
                 JOIN guru g ON g.id = pw.guru_id
                WHERE pw.periode_id = ?
                ORDER BY pw.hari, pw.sesi, pw.ruang, pw.urutan""",
            (pid,),
        ).fetchall()
    ]

    return {
        "periode": _format_periode_row(p_row),
        "waktu_pelajaran": waktu_pelajaran,
        "guru": guru,
        "mapel": mapel,
        "rombel": rombel,
        "plot_jam": plot_jam,
        "jadwal_ajar": jadwal_ajar,
        "jadwal_piket": jadwal_piket,
        "ujian": {
            "mode": ujian_mode,
            "sesi": ujian_sesi,
            "jadwal_tes": jadwal_tes,
            "pengawasan": pengawasan_rows,
        },
    }


def register_sync_routes(app, get_db, require_admin):
    """Daftarkan endpoint API read-only sinkronisasi & rotasi token admin."""

    @app.route("/api/v1/sinkron/periode", methods=["GET"])
    def api_sinkron_periode():
        con = get_db()
        try:
            if not verify_bearer_token(con, request.headers.get("Authorization", "")):
                return jsonify({"ok": False, "error": "Unauthorized"}), 401
            return jsonify({"ok": True, "periodes": build_sync_periode_list(con)})
        finally:
            con.close()

    @app.route("/api/v1/sinkron/paket", methods=["GET"])
    def api_sinkron_paket():
        con = get_db()
        try:
            if not verify_bearer_token(con, request.headers.get("Authorization", "")):
                return jsonify({"ok": False, "error": "Unauthorized"}), 401
            raw_pid = request.args.get("periode_id", "").strip()
            pid = None
            if raw_pid:
                try:
                    pid = int(raw_pid)
                except ValueError:
                    return jsonify(
                        {"ok": False, "error": "Parameter periode_id tidak valid"}
                    ), 400
            paket = build_sync_paket(con, pid)
            if paket is None:
                return jsonify(
                    {"ok": False, "error": "Periode tidak ditemukan"}
                ), 404
            return jsonify({"ok": True, **paket})
        finally:
            con.close()

    @app.route("/admin/sinkron/token", methods=["POST"])
    @require_admin
    def admin_sinkron_token():
        token = secrets.token_hex(32)
        con = get_db()
        try:
            con.execute(
                "INSERT INTO meta (kunci, nilai) VALUES ('sync_api_token', ?) "
                "ON CONFLICT(kunci) DO UPDATE SET nilai=excluded.nilai",
                (token,),
            )
            con.commit()
        finally:
            con.close()
        flash(
            "Token sinkronisasi API berhasil dibuat/dirotasi. "
            "Salin token pada kartu Integrasi MCKS / Jurnal di bawah lalu simpan di MCKS -> Sinkronisasi Jadwal -> Pengaturan Token & Koneksi."
        )
        return redirect(url_for("admin"))
