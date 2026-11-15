import os
import hmac
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any

try:  # model NER bersifat opsional; regex tetap menjadi cadangan.
    import spacy
except ImportError:  # pragma: no cover
    spacy = None
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config as C
from . import normalizer as N
from . import planner as P
from . import scheduler as S
from . import absensi as A

VERSION = "3.2.0"
app = FastAPI(title="Penjadwalan & Absensi SMPN 1 Dawuan", version=VERSION)
BACKEND_API_KEY = os.getenv("BACKEND_API_KEY", "").strip()


@app.middleware("http")
async def protect_backend(request: Request, call_next):
    # /health tetap publik untuk health check; endpoint pemrosesan dilindungi jika key dikonfigurasi.
    # Autentikasi pengguna Telegram TIDAK ditangani di sini: GAS memvalidasi hak akses sebelum memanggil backend.
    if BACKEND_API_KEY and request.url.path != "/health":
        supplied = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(supplied, BACKEND_API_KEY):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
    return await call_next(request)


WIB = timezone(timedelta(hours=7))
HARI_INDO = ["Senin", "Selasa", "Rabu", "Kamis", "Jum'at", "Sabtu", "Minggu"]
HERE = os.path.dirname(os.path.abspath(__file__))
nlp = None
if spacy is not None:
    try:
        nlp = spacy.load(os.path.join(HERE, "model_nlp"))
    except Exception:
        nlp = None

RE_NIP = re.compile(r"(?<!\d)\d{8,20}(?!\d)")
RE_JP = re.compile(r"(?<!\d)(\d{1,2})\s*(?:jp|jam(?:\s*pelajaran)?)\b", re.I)
RE_GURU = re.compile(r"\b(?:pak|bu|bapak|ibu)\s+([A-Za-zÀ-ÿ'’-]+(?:\s+[A-Za-zÀ-ÿ'’-]+){0,4})", re.I)
RE_MANUAL = A.RE_JAM_MANUAL


def extract_raw(text):
    spans = {}
    if nlp:
        try:
            for ent in nlp(text).ents:
                spans.setdefault(ent.label_, []).append(ent.text)
        except Exception:
            pass
    m_nip = RE_NIP.search(text)
    m_jp = RE_JP.search(text)
    m_guru = RE_GURU.search(text)
    return {
        "GURU": (spans.get("GURU") or [None])[0] or (m_guru.group(1) if m_guru else None),
        "NIP": (spans.get("NIP") or [None])[0] or (m_nip.group(0) if m_nip else None),
        "MAPEL": (spans.get("MAPEL") or [None])[0],
        "KELAS": " ".join(spans.get("KELAS", [])) or None,
        "JUMLAH_JAM": (spans.get("JUMLAH_JAM") or [None])[0] or (m_jp.group(1) if m_jp else None),
    }


class BaseReq(BaseModel):
    text: Optional[str] = None
    master: Dict[str, Any] = Field(default_factory=dict)
    existing: List[dict] = Field(default_factory=list)


class TextReq(BaseReq):
    text: str


class PlotReq(BaseReq):
    seed: Optional[int] = None
    attempts: int = 1000


class AbsenReq(BaseReq):
    text: str
    # Kode guru yang sudah diautentikasi oleh GAS (akun Telegram terverifikasi).
    # Jika diisi, identitas guru TIDAK ditebak dari kalimat.
    kode: Optional[int] = None
    # Opsional: simulasi waktu "sekarang" (WIB) untuk pengujian, mis. "Senin 07.50".
    now: Optional[str] = None


@app.get("/health")
def health():
    return {"status": "ok", "ner_loaded": nlp is not None, "version": VERSION}


@app.get("/default-schedule")
def default_schedule():
    return {"status": "success", "data": C.SLOTS}


@app.post("/extract-nlp")
def extract_nlp(req: TextReq):
    raw = extract_raw(req.text)
    resolved = N.resolve_entities(raw, req.text, req.master)
    return {"status": "success", "raw": raw, "data": resolved}


