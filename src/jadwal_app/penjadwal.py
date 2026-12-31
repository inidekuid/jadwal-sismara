# -*- coding: utf-8 -*-
"""Mesin penjadwal otomatis (tanpa Flask).

Prinsip:
- Plot mingguan dipecah menjadi blok: 3 JP -> 2+1, 4 JP -> 2+2, 5 JP -> 2+3.
- Blok dari pelajaran yang sama disebar ke hari berbeda.
- Hari prioritas per mapel diutamakan, tetapi boleh bergeser bila tidak muat.
- Satu guru tidak boleh mengajar dua kelas pada slot yang sama.
- MGMP: guru tidak tersedia setelah jam tertentu pada hari MGMP mapelnya.
- Konstruksi greedy + randomized restart; hasil terbaik yang dipakai.
"""

import random
import time

HARI = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat")

POLA_BAWAAN = {
    1: (1,),
    2: (2,),
    3: (2, 1),
    4: (2, 2),
    5: (2, 3),
    6: (2, 2, 2),
    7: (2, 2, 3),
    8: (2, 2, 2, 2),
}


def pecah_blok(jam, pola=None):
    """Pecah jumlah JP menjadi daftar ukuran blok."""
    pola = pola or POLA_BAWAAN
    if jam in pola:
        return list(pola[jam])
    sisa = int(jam)
    hasil = []
    while sisa >= 3:
        hasil.append(3)
        sisa -= 3
    if sisa == 2:
        hasil.append(2)
    elif sisa == 1:
        hasil.append(1)
    return hasil


def _blok_guru(pelajaran, mgmp, slot_maks):
    """Slot guru yang tertutup karena MGMP."""
    tertutup = set()
    for p in pelajaran:
        aturan = mgmp.get(p["mapel_id"])
        if not aturan:
            continue
        hari = aturan["hari"]
        maks = int(aturan.get("jam_maks") or 4)
        for jam in range(maks + 1, slot_maks.get(hari, 10) + 1):
            tertutup.add((p["guru_id"], hari, jam))
    return tertutup


def _buat_tugas(pelajaran, prioritas, pola, pola_mapel=None):
    tugas = []
    pola_mapel = pola_mapel or {}
    for p in pelajaran:
        lesson = (p["kelas_id"], p["guru_id"], p["mapel_id"])
        pola_p = dict(pola)
        pola_p.update(pola_mapel.get(p["mapel_id"], {}))
        for i, size in enumerate(pecah_blok(p["jam"], pola_p)):
            tugas.append({
                "id": len(tugas),
                "kelas": p["kelas_id"],
                "guru": p["guru_id"],
                "mapel": p["mapel_id"],
                "lesson": lesson,
                "size": int(size),
                "prior": prioritas.get(p["mapel_id"]),
                "nama_mapel": p.get("mapel", ""),
                "kode_guru": p.get("guru", ""),
                "kode_kelas": p.get("kelas_kode", ""),
                "seq": i,
            })
    return tugas


def _runs(kelas, hari, size, isi_kelas, tertutup, guru, slot_maks):
    """Rentang slot kosong bagi kelas + guru pada satu hari."""
    maks = slot_maks.get(hari, 10)
    runs = []
    mulai = None
    for jam in range(1, maks + 1):
        bebas = ((kelas, hari, jam) not in isi_kelas
                 and (guru, hari, jam) not in tertutup)
        if bebas and mulai is None:
            mulai = jam
        elif not bebas and mulai is not None:
            runs.append((mulai, jam - 1))
            mulai = None
    if mulai is not None:
        runs.append((mulai, maks))
    return [(a, b) for a, b in runs if b - a + 1 >= size]


