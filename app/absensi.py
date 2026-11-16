import re

STATUS_KATA = {
    "izin": ["izin", "ijin"],
    "sakit": ["sakit"],
    "alfa": ["alfa", "alpa", "alpha"],
    "hadir": ["hadir"],
}
KEYWORD_TO_STATUS = {kw: st for st, kws in STATUS_KATA.items() for kw in kws}

STOP = {
    "absen", "absensi", "kelas", "kls", "siswa", "pak", "bu", "bapak", "ibu",
    "dan", "serta", "yang", "tidak", "masuk", "hari", "ini", "guru", "mapel",
    "pelajaran", "mata", "dengan", "untuk", "ada", "nihil", "kosong", "lainnya",
    "lain", "semua", "sisanya", "hadir", "jam", "jp", "adalah", "karena",
    "keterangan", "tanpa", "sedang", "nya", "yg", "dgn", "utk",
}
SEPARATOR = {"dan", "serta", "&", "+", "sama"}

RE_JAM_MANUAL = re.compile(r"(\d{1,2}[:.]\d{2})\s*(?:-|s/d|sampai)\s*(\d{1,2}[:.]\d{2})", re.I)
RE_KELAS_TOKEN = re.compile(r"(?<![a-z0-9])(?:viii|vii|ix|[789])\s*-?\s*[a-e](?![a-z0-9])", re.I)
RE_TOKEN = re.compile(r"[a-z']+|&|\+")


def to_format_siswa(kelas_resmi):
    if not kelas_resmi:
        return None
    parts = str(kelas_resmi).split()
    if len(parts) != 2:
        return None
    roman = {"VII": "7", "VIII": "8", "IX": "9"}
    return roman.get(parts[0].upper(), "") + parts[1].upper()


def resolve_mapel_guru(existing_schedule, penugasan, kode_guru, kelas_resmi):
    if kode_guru is None or not kelas_resmi:
        return None

    k_str = str(kode_guru).strip()
    kelas_low = kelas_resmi.strip().lower()

    for row in existing_schedule or []:
        if str(row.get("kode", "")).strip() == k_str and str(row.get("kelas", "")).strip().lower() == kelas_low:
            mp = str(row.get("mapel", "")).strip()
            if mp:
                return mp

    for row in penugasan or []:
        if str(row.get("kode", "")).strip() == k_str and str(row.get("kelas", "")).strip().lower() == kelas_low:
            mp = str(row.get("mapel", "")).strip()
            if mp:
                return mp

    return None


def _normalise(text, buang=()):
    t = str(text or "").lower()
    for b in buang:
        if b:
            t = re.sub(rf"(?<!\w){re.escape(str(b).lower())}(?!\w)", " ", t)
    t = RE_JAM_MANUAL.sub(" ", t)
    t = RE_KELAS_TOKEN.sub(" ", t)
    t = re.sub(r"tanpa\s+keterangan", " alpa ", t)
    t = re.sub(r"\d+", " ", t)
    return t


def parse_status(text, buang=()):
    out = {"izin": [], "sakit": [], "alfa": []}
    t = _normalise(text, buang)
    pending = None

    def add(status, chunks):
        if status not in out:
            return
        for name in chunks:
            if len(name) > 1 and name not in out[status]:
                out[status].append(name)

    for seg in re.split(r"[,;\n:]", t):
        chunks, words = [], []

        def flush():
            nonlocal words
            name = " ".join(w for w in words if w not in STOP).strip()
            if name:
                chunks.append(name)
            words = []

        for tok in RE_TOKEN.findall(seg):
            if tok in KEYWORD_TO_STATUS:
                status = KEYWORD_TO_STATUS[tok]
                flush()
                if chunks:
                    add(status, chunks)
                    chunks = []
                    pending = None
                else:
                    pending = status if status != "hadir" else None
            elif tok in SEPARATOR:
                flush()
            else:
                words.append(tok)
        flush()
        if chunks and pending:
            add(pending, chunks)
    return out