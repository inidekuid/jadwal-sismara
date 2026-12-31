# Panduan Pengguna

Panduan ini untuk **admin sekolah dan guru**, ditulis tanpa istilah teknis. Istilah yang dipakai aplikasi:

- **Periode** — tahun ajaran dan semester, mis. *2026/2027 — Gasal*. Semua jadwal tersimpan per periode.
- **Kelas (rombel)** — rombongan belajar, mis. *X.1*.
- **Plot** — jatah jam mengajar seorang guru untuk satu mata pelajaran di satu kelas, sesuai SK pembagian tugas.
- **Sel** — satu kotak jadwal: kelas tertentu, pada hari dan jam tertentu.

## Masuk dan Keluar

1. Buka alamat aplikasi (mis. `http://127.0.0.1:5000` di komputer server, atau alamat yang diberikan sekolah).
2. Masukkan username dan password:
   - Admin: username `admin`.
   - Guru: username adalah **kode guru** (mis. `A1`), password pertama kali sama dengan kode guru itu.
3. Klik **Masuk**. Untuk keluar, klik **Keluar** di kanan atas.

### Cara mengganti password

- **Admin**: dari dasbor admin, cari bagian *Ganti password admin*, isi password baru (minimal 6 karakter), simpan.
- **Guru**: di halaman guru sendiri, isi form *Ganti password*, lalu simpan.

> Lakukan ini segera setelah pertama kali masuk, karena password awal mudah ditebak.

## Import Data dari Excel

Untuk mengisi data dari file Excel resmi (format acuan di folder `local/sumber/`):

1. Buka **Menu Admin → Import Data**. Setiap kartu menyediakan tombol **Unduh Template (.xlsx)** bila Anda belum punya file dengan format yang benar. Ganti/hapus baris contoh di template sebelum mengunggah.
2. **Data Guru** — unggah `Data_guru.xlsx` (kolom NO, NIP, Nama, Kodeguru, Status). Password awal guru baru = kode guru.
3. **Data Kelas** — unggah `kelas.xlsx` (kolom Kode, Tingkat).
4. **Plot Mingguan** — pilih periode tujuan, unggah `plot_mengajar_perminggu.xlsx`; pilih mode *gabung* atau *ganti*. Plot dan tugas tambahan ikut diimpor.
5. **Jadwal Pelajaran** — pilih periode tujuan, unggah `jadwal_pelajaran.xlsx`; pilih mode *ganti* untuk mengganti seluruh jadwal periode. Import plot dulu agar mapel tiap sel terisi benar.

Mapel standar SMA sudah tersedia otomatis pada instalasi baru; tidak perlu diimpor. Setiap import membuat backup database lebih dulu di `data/`.

## Menyiapkan Awal Semester

> Untuk sekolah yang memakai aplikasi ini pertama kali, kerjakan berurutan: identitas → periode → guru → mapel → kelas → plot → jadwal → piket. Dasbor admin menampilkan 7 langkah ini beserta tanda langkah mana yang sudah selesai.

### Cara mengatur identitas sekolah

1. Masuk sebagai admin, buka menu **Periode**.
2. Di bagian *Identitas sekolah & SK*, isi: nama sekolah, nomor SK, nama dan NIP kepala sekolah, tanggal tanda tangan, dan "jadwal berlaku mulai".
3. Klik **Simpan**. Data ini muncul pada kepala semua halaman cetak.

### Cara membuat periode (semester) baru

1. Buka menu **Periode**.
2. Isi tahun ajaran (format `2026/2027`) dan pilih semester **Gasal** atau **Genap**.
3. Centang **Salin plot dari periode aktif** bila pembagian tugas guru tidak berubah — ini menyalin seluruh plot dan tugas tambahan ke periode baru.
4. Klik **Buat**. Periode baru langsung aktif; periode lama menjadi arsip.
5. Untuk berpindah balik, klik **Aktifkan** pada periode yang dituju. Periode aktif ditandai di bilah atas.

> Jadwal (isi per hari/jam) **tidak ikut disalin** — hanya plot-nya. Semester baru memang perlu disusun ulang.

## Mengelola Data Dasar

### Cara menambah atau mengubah guru

