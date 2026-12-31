# -*- coding: utf-8 -*-
"""Mesin penjadwal pengawasan TES & penerjemah aturan AI (tanpa Flask/SQLite)."""

import json
import random
import re
import secrets
import urllib.error
import urllib.request

AI_URL_BAWAAN = "http://localhost:20128/v1"
AI_MODEL_BAWAAN = "auto"

AI_PROVIDER_PRESETS = {
    "9router": {
        "label": "9router (Lokal)",
        "base_url": "http://localhost:20128/v1",
        "model": "auto",
        "butuh_key": False,
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "butuh_key": True,
    },
    "gemini": {
        "label": "Google Gemini (OpenAI-compatible)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.5-flash",
        "butuh_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "butuh_key": True,
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "butuh_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openrouter/auto",
        "butuh_key": True,
    },
    "ollama": {
        "label": "Ollama (Lokal)",
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.1",
        "butuh_key": False,
    },
    "custom": {
        "label": "Custom (OpenAI-compatible)",
        "base_url": "",
        "model": "",
        "butuh_key": False,
    },
}

TIPE_ATURAN_AI = (
    "blokir_slot",
    "maks_beban",
    "ruang_hindari",
    "ruang_hanya",
    "pisah_pasangan",
    "tutup_ruang",
)


def normalisasi_slot_tutup(raw):
    """Normalisasi daftar slot tutup: [{hari, sesi, ruang}, ...]."""
    if not isinstance(raw, list):
        return []
    unik = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        hari = str(item.get("hari") or item.get("tanggal") or "").strip()
        ruang = str(item.get("ruang") or "").strip()
        try:
            sesi = int(item.get("sesi") or 0)
        except (TypeError, ValueError):
            sesi = 0
        if hari and ruang and sesi >= 1:
            unik[(hari, sesi, ruang)] = {
                "hari": hari, "sesi": sesi, "ruang": ruang
            }
    return [unik[k] for k in sorted(unik)]


def normalisasi_aturan_ai(raw):
    """Bersihkan daftar aturan JSON hasil AI / review admin."""
    if not isinstance(raw, list):
        return []
    hasil = []
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            continue
        tipe = str(item.get("tipe") or "").strip()
        kode = str(item.get("kode_guru") or "").strip().upper()
        if tipe not in TIPE_ATURAN_AI:
            continue
        if tipe != "tutup_ruang" and not kode:
            continue
        if tipe == "tutup_ruang" and not kode:
            kode = "RUANG"
        tgl = str(item.get("tanggal") or "").strip() or None
        sesi = item.get("sesi")
        try:
            sesi = int(sesi) if sesi not in (None, "", "null") else None
        except (TypeError, ValueError):
            sesi = None
        nilai = item.get("nilai")
        try:
            nilai = int(nilai) if nilai not in (None, "", "null") else None
        except (TypeError, ValueError):
            nilai = None
        ruang = [str(r).strip() for r in (item.get("ruang") or [])
                 if str(r).strip()]
        pasangan = str(item.get("pasangan_kode") or "").strip().upper() or None
        ringkasan = str(item.get("ringkasan") or "").strip() or f"{kode}: {tipe}"
        hasil.append({
            "id": str(item.get("id") or f"r{i}"),
            "aktif": bool(item.get("aktif", True)),
            "tipe": tipe,
            "kode_guru": kode,
            "tanggal": tgl,
            "sesi": sesi,
            "nilai": nilai,
            "ruang": ruang,
            "pasangan_kode": pasangan,
            "ringkasan": ringkasan,
        })
    return hasil


