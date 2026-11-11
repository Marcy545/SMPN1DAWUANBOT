# main.py
"""
Backend FastAPI penjadwalan & absensi SMPN 1 Dawuan (versi perbaikan).

Prinsip:
  - STATELESS: jadwal yang sudah ada dikirim Google Apps Script di field `existing`
    (tidak perlu kredensial Google Sheets di Render).
  - Master guru/mapel/slot dari master_data.json (hasil extract_master.py), bukan dari sheet Guru.
  - Identitas guru = KODE (integer), bukan NIP (5 guru belum punya NIP).
  - Kelas diparse oleh normalizer.parse_kelas (tidak ada lagi perluasan kelas manual).

Jalankan lokal:  uvicorn main:app --reload
Render start  :  uvicorn main:app --host 0.0.0.0 --port $PORT
"""
import os
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import FastAPI
from pydantic import BaseModel

import absensi as A
import config as C
import normalizer as N
import planner as P
import scheduler as S

app = FastAPI(title="Penjadwalan SMPN 1 Dawuan")
HERE = os.path.dirname(os.path.abspath(__file__))
WIB = timezone(timedelta(hours=7))
HARI_INDO = ["Senin", "Selasa", "Rabu", "Kamis", "Jum'at", "Sabtu", "Minggu"]

try:
    import spacy
    nlp = spacy.load(os.path.join(HERE, "model_nlp"))
    print("✅ Model NER dimuat.")
except Exception:
    print("⚠️ Model NER belum ada; memakai regex + ML normalisasi saja.")
    nlp = None

NORM = N.EntityNormalizer.load_or_train()

# ----------------------------------------------------------------- ekstraksi entitas
RE_NIP = re.compile(r"\b\d{8,19}\b")
RE_JAM = re.compile(r"(\d+)\s*(?:jp|jam)\b", re.I)
RE_KELAS = re.compile(
    r"\b(?:VIII|VII|IX|[789])\s*-?\s*[A-E]{1,5}(?:\s*-\s*[A-E])?\b|\bkelas\s*(?:VIII|VII|IX|[789])\b|semua kelas|seluruh kelas",
    re.I)
RE_GURU = re.compile(r"\b(?:pak|bu|bapak|ibu)\s+([A-Za-z']+(?:\s+[A-Za-z']+)?)", re.I)


def extract_raw(text):
    """spaCy NER dulu; regex/ML hanya mengisi entitas yang tidak terdeteksi."""
    spans = {}
    if nlp:
        for ent in nlp(text).ents:
            spans.setdefault(ent.label_, []).append(ent.text)
    raw = {
        "GURU": (spans.get("GURU") or [None])[0],
        "NIP": (spans.get("NIP") or [None])[0],
        "MAPEL": (spans.get("MAPEL") or [None])[0],
        "KELAS": " ".join(spans["KELAS"]) if spans.get("KELAS") else None,
        "JUMLAH_JAM": (spans.get("JUMLAH_JAM") or [None])[0],
    }
    if not raw["NIP"] and (m := RE_NIP.search(text)):
        raw["NIP"] = m.group()
    if not raw["JUMLAH_JAM"] and (m := RE_JAM.search(text)):
        raw["JUMLAH_JAM"] = m.group(1)
    if not raw["KELAS"] and (ms := [m.group() for m in RE_KELAS.finditer(text)]):
        raw["KELAS"] = " ".join(ms)
    if not raw["GURU"] and (m := RE_GURU.search(text)):
        raw["GURU"] = m.group(1)
    if not raw["MAPEL"]:                      # cari kata/bigram yang paling diyakini ML sebagai mapel
        kata = re.findall(r"[A-Za-z.']+", text)
        best = (0.0, None)
        for c in kata + [f"{a} {b}" for a, b in zip(kata, kata[1:])]:
            r = NORM.mapel.predict(c)
            if r["label"] and r["method"] == "ml" and r["conf"] > best[0]:
                best = (r["conf"], c)
        if best[0] >= 0.8:
            raw["MAPEL"] = best[1]
    return raw


# ----------------------------------------------------------------- skema request
class TextReq(BaseModel):
    text: str


class PlotReq(BaseModel):
    text: Optional[str] = None
    guru: Optional[str] = None
    nip: Optional[str] = None
    mapel: Optional[str] = None
    kelas: Optional[str] = None
    total_jp: Optional[int] = None
    existing: List[dict] = []          # baris dari sheet Penjadwalan: kode, hari, waktu, jam_ke, kelas
    seed: Optional[int] = None