def _cari_tempat(tugas, state, slot_maks, tertutup, rnd, longgar=False,
                 jendela=None):
    isi_kelas = state["isi_kelas"]
    isi_guru = state["isi_guru"]
    lesson_hari = state["lesson_hari"]
    kelas_hari = state["kelas_hari"]
    guru_hari = state["guru_hari"]
    mapel_hari = state["mapel_hari"]
    jendela = jendela or {}
    size = tugas["size"]
    kelas = tugas["kelas"]
    guru = tugas["guru"]
    lesson = tugas["lesson"]

    dipakai = set() if longgar else lesson_hari.get(lesson, set())
    hari_urut = [h for h in HARI if h not in dipakai]
    if not hari_urut:
        return None

    prior = tugas["prior"]
    if prior in hari_urut:
        hari_urut.remove(prior)
        hari_urut.insert(0, prior)

    def kunci_hari(h):
        sisa = slot_maks.get(h, 10) - kelas_hari.get((kelas, h), 0)
        return (-(sisa), rnd.random())

    ekor = sorted([h for h in hari_urut if h != prior], key=kunci_hari)
    hari_urut = ([prior] if prior in hari_urut else []) + ekor

    terbaik = None
    for hari in hari_urut:
        maks = slot_maks.get(hari, 10)
        if maks < size:
            continue
        for a, b in _runs(kelas, hari, size, isi_kelas, tertutup, guru,
                          slot_maks):
            pilihan = {a, b - size + 1}
            pilihan.update(range(a, b - size + 2))
            for mulai in pilihan:
                if any((guru, hari, j) in isi_guru
                       for j in range(mulai, mulai + size)):
                    continue
                akhir = mulai + size - 1
                if tugas["mapel"] in jendela:
                    if not any(a <= mulai and akhir <= b
                               for a, b in jendela[tugas["mapel"]]):
                        continue
                skor = 0
                if hari == prior:
                    skor += 10000
                skor -= kelas_hari.get((kelas, hari), 0) * 40
                skor -= guru_hari.get((guru, hari), 0) * 25
                if mapel_hari.get((kelas, tugas["mapel"], hari), 0):
                    skor -= 900
                if longgar and hari in lesson_hari.get(lesson, set()):
                    # sengaja mengulang hari yang sama: hanya bila terpaksa
                    skor -= 5000
                skor -= mulai * 2
                if mulai == a or akhir == b:
                    skor += 250
                # hindari menyisakan potongan kecil yang tidak bisa dipakai
                kiri = mulai - a
                kanan = b - akhir
                if kiri and kanan:
                    skor -= 300
                if kiri == 1 or kanan == 1:
                    skor -= 150
                skor += (maks - kelas_hari.get((kelas, hari), 0)) * 4
                skor += rnd.random() * 60
                if terbaik is None or skor > terbaik[0]:
                    terbaik = (skor, hari, mulai)
    return terbaik


def _pasang(tugas, hari, mulai, state):
    size = tugas["size"]
    for jam in range(mulai, mulai + size):
        state["isi_kelas"][(tugas["kelas"], hari, jam)] = tugas
        state["isi_guru"][(tugas["guru"], hari, jam)] = tugas["kelas"]
    state["posisi"][tugas["id"]] = (hari, mulai)
    state["lesson_hari"].setdefault(tugas["lesson"], set()).add(hari)
    state["kelas_hari"][(tugas["kelas"], hari)] = (
        state["kelas_hari"].get((tugas["kelas"], hari), 0) + size)
    state["guru_hari"][(tugas["guru"], hari)] = (
        state["guru_hari"].get((tugas["guru"], hari), 0) + size)
    key = (tugas["kelas"], tugas["mapel"], hari)
    state["mapel_hari"][key] = state["mapel_hari"].get(key, 0) + size


def _lepas(tugas, state):
    hari, mulai = state["posisi"].pop(tugas["id"])
    size = tugas["size"]
    for jam in range(mulai, mulai + size):
        state["isi_kelas"].pop((tugas["kelas"], hari, jam), None)
        state["isi_guru"].pop((tugas["guru"], hari, jam), None)
    state["kelas_hari"][(tugas["kelas"], hari)] -= size
    state["guru_hari"][(tugas["guru"], hari)] -= size
    key = (tugas["kelas"], tugas["mapel"], hari)
    state["mapel_hari"][key] -= size
    # hitung ulang hari yang dipakai pelajaran ini
    state["lesson_hari"][tugas["lesson"]] = {
        h for (k, h, j), t in state["isi_kelas"].items()
        if k == tugas["kelas"] and t["lesson"] == tugas["lesson"]}
    return hari


