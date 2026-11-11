"""
Backend FastAPI penjadwalan SMPN 1 Dawuan.
Alur: /auto-plot & /auto-absensi (Berbasis Nama Siswa)
"""
import os
import re
from datetime import datetime, timedelta
from typing import List, Optional
from fastapi import FastAPI
from pydantic import BaseModel

import config as C
import normalizer as N
import planner as P
import scheduler as S

app = FastAPI(title="Penjadwalan SMPN 1 Dawuan")
HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------- Load Model NLP
try:
    import spacy
    nlp = spacy.load(os.path.join(HERE, "model_nlp"))
    print("✅ Model NLP berhasil dimuat.")
except Exception:
    print("⚠️ Peringatan: Model NLP gagal dimuat. Menggunakan Regex murni.")
    nlp = None

NORM = N.EntityNormalizer.load_or_train()

# ----------------------------------------------------------------- Ekstraksi NLP, Regex & Kamus Darurat
RE_NIP = re.compile(r"\b\d{8,19}\b")
RE_JAM = re.compile(r"(\d+)\s*(?:jp|jam)\b", re.I)
RE_KELAS = re.compile(r"\bkelas\s*(?:VIII|VII|IX|[789])\b|\b(?:VIII|VII|IX|[789])\s*-?\s*[A-E]\b|semua kelas|seluruh kelas", re.I)
RE_GURU = re.compile(r"\b(?:pak|bu|bapak|ibu)\s+([A-Za-z']+(?:\s+[A-Za-z']+)?)", re.I)

MAPEL_ALIAS_DARURAT = {
    "mtk": "Matematika",
    "matematika": "Matematika",
    "ipa": "IPA",
    "ips": "IPS",
    "b.indo": "Bahasa Indonesia",
    "b indo": "Bahasa Indonesia",
    "b.inggris": "Bahasa Inggris",
    "inggris": "Bahasa Inggris",
    "pjok": "PJOK",
    "tik": "TIK",
    "pancasila": "Pendidikan Pancasila",
    "pkn": "Pendidikan Pancasila",
    "b sunda": "Bahasa Sunda",
    "seni musik": "Seni Musik",
    "pai": "PAI"
}

HARI_INDO = ["Senin", "Selasa", "Rabu", "Kamis", "Jum'at", "Sabtu", "Minggu"]

def expand_kelas_otomatis(kelas_str):
    if not kelas_str:
        return []
    k_lower = kelas_str.lower().strip()
    if any(k in k_lower for k in ["7", "vii", "tujuh"]):
        return [k for k in C.KELAS if k.startswith("VII ")]
    elif any(k in k_lower for k in ["8", "viii", "delapan"]):
        return [k for k in C.KELAS if k.startswith("VIII ")]
    elif any(k in k_lower for k in ["9", "ix", "sembilan"]):
        return [k for k in C.KELAS if k.startswith("IX ")]
    return [kelas_str]

def extract_raw(text):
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

    text_lower = text.lower()
    for alias, resmi in MAPEL_ALIAS_DARURAT.items():
        if f" {alias} " in f" {text_lower} " or text_lower.startswith(alias + " ") or text_lower.endswith(" " + alias):
            raw["MAPEL"] = resmi
            break

    if not raw["NIP"] and (m := RE_NIP.search(text)):
        raw["NIP"] = m.group()
    if not raw["JUMLAH_JAM"] and (m := RE_JAM.search(text)):
        raw["JUMLAH_JAM"] = m.group(1)
    if not raw["KELAS"] and (ms := [m.group() for m in RE_KELAS.finditer(text)]):
        raw["KELAS"] = " ".join(ms)
    if not raw["GURU"] and (m := RE_GURU.search(text)):
        raw["GURU"] = m.group(1)
        
    if not raw["MAPEL"]:                                         
        kata = re.findall(r"[A-Za-z.']+", text)
        cands = kata + [f"{a} {b}" for a, b in zip(kata, kata[1:])]
        best = (0.0, None)
        for c in cands:
            r = NORM.mapel.predict(c)
            if r["label"] and r["method"] == "ml" and r["conf"] > best[0]:
                best = (r["conf"], c)
        if best[0] >= 0.8:
            raw["MAPEL"] = best[1]
            
    return raw

# ----------------------------------------------------------------- Skema Request (Pydantic)
class TextReq(BaseModel):
    text: str

class PlotReq(BaseModel):
    text: Optional[str] = None          
    guru: Optional[str] = None          
    nip: Optional[str] = None
    mapel: Optional[str] = None
    kelas: Optional[str] = None
    total_jp: Optional[int] = None
    existing: List[dict] = []            
    seed: Optional[int] = None          

# ----------------------------------------------------------------- Endpoint API
@app.get("/health")
def health():
    return {"status": "ok", "ner_loaded": nlp is not None, "guru": len(C.GURU), "kelas": len(C.KELAS)}

@app.get("/default-schedule")
def default_schedule():
    return {"status": "success", "data": C.default_schedule_rows()}

@app.get("/master")
def master():
    return {"slots": C.SLOTS, "mapel_jp": C.MAPEL_JP, "guru": [{"kode": k, "nama": g["nama"], "nip": g["nip"]} for k, g in C.GURU.items() if k in C.GURU_AKTIF]}

