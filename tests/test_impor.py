# -*- coding: utf-8 -*-
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SRC = str(ROOT / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from jadwal_app import impor
from jadwal_app import web as jadwal_app


def _workbook_bytes(rows, title="Sheet1"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class TestImpor(unittest.TestCase):
    def setUp(self):
        self._orig_db_path = jadwal_app.DB_PATH
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_import.db"
        jadwal_app.DB_PATH = self.db_path
        con = sqlite3.connect(self.db_path)
        con.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        con.commit()
        con.close()
        jadwal_app.init_db()
        self.con = sqlite3.connect(self.db_path)
        self.con.row_factory = sqlite3.Row

    def tearDown(self):
        self.con.close()
        jadwal_app.DB_PATH = self._orig_db_path
        self._tmpdir.cleanup()

    def test_mapel_bawaan_otomatis_tersedia_di_instalasi_baru(self):
        mapel = {r["nama"] for r in self.con.execute(
            "SELECT nama FROM mapel")}
        self.assertGreaterEqual(len(mapel), len(impor.MAPEL_BAWAAN))
        self.assertIn("Matematika", mapel)
        self.assertIn("Bahasa Indonesia", mapel)
        self.assertIn("BK", mapel)

    def test_import_guru_kelas_plot_dan_jadwal(self):
        guru_buf = _workbook_bytes([
            ["NO", "NIP", "Nama", "Kodeguru", "Status"],
            [1, "198001012005011001", "Guru Satu, S.Pd.", "A1", "Guru"],
        ])
        self.assertEqual(impor.import_guru(
            self.con, impor.parse_guru_xlsx(guru_buf))["ditambah"], 1)

        kelas_buf = _workbook_bytes([
            ["Kode", "Tingkat"],
            ["X.1", "X"], ["X.2", "X"], ["X.3", "X"],
        ])
        self.assertEqual(impor.import_kelas(
            self.con, impor.parse_kelas_xlsx(kelas_buf))["ditambah"], 3)

        plot_buf = _workbook_bytes([
            ["PEMBAGIAN TUGAS GURU"],
            [],
            [],
            [None, None, 1, 2, 3],
            ["No.", "Kode", "Kode", "Nama", "Mata Pelajaran", "X", None, None,
             "Jam Tatap Muka", "Tugas Tambahan", None, None, None, "Jumlah"],
            [None, None, None, None, None, "X.1", "X.2", "X.3",
             "Tatap Muka", "Guru Wali", "Wakil Kepala Sekolah", None, None,
             "Jumlah"],
            [1, "A1", "A1", "Guru Satu, S.Pd.", "Matematika",
             4, 2, None, 6, 2, None, None, None, 8],
        ], title="entri jam ajar")
        data_plot = impor.parse_plot_xlsx(plot_buf)
        stats = impor.import_plot(self.con, 1, data_plot, mode="ganti")
        self.assertEqual(stats["plot_ditambah"], 2)
        self.assertEqual(stats["mapel_baru"], 0)

        jadwal_buf = _workbook_bytes([
            ["JADWAL AJAR GURU"],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ["Hari", "Jam ke-", "Waktu", None, None,
             "Kelas X", None, None],
            [None, None, None, None, None, "X.1", "X.2", "X.3"],
            ["Senin", 1, "07.00 - 07.45", None, None,
             "A1", None, None],
            [None, 2, "07.45 - 08.30", None, None,
             "A1", None, None],
        ], title="jadwalNew ")
        data_jadwal = impor.parse_jadwal_xlsx(jadwal_buf)
        self.assertEqual(len(data_jadwal["cells"]), 2)
        stats = impor.import_jadwal(self.con, 1, data_jadwal, mode="ganti")
        self.assertEqual(stats["sel_diproses"], 2)
        self.assertEqual(stats["mapel_kosong"], 0)
        row = self.con.execute(
            "SELECT COUNT(*) FROM jadwal_ajar WHERE periode_id=1 "
            "AND mapel_id IS NOT NULL").fetchone()[0]
        self.assertEqual(row, 2)

    def test_import_menolak_file_bukan_excel(self):
        with self.assertRaises(impor.ImportDataError):
            impor.parse_guru_xlsx(io.BytesIO(b"bukan excel"))

    def test_template_import_tersedia_dan_terbaca(self):
        folder = ROOT / "template_import"
        files = {
            "template_data_guru.xlsx": impor.parse_guru_xlsx,
            "template_kelas.xlsx": impor.parse_kelas_xlsx,
            "template_plot_mengajar_perminggu.xlsx": impor.parse_plot_xlsx,
            "template_jadwal_pelajaran.xlsx": impor.parse_jadwal_xlsx,
        }
        for nama, parser in files.items():
            path = folder / nama
            self.assertTrue(path.exists(), nama)
            hasil = parser(path)
            if isinstance(hasil, dict):
                self.assertTrue(hasil.get("plots") or hasil.get("cells"), nama)
            else:
                self.assertTrue(hasil, nama)


if __name__ == "__main__":
    unittest.main()
