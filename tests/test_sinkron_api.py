# -*- coding: utf-8 -*-
import json
import os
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
from jadwal_app.sinkron_api import suggested_idtp


class TestSinkronApi(unittest.TestCase):
    def setUp(self):
        self._orig_db_path = jadwal_app.DB_PATH
        self._orig_env_token = os.environ.get("JADWAL_SYNC_TOKEN")
        os.environ.pop("JADWAL_SYNC_TOKEN", None)

        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_jadwal.db"
        jadwal_app.DB_PATH = self.db_path

        schema_sql = (ROOT / "schema.sql").read_text(encoding="utf-8")
        con = sqlite3.connect(self.db_path)
        con.executescript(schema_sql)
        con.commit()
        con.close()

        jadwal_app.init_db()
        self._seed_fixture()

        jadwal_app.app.config["TESTING"] = True
        self.client = jadwal_app.app.test_client()

    def tearDown(self):
        jadwal_app.DB_PATH = self._orig_db_path
        if self._orig_env_token is not None:
            os.environ["JADWAL_SYNC_TOKEN"] = self._orig_env_token
        else:
            os.environ.pop("JADWAL_SYNC_TOKEN", None)
        self._tmpdir.cleanup()

    def _seed_fixture(self):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT OR REPLACE INTO meta(kunci, nilai) VALUES (?, ?)",
            ("sync_api_token", "test-secret-token-123"),
        )
        # Active period (id=1 created by init_db -> update to known values)
        con.execute(
            "UPDATE periode SET tahun_ajaran='2026/2027', semester='Gasal', aktif=1 WHERE id=1"
        )
        con.execute(
            "INSERT INTO periode(id, tahun_ajaran, semester, aktif) VALUES (2, '2026/2027', 'Genap', 0)"
        )
        con.execute(
            "INSERT INTO waktu_pelajaran(jam_ke, jam_mulai, jam_selesai) VALUES (1, '07:00', '07:45'), (2, '07:45', '08:30')"
        )
        con.execute(
            "INSERT INTO guru(id, kode, nip, nama, mapel_utama, status, peran) VALUES "
            "(1, 'A1', '198001012005011001', 'Guru Satu', 'Matematika', 'aktif', 'guru'),"
            "(2, 'I1', '', 'Kepala Sekolah', '', 'aktif', 'guru')"
        )
        con.execute("INSERT OR IGNORE INTO mapel(nama) VALUES ('Matematika')")
        self.mapel_id = con.execute(
            "SELECT id FROM mapel WHERE nama='Matematika'").fetchone()[0]
        con.execute("INSERT INTO rombel(id, tingkat, nomor, kode) VALUES (1, 'X', 1, 'X.1')")
        con.execute(
            "INSERT INTO plot_jam(periode_id, guru_id, mapel_id, rombel_id, jam) VALUES (1, 1, ?, 1, 4)",
            (self.mapel_id,)
        )
        con.execute(
            "INSERT INTO jadwal_ajar(periode_id, hari, urutan_hari, jam_ke, rombel_id, guru_id, kode_guru, mapel_id, jam_mulai, jam_selesai) "
            "VALUES (1, 'Senin', 1, 1, 1, 1, 'A1', ?, '07:00', '07:45')",
            (self.mapel_id,)
        )
        con.execute(
            "INSERT INTO jadwal_piket(periode_id, hari, jam_ke, guru_id, catatan) "
            "VALUES (1, 'Senin', 1, 1, 'Gerbang depan'), (1, 'Jumat', 2, 1, NULL)"
        )
        hari_json = json.dumps([
            {
                "tanggal": "2026-11-24",
                "sesi": [
                    {"nama": "Sesi 1", "mulai": "07:30", "selesai": "09:30"},
                    {"nama": "Sesi 2", "mulai": "10:00", "selesai": "12:00"},
                ],
            }
        ])
        con.execute(
            "INSERT INTO pengawasan_setting(periode_id, ruang, sesi, hari, mode, pool) "
            "VALUES (1, '[\"R1\"]', '[]', ?, 'pasangan', 'reguler')",
            (hari_json,),
        )
        con.execute(
            "INSERT INTO tes_jadwal(periode_id, tanggal, sesi, tingkat, mapel) "
            "VALUES (1, '2026-11-24', 1, 'X', 'MATEMATIKA')"
        )
        con.execute(
            "INSERT INTO pengawasan(periode_id, hari, sesi, ruang, guru_id, urutan) "
            "VALUES (1, '2026-11-24', 1, 'R1', 1, 1)"
        )
        con.commit()
        con.close()

    def test_suggested_idtp_formats_gasal_ganjil_genap(self):
        self.assertEqual(suggested_idtp("2026/2027", "Gasal"), "20261")
        self.assertEqual(suggested_idtp("2026/2027", "Ganjil"), "20261")
        self.assertEqual(suggested_idtp("2026/2027", "Genap"), "20262")

    def test_api_rejects_missing_or_wrong_bearer_token(self):
        for url in ("/api/v1/sinkron/periode", "/api/v1/sinkron/paket"):
            res_no_auth = self.client.get(url)
            self.assertEqual(res_no_auth.status_code, 401, url)

            res_bad = self.client.get(url, headers={"Authorization": "Bearer wrong-token"})
            self.assertEqual(res_bad.status_code, 401, url)

    def test_api_periode_lists_all_periods_with_suggested_idtp(self):
        res = self.client.get(
            "/api/v1/sinkron/periode",
            headers={"Authorization": "Bearer test-secret-token-123"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["periodes"]), 2)
        by_id = {p["id"]: p for p in data["periodes"]}
        self.assertEqual(by_id[1]["suggested_idtp"], "20261")
        self.assertTrue(by_id[1]["aktif"])
        self.assertEqual(by_id[2]["suggested_idtp"], "20262")
        self.assertFalse(by_id[2]["aktif"])

    def test_api_paket_returns_complete_schema_including_ujian_sesi(self):
        res = self.client.get(
            "/api/v1/sinkron/paket?periode_id=1",
            headers={"Authorization": "Bearer test-secret-token-123"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ok"])
        for key in (
            "periode",
            "waktu_pelajaran",
            "guru",
            "mapel",
            "rombel",
            "plot_jam",
            "jadwal_ajar",
            "jadwal_piket",
            "ujian",
        ):
            self.assertIn(key, data)

        self.assertEqual(data["periode"]["id"], 1)
        self.assertEqual(data["periode"]["suggested_idtp"], "20261")

        self.assertEqual(
            data["waktu_pelajaran"][0],
            {"jam_ke": 1, "jam_mulai": "07:00", "jam_selesai": "07:45"},
        )
        self.assertEqual(
            set(data["guru"][0].keys()),
            {"id", "kode", "nip", "nama", "status"},
        )
        self.assertEqual(set(data["mapel"][0].keys()), {"id", "nama"})
        self.assertEqual(set(data["rombel"][0].keys()), {"id", "tingkat", "nomor", "kode"})
        self.assertEqual(
            data["plot_jam"][0],
            {
                "guru_id": 1,
                "nip": "198001012005011001",
                "kode_guru": "A1",
                "nama_guru": "Guru Satu",
                "mapel_id": self.mapel_id,
                "mapel_nama": "Matematika",
                "rombel_id": 1,
                "rombel_kode": "X.1",
                "jam": 4,
            },
        )
        self.assertEqual(
            data["jadwal_ajar"][0],
            {
                "hari": "Senin",
                "urutan_hari": 1,
                "jam_ke": 1,
                "rombel_kode": "X.1",
                "nip": "198001012005011001",
                "kode_guru": "A1",
                "nama_guru": "Guru Satu",
                "mapel_nama": "Matematika",
                "jam_mulai": "07:00",
                "jam_selesai": "07:45",
            },
        )
        piket_by_hari = {row["hari"]: row for row in data["jadwal_piket"]}
        self.assertEqual(piket_by_hari["Senin"]["urutan_hari"], 1)
        self.assertEqual(piket_by_hari["Jumat"]["urutan_hari"], 5)
        self.assertEqual(piket_by_hari["Senin"]["nama_guru"], "Guru Satu")
        self.assertEqual(
            set(piket_by_hari["Senin"].keys()),
            {"hari", "urutan_hari", "jam_ke", "nip", "kode_guru", "nama_guru", "catatan"},
        )

        ujian = data["ujian"]
        self.assertEqual(ujian["mode"], "pasangan")
        self.assertEqual(
            ujian["sesi"],
            [
                {
                    "tanggal": "2026-11-24",
                    "sesi_no": 1,
                    "nama_sesi": "Sesi 1",
                    "jam_mulai": "07:30",
                    "jam_selesai": "09:30",
                },
                {
                    "tanggal": "2026-11-24",
                    "sesi_no": 2,
                    "nama_sesi": "Sesi 2",
                    "jam_mulai": "10:00",
                    "jam_selesai": "12:00",
                },
            ],
        )
        self.assertEqual(
            ujian["jadwal_tes"],
            [{"tanggal": "2026-11-24", "sesi_no": 1, "tingkat": "X", "mapel": "MATEMATIKA"}],
        )
        self.assertEqual(
            ujian["pengawasan"],
            [
                {
                    "tanggal": "2026-11-24",
                    "sesi_no": 1,
                    "ruang": "R1",
                    "urutan": 1,
                    "nip": "198001012005011001",
                    "kode_guru": "A1",
                    "nama_guru": "Guru Satu",
                }
            ],
        )

    def test_api_paket_returns_404_for_unknown_periode_id(self):
        res = self.client.get(
            "/api/v1/sinkron/paket?periode_id=9999",
            headers={"Authorization": "Bearer test-secret-token-123"},
        )
        self.assertEqual(res.status_code, 404)
        data = res.get_json()
        self.assertFalse(data["ok"])

    def test_admin_token_rotation_requires_admin_login_and_persists_meta(self):
        unauth = self.client.post("/admin/sinkron/token")
        self.assertEqual(unauth.status_code, 302)
        self.assertIn("/login", unauth.headers["Location"])

        with self.client.session_transaction() as sess:
            sess["role"] = "admin"
            sess["nama"] = "Admin"

        res = self.client.post("/admin/sinkron/token")
        self.assertEqual(res.status_code, 302)

        con = sqlite3.connect(self.db_path)
        row = con.execute(
            "SELECT nilai FROM meta WHERE kunci='sync_api_token'"
        ).fetchone()
        con.close()
        self.assertIsNotNone(row)
        token1 = row[0]
        self.assertEqual(len(token1), 64)
        int(token1, 16)

        # Rotate again -> must produce a new 64-char hex token
        res2 = self.client.post("/admin/sinkron/token")
        self.assertEqual(res2.status_code, 302)
        con = sqlite3.connect(self.db_path)
        token2 = con.execute(
            "SELECT nilai FROM meta WHERE kunci='sync_api_token'"
        ).fetchone()[0]
        con.close()
        self.assertEqual(len(token2), 64)
        self.assertNotEqual(token1, token2)

        # Admin page renders integration card with token status, copy/toggle box, and missing NIP count
        admin_page = self.client.get("/admin")
        self.assertEqual(admin_page.status_code, 200)
        html = admin_page.get_data(as_text=True)
        self.assertIn("Integrasi MCKS / Jurnal", html)
        self.assertIn("Aktif", html)
        self.assertIn("Guru aktif tanpa NIP", html)
        self.assertIn("<strong>1</strong>", html)
        self.assertIn('id="syncTokenBox"', html)
        self.assertIn('id="btnCopySyncToken"', html)
        self.assertIn('id="btnToggleSyncToken"', html)
        self.assertIn("onsubmit=\"return confirm(", html)

    def test_api_paket_defaults_to_active_periode_and_rejects_non_int(self):
        res_default = self.client.get(
            "/api/v1/sinkron/paket",
            headers={"Authorization": "Bearer test-secret-token-123"},
        )
        self.assertEqual(res_default.status_code, 200)
        self.assertEqual(res_default.get_json()["periode"]["id"], 1)

        res_bad = self.client.get(
            "/api/v1/sinkron/paket?periode_id=abc",
            headers={"Authorization": "Bearer test-secret-token-123"},
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertFalse(res_bad.get_json()["ok"])

    def test_env_token_fallback_when_meta_token_absent(self):
        con = sqlite3.connect(self.db_path)
        con.execute("DELETE FROM meta WHERE kunci='sync_api_token'")
        con.commit()
        con.close()

        # Without env fallback -> 401
        res_unauth = self.client.get(
            "/api/v1/sinkron/periode",
            headers={"Authorization": "Bearer env-fallback-token"},
        )
        self.assertEqual(res_unauth.status_code, 401)

        # With env fallback -> 200
        os.environ["JADWAL_SYNC_TOKEN"] = "env-fallback-token"
        res_ok = self.client.get(
            "/api/v1/sinkron/periode",
            headers={"Authorization": "Bearer env-fallback-token"},
        )
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
