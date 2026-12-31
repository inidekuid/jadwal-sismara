# Panduan Kontribusi

Terima kasih ingin mengembangkan Aplikasi Penjadwalan ini. Dokumen ini menjelaskan cara bekerja di repositori agar riwayat git rapi dan perubahan mudah ditinjau.

## Cara Mulai

1. **Fork** repositori ini (untuk kontributor eksternal) atau langsung buat branch (untuk tim sekolah).
2. Ikuti langkah instalasi di [README.md](README.md) sampai aplikasi berjalan di `http://127.0.0.1:5000`.
3. Buat branch baru dari `main` sebelum mengubah apa pun.

## Penamaan Branch

Gunakan awalan sesuai jenis perubahan, lalu deskripsi singkat dengan tanda hubung:

| Awalan | Untuk | Contoh |
|---|---|---|
| `feat/` | fitur baru | `feat/ekspor-jadwal-pdf` |
| `fix/` | perbaikan bug | `fix/bentrok-piket-upacara` |
| `docs/` | dokumentasi saja | `docs/user-guide-screenshot` |
| `refactor/` | penataan kode tanpa perubahan perilaku | `refactor/pisah-query-validasi` |
| `chore/` | perawatan (dependensi, CI, dsb.) | `chore/naikkan-flask` |

## Konvensi Commit (Conventional Commits)

Format: `<tipe>: <deskripsi singkat dalam bahasa Indonesia>`.

```
feat: tambah tombol lompat ke sel kosong di Master Grid
fix: cegah guru pensiun dipilih sebagai piket
docs: lengkapi FAQ panduan pengguna
chore: perbarui Flask ke 3.1
```

Tipe yang dipakai: `feat`, `fix`, `docs`, `refactor`, `chore`, `test`. Satu commit satu maksud; jangan mencampur perbaikan bug dengan fitur baru.

## Menjalankan dan Menguji Perubahan

Jalankan tes otomatis yang tersedia (`python -m unittest discover -s tests -v`), lalu lakukan pemeriksaan manual berikut sesuai area yang Anda ubah:

1. `python app.py` — aplikasi hidup tanpa traceback di konsol (atau `docker compose up --build`).
2. Login admin dan guru (dua peran) — semua halaman yang disentuh terbuka tanpa error 500.
3. Untuk perubahan jadwal: simpan sel lewat Master Grid, coba buat tabrakan guru (harus ditolak atau diminta paksa), jalankan **Generate Otomatis**, lalu **Terapkan** dan **Batalkan Hasil Generate**.
4. Buka halaman **Validasi** — tidak boleh muncul pemeriksaan baru yang gagal akibat perubahan Anda.
5. Buka halaman cetak (per kelas, per guru, semua kelas, piket) bila Anda mengubah tampilan atau data.

## Gaya Kode

- **Python**: ikuti gaya yang sudah ada — `snake_case`, docstring singkat berbahasa Indonesia untuk fungsi yang tidak jelas, SQL ditulis kapital untuk kata kunci. Usahakan lolos `python -m compileall -q src scripts app.py wsgi.py` dan `python -m unittest discover -s tests -v`.
- **Bahasa antarmuka**: label UI, pesan `flash()`, dan komentar tetap **Bahasa Indonesia** agar konsisten dengan seluruh aplikasi.
- **Template Jinja2**: halaman admin mewarisi `templates/base.html`. Gaya visual aplikasi (hitam-putih-abu, IBM Plex, tanpa warna status) dirumuskan di `SKILL.md` (aturan *jadwal-sekolah-design*) — ikuti aturan itu saat mengubah tampilan.
- **Database**: perubahan struktur tabel dilakukan sebagai *migrasi ringan* di `init_db()` (pola: cek kolom/tabel, backup otomatis via `_cadangkan_db()`, lalu `ALTER`/rebuild). Jangan mengubah `schema.sql` dan lupa migrasinya — keduanya harus konsisten.

## Aturan Data

- **Jangan pernah commit** `*.db`, dokumen Excel/PDF sumber, atau konten apa pun yang memuat nama/NIP guru asli. `.gitignore` sudah menguncinya; jangan dilepaskan.
- Contoh data di dokumentasi dan screenshot harus fiktif (nama dan kode guru boleh diarukan, mis. `AB1 — Budi Santoso`).

## Alur Pull Request

1. Pastikan branch Anda berisi commit yang rapi (tipe sesuai daftar di atas).
2. Push ke fork/origin: `git push origin feat/nama-fitur`.
3. Buka PR ke `main` dengan judul yang sama dengan commit utama, isi [.github/pull_request_template.md](.github/pull_request_template.md).
4. Jelaskan **mengapa** perubahan diperlukan, bukan hanya apa yang diubah. Sertakan langkah penguji agar peninjau bisa mencoba sendiri.
5. Tanggapi komentar peninjauan dengan commit tambahan di branch yang sama.