@app.post("/extract-nlp")
def extract_nlp(req: TextReq):
    raw = extract_raw(req.text)
    return {"status": "success", "raw": raw, "data": N.resolve_entities(raw, NORM)}

@app.get("/refresh-master")
def refresh_master():
    C.GURU = C.get_master_guru()
    C.GURU_AKTIF = list(C.GURU.keys())
    return {"status": "success", "total_guru_di_spreadsheet": len(C.GURU)}

@app.post("/auto-plot")
def auto_plot(req: PlotReq):
    raw = extract_raw(req.text) if req.text else {}
    for k, v in (("GURU", req.guru), ("NIP", req.nip), ("MAPEL", req.mapel), ("KELAS", req.kelas),
                 ("JUMLAH_JAM", str(req.total_jp) if req.total_jp else None)):
        if v:
            raw[k] = v
            
    resolved = N.resolve_entities(raw, NORM)

    if raw.get("KELAS"):
        expanded_list = expand_kelas_otomatis(raw["KELAS"])
        if expanded_list and len(expanded_list) > 1:
            resolved["kelas"] = expanded_list

    plan = P.build_targets(resolved) 
    if plan["status"] != "ok":
        return {**plan, "resolved": resolved}

    live_existing_schedules = C.get_existing_schedules()
    result = S.plot(plan["kode"], plan["mapel"], plan["quotas"], existing=live_existing_schedules, seed=req.seed)
    
    if result["status"] != "success":
        return {"status": "failed", "message": result["message"], "resolved": resolved, "quotas": plan["quotas"], "warnings": plan["warnings"]}
                
    return {"status": "success", "data": result["rows"], "summary": result["summary"], "quotas": plan["quotas"], "resolved": resolved, "warnings": plan["warnings"] + result["warnings"], "level": result["level"]}

@app.post("/auto-absensi")
def auto_absensi(req: TextReq):
    text_lower = req.text.lower() + " "
    raw = extract_raw(req.text)
    
    if raw.get("KELAS"):
        expanded = expand_kelas_otomatis(raw.get("KELAS"))
        raw["KELAS"] = expanded[0] if expanded else raw.get("KELAS")

    resolved = N.resolve_entities(raw, NORM)
    nip_target = resolved.get("kode")
    kelas_target = raw.get("KELAS")
    mapel_target = resolved.get("mapel")
    
    waktu_wib = datetime.utcnow() + timedelta(hours=7)
    hari_ini = HARI_INDO[waktu_wib.weekday()]
    
    jam_mulai, jam_selesai = None, None
    
    if nip_target and kelas_target:
        jadwal_aktif = C.get_existing_schedules()
        slot_ditemukan = []
        for j in jadwal_aktif:
            if j["nip"] == nip_target and j["kelas"] == kelas_target and j["hari"] == hari_ini:
                if not mapel_target:
                    mapel_target = j["mapel"] 
                slot_ditemukan.append(j["waktu"])
        
        if slot_ditemukan:
            jam_mulai = min([w.split("-")[0] for w in slot_ditemukan])
            jam_selesai = max([w.split("-")[1] for w in slot_ditemukan])

    # Deteksi jam manual jika diketik di teks (misal: jam 7:15 - 8:45)
    if not jam_mulai:
        m_jam = re.search(r"(\d{1,2}[:.]\d{2})\s*(?:-|s/d|sampai)\s*(\d{1,2}[:.]\d{2})", text_lower)
        if m_jam:
            jam_mulai = m_jam.group(1).replace(":", ".").zfill(5)
            jam_selesai = m_jam.group(2).replace(":", ".").zfill(5)

    # PARSER PINTAR BERBASIS KOMA (Mendukung "nama izin" maupun "izin nama")
    izin_names, sakit_names, alfa_names = [], [], []
    segments = text_lower.split(',')
    
    for seg in segments:
        seg = seg.strip()
        if 'izin' in seg:
            clean_seg = seg.replace('izin', '').strip()
            parts = re.split(r'\bdan\b|\bserta\b', clean_seg)
            for p in parts:
                p_clean = p.strip()
                if len(p_clean) > 1 and p_clean not in ["nihil", "tidak ada", "-", "kosong"]:
                    izin_names.append(p_clean)
        elif 'sakit' in seg:
            clean_seg = seg.replace('sakit', '').strip()
            parts = re.split(r'\bdan\b|\bserta\b', clean_seg)
            for p in parts:
                p_clean = p.strip()
                if len(p_clean) > 1 and p_clean not in ["nihil", "tidak ada", "-", "kosong"]:
                    sakit_names.append(p_clean)
        elif 'alfa' in seg or 'alpha' in seg:
            clean_seg = seg.replace('alfa', '').replace('alpha', '').strip()
            parts = re.split(r'\bdan\b|\bserta\b', clean_seg)
            for p in parts:
                p_clean = p.strip()
                if len(p_clean) > 1 and p_clean not in ["nihil", "tidak ada", "-", "kosong"]:
                    alfa_names.append(p_clean)

    return {
        "status": "success",
        "data": {
            "guru_terdeteksi": raw.get("GURU"),
            "nip": nip_target,
            "kelas": kelas_target,
            "mapel": mapel_target,
            "hari_dibaca": hari_ini,
            "jamMulai": jam_mulai,
            "jamSelesai": jam_selesai,
            "izin": izin_names,
            "sakit": sakit_names,
            "alfa": alfa_names
        }
    }