## Ringkasan

<!-- Mengapa perubahan ini diperlukan? Rujuk issue bila ada (mis. "Menutup #12"). -->

## Jenis Perubahan

- [ ] `feat` — fitur baru
- [ ] `fix` — perbaikan bug
- [ ] `docs` — dokumentasi saja
- [ ] `refactor` — penataan kode tanpa perubahan perilaku
- [ ] `chore` — perawatan (dependensi, konfigurasi)

## Cara Mengujinya

<!-- Langkah persis agar peninjau bisa mengulang: jalankan apa, klik apa, lihat apa. -->
1.
2.

## Pemeriksaan

- [ ] `python app.py` jalan tanpa traceback
- [ ] Pemeriksaan manual sesuai [CONTRIBUTING.md](../CONTRIBUTING.md#menjalankan-dan-menguji-perubahan) sudah dilakukan
- [ ] Perubahan skema database (jika ada): migrasi di `init_db()` + `schema.sql` konsisten, dan ada backup otomatis sebelum rebuild
- [ ] Tidak ada file `*.db`, dokumen sumber sekolah, atau data pribadi (nama/NIP guru) yang ikut di-commit
- [ ] Label UI dan pesan tetap Bahasa Indonesia; tampilan mengikuti gaya hitam-putih-abu di `SKILL.md`
- [ ] Commit memakai Conventional Commits