def indeks_aturan_ai(aturan):
    """Ubah daftar aturan AI aktif menjadi struktur lookup cepat untuk solver."""
    blokir = set()       # (kode, tanggal_or_None, sesi_or_None)
    maks_beban = {}      # kode -> int
    ruang_hindari = {}   # kode -> set(ruang)
    ruang_hanya = {}     # kode -> set(ruang)
    pisah = {}           # kode -> set(kode_lain)
    slot_tutup = set()   # (tanggal, sesi, ruang)
    for r in aturan or []:
        if not r.get("aktif", True):
            continue
        tipe = r.get("tipe")
        if tipe == "tutup_ruang":
            tgl = r.get("tanggal")
            sesi = r.get("sesi")
            if tgl and sesi:
                for rm in r.get("ruang") or []:
                    slot_tutup.add((tgl, int(sesi), rm))
            continue
        kode = r.get("kode_guru")
        if not kode:
            continue
        if tipe == "blokir_slot":
            blokir.add((kode, r.get("tanggal"), r.get("sesi")))
        elif tipe == "maks_beban" and r.get("nilai") is not None:
            maks_beban[kode] = max(0, int(r["nilai"]))
        elif tipe == "ruang_hindari" and r.get("ruang"):
            ruang_hindari.setdefault(kode, set()).update(r["ruang"])
        elif tipe == "ruang_hanya" and r.get("ruang"):
            s = set(r["ruang"])
            if kode in ruang_hanya:
                ruang_hanya[kode] &= s
            else:
                ruang_hanya[kode] = s
        elif tipe == "pisah_pasangan" and r.get("pasangan_kode"):
            lain = r["pasangan_kode"]
            pisah.setdefault(kode, set()).add(lain)
            pisah.setdefault(lain, set()).add(kode)
    return {
        "blokir": blokir,
        "maks_beban": maks_beban,
        "ruang_hindari": ruang_hindari,
        "ruang_hanya": ruang_hanya,
        "pisah": pisah,
        "slot_tutup": slot_tutup,
    }


def guru_diblokir_ai(indeks, kode, hari, sesi):
    b = indeks["blokir"]
    return (
        (kode, hari, sesi) in b
        or (kode, hari, None) in b
        or (kode, None, sesi) in b
        or (kode, None, None) in b
    )


def ekstrak_json_ai(teks):
    """Ambil objek/array JSON dari respons teks LLM (tahan markdown fence)."""
    teks = (teks or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", teks)
    if m:
        teks = m.group(1).strip()
    return json.loads(teks)


def panggil_ai_json(url, payload=None, api_key="", method="POST", timeout=30):
    """Panggil endpoint OpenAI-compatible dan kembalikan respons JSON."""
    headers = {"Authorization": f"Bearer {api_key or '9router'}"}
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:240]
        raise RuntimeError(f"AI HTTP {exc.code}: {detail or exc.reason}")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal terhubung ke {url}: {exc.reason}")
    except Exception as exc:
        raise RuntimeError(f"Gagal memanggil AI: {exc}")