@app.post("/input-penugasan")
def input_penugasan(req: TextReq):
    raw = extract_raw(req.text)
    result = N.parse_penugasan(req.text, req.master, raw)
    result["raw"] = raw
    return result


@app.post("/auto-plot")
def auto_plot(req: PlotReq):
    # Plotting global: semua baris sheet Penugasan diproses sekaligus.
    validation = P.validate_assignments(req.master)
    if validation["status"] != "success":
        return validation
    slots = req.master.get("slots") or C.SLOTS
    result = S.plot_all(validation["assignments"], slots, seed=req.seed, attempts=req.attempts)
    if result["status"] != "success":
        return {"status": "failed", "message": result.get("message"),
                "warnings": result.get("warnings", []), "assignment_summary": validation["summary"]}
    return {"status": "success", "data": result["rows"], "summary": result["summary"],
            "assignment_summary": validation["summary"], "warnings": result.get("warnings", [])}

def _now_wib(simulated):
    """Waktu WIB saat ini; `simulated` berformat 'Senin 07.50' hanya untuk pengujian."""
    if simulated:
        m = re.fullmatch(r"\s*(\S+)\s+(\d{1,2})[.:](\d{2})\s*", simulated)
        if m and m.group(1) in HARI_INDO:
            return m.group(1), int(m.group(2)) * 60 + int(m.group(3))
    now = datetime.now(WIB)
    return HARI_INDO[now.weekday()], now.hour * 60 + now.minute


@app.post("/auto-absensi")
def auto_absensi(req: AbsenReq):
    raw = extract_raw(req.text)
    resolved = N.resolve_entities(raw, req.text, req.master)
    warnings = list(resolved.get("warnings", []))

    if req.kode is not None:  # identitas dari akun Telegram terverifikasi
        teacher = next((g for g in req.master.get("guru", []) if str(g.get("kode")) == str(req.kode)), None)
        resolved["kode"] = int(req.kode)
        resolved["guru"] = teacher.get("nama") if teacher else resolved.get("guru")
        resolved["nip"] = (teacher.get("nip") or None) if teacher else resolved.get("nip")
        warnings = [w for w in warnings if "nama guru" not in w.lower()]

    kode = resolved.get("kode")
    kelas_list = resolved.get("kelas") or []
    kelas_resmi = kelas_list[0] if len(kelas_list) == 1 else None
    if len(kelas_list) > 1:
        warnings.append("Absensi hanya mendukung satu kelas dalam satu permintaan.")

    hari, menit = _now_wib(req.now)
    jam_mulai = jam_selesai = mapel_jadwal = None
    if kode is not None and kelas_resmi:
        jam_mulai, jam_selesai, mapel_jadwal = A.pilih_slot(req.existing, kode, kelas_resmi, hari, menit)
    if not jam_mulai:
        m = RE_MANUAL.search(req.text)
        if m:
            jam_mulai = m.group(1).replace(":", ".").zfill(5)
            jam_selesai = m.group(2).replace(":", ".").zfill(5)

    status = A.parse_status(req.text, buang=[raw.get("GURU"), raw.get("KELAS"), raw.get("MAPEL"), raw.get("NIP"),
                                              resolved.get("guru"), resolved.get("mapel"),
                                              *(resolved.get("kelas") or [])])
    return {"status": "success", "warnings": warnings, "data": {
        "kode": kode, "nip": resolved.get("nip"), "guru": resolved.get("guru"),
        "kelas": A.to_format_siswa(kelas_resmi), "kelas_resmi": kelas_resmi,
        "mapel": resolved.get("mapel") or mapel_jadwal, "hari_dibaca": hari,
        "jamMulai": jam_mulai, "jamSelesai": jam_selesai,
        "izin": status["izin"], "sakit": status["sakit"], "alfa": status["alfa"]}}