class AbsenReq(BaseModel):
    text: str
    existing: List[dict] = []          # jadwal yang sama; dipakai mencari jam pelajaran guru hari ini


# ----------------------------------------------------------------- endpoint
@app.get("/health")
def health():
    return {"status": "ok", "ner_loaded": nlp is not None, "guru": len(C.GURU), "kelas": len(C.KELAS)}


@app.get("/default-schedule")
def default_schedule():
    return {"status": "success", "data": C.default_schedule_rows()}


@app.get("/master")
def master():
    return {"slots": C.SLOTS, "mapel_jp": C.MAPEL_JP,
            "guru": [{"kode": k, "nama": g["nama"], "nip": g["nip"]} for k, g in C.GURU.items() if k in C.GURU_AKTIF]}


@app.post("/extract-nlp")
def extract_nlp(req: TextReq):
    raw = extract_raw(req.text)
    return {"status": "success", "raw": raw, "data": N.resolve_entities(raw, NORM)}


@app.post("/auto-plot")
def auto_plot(req: PlotReq):
    raw = extract_raw(req.text) if req.text else {}
    for k, v in (("GURU", req.guru), ("NIP", req.nip), ("MAPEL", req.mapel), ("KELAS", req.kelas),
                 ("JUMLAH_JAM", str(req.total_jp) if req.total_jp else None)):
        if v:
            raw[k] = v
    resolved = N.resolve_entities(raw, NORM)         # kelas sudah diparse benar (A-C, ABC, 7, semua kelas)

    plan = P.build_targets(resolved)
    if plan["status"] != "ok":
        return {**plan, "resolved": resolved}

    result = S.plot(plan["kode"], plan["mapel"], plan["quotas"], existing=req.existing, seed=req.seed)
    if result["status"] != "success":
        return {"status": "failed", "message": result["message"], "resolved": resolved,
                "quotas": plan["quotas"], "warnings": plan["warnings"]}
    return {"status": "success", "data": result["rows"], "summary": result["summary"],
            "quotas": plan["quotas"], "resolved": resolved,
            "warnings": plan["warnings"] + result["warnings"], "level": result["level"]}


@app.post("/auto-absensi")
def auto_absensi(req: AbsenReq):
    raw = extract_raw(req.text)
    resolved = N.resolve_entities(raw, NORM)
    kode = resolved.get("kode")
    mapel = resolved.get("mapel")
    warnings = list(resolved.get("warnings", []))

    # absensi hanya untuk SATU kelas
    daftar = resolved.get("kelas") or []
    kelas_resmi = daftar[0] if len(daftar) == 1 else None
    if len(daftar) > 1:
        warnings.append(f"Absensi hanya bisa satu kelas, tetapi terbaca {len(daftar)} kelas.")

    now = datetime.now(WIB)
    hari_ini = HARI_INDO[now.weekday()]
    menit = now.hour * 60 + now.minute

    jam_mulai = jam_selesai = None
    if kode and kelas_resmi:
        jam_mulai, jam_selesai, mapel_jadwal = A.pilih_slot(req.existing, kode, kelas_resmi, hari_ini, menit)
        mapel = mapel or mapel_jadwal

    if not jam_mulai and (m := A.RE_JAM_MANUAL.search(req.text.lower())):        # jam diketik manual
        jam_mulai = m.group(1).replace(":", ".").zfill(5)
        jam_selesai = m.group(2).replace(":", ".").zfill(5)

    # nama guru/kelas/mapel dibuang dulu agar tidak terbaca sebagai nama siswa
    status = A.parse_status(req.text, buang=[raw.get("GURU"), raw.get("KELAS"), raw.get("MAPEL"), raw.get("NIP")])

    return {"status": "success", "warnings": warnings, "data": {
        "kode": kode,
        "guru": resolved.get("guru"),
        "kelas": A.to_format_siswa(kelas_resmi),       # format sheet Siswa, mis. "7A"
        "kelas_resmi": kelas_resmi,                    # "VII A"
        "mapel": mapel,
        "hari_dibaca": hari_ini,
        "jamMulai": jam_mulai,
        "jamSelesai": jam_selesai,
        "izin": status["izin"], "sakit": status["sakit"], "alfa": status["alfa"],
    }}