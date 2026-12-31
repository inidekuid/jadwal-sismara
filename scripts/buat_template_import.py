# -*- coding: utf-8 -*-
"""Buat file template Excel untuk fitur Admin -> Import Data.

Jalankan ulang bila format template perlu diperbarui:
    python scripts/buat_template_import.py
Output ada di ``template_import/``.
"""
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "template_import"
OUT.mkdir(exist_ok=True)

JUDUL = Font(bold=True)
KEPALA = Font(bold=True, color="FFFFFF")
KEPALA_FILL = PatternFill("solid", fgColor="111111")
TEBAL = Font(bold=True)


def _hias_header(ws, row, max_col):
    for c in range(1, max_col + 1):
        sel = ws.cell(row, c)
        sel.font = KEPALA
        sel.fill = KEPALA_FILL
        sel.alignment = Alignment(horizontal="center", vertical="center",
                                  wrap_text=True)


def buat_template_guru():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data Guru"
    ws.append(["NO", "NIP", "Nama", "Kodeguru", "Status"])
    ws.append([1, "198001012005011001", "Contoh Guru Satu, S.Pd.", "A1", "Guru"])
    ws.append([2, "198502022010012002", "Contoh Guru Dua, S.Pd.", "A2", "Guru"])
    ws.append([3, "197001011995011001", "Contoh Kepala Sekolah, M.Pd.", "I1", "Kepala Sekolah"])
    _hias_header(ws, 1, 5)
    lebar = [6, 22, 34, 12, 18]
    for i, w in enumerate(lebar, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    petunjuk = wb.create_sheet("Petunjuk")
    petunjuk.append(["PETUNJUK IMPORT DATA GURU"])
    petunjuk["A1"].font = Font(bold=True, size=13)
    for baris in [
        "1. Isi sheet 'Data Guru'. Baris contoh (A1, A2, I1) wajib diganti/dihapus.",
        "2. Kolom wajib: Nama dan Kodeguru. NIP boleh dikosongkan.",
        "3. Status: 'Guru' atau 'Kepala Sekolah' (aktif), atau 'Pensiun'.",
        "4. Kode guru dicocokkan ke data lama: jika sudah ada diperbarui, jika belum ditambahkan.",
        "5. Password awal guru baru = kode gurunya (contoh A1 -> password A1).",
        "6. Jangan mengubah nama kolom header di baris 1.",
    ]:
        petunjuk.append([baris])
    petunjuk.column_dimensions["A"].width = 96
    wb.save(OUT / "template_data_guru.xlsx")


def buat_template_kelas():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Kelas"
    ws.append(["Kode", "Tingkat"])
    for tingkat in ("X", "XI", "XII"):
        for no in range(1, 12):
            ws.append([f"{tingkat}.{no}", tingkat])
    _hias_header(ws, 1, 2)
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 12

    petunjuk = wb.create_sheet("Petunjuk")
    petunjuk.append(["PETUNJUK IMPORT DATA KELAS"])
    petunjuk["A1"].font = Font(bold=True, size=13)
    for baris in [
        "1. Isi sheet 'Kelas' dengan kolom Kode dan Tingkat.",
        "2. Format kode: X.1, X.2, ..., XI.1, ..., XII.11.",
        "3. Tingkat harus X, XI, atau XII dan harus cocok dengan awalan kode.",
        "4. Daftar di template sudah berisi 33 kelas standar; sesuaikan/hapus bila perlu.",
        "5. Kode kelas dicocokkan ke data lama: jika sudah ada diperbarui, jika belum ditambahkan.",
    ]:
        petunjuk.append([baris])
    petunjuk.column_dimensions["A"].width = 92
    wb.save(OUT / "template_kelas.xlsx")


CLASS_CODES = (
    [f"X.{i}" for i in range(1, 12)]
    + [f"XI.{i}" for i in range(1, 12)]
    + [f"XII.{i}" for i in range(1, 12)]
)


def buat_template_plot():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "entri jam ajar"
    ws.cell(1, 1, "PEMBAGIAN TUGAS GURU DALAM KEGIATAN BELAJAR MENGAJAR").font = JUDUL
    ws.cell(2, 1, "SMA NEGERI 1 JEPARA").font = JUDUL
    ws.cell(3, 1, "SEMESTER .... TAHUN AJARAN ....").font = JUDUL

    for i in range(1, 24):
        ws.cell(4, i + 2, i)

    for col, teks in {
        1: "No.", 2: "Kode", 3: "Kode", 4: "Nama", 5: "Mata Pelajaran",
        6: "X", 17: "XI", 28: "XII", 39: "Jam Tatap Muka",
        41: "Tugas Tambahan", 48: "Ekuivalensi Kegiatan Guru",
        50: "Jumlah", 51: "Uraian",
    }.items():
        ws.cell(5, col, teks).font = TEBAL

    for idx, kode_kelas in enumerate(CLASS_CODES):
        ws.cell(6, 6 + idx, kode_kelas).font = TEBAL
    for col, teks in {
        39: "Tatap Muka", 40: "Guru Wali", 41: "Wali Kelas",
        42: "Piket", 43: "Ko Kokurikuler", 44: "Kepala Sekolah",
        45: "Wakil Kepala Sekolah", 46: "Kepala Lab", 47: "Ka Perpus",
        48: "Pembina Ekstra kurikuler", 49: "Wali Kelas",
    }.items():
        ws.cell(6, col, teks).font = TEBAL
    for c in range(1, 52):
        ws.cell(5, c).alignment = Alignment(horizontal="center", wrap_text=True)
        ws.cell(6, c).alignment = Alignment(horizontal="center", wrap_text=True)
    ws.freeze_panes = "F7"

    # Contoh pengisian (ganti/hapus sebelum import).
    ws.cell(7, 1, 1)
    ws.cell(7, 2, "A1")
    ws.cell(7, 3, "A1")
    ws.cell(7, 4, "Contoh Guru Satu, S.Pd.")
    ws.cell(7, 5, "Matematika")
    ws.cell(7, 6, 4)   # X.1
    ws.cell(7, 7, 4)   # X.2
    ws.cell(7, 39, 8)
    ws.cell(7, 40, 2)
    ws.cell(7, 50, 10)

    ws.cell(8, 1, 2)
    ws.cell(8, 2, "A2")
    ws.cell(8, 3, "A2")
    ws.cell(8, 4, "Contoh Guru Dua, S.Pd.")
    ws.cell(8, 5, "Bahasa Indonesia")
    ws.cell(8, 6, 4)
    ws.cell(8, 39, 4)
    ws.cell(8, 40, 2)
    ws.cell(8, 50, 6)

    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 7
    ws.column_dimensions["C"].width = 7
    ws.column_dimensions["D"].width = 32
    ws.column_dimensions["E"].width = 38
    for c in range(6, 39):
        ws.column_dimensions[get_column_letter(c)].width = 6

    petunjuk = wb.create_sheet("Petunjuk")
    petunjuk.append(["PETUNJUK IMPORT PLOT MINGGUAN"])
    petunjuk["A1"].font = Font(bold=True, size=13)
    for baris in [
        "1. Isi sheet 'entri jam ajar'. Baris contoh (A1, A2) wajib diganti/dihapus.",
        "2. Kolom kode guru ada di kolom B (atau C), nama di D, mapel di E.",
        "3. Isi jumlah jam per minggu pada kolom kelas X.1..XII.11 (mulai kolom F).",
        "4. Kosongkan sel kelas yang tidak diajar.",
        "5. Kolom Tugas Tambahan (Guru Wali, Wali Kelas, Piket, Ko Kokurikuler, Kepala Sekolah, Wakil Kepala Sekolah, Kepala Lab, Ka Perpus, Pembina Ekstrakurikuler) diisi jam/minggu bila ada.",
        "6. Satu guru boleh lebih dari satu baris bila mengajar beberapa mapel (kode dan nama diulang).",
        "7. Gunakan nama mapel standar SMA; nama yang belum ada akan ditambahkan otomatis.",
        "8. Jangan mengubah posisi baris header dan baris kode kelas.",
    ]:
        petunjuk.append([baris])
    petunjuk.column_dimensions["A"].width = 120
    wb.save(OUT / "template_plot_mengajar_perminggu.xlsx")


WAKTU = [
    ("07.00 - 07.45", "07:00", "07:45"),
    ("07.45 - 08.30", "07:45", "08:30"),
    ("08.30 - 09.15", "08:30", "09:15"),
    ("09.30 - 10.15", "09:30", "10:15"),
    ("10.15 - 11.00", "10:15", "11:00"),
    ("11.00 - 11.45", "11:00", "11:45"),
    ("12.30 - 13.15", "12:30", "13:15"),
    ("13.15 - 14.00", "13:15", "14:00"),
    ("14.00 - 14.45", "14:00", "14:45"),
    ("14.45 - 15.30", "14:45", "15:30"),
]


def buat_template_jadwal():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "jadwalNew "
    ws.cell(1, 1, "Lampiran III").font = JUDUL
    ws.cell(2, 1, "SK Kepala SMA Negeri 1 JEPARA").font = JUDUL
    ws.cell(5, 1, "JADWAL AJAR GURU").font = JUDUL
    ws.cell(6, 1, "SMA NEGERI 1 JEPARA").font = JUDUL
    ws.cell(7, 1, "SEMESTER .... TAHUN AJARAN ....").font = JUDUL

    ws.cell(9, 1, "Hari").font = TEBAL
    ws.cell(9, 2, "Jam ke-").font = TEBAL
    ws.cell(9, 3, "Waktu").font = TEBAL
    ws.cell(9, 6, "Kelas X").font = TEBAL
    ws.cell(9, 17, "Kelas XI").font = TEBAL
    ws.cell(9, 28, "Kelas XII").font = TEBAL
    for idx, kode_kelas in enumerate(CLASS_CODES):
        ws.cell(10, 6 + idx, kode_kelas).font = TEBAL
        ws.cell(10, 6 + idx).alignment = Alignment(horizontal="center")
    ws.freeze_panes = "F11"

    row = 11
    for hari in ("Senin", "Selasa", "Rabu", "Kamis", "Jumat"):
        if hari == "Senin":
            ws.cell(row, 1, hari)
            ws.cell(row, 6, "UPACARA")
            ws.cell(row, 17, "UPACARA")
            ws.cell(row, 28, "UPACARA")
            row += 1
        jumlah_jam = 8 if hari == "Jumat" else 10
        for jam_ke in range(1, jumlah_jam + 1):
            teks_waktu, mulai, selesai = WAKTU[jam_ke - 1]
            ws.cell(row, 1, hari if jam_ke == 1 else None)
            ws.cell(row, 2, jam_ke)
            ws.cell(row, 3, teks_waktu)
            # Satu contoh pengisian; ganti/hapus sebelum import.
            if hari == "Senin" and jam_ke == 1:
                ws.cell(row, 6, "A1")
            row += 1

    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 8
    ws.column_dimensions["C"].width = 15
    for c in range(6, 39):
        ws.column_dimensions[get_column_letter(c)].width = 6

    petunjuk = wb.create_sheet("Petunjuk")
    petunjuk.append(["PETUNJUK IMPORT JADWAL PELAJARAN"])
    petunjuk["A1"].font = Font(bold=True, size=13)
    for baris in [
        "1. Isi sheet 'jadwalNew'. Contoh kode A1 di Senin jam 1 X.1 wajib diganti/dihapus.",
        "2. Kolom A = Hari (Senin-Jumat), B = Jam ke- (1-10; Jumat 1-8), C = Waktu.",
        "3. Kolom F..AL = kelas X.1..XII.11. Isi dengan kode guru (contoh A1, N4, R5).",
        "4. Kosongkan sel bila tidak ada jadwal; baris UPACARA diabaikan.",
        "5. Mapel tiap sel diambil dari plot mingguan. Import plot terlebih dahulu.",
        "6. Import guru dan kelas terlebih dahulu sebelum import jadwal.",
        "7. Jangan mengubah posisi baris header (baris 9-10) dan kolom kelas.",
    ]:
        petunjuk.append([baris])
    petunjuk.column_dimensions["A"].width = 110
    wb.save(OUT / "template_jadwal_pelajaran.xlsx")


if __name__ == "__main__":
    buat_template_guru()
    buat_template_kelas()
    buat_template_plot()
    buat_template_jadwal()
    print(f"Template dibuat di {OUT}")