def _perbaiki(state, sisa, slot_maks, tertutup, rnd, batas=400, jendela=None):
    """Coba tempatkan blok sisa dengan menukar blok lain di kelas yang sama."""
    if not sisa:
        return sisa
    gagal = []
    for t in sorted(sisa, key=lambda x: -x["size"]):
        berhasil = False
        kandidat = [p for p in state["isi_kelas"].values()
                    if p["kelas"] == t["kelas"]]
        kandidat = list({p["id"]: p for p in kandidat}.values())
        kandidat.sort(key=lambda p: (p["size"] != t["size"], rnd.random()))
        dicoba = 0
        for p in kandidat:
            if dicoba >= batas:
                break
            dicoba += 1
            hari_p, mulai_p = state["posisi"][p["id"]]
            _lepas(p, state)
            tempat_t = _cari_tempat(t, state, slot_maks, tertutup, rnd,
                                    jendela=jendela)
            if tempat_t is not None:
                _pasang(t, tempat_t[1], tempat_t[2], state)
                tempat_p = _cari_tempat(p, state, slot_maks, tertutup, rnd,
                                        jendela=jendela)
                if tempat_p is not None:
                    _pasang(p, tempat_p[1], tempat_p[2], state)
                    berhasil = True
                    break
                _lepas(t, state)
            _pasang(p, hari_p, mulai_p, state)
        if not berhasil:
            gagal.append(t)
    return gagal


def _kosongkan():
    return {
        "isi_kelas": {},
        "isi_guru": {},
        "posisi": {},
        "lesson_hari": {},
        "kelas_hari": {},
        "guru_hari": {},
        "mapel_hari": {},
    }


