import os
import hmac
import re
import time
import uuid
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any

try:
    import spacy
except ImportError:
    spacy = None
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config as C
from . import normalizer as N
from . import planner as P
from . import scheduler as S
from . import absensi as A

VERSION = "4.0.0"
app = FastAPI(title="Penjadwalan & Absensi SMPN 1 Dawuan", version=VERSION)
BACKEND_API_KEY = os.getenv("BACKEND_API_KEY", "").strip()


@app.middleware("http")
async def protect_backend(request: Request, call_next):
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
RE_GURU = re.compile(
    r"\b(?:pak|bu|bapak|ibu)\s+((?:(?!(?:mengajar|ngajar|ampu|mengampu|di|kelas|mapel)\b)[A-Za-zÀ-ÿ'’.-]+(?:\s+|$)){1,4})",
    re.I
)
RE_MANUAL = A.RE_JAM_MANUAL

PLOT_JOBS: Dict[str, Dict[str, Any]] = {}
PLOT_JOBS_LOCK = threading.Lock()
JOB_TTL_SECONDS = 3600


def _cleanup_old_jobs():
    cutoff = time.time() - JOB_TTL_SECONDS
    with PLOT_JOBS_LOCK:
        stale = [jid for jid, job in PLOT_JOBS.items() if job.get("created_at", 0) < cutoff]
        for jid in stale:
            del PLOT_JOBS[jid]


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
    guru_regex = m_guru.group(1).strip() if m_guru else None
    return {
        "GURU": (spans.get("GURU") or [None])[0] or guru_regex,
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
    async_mode: bool = False


class AbsenReq(BaseReq):
    text: str
    kode: Optional[int] = None
    now: Optional[str] = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "ner_loaded": nlp is not None,
        "cp_sat_loaded": S.HAS_ORTOOLS,
        "version": VERSION
    }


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


def _run_plot_worker(job_id: str, assignments: list, slots: dict, seed: Optional[int], attempts: int, assignment_summary: dict):
    try:
        result = S.plot_all(assignments, slots, seed=seed, attempts=attempts)
        with PLOT_JOBS_LOCK:
            if job_id not in PLOT_JOBS:
                return
            if result["status"] != "success":
                PLOT_JOBS[job_id].update({
                    "status": "failed",
                    "finished_at": time.time(),
                    "message": result.get("message", "Plotting gagal."),
                    "warnings": result.get("warnings", []),
                    "assignment_summary": assignment_summary
                })
            else:
                PLOT_JOBS[job_id].update({
                    "status": "success",
                    "finished_at": time.time(),
                    "data": result["rows"],
                    "summary": result["summary"],
                    "assignment_summary": assignment_summary,
                    "warnings": result.get("warnings", [])
                })
    except Exception as exc:
        with PLOT_JOBS_LOCK:
            if job_id in PLOT_JOBS:
                PLOT_JOBS[job_id].update({
                    "status": "failed",
                    "finished_at": time.time(),
                    "message": f"Kesalahan internal solver: {exc}",
                    "warnings": [],
                    "assignment_summary": assignment_summary
                })


@app.post("/auto-plot")
def auto_plot(req: PlotReq):
    _cleanup_old_jobs()

    validation = P.validate_assignments(req.master)
    if validation["status"] != "success":
        return validation

    slots = req.master.get("slots") or C.SLOTS

    if not req.async_mode:
        result = S.plot_all(validation["assignments"], slots, seed=req.seed, attempts=req.attempts)
        if result["status"] != "success":
            return {
                "status": "failed",
                "message": result.get("message"),
                "warnings": result.get("warnings", []),
                "assignment_summary": validation["summary"]
            }
        return {
            "status": "success",
            "data": result["rows"],
            "summary": result["summary"],
            "assignment_summary": validation["summary"],
            "warnings": result.get("warnings", [])
        }

    job_id = uuid.uuid4().hex[:12]
    with PLOT_JOBS_LOCK:
        PLOT_JOBS[job_id] = {
            "status": "running",
            "created_at": time.time(),
            "assignment_summary": validation["summary"]
        }

    worker = threading.Thread(
        target=_run_plot_worker,
        args=(job_id, validation["assignments"], slots, req.seed, req.attempts, validation["summary"]),
        daemon=True
    )
    worker.start()

    return {
        "status": "queued",
        "job_id": job_id,
        "message": "Penyusunan jadwal dimulai di latar belakang...",
        "assignment_summary": validation["summary"]
    }


@app.get("/auto-plot/status/{job_id}")
def auto_plot_status(job_id: str):
    with PLOT_JOBS_LOCK:
        job = PLOT_JOBS.get(job_id)
        if not job:
            return {
                "status": "failed",
                "message": "Job plotting tidak ditemukan atau server sempat restart. Silakan ulangi /autoplot."
            }
        resp = dict(job)

    if resp["status"] == "running":
        resp["elapsed_sec"] = round(time.time() - resp.get("created_at", time.time()), 1)
    return resp


def _now_wib(simulated):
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

    if req.kode is not None:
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

    hari, _menit = _now_wib(req.now)
    mapel_guru = A.resolve_mapel_guru(
        req.existing,
        req.master.get("penugasan", []),
        kode,
        kelas_resmi,
    )

    status = A.parse_status(
        req.text,
        buang=[
            raw.get("GURU"), raw.get("KELAS"), raw.get("MAPEL"), raw.get("NIP"),
            resolved.get("guru"), resolved.get("mapel"), *(resolved.get("kelas") or [])
        ]
    )
    return {
        "status": "success",
        "warnings": warnings,
        "data": {
            "kode": kode,
            "nip": resolved.get("nip"),
            "guru": resolved.get("guru"),
            "kelas": A.to_format_siswa(kelas_resmi),
            "kelas_resmi": kelas_resmi,
            "mapel": resolved.get("mapel") or mapel_guru,
            "hari_dibaca": hari,
            "izin": status["izin"],
            "sakit": status["sakit"],
            "alfa": status["alfa"]
        }
    }