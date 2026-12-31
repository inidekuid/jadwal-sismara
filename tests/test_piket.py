# -*- coding: utf-8 -*-
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = str(ROOT / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jadwal_app import web as jadwal_app


class TestPiketManajemen(unittest.TestCase):
    def setUp(self):
        self._orig_db_path = jadwal_app.DB_PATH
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_piket.db"
        jadwal_app.DB_PATH = self.db_path
        con = sqlite3.connect(self.db_path)
        con.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        con.commit()
        con.close()
        jadwal_app.init_db()

        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        for kode, nama in (
            ("A1", "Guru Reguler"),
            ("A2", "Kepala Sekolah"),
            ("A3", "Wakil Kepala"),
            ("A4", "Tim Kurikulum"),
            ("A5", "Tim Kesiswaan"),
        ):
            con.execute(
                "INSERT INTO guru (kode, nama, status, password_hash) "
                "VALUES (?,?, 'aktif', 'x')", (kode, nama))
        tugas = [
            ("A2", "Kepala Sekolah", 24),
            ("A3", "Wakil Kepala Sekolah", 12),
            ("A4", "Tim Manajemen Bidang Kurikulum", 12),
            ("A5", "Tim Manajemen Bidang Kesiswaan", 12),
        ]
        for kode, kategori, jam in tugas:
            gid = con.execute("SELECT id FROM guru WHERE kode=?",
                              (kode,)).fetchone()["id"]
            con.execute(
                "INSERT INTO tugas_tambahan (periode_id, guru_id, kategori, jam) "
                "VALUES (1, ?, ?, ?)", (gid, kategori, jam))
        con.commit()
        self.reguler_id = con.execute(
            "SELECT id FROM guru WHERE kode='A1'").fetchone()["id"]
        self.dilarang_ids = {r["id"] for r in con.execute(
            "SELECT id FROM guru WHERE kode IN ('A2','A3','A4','A5')")}
        con.close()

        jadwal_app.app.config["TESTING"] = True
        self.client = jadwal_app.app.test_client()
        with self.client.session_transaction() as sess:
            sess["role"] = "admin"
            sess["nama"] = "Admin"

    def tearDown(self):
        jadwal_app.DB_PATH = self._orig_db_path
        self._tmpdir.cleanup()

    def test_generate_piket_mengecualikan_semua_tim_manajemen(self):
        # Indikator ketersediaan hanya menghitung guru reguler.
        page = self.client.get("/admin/piket")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("1 tersedia", html)
        self.assertIn("1 guru yang boleh piket", html)
        self.assertNotIn("A4 — Tim Kurikulum", html)

        res = self.client.post(
            "/admin/piket/auto",
            data={"target_per_slot": "1", "ganti_semua": "1"},
        )
        self.assertEqual(res.status_code, 302)

        con = sqlite3.connect(self.db_path)
        guru_ids = {r[0] for r in con.execute(
            "SELECT DISTINCT guru_id FROM jadwal_piket WHERE periode_id=1")}
        total = con.execute(
            "SELECT COUNT(*) FROM jadwal_piket WHERE periode_id=1").fetchone()[0]
        con.close()
        self.assertEqual(guru_ids, {self.reguler_id})
        self.assertFalse(guru_ids & self.dilarang_ids)
        self.assertGreater(total, 0)

    def test_generate_dan_input_piket_menghormati_hari_mgmp(self):
        con = sqlite3.connect(self.db_path)
        mapel_id = con.execute(
            "SELECT id FROM mapel WHERE nama='Matematika'").fetchone()[0]
        con.execute(
            "INSERT INTO rombel (tingkat, nomor, kode) VALUES ('X', 1, 'X.1')")
        rombel_id = con.execute(
            "SELECT id FROM rombel WHERE kode='X.1'").fetchone()[0]
        con.execute(
            "INSERT INTO plot_jam (periode_id, guru_id, mapel_id, rombel_id, jam) "
            "VALUES (1, ?, ?, ?, 4)", (self.reguler_id, mapel_id, rombel_id))
        con.execute(
            "INSERT INTO mgmp (mapel_id, hari, jam_maks) VALUES (?, 'Rabu', 4)",
            (mapel_id,))
        con.commit()
        con.close()

        # Tambah manual di Rabu jam 5 harus ditolak karena MGMP setelah jam 4.
        res = self.client.post(
            "/admin/piket/aksi",
            data={"aksi": "tambah", "guru_id": str(self.reguler_id),
                  "hari": "Rabu", "jam_ke": "5"},
        )
        self.assertEqual(res.status_code, 302)

        # Generate otomatis tidak boleh mengisi Rabu jam 5-10 untuk guru itu.
        res = self.client.post(
            "/admin/piket/auto",
            data={"target_per_slot": "1", "ganti_semua": "1"},
        )
        self.assertEqual(res.status_code, 302)
        con = sqlite3.connect(self.db_path)
        mgmp_rows = con.execute(
            "SELECT COUNT(*) FROM jadwal_piket WHERE periode_id=1 "
            "AND guru_id=? AND hari='Rabu' AND jam_ke > 4",
            (self.reguler_id,)).fetchone()[0]
        rabu_pagi = con.execute(
            "SELECT COUNT(*) FROM jadwal_piket WHERE periode_id=1 "
            "AND guru_id=? AND hari='Rabu' AND jam_ke <= 4",
            (self.reguler_id,)).fetchone()[0]
        con.close()
        self.assertEqual(mgmp_rows, 0)
        self.assertEqual(rabu_pagi, 4)

        # Indikator menampilkan info MGMP pada Rabu jam 5.
        page = self.client.get("/admin/piket")
        self.assertEqual(page.status_code, 200)
        self.assertIn("1 MGMP", page.get_data(as_text=True))

    def test_tambah_piket_manual_menolak_tim_manajemen(self):
        for gid in self.dilarang_ids:
            res = self.client.post(
                "/admin/piket/aksi",
                data={"aksi": "tambah", "guru_id": str(gid),
                      "hari": "Senin", "jam_ke": "1"},
            )
            self.assertEqual(res.status_code, 302)
        con = sqlite3.connect(self.db_path)
        total = con.execute(
            "SELECT COUNT(*) FROM jadwal_piket WHERE periode_id=1").fetchone()[0]
        con.close()
        self.assertEqual(total, 0)


if __name__ == "__main__":
    unittest.main()