def buat_rencana(kelas, pelajaran, slot_maks, prioritas, mgmp,
                 opsi=None):
    """Hasilkan rencana penempatan.

    kelas     : [{"id", "kode"}]
    pelajaran : [{"kelas_id","kelas_kode","guru_id","guru","mapel_id",
                  "mapel","jam"}]
    prioritas : {mapel_id: "Senin"|...|None}
    mgmp      : {mapel_id: {"hari": ..., "jam_maks": 4}}
    opsi      : {"seed","batas_detik","jam1_senin","pola",
                 "pola_mapel","jendela","jangan_pecah"}
    """
    opsi = opsi or {}
    rnd = random.Random(opsi.get("seed") or 1)
    batas = float(opsi.get("batas_detik") or 20)
    maks_percobaan = int(opsi.get("maks_percobaan") or 80)
    pola = opsi.get("pola") or POLA_BAWAAN
    pola_mapel = opsi.get("pola_mapel") or {}
    jendela = opsi.get("jendela") or {}
    jangan_pecah = set(opsi.get("jangan_pecah") or ())
    jam1 = opsi.get("jam1_senin", True)

    tugas = _buat_tugas(pelajaran, prioritas, pola, pola_mapel)
    if not tugas:
        return {"cells": [], "unscheduled": [], "stats": {
            "blok": 0, "terpasang": 0, "prioritas": 0, "longgar": 0,
            "dipecah": 0, "percobaan": 0}}

    tertutup = _blok_guru(pelajaran, mgmp, slot_maks)
    if not jam1:
        for k in kelas:
            tertutup.add((k["id"], "Senin", 1))
        for p in pelajaran:
            tertutup.add((p["guru_id"], "Senin", 1))

    guru_jam = {}
    kelas_jam = {}
    for p in pelajaran:
        guru_jam[p["guru_id"]] = guru_jam.get(p["guru_id"], 0) + p["jam"]
        kelas_jam[p["kelas_id"]] = kelas_jam.get(p["kelas_id"], 0) + p["jam"]

    tugas.sort(key=lambda t: (-t["size"], -guru_jam.get(t["guru"], 0),
                              -kelas_jam.get(t["kelas"], 0), t["seq"]))
    # acak halus agar restart menghasilkan susunan berbeda
    dasar = list(tugas)
    mode = opsi.get("urutan", "besar")

    def kunci(t):
        if mode == "kecil":
            utama = t["size"]
        elif mode == "tiga_satu_dua":
            utama = {3: 0, 1: 1, 2: 2}.get(t["size"], 3)
        elif mode == "dua_tiga_satu":
            utama = {2: 0, 3: 1, 1: 2}.get(t["size"], 3)
        else:
            utama = -t["size"]
        return (utama, -guru_jam.get(t["guru"], 0),
                -kelas_jam.get(t["kelas"], 0), t["seq"])

    mulai_waktu = time.time()
    terbaik = None
    percobaan = 0
    while time.time() - mulai_waktu < batas:
        percobaan += 1
        state = _kosongkan()
        sisa = []
        urut = list(dasar)
        # kelompok ukuran sama diacak; kelompok besar tetap didahulukan
        rnd.shuffle(urut)
        urut.sort(key=kunci)
        for t in urut:
            tempat = _cari_tempat(t, state, slot_maks, tertutup, rnd,
                                  jendela=jendela)
            if tempat is None:
                sisa.append(t)
            else:
                _pasang(t, tempat[1], tempat[2], state)

        pelanggaran = 0
        sudah = set()
        for t in urut:
            if not t["prior"] or t["lesson"] in sudah:
                continue
            sudah.add(t["lesson"])
            if t["prior"] not in state["lesson_hari"].get(t["lesson"], set()):
                pelanggaran += 1
        nilai = (len(urut) - len(sisa), -pelanggaran)
        if terbaik is None or nilai > terbaik[0]:
            terbaik = (nilai, state, sisa, urut)

        if not sisa and pelanggaran == 0:
            break
        if percobaan >= maks_percobaan:
            break

    _, state, sisa, urut = terbaik
    for _ in range(3):
        sebelum = len(sisa)
        sisa = _perbaiki(state, sisa, slot_maks, tertutup, rnd,
                         jendela=jendela)
        if len(sisa) >= sebelum:
            break

    # langkah terakhir: izinkan blok pelajaran yang sama jatuh di hari yang sama
    dipecah = 0
    if sisa:
        masih = []
        for t in sisa:
            tempat = _cari_tempat(t, state, slot_maks, tertutup, rnd,
                                  longgar=True, jendela=jendela)
            if tempat is not None:
                _pasang(t, tempat[1], tempat[2], state)
                continue
            if t["mapel"] in jangan_pecah:
                masih.append(t)
                continue
            # terpaksa pecah blok menjadi bagian lebih kecil (mis. 2 -> 1+1)
            def coba(tugas_sub):
                bukan = _cari_tempat(tugas_sub, state, slot_maks, tertutup,
                                     rnd, longgar=True, jendela=jendela)
                if bukan is not None:
                    _pasang(tugas_sub, bukan[1], bukan[2], state)
                    return [tugas_sub]
                if tugas_sub["size"] == 1:
                    return None
                satu = dict(tugas_sub)
                satu["size"] = 1
                satu["id"] = len(urut) + 100000 + len(state["posisi"])
                if not coba(satu):
                    return None
                sisa_besar = dict(tugas_sub)
                sisa_besar["size"] = tugas_sub["size"] - 1
                sisa_besar["id"] = len(urut) + 200000 + len(state["posisi"])
                hasil_besar = coba(sisa_besar)
                if hasil_besar is None:
                    _lepas(satu, state)
                    return None
                return [satu] + hasil_besar

            if coba(t) is not None:
                dipecah += 1
            else:
                masih.append(t)
        sisa = masih

    pelanggaran = 0
    sudah = set()
    for t in urut:
        if not t["prior"] or t["lesson"] in sudah:
            continue
        sudah.add(t["lesson"])
        if t["prior"] not in state["lesson_hari"].get(t["lesson"], set()):
            pelanggaran += 1

    # hitung blok yang menumpuk pada hari yang sama (mode longgar)
    per_lesson_hari = {}
    for t in urut:
        if t["id"] not in state["posisi"]:
            continue
        hari = state["posisi"][t["id"]][0]
        per_lesson_hari.setdefault(t["lesson"], {})
        per_lesson_hari[t["lesson"]][hari] = (
            per_lesson_hari[t["lesson"]].get(hari, 0) + 1)
    longgar = sum(max(0, n - 1)
                  for d in per_lesson_hari.values() for n in d.values())

    cells = []
    for (kelas_id, hari, jam), t in sorted(
            state["isi_kelas"].items(),
            key=lambda x: (x[0][0], HARI.index(x[0][1]), x[0][2])):
        cells.append({
            "kelas_id": kelas_id, "hari": hari, "jam_ke": jam,
            "guru_id": t["guru"], "mapel_id": t["mapel"],
        })

    unscheduled = [{
        "kelas": t["kode_kelas"], "kelas_id": t["kelas"],
        "guru": t["kode_guru"], "guru_id": t["guru"],
        "mapel": t["nama_mapel"], "mapel_id": t["mapel"],
        "size": t["size"], "prior": t["prior"],
    } for t in sisa]

    return {
        "cells": cells,
        "unscheduled": unscheduled,
        "stats": {
            "blok": len(urut),
            "terpasang": len(urut) - len(sisa),
            "prioritas": pelanggaran,
            "longgar": longgar,
            "dipecah": dipecah,
            "percobaan": percobaan,
        },
    }