def terjemahkan_aturan_ai(hari_list, ruang_list, mode, guru_list,
                          catatan, ai_cfg, label_hari_fn=str):
    """Panggil endpoint OpenAI-compatible untuk terjemahkan request ke JSON."""
    kode_valid = {g["kode"].upper(): g for g in guru_list}
    tgl_valid = {h["tanggal"] for h in hari_list}
    ruang_valid = set(ruang_list)

    daftar_hari = [
        {
            "tanggal": h["tanggal"],
            "label": label_hari_fn(h["tanggal"]),
            "sesi": [{"no": i, "nama": s["nama"], "mulai": s["mulai"],
                      "selesai": s["selesai"]}
                     for i, s in enumerate(h["sesi"], 1)],
        }
        for h in hari_list
    ]
    daftar_guru = [{"kode": g["kode"], "nama": g["nama"]} for g in guru_list]

    sistem = (
        "Anda adalah asisten penjadwalan pengawas ujian sekolah. "
        "Tugas Anda HANYA menerjemahkan permintaan admin berbahasa Indonesia "
        "menjadi JSON murni tanpa teks lain, dengan format:\n"
        '{"aturan": [ ... ], "catatan": "..."}\n'
        "Setiap item dalam 'aturan' wajib memakai salah satu tipe berikut:\n"
        "1. blokir_slot: {\"tipe\":\"blokir_slot\", \"kode_guru\":\"A1\", "
        "\"tanggal\":\"YYYY-MM-DD\" atau null, \"sesi\":1..N atau null, "
        "\"ringkasan\":\"...\"}\n"
        "   - Gunakan tanggal=null jika berlaku untuk semua hari (mis. tidak bisa sesi 3).\n"
        "   - Gunakan sesi=null jika berlaku untuk semua sesi pada tanggal itu.\n"
        "2. maks_beban: {\"tipe\":\"maks_beban\", \"kode_guru\":\"A1\", "
        "\"nilai\":angka_integer, \"ringkasan\":\"...\"}\n"
        "3. ruang_hindari: {\"tipe\":\"ruang_hindari\", \"kode_guru\":\"A1\", "
        "\"ruang\":[\"R1\",...], \"ringkasan\":\"...\"}\n"
        "4. ruang_hanya: {\"tipe\":\"ruang_hanya\", \"kode_guru\":\"A1\", "
        "\"ruang\":[\"R1\",...], \"ringkasan\":\"...\"}\n"
        "5. pisah_pasangan: {\"tipe\":\"pisah_pasangan\", \"kode_guru\":\"A1\", "
        "\"pasangan_kode\":\"A2\", \"ringkasan\":\"...\"}\n"
        "6. tutup_ruang: {\"tipe\":\"tutup_ruang\", \"tanggal\":\"YYYY-MM-DD\", "
        "\"sesi\":1..N, \"ruang\":[\"R22\",...], \"ringkasan\":\"...\"}\n"
        "   - Gunakan tutup_ruang jika ada ruang yang tidak ada jadwal tes pada sesi tertentu.\n"
        "Gunakan HANYA kode_guru, tanggal, dan nama ruang yang ada di konteks."
    )
    konteks = json.dumps({
        "hari": daftar_hari,
        "ruang": ruang_list,
        "mode": mode,
        "guru": daftar_guru,
        "permintaan_admin": catatan,
    }, ensure_ascii=False)

    url = ai_cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": ai_cfg["model"] or AI_MODEL_BAWAAN,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": sistem},
            {"role": "user", "content": konteks},
        ],
    }
    body = panggil_ai_json(url, payload=payload, api_key=ai_cfg["api_key"],
                           method="POST", timeout=30)

    try:
        konten = body["choices"][0]["message"]["content"]
        parsed = ekstrak_json_ai(konten)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Format respons AI tidak valid: {exc}")

    raw_list = parsed.get("aturan", []) if isinstance(parsed, dict) else parsed
    aturan = normalisasi_aturan_ai(raw_list)
    valid = []
    peringatan = []
    for r in aturan:
        if r["tipe"] == "tutup_ruang":
            if not r["tanggal"] or r["tanggal"] not in tgl_valid:
                peringatan.append(f"Tanggal '{r['tanggal']}' untuk tutup_ruang tidak valid.")
                continue
            if not r["sesi"]:
                peringatan.append("Sesi untuk tutup_ruang wajib diisi.")
                continue
            r["ruang"] = [rm for rm in r["ruang"] if rm in ruang_valid]
            if not r["ruang"]:
                peringatan.append("Ruang untuk tutup_ruang tidak valid.")
                continue
            r["id"] = f"ai-{len(valid) + 1}-{secrets.token_hex(2)}"
            valid.append(r)
            continue
        if r["kode_guru"] not in kode_valid:
            peringatan.append(f"Kode guru '{r['kode_guru']}' tidak ada di peserta.")
            continue
        if r["tanggal"] and r["tanggal"] not in tgl_valid:
            peringatan.append(f"Tanggal '{r['tanggal']}' tidak ada di jadwal.")
            continue
        if r["tipe"] in ("ruang_hindari", "ruang_hanya"):
            r["ruang"] = [rm for rm in r["ruang"] if rm in ruang_valid]
            if not r["ruang"]:
                peringatan.append(f"Ruang untuk {r['kode_guru']} tidak valid.")
                continue
        if r["tipe"] == "pisah_pasangan" and (
                not r["pasangan_kode"] or r["pasangan_kode"] not in kode_valid):
            peringatan.append(f"Pasangan '{r['pasangan_kode']}' tidak valid.")
            continue
        r["id"] = f"ai-{len(valid) + 1}-{secrets.token_hex(2)}"
        valid.append(r)
    return valid, peringatan