1. Buka menu **Data Guru** (Langkah 2).
2. Isi **kode** (mis. `AB1`), **nama**, dan mata pelajaran utama, lalu simpan. Password awal guru = kode guru-nya; sampaikan ke guru bersangkutan agar segera diganti.
3. Untuk mengubah data, klik nama guru di daftar.
4. Guru yang berhenti: klik **Pensiunkan**. Guru pensiun tidak bisa masuk lagi, tetapi riwayat jadwalnya tetap tersimpan. Kode-nya otomatis ditag akhiran `-P` (mis. `E1` menjadi `E1-P`) — kode bertag itu tidak bisa dipakai ulang siapa pun, sedangkan kode aslinya bebas dipakai guru pengganti.
5. **Tugas tambahan** (Guru Wali, Kepala Lab, Wakil Kepala Sekolah, Tim Manajemen Bidang Kurikulum/Kesiswaan/Sarpras/Humas, dst.) diatur di halaman guru: pilih kategori, isi jumlah jam, simpan. Kategori **Kepala Sekolah**, **Wakil Kepala Sekolah**, dan **Tim Manajemen** (termasuk keempat bidangnya) membebaskan guru dari tugas piket; **Kepala Sekolah** juga tidak bisa diberi tugas mengajar. Total jam guru (plot + tugas tambahan) dihitung ulang otomatis.

### Cara mengelola mata pelajaran

1. Buka menu **Mata Pelajaran** (Langkah 3).
2. Ketik nama mapel (mis. `Matematika`) lalu tambahkan. Nama tidak boleh kembar.
3. Mapel yang masih dipakai di plot atau jadwal tidak bisa dihapus.

### Cara menambah atau menghapus kelas

1. Buka menu **Kelas** (Langkah 4).
2. Pilih tingkat (`X`/`XI`/`XII`) lalu tambahkan. Nomor kelas diisi otomatis mulai dari yang kosong (maksimal 11 kelas per tingkat).
3. Menghapus kelas ikut menghapus plot dan jadwal kelas tersebut di semua periode — gunakan dengan hati-hati.

### Cara mengisi plot mingguan (jatah jam mengajar)

1. Buka menu **Plot Mingguan** (Langkah 5).
2. Pilih satu guru. Tabel menampilkan plot guru tersebut seperti lembar SK: baris mata pelajaran, kolom kelas.
3. Tambahkan plot: pilih mapel, kelas, dan jumlah jam per minggu (mis. `Matematika` di `X.1` sebanyak `4`).
4. Setiap penambahan otomatis memperbarui **jumlah jam guru** (plot + tugas tambahan). Cocokkan hasilnya dengan kolom *Jumlah* pada SK.
5. Untuk guru dengan tugas tambahan (Guru Wali, Waka, dsb.), plot tetap diisi hanya untuk jam mengajarnya; tugas tambahan diambil otomatis dari data SK.

## Menyusun Jadwal

### Cara membuat jadwal otomatis (Generate)

1. Buka menu **Jadwal** (Langkah 6), klik **Generate Otomatis**. (Jalankan setelah plot lengkap dan **aturan** di bawah sudah diatur.)
2. Atur pilihan:
   - **Seberapa keras mencari**: *Cepat*, *Sedang*, atau *Teliti* — semakin teliti semakin lama mencari.
   - **Angka acak (seed)**: hasil untuk seed yang sama selalu sama; ganti seed bila hasil kurang pas, lalu coba lagi.
   - **Upacara Senin jam 1**: biarkan aktif bila Senin jam pertama dipakai upacara.
   - **Pola blok**: cara memecah mapel 3/4/5 jam, mis. 4 jam menjadi `2+2`.
   - **Kelas yang mendapat BK**: biasanya XI dan XII.
   - **PJOK 3 jam utuh**: menjaga PJOK tetap satu blok 3 jam.
   - **Pakai jadwal periode lain sebagai contoh**: bila ada jadwal lengkap sebelumnya dengan pembagian tugas yang sama.
3. Klik **Jalankan**. Muncul **pratinjau** hasil: statistik, daftar pelajaran yang belum muat, dan saran perbaikannya.
4. Bila sudah yakin, klik **Terapkan**. Bila belum, klik **Batalkan** — jadwal lama tidak tersentuh sama sekali.
5. Salah terapkan? Di halaman jadwal ada tombol **Batalkan Hasil Generate** yang mengembalikan jadwal seperti sebelumnya (sampai 10 langkah terakhir).