def sisipkan_bk(cells, bk, slot_maks, mgmp=None, seed=1):
    """Sisipkan pelajaran 1 JP (mis. BK) ke slot kosong kelas.

    Dipakai setelah jadwal utama terbentuk. Kelas XI/XII biasanya menyisakan
    satu slot kosong (47 JP dari 48), sehingga BK 1 JP bisa masuk tanpa
    menggeser blok lain. Bila slot kosong gurunya sibuk, dicoba menukar dengan
    blok 1 JP lain di kelas yang sama. Bila tetap tidak ada, BK masuk sisa.
    """
    if not bk:
        return cells, []
    rnd = random.Random(seed)
    mgmp = mgmp or {}

    def boleh_guru(guru, mapel, hari, jam):
        aturan = mgmp.get(mapel)
        if aturan and hari == aturan["hari"] and \
                jam > int(aturan.get("jam_maks") or 4):
            return False
        return True

    def opsi_bebas(p, isi_kelas, isi_guru):
        hasil = []
        for hari in HARI:
            for jam in range(1, slot_maks.get(hari, 10) + 1):
                if (p["kelas_id"], hari, jam) in isi_kelas:
                    continue
                if (p["guru_id"], hari, jam) in isi_guru:
                    continue
                if not boleh_guru(p["guru_id"], p["mapel_id"], hari, jam):
                    continue
                hasil.append((hari, jam))
        return hasil

    terbaik = None
    for _ in range(60):
        isi_kelas = {(c["kelas_id"], c["hari"], c["jam_ke"]) for c in cells}
        isi_guru = {(c["guru_id"], c["hari"], c["jam_ke"])
                    for c in cells if c.get("guru_id")}
        urut = list(bk)
        rnd.shuffle(urut)
        urut.sort(key=lambda p: len(opsi_bebas(p, isi_kelas, isi_guru)))
        hasil, sisa = [], []
        for p in urut:
            opsi = opsi_bebas(p, isi_kelas, isi_guru)
            if not opsi:
                sisa.append(p)
                continue

            def skor(x, p=p):
                hari, jam = x
                tetangga = 0
                for d in (-1, 1):
                    if (p["kelas_id"], hari, jam + d) in isi_kelas:
                        tetangga += 1
                return (-tetangga, rnd.random())

            hari, jam = sorted(opsi, key=skor)[0]
            hasil.append({
                "kelas_id": p["kelas_id"], "hari": hari, "jam_ke": jam,
                "guru_id": p["guru_id"], "mapel_id": p["mapel_id"],
                "bk_sisip": True,
            })
            isi_kelas.add((p["kelas_id"], hari, jam))
            isi_guru.add((p["guru_id"], hari, jam))
        nilai = (len(hasil), -len(sisa))
        if terbaik is None or nilai > terbaik[0]:
            terbaik = (nilai, hasil, sisa)
        if not sisa:
            break

    _, hasil, sisa = terbaik
    semua = list(cells) + hasil
    if not sisa:
        return semua, []

    # fallback: tukar BK dengan blok 1 JP lain di kelas yang sama
    isi_kelas = {(c["kelas_id"], c["hari"], c["jam_ke"]) for c in semua}
    isi_guru = {(c["guru_id"], c["hari"], c["jam_ke"])
                for c in semua if c.get("guru_id")}
    peta = {(c["kelas_id"], c["hari"], c["jam_ke"]): c for c in semua}

    def satu_jp(c):
        for d in (-1, 1):
            n = peta.get((c["kelas_id"], c["hari"], c["jam_ke"] + d))
            if n and n.get("guru_id") == c.get("guru_id") and \
                    n.get("mapel_id") == c.get("mapel_id"):
                return False
        return True

    masih = []
    for p in sisa:
        opsi = opsi_bebas(p, isi_kelas, isi_guru)
        if opsi:
            hari, jam = opsi[0]
            cell = {"kelas_id": p["kelas_id"], "hari": hari, "jam_ke": jam,
                    "guru_id": p["guru_id"], "mapel_id": p["mapel_id"],
                    "bk_sisip": True}
            semua.append(cell)
            peta[(p["kelas_id"], hari, jam)] = cell
            isi_kelas.add((p["kelas_id"], hari, jam))
            isi_guru.add((p["guru_id"], hari, jam))
            continue

        berhasil = False
        kosong = [(ha, j) for ha in HARI
                  for j in range(1, slot_maks.get(ha, 10) + 1)
                  if (p["kelas_id"], ha, j) not in isi_kelas]
        kandidat = [c for c in semua
                    if c["kelas_id"] == p["kelas_id"]
                    and not c.get("bk_sisip")
                    and c["guru_id"] != p["guru_id"]
                    and satu_jp(c)]
        rnd.shuffle(kandidat)
        for f in kosong:
            for c in kandidat:
                s_hari, s_jam = c["hari"], c["jam_ke"]
                if (p["guru_id"], s_hari, s_jam) in isi_guru:
                    continue
                if not boleh_guru(p["guru_id"], p["mapel_id"],
                                  s_hari, s_jam):
                    continue
                if (c["guru_id"], f[0], f[1]) in isi_guru:
                    continue
                if not boleh_guru(c["guru_id"], c["mapel_id"], f[0], f[1]):
                    continue
                # pindahkan blok 1 JP ke slot kosong, BK ambil slotnya
                semua.remove(c)
                del peta[(c["kelas_id"], s_hari, s_jam)]
                isi_kelas.discard((c["kelas_id"], s_hari, s_jam))
                isi_guru.discard((c["guru_id"], s_hari, s_jam))

                bk_cell = {"kelas_id": p["kelas_id"], "hari": s_hari,
                           "jam_ke": s_jam, "guru_id": p["guru_id"],
                           "mapel_id": p["mapel_id"], "bk_sisip": True}
                semua.append(bk_cell)
                peta[(p["kelas_id"], s_hari, s_jam)] = bk_cell
                isi_kelas.add((p["kelas_id"], s_hari, s_jam))
                isi_guru.add((p["guru_id"], s_hari, s_jam))

                pindah = dict(c)
                pindah["hari"], pindah["jam_ke"] = f
                semua.append(pindah)
                peta[(p["kelas_id"], f[0], f[1])] = pindah
                isi_kelas.add((p["kelas_id"], f[0], f[1]))
                isi_guru.add((c["guru_id"], f[0], f[1]))
                berhasil = True
                break
            if berhasil:
                break
        if not berhasil:
            masih.append(p)

    return semua, masih