def generate_penugasan(hari_list, ruang_list, guru_list, existing_rows,
                       mode="single", seed=1, aturan_ai=None,
                       metode="merata", slot_tutup=None):
    """Susun penugasan pengawasan secara deterministik (2-pass).

    metode:
      - 'merata': prioritaskan guru dengan beban terendah (default).
      - 'siklik': rotasi siklik berlawanan arah (Pass 1 maju +1, Pass 2
                  mundur -1) agar pasangan & ruang bergilir teratur.

    Pass 1 memastikan setiap ruang mendapat minimal 1 pengawas dulu agar tidak
    ada ruang kosong saat jumlah guru < 2 * jumlah_ruang. Pass 2 (mode pasangan)
    menambahkan pengawas ke-2 sebanyak guru yang tersedia.

    Mengembalikan (tambahan, kurang) di mana tambahan adalah list tuple
    (hari, sesi, ruang, guru_id, urutan).
    """
    per = 2 if mode == "pasangan" else 1
    if metode not in ("merata", "siklik"):
        metode = "merata"
    gmap = {g["id"]: g for g in guru_list}
    indeks_ai = indeks_aturan_ai(aturan_ai)
    tutup_set = set(indeks_ai["slot_tutup"])
    for x in slot_tutup or []:
        tutup_set.add((x["hari"], int(x["sesi"]), x["ruang"]))

    existing = {}
    sibuk = {}
    beban = {g["id"]: 0 for g in guru_list}
    ruang_hari = {}   # (hari, guru_id) -> set(ruang)
    ruang_total = {}  # (guru_id, ruang) -> int
    for r in existing_rows:
        existing.setdefault(
            (r["hari"], r["sesi"], r["ruang"]), []).append(dict(r))
        sibuk[(r["hari"], r["sesi"], r["guru_id"])] = r["ruang"]
        ruang_hari.setdefault((r["hari"], r["guru_id"]), set()).add(r["ruang"])
        ruang_total[(r["guru_id"], r["ruang"])] = (
            ruang_total.get((r["guru_id"], r["ruang"]), 0) + 1
        )
        if r["guru_id"] in beban:
            beban[r["guru_id"]] += 1

    rnd = random.Random(seed)
    cincin = list(guru_list)
    rnd.shuffle(cincin)
    n_guru = len(cincin)
    n_ruang = len(ruang_list)
    ruang_single_cnt = {r: 0 for r in ruang_list}
    tambahan = []

    def _boleh(g, hari, sesi, ruang, sudah, sudah_kode):
        return (
            g["id"] not in sudah
            and (hari, sesi, g["id"]) not in sibuk
            and not guru_diblokir_ai(indeks_ai, g["kode"], hari, sesi)
            and (g["kode"] not in indeks_ai["maks_beban"]
                 or beban[g["id"]] < indeks_ai["maks_beban"][g["kode"]])
            and ruang not in indeks_ai["ruang_hindari"].get(g["kode"], ())
            and (g["kode"] not in indeks_ai["ruang_hanya"]
                 or ruang in indeks_ai["ruang_hanya"][g["kode"]])
            and not (sudah_kode & indeks_ai["pisah"].get(g["kode"], set()))
        )

    def _tetapkan(g, hari, sesi, ruang, current):
        urutan = next(n for n in range(1, per + 1)
                      if n not in {r["urutan"] for r in current})
        current.append({"guru_id": g["id"], "urutan": urutan})
        existing[(hari, sesi, ruang)] = current
        sibuk[(hari, sesi, g["id"])] = ruang
        ruang_hari.setdefault((hari, g["id"]), set()).add(ruang)
        ruang_total[(g["id"], ruang)] = (
            ruang_total.get((g["id"], ruang), 0) + 1
        )
        beban[g["id"]] += 1
        tambahan.append((hari, sesi, ruang, g["id"], urutan))

    def _pilih_untuk_ruang(hari, sesi, ruang, target_urutan, ptr):
        current = existing.get((hari, sesi, ruang), [])
        sudah = {r["guru_id"] for r in current}
        sudah_kode = {gmap[gid]["kode"] for gid in sudah if gid in gmap}

        dipilih = None
        if metode == "siklik" and n_guru:
            arah = 1 if target_urutan == 1 else -1
            for tahap in (1, 2, 3):
                for langkah in range(n_guru):
                    idx = (ptr + arah * langkah) % n_guru
                    g = cincin[idx]
                    if not _boleh(g, hari, sesi, ruang, sudah, sudah_kode):
                        continue
                    sama_hari = ruang in ruang_hari.get((hari, g["id"]), ())
                    pernah = ruang_total.get((g["id"], ruang), 0) > 0
                    if tahap == 1 and (sama_hari or pernah):
                        continue
                    if tahap == 2 and sama_hari:
                        continue
                    dipilih = g
                    ptr = (idx + arah) % n_guru
                    break
                if dipilih:
                    break
        else:
            kandidat = [g for g in guru_list
                        if _boleh(g, hari, sesi, ruang, sudah, sudah_kode)]
            if kandidat:
                rnd.shuffle(kandidat)
                kandidat.sort(key=lambda g: (
                    1 if ruang in ruang_hari.get((hari, g["id"]), ()) else 0,
                    ruang_total.get((g["id"], ruang), 0),
                    beban[g["id"]],
                ))
                dipilih = kandidat[0]

        if not dipilih:
            return False, ptr
        _tetapkan(dipilih, hari, sesi, ruang, current)
        return True, ptr

    def _urutan_ruang_pass2():
        # Prioritaskan ruang yang sebelumnya paling sering hanya 1 pengawas
        # agar ruang dengan 1 pengawas tersebar merata, tidak selalu di akhir.
        acuan = list(ruang_list)
        rnd.shuffle(acuan)
        acuan.sort(key=lambda r: -ruang_single_cnt[r])
        return acuan

    for hari_idx, entri in enumerate(hari_list):
        hari = entri["tanggal"]
        n_sesi = len(entri["sesi"])
        for sesi in range(1, n_sesi + 1):
            if metode == "siklik" and sesi > 1 and n_ruang > 1:
                # Geser posisi ruang dari sesi sebelumnya di hari yang sama:
                # kolom kiri (urutan 1) geser +1 ruang, kolom kanan (urutan 2) geser -1 ruang.
                for target_urutan, arah_ruang in ((1, 1), (2, -1)):
                    if target_urutan > per:
                        continue
                    for idx_r, ruang in enumerate(ruang_list):
                        if (hari, sesi, ruang) in tutup_set:
                            continue
                        current = existing.get((hari, sesi, ruang), [])
                        if len(current) >= target_urutan:
                            continue
                        sumber_r = ruang_list[(idx_r - arah_ruang) % n_ruang]
                        prev_list = existing.get((hari, sesi - 1, sumber_r), [])
                        prev_item = next(
                            (x for x in prev_list if x["urutan"] == target_urutan),
                            None)
                        if not prev_item:
                            continue
                        g = gmap.get(prev_item["guru_id"])
                        if not g:
                            continue
                        sudah = {r["guru_id"] for r in current}
                        sudah_kode = {gmap[gid]["kode"]
                                      for gid in sudah if gid in gmap}
                        if _boleh(g, hari, sesi, ruang, sudah, sudah_kode):
                            _tetapkan(g, hari, sesi, ruang, current)

            for target_urutan in range(1, per + 1):
                if n_guru:
                    if target_urutan == 1:
                        ptr = (hari_idx * 7) % n_guru
                    else:
                        ptr = (n_guru // 2 - hari_idx * 7) % n_guru
                else:
                    ptr = 0
                urutan_r = ruang_list if target_urutan == 1 else _urutan_ruang_pass2()
                for ruang in urutan_r:
                    if (hari, sesi, ruang) in tutup_set:
                        continue
                    current = existing.get((hari, sesi, ruang), [])
                    if len(current) < target_urutan:
                        _, ptr = _pilih_untuk_ruang(
                            hari, sesi, ruang, target_urutan, ptr)

            if per == 2:
                for ruang in ruang_list:
                    if (hari, sesi, ruang) in tutup_set:
                        continue
                    if len(existing.get((hari, sesi, ruang), [])) < 2:
                        ruang_single_cnt[ruang] += 1

    kurang = 0
    for entri in hari_list:
        hari = entri["tanggal"]
        for sesi in range(1, len(entri["sesi"]) + 1):
            for ruang in ruang_list:
                if (hari, sesi, ruang) in tutup_set:
                    continue
                n_ada = len(existing.get((hari, sesi, ruang), []))
                if n_ada < per:
                    kurang += per - n_ada

    return tambahan, kurang