> Aturan yang diikuti generate: satu guru tidak boleh di dua kelas pada jam yang sama, kuota plot tidak boleh terlampaui, mapel dengan hari prioritas diutamakan di hari itu, guru tidak mengajar melewati batas jam pada hari MGMP mapelnya, dan PJOK 3 jam utuh di jam 1–6 atau 8–10.

### Cara mengatur aturan hari & MGMP

1. Dari halaman jadwal, klik **Aturan Hari & MGMP**.
2. Untuk setiap mapel, pilih **hari prioritas** (mis. Matematika lebih dulu di hari Rabu) — boleh dikosongkan.
3. Untuk mapel yang punya MGMP, pilih harinya dan batas jam terakhir guru boleh mengajar di hari itu (mis. maksimal jam ke-4).
4. Simpan. Generate akan mengikuti aturan ini; editor manual juga memperingatkan bila melanggarnya.

### Cara menyunting jadwal manual

Tiga tampilan tersedia di menu **Jadwal**:

- **Per Kelas**: grid satu kelas, hari ke kanan, jam ke bawah. Di bawahnya ada tabel kuota: plot per guru/mapel vs yang sudah terjadwal.
- **Master Grid**: satu hari, semua 33 kelas sekaligus. Gunakan *Cari kode guru* untuk menyorot semua jam seorang guru, dan *Lompat ke sel kosong* untuk berpindah cepat. Sel hitam berarti bentrok guru.
- **Per Guru**: grid satu guru — berguna mengecek hari dan jam kosongnya.

Cara mengisi satu sel:

1. Klik sel yang kosong. Panel di samping menampilkan jam (mis. *X.4, Senin jam 3*) dan jam mulai–selesainya.
2. Panel mendaftar guru yang berhak di kelas itu beserta keterangannya: `sisa 2 jam` (masih boleh), `sisa 0 jam` (kuota habis), atau `bentrok: X.9` (guru sedang di kelas lain — tidak bisa dipilih).
3. Pilih guru/mapel lalu simpan. Bila aplikasi mendeteksi bentrok atau kuota habis, ia menanyakannya dulu; hanya lanjutkan **dengan paksa** bila Anda yakin keputusannya (mis. guru memang menggantikan kolega sesaat).
4. Untuk mengosongkan sel, buka sel itu lalu klik **Kosongkan**.

> Senin jam 1 dikunci untuk upacara bila opsi upacara aktif; Jumat hanya sampai jam ke-8.

### Cara memeriksa jadwal (Validasi)

1. Buka menu **Validasi** dari halaman jadwal.
2. Halaman ini memeriksa 8 hal: guru bentrok, sel masih kosong, kode guru tidak dikenal, guru pensiun masih terjadwal, penugasan di luar plot, selisih jumlah jam plot vs jadwal per guru, kuota plot terlampaui, dan piket yang bertabrakan dengan jam mengajar.
3. Perbaiki setiap temuan lewat editor sel, lalu buka Validasi lagi sampai bersih. Lakukan ini **sebelum** jadwal dicetak dan disebar.

### Cara mengatur piket

1. Buka menu **Piket** (Langkah 7).
2. **Cara manual**: pilih hari dan jam, lalu tambahkan guru dari daftar. Daftar hanya menampilkan guru yang sedang tidak mengajar di jam itu. Bisa diberi catatan (mis. koordinator).
3. **Cara otomatis**: klik *Generate otomatis*, tentukan berapa guru per jam (bawaan 2) dan apakah piket lama diganti semua. Aplikasi memilih guru yang tidak sedang mengajar dan membagi beban piket secukupnya.
4. Hapus satu guru atau kosongkan satu slot bila perlu.

## Mengatur Pengawasan Ujian (TES)

Menu **Pengawasan TES** menyusun siapa mengawas di ruang mana saat ujian — terpisah dari jadwal KBM. Tombolnya ada di dasbor admin (kartu *Pemeriksaan & hasil*).

### Cara mengatur pengawasan ujian