def _blok_dari_cells(cells):
    """Kelompokkan sel menjadi blok berurutan per kelas+guru+mapel+hari."""
    per = {}
    for c in cells:
        key = (c["kelas_id"], c["gid"], c["mid"], c["hari"])
        per.setdefault(key, []).append(c)
    blok = []
    for (rid, gid, mid, hari), arr in per.items():
        arr.sort(key=lambda x: x["jam"])
        run = [arr[0]]
        for c in arr[1:]:
            if c["jam"] == run[-1]["jam"] + 1:
                run.append(c)
            else:
                blok.append({"kelas_id": rid, "gid": gid, "mid": mid,
                             "hari": hari, "start": run[0]["jam"],
                             "size": len(run), "cells": run})
                run = [c]
        blok.append({"kelas_id": rid, "gid": gid, "mid": mid, "hari": hari,
                     "start": run[0]["jam"], "size": len(run), "cells": run})
    return blok


def _boleh_slot(gid, mid, hari, jam, mgmp, slot_maks, jendela, start, size):
    if jam < 1 or jam > slot_maks.get(hari, 10):
        return False
    aturan = mgmp.get(mid)
    if aturan and hari == aturan["hari"] and \
            jam > int(aturan.get("jam_maks") or 4):
        return False
    if mid in jendela:
        if not any(a <= start and start + size - 1 <= b
                   for a, b in jendela[mid]):
            return False
    return True


def _valid_blok(b, hari, start, occ_guru, occ_kelas, ignore, mgmp,
                slot_maks, jendela):
    for k in range(b["size"]):
        jam = start + k
        if not _boleh_slot(b["gid"], b["mid"], hari, jam, mgmp, slot_maks,
                           jendela, start, b["size"]):
            return False
        cg = occ_guru.get((b["gid"], hari, jam))
        if cg is not None and id(cg) not in ignore:
            return False
        ck = occ_kelas.get((b["kelas_id"], hari, jam))
        if ck is not None and id(ck) not in ignore:
            return False
    return True


def _ganti_blok(cells, moves):
    """Pindahkan beberapa blok ke (hari, start) baru, kembalikan list baru."""
    lama = set()
    for b, _h, _s in moves:
        for c in b["cells"]:
            lama.add((c["kelas_id"], c["gid"], c["mid"], c["hari"], c["jam"]))
    baru = [c for c in cells
            if (c["kelas_id"], c["gid"], c["mid"], c["hari"], c["jam"])
            not in lama]
    for b, hari, start in moves:
        for k in range(b["size"]):
            baru.append({"kelas_id": b["kelas_id"], "hari": hari,
                         "jam": start + k, "gid": b["gid"], "mid": b["mid"]})
    return baru


def _blok_melanggar(cells, mgmp, slot_maks, jendela, blok=None):
    """Daftar blok yang melanggar MGMP/window PJOK."""
    blok = blok if blok is not None else _blok_dari_cells(cells)
    per_lesson = {}
    for b in blok:
        per_lesson.setdefault((b["kelas_id"], b["gid"], b["mid"]), []).append(b)
    salah = []
    for b in blok:
        for k in range(b["size"]):
            jam = b["start"] + k
            if not _boleh_slot(b["gid"], b["mid"], b["hari"], jam, mgmp,
                               slot_maks, jendela, b["start"], b["size"]):
                salah.append(b)
                break
        else:
            if b["mid"] in jendela:
                daftar = per_lesson[(b["kelas_id"], b["gid"], b["mid"])]
                if len(daftar) != 1 or daftar[0]["size"] != 3:
                    salah.append(b)
    return salah