1. Dari dasbor admin, klik **Pengawasan TES**.
2. Di bagian parameter, isi:
   - **Ruang ujian**: daftar nama ruang, pisahkan dengan koma atau baris baru (maksimal 50), mis. `R1, R2, R3, R4`.
   - **Hari & sesi pelaksanaan**: klik **+ Tambah hari** untuk setiap tanggal ujian, lalu isi daftar sesi hari tersebut (nama sesi, jam mulai, jam selesai). Jumlah sesi dan jam tiap hari boleh berbeda — hari 1 bisa 3 sesi, hari 2 cukup 1 sesi, dst. Hari baru menyalin sesi hari sebelumnya agar tinggal disesuaikan (maksimal 10 sesi per hari, tanggal tidak boleh dobel).
   - **Mode**: *Pasangan* (2 pengawas per ruang) atau *Sendiri* (1 pengawas).
   - **Calon pengawas**: *Reguler* (tanpa kepala sekolah/wakil/tim manajemen) atau *Semua guru*. Selain itu: pegawai berkode **E1, R3, R5, D1, C4** (panitia inti) dan **I1** (kepala sekolah) selalu dikecualikan apa pun mode-nya, dan pemegang tugas **Tim Manajemen Bidang Kurikulum** dikecualikan pada mode Reguler — bidang Kesiswaan/Sarpras/Humas tetap bisa mengawas.
3. Klik **Simpan parameter**.
4. Klik **Generate**. Aplikasi mengisi setiap slot (hari × sesi × ruang) dengan guru yang belum bertugas di sesi itu dan beban pengawasannya paling ringan.
5. **Menyunting manual**: klik slot di papan penugasan untuk menambah/menghapus pengawas satu per satu — aplikasi menolak bila slot penuh atau guru sudah bertugas di ruang lain pada sesi yang sama.
6. Tombol **Kosongkan** menghapus seluruh penugasan (parameter tetap tersimpan).

### Impor jadwal ujian dari PDF

Jika sekolah punya PDF resmi jadwal penilaian sumatif (mis. `Jadwal TES.pdf`),
jalankan:

```
python scripts/impor_jadwal_tes.py "Jadwal TES.pdf"
```

Secara bawaan data masuk ke **periode aktif**. Untuk menyasar periode lain
(mis. jadwal ujian Gasal saat periode aktif sedang Genap), tambahkan id
periodenya sebagai argumen ketiga:

```
python scripts/impor_jadwal_tes.py "Jadwal TES.pdf" data/jadwal_ajar_sman1jepara.db 1
```

Skrip ini (aman dijalankan berulang, database dibackup dulu otomatis):

1. Mengisi tabel `tes_jadwal`: mapel yang diujikan per tanggal × sesi × tingkat (X/XI/XII).
2. Mengisi **Hari & sesi pelaksanaan** di halaman Pengawasan TES persis seperti PDF — jumlah sesi dan jam tiap hari mengikuti dokumen (ruang, mode, dan pool yang sudah diatur tidak diubah).
3. Menghapus penugasan pengawasan yang jatuh di luar jadwal baru (bila ada).

Setelahnya, header tiap kolom sesi di papan pengawasan dan panel slot menampilkan mapel yang diujikan, sehingga jelas ruang/sesi itu mengawas ujian apa.

### Laporan pengawasan per guru

Menu **Preview & Cetak → Cetak Rekap Pengawasan** menampilkan beban tiap
guru (total berapa kali, hari apa, di hari itu sesi & ruang mana) dalam
bentuk siap cetak, beserta peringatan bila ada guru di bawah minimal
(mengikuti jumlah hari pelaksanaan). File lokal **`laporan_pengawasan_tes.html`**
di folder aplikasi ditulis ulang otomatis setiap penugasan berubah
(simpan parameter, generate, sunting manual, kosongkan), jadi selalu sinkron
dengan data terbaru tanpa perlu membuka aplikasi.

## Mencetak Jadwal

Dari menu **Preview & Cetak** tersedia 5 format; semuanya sudah berbentuk siap cetak (satu lembar):

| Yang dicetak | Dipakai untuk |
|---|---|
| **Semua kelas (satu lembar)** | Ditempel di ruang guru — seperti jadwal Excel yang dulu |
| **Per kelas** | Ditempel di kelas masing-masing |
| **Per guru** | Dibagikan ke guru |
| **Rekap Pengawasan TES per Guru** | Beban tiap guru pengawas: berapa kali, hari apa, di ruang mana |
| **Piket** | Jadwal piket harian |

Klik cetak dari browser (Ctrl+P) untuk menyimpan PDF atau mencetak langsung.

## Untuk Guru

Setelah masuk dengan kode guru, halaman guru menampilkan:

- **Jadwal mengajar** Anda per hari dan per jam, lengkap dengan jam mulai–selesai.
- **Rekap plot**: jatah jam per mapel dan kelas.
- **Tugas tambahan** yang dipikul.
- Form **ganti password**.

Guru hanya dapat melihat data dirinya sendiri.

## FAQ

**Lupa password admin, bagaimana?**
Dibantu orang yang mengelola server: hapus baris `admin_password_hash` pada tabel `meta` di database, lalu jalankan ulang aplikasi. Password kembali ke `admin123` — segera ganti lagi.

**Lupa password guru, bagaimana?**
Admin tidak bisa membaca atau mengganti password guru dari aplikasi. Solusinya dibantu pengelola server: kosongkan kolom `password_hash` guru tersebut di database lalu jalankan ulang aplikasi; password kembali menjadi kode guru-nya.

**Kenapa seorang guru tidak muncul di daftar pengisi sel?**
Tiga kemungkinan: kuota plot-nya habis (`sisa 0 jam`), ia sedang mengajar di kelas lain pada jam itu (`bentrok`), atau ia memang tidak punya plot di kelas itu. Panel sel selalu menuliskan alasannya — baris tidak disembunyikan.

**Kenapa hasil generate ada yang belum terpasang?**
Umumnya karena slot kelas penuh atau semua slot bebas bertabrakan dengan jam gurunya. Pratinjau memberi daftar pelajaran yang belum muat beserta saran slot kosong. Perbaiki lewat saran itu, longgarkan aturan (mis. batas MGMP), atau jalankan ulang dengan seed lain.

**Kenapa BK tidak masuk di kelas X?**
Kelas X sudah penuh 48 jam tanpa BK, jadi BK hanya dijadwalkan di jenjang yang dipilih saat generate (bawaan XI dan XII).

**Kenapa kepala sekolah tidak muncul di daftar piket atau pengawas reguler?**
Bukan error — guru dengan tugas tambahan berkategori Kepala Sekolah, Wakil Kepala Sekolah, atau Tim Manajemen memang dikecualikan dari tugas mengajar, piket, dan pengawasan mode *Reguler*. Bila harus ikut mengawas, ubah mode calon pengawas menjadi *Semua guru*.

**Kenapa Jumat tidak punya jam 9–10?**
Sesuai kebijakan sekolah, Jumat hanya sampai jam ke-8. Angka ini bisa diubah pengelola aplikasi bila kebijakannya berbeda.

**Periode lama masih bisa dilihat?**
Ya. Buka menu **Periode** dan aktifkan periode lama untuk melihat plot/jadwal arsipnya. Jangan hapus periode yang masih punya data — aplikasi menolaknya.

## Pemecahan Masalah Umum

| Gejala | Sebab umum | Yang dilakukan |
|---|---|---|
| Login gagal padahal kode benar | Guru sudah berstatus pensiun, atau password salah | Cek status guru di menu Data Guru; reset password dibantu pengelola server |
| Sel tidak bisa disimpan, muncul "bentrok" | Guru sedang di kelas lain pada jam yang sama | Pilih guru lain, atau geser jam, atau tukar dengan sel lain |
| Generate sering menghasilkan "belum tertempatkan" | Plot total melebihi jumlah slot kelas, atau aturan terlalu ketat | Cek Validasi bagian selisih jam; longgarkan MGMP/hari prioritas; coba seed/usaha lain |
| Jam mulai–selesai kosong di cetakan | Tabel waktu pelajaran belum terisi di database | Minta pengelola server mengisi `waktu_pelajaran` (lihat README langkah 4) |
| Jadwal berubah semua secara tak sengaja | Baru saja menekan Terapkan hasil generate | Klik **Batalkan Hasil Generate** di halaman jadwal untuk memulihkan |
| Halaman cetak terpotong | Ukuran kertas/penskalaan browser | Di dialog cetak pilih A4 lanskap, aktifkan "Background graphics" |

Masih buntu? Catat pesan yang muncul di layar dan laporkan lewat [panduan kontribusi](../CONTRIBUTING.md) atau langsung ke pengelola aplikasi.