def perbaiki_hard(cells, mgmp, slot_maks, jendela=None, maks=30):
    """Perbaiki pelanggaran MGMP/PJOK pada jadwal penuh dengan tukar blok.

    Hanya menukar blok di kelas yang sama, sehingga jumlah sel per kelas tetap.
    """
    jendela = jendela or {}
    sel = [dict(c) for c in cells]
    catatan = []
    for _ in range(maks):
        blok = _blok_dari_cells(sel)
        salah = _blok_melanggar(sel, mgmp, slot_maks, jendela, blok=blok)
        if not salah:
            break
        occ_guru = {(c["gid"], c["hari"], c["jam"]): c for c in sel}
        occ_kelas = {(c["kelas_id"], c["hari"], c["jam"]): c for c in sel}
        berhasil = False

        for b in salah:
            # 1) tukar blok seukuran dalam kelas yang sama
            for x in blok:
                if x is b or x["kelas_id"] != b["kelas_id"] or \
                        x["size"] != b["size"]:
                    continue
                ignore = {id(c) for c in b["cells"] + x["cells"]}
                if _valid_blok(b, x["hari"], x["start"], occ_guru, occ_kelas,
                               ignore, mgmp, slot_maks, jendela) and \
                        _valid_blok(x, b["hari"], b["start"], occ_guru,
                                    occ_kelas, ignore, mgmp, slot_maks,
                                    jendela):
                    sel = _ganti_blok(sel, [(b, x["hari"], x["start"]),
                                            (x, b["hari"], b["start"])])
                    catatan.append(
                        f"tukar blok {b['size']} JP kelas {b['kelas_id']} "
                        f"{b['hari']} {b['start']} dengan {x['hari']} "
                        f"{x['start']}")
                    berhasil = True
                    break
            if berhasil:
                break

            # 2) blok 2 JP: tukar 3 arah dengan 1 JP tetangga + 3 JP
            if b["size"] == 2:
                qs = [x for x in blok
                      if x["kelas_id"] == b["kelas_id"] and x["size"] == 1 and
                      x["hari"] == b["hari"] and
                      (x["start"] == b["start"] - 1 or
                       x["start"] == b["start"] + 2)]
                ps = [x for x in blok
                      if x["kelas_id"] == b["kelas_id"] and x["size"] == 3]
                for q in qs:
                    for p in ps:
                        for i in (0, 1):
                            fstart = p["start"] + i
                            qjam = p["start"] + (2 - 2 * i)
                            pj = sorted([b["start"], b["start"] + 1,
                                         q["start"]])
                            if pj[1] != pj[0] + 1 or pj[2] != pj[1] + 1:
                                continue
                            ignore = {id(c) for c in b["cells"] + q["cells"] +
                                      p["cells"]}
                            if _valid_blok(b, p["hari"], fstart, occ_guru,
                                           occ_kelas, ignore, mgmp,
                                           slot_maks, jendela) and \
                                    _valid_blok(q, p["hari"], qjam, occ_guru,
                                                occ_kelas, ignore, mgmp,
                                                slot_maks, jendela) and \
                                    _valid_blok(p, b["hari"], pj[0],
                                                occ_guru, occ_kelas, ignore,
                                                mgmp, slot_maks, jendela):
                                sel = _ganti_blok(sel, [
                                    (b, p["hari"], fstart),
                                    (q, p["hari"], qjam),
                                    (p, b["hari"], pj[0])])
                                catatan.append(
                                    f"tukar 3 arah: 2 JP {b['hari']} "
                                    f"{b['start']} -> {p['hari']} {fstart}; "
                                    f"1 JP -> {p['hari']} {qjam}; 3 JP -> "
                                    f"{b['hari']} {pj[0]}")
                                berhasil = True
                                break
                        if berhasil:
                            break
                    if berhasil:
                        break
            if berhasil:
                break

        if not berhasil:
            break
    return sel, _blok_melanggar(sel, mgmp, slot_maks, jendela), catatan


def validasi(cells):
    """Kembalikan daftar bentrok guru dan bentrok kelas."""
    guru = {}
    kelas = {}
    for c in cells:
        kg = (c["guru_id"], c["hari"], c["jam_ke"])
        kk = (c["kelas_id"], c["hari"], c["jam_ke"])
        if kg in guru:
            return {"guru": [kg], "kelas": []}
        guru[kg] = c
        if kk in kelas:
            return {"guru": [], "kelas": [kk]}
        kelas[kk] = c
    return {"guru": [], "kelas": []}
