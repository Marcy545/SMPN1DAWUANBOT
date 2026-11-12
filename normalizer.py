import re
from rapidfuzz import process, fuzz

ROMAN = {"7": "VII", "8": "VIII", "9": "IX", "VII": "VII", "VIII": "VIII", "IX": "IX"}
MAPEL_ALIASES = {
    "mtk": "Matematika", "matematika": "Matematika", "ipa": "IPA", "sains": "IPA",
    "ips": "IPS", "sosial": "IPS", "pai": "PAI", "agama": "PAI",
    "pkn": "Pendidikan Pancasila", "pp": "Pendidikan Pancasila",
    "pancasila": "Pendidikan Pancasila",
    "b indo": "Bahasa Indonesia", "b.indo": "Bahasa Indonesia", "bindo": "Bahasa Indonesia",
    "indonesia": "Bahasa Indonesia",
    "b inggris": "Bahasa Inggris", "b.inggris": "Bahasa Inggris", "b.ing": "Bahasa Inggris",
    "inggris": "Bahasa Inggris",
    "b sunda": "Bahasa Sunda", "b.sunda": "Bahasa Sunda", "olahraga": "PJOK", "pjok": "PJOK",
    "tik": "TIK", "komputer": "TIK", "sbk": "Seni Musik", "seni musik": "Seni Musik",
}
PREFIX = re.compile(r"^(pak|bu|bapak|ibu)\s+", re.I)


def clean(s):
    return re.sub(r"\s+", " ", str(s or "").strip())


def parse_kelas(text, kelas_master=None):
    text = clean(text).upper()
    master = kelas_master or [f"{g} {r}" for g in ("VII", "VIII", "IX") for r in "ABCDE"]
    lookup = {str(k).upper(): str(k) for k in master}
    if re.search(r"\b(SEMUA|SELURUH)\s+KELAS\b", text):
        return list(master)
    found = []
    pattern = re.compile(r"(?<![A-Z0-9])(VIII|VII|IX|[789])\s*-?\s*([A-E])\b", re.I)
    for m in pattern.finditer(text):
        grade = ROMAN[m.group(1).upper()]
        key = f"{grade} {m.group(2).upper()}"
        if key in lookup and lookup[key] not in found:
            found.append(lookup[key])
    for m in re.finditer(r"\bKELAS\s+(VIII|VII|IX|[789])\b(?!\s*-?\s*[A-E]\b)", text):
        grade = ROMAN[m.group(1).upper()]
        for k in master:
            if str(k).upper().startswith(grade + " ") and k not in found:
                found.append(k)
    return found


def match_mapel(text, mapel_names):
    if not text or not mapel_names:
        return None
    t = clean(text).lower()
    for alias, canonical in sorted(MAPEL_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", t) and canonical in mapel_names:
            return canonical
    for name in sorted(mapel_names, key=len, reverse=True):
        if re.search(r"(?<!\w)" + re.escape(name.lower()) + r"(?!\w)", t):
            return name
    words = re.findall(r"[a-zA-Z.']+", t)
    candidates = set(words)
    for n in (2, 3):
        candidates.update(" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1)))
    best = (None, 0)
    for candidate in candidates:
        hit = process.extractOne(candidate, mapel_names, scorer=fuzz.WRatio)
        if hit and hit[1] > best[1]:
            best = (hit[0], hit[1])
    return best[0] if best[1] >= 88 else None


def match_teacher(text, raw_guru, raw_nip, teachers):
    nip = re.sub(r"\D", "", str(raw_nip or ""))
    if nip:
        found = [g for g in teachers if str(g.get("nip") or "").strip() == nip]
        if len(found) == 1:
            return found[0], None
    source = PREFIX.sub("", clean(raw_guru))
    # Regex/NER kadang menangkap kata setelah nama. Potong pada kata kerja/keterangan umum.
    source = re.split(
        r"\b(?:mengajar|mengampu|mapel|pelajaran|kelas|untuk|di|sebanyak|selama|dengan)\b",
        source, maxsplit=1, flags=re.I)[0].strip()
    if source:
        exact = [g for g in teachers if str(g.get("nama", "")).strip().lower() == source.lower()]
        if len(exact) == 1:
            return exact[0], None
        names = [str(g.get("nama", "")).strip() for g in teachers if g.get("nama")]
        # Nama satu kata tidak difuzzy ke nama dua kata agar tidak salah pilih guru.
        hit = process.extractOne(source, names, scorer=fuzz.WRatio) if names and len(source.split()) >= 2 else None
        if hit and hit[1] >= 94:
            same = [g for g in teachers if str(g.get("nama", "")).strip() == hit[0]]
            if len(same) == 1:
                return same[0], None
            return None, "Nama guru cocok dengan lebih dari satu data master."
    low = clean(text).lower()
    found = [g for g in teachers if g.get("nama") and str(g["nama"]).lower() in low]
    if len(found) == 1:
        return found[0], None
    if len(found) > 1:
        return None, "Terdapat lebih dari satu nama guru pada pesan. Input satu guru per pesan."
    return None, None


def resolve_entities(raw, text, master):
    teachers = master.get("guru", [])
    mapel_names = list((master.get("mapel_jp") or {}).keys())
    kelas_master = master.get("kelas") or [f"{g} {r}" for g in ("VII", "VIII", "IX") for r in "ABCDE"]
    teacher, warning = match_teacher(text, raw.get("GURU"), raw.get("NIP"), teachers)
    mapel = match_mapel((str(raw.get("MAPEL") or "") + " " + str(text or "")).strip(), mapel_names)
    # Selalu baca seluruh kalimat agar semua kelas yang disebut terdeteksi, bukan hanya entitas pertama dari NER.
    kelas = parse_kelas(text, kelas_master)
    nip = str(teacher.get("nip") or "").strip() or None if teacher else None
    kode = int(teacher["kode"]) if teacher and str(teacher.get("kode", "")).strip() else None
    jp_match = re.search(r"(?<!\d)(\d{1,2})\s*(?:jp|jam(?:\s*pelajaran)?)\b", text, re.I)
    total_jp = int(jp_match.group(1)) if jp_match else None
    warnings = [warning] if warning else []
    return {"kode": kode, "nip": nip, "guru": teacher.get("nama") if teacher else None,
            "mapel": mapel, "kelas": kelas, "total_jp": total_jp, "warnings": warnings}


def parse_penugasan(text, master, raw=None):
    raw = dict(raw or {})
    if not raw.get("NIP") and re.search(r"\b\d{8,20}\b", text):
        raw["NIP"] = re.search(r"\b\d{8,20}\b", text).group(0)
    resolved = resolve_entities(raw, text, master)
    errors = []
    if not resolved["kode"]:
        errors.append("Nama guru/NIP belum dikenali dari sheet Guru.")
    if not resolved["mapel"]:
        errors.append("Mata pelajaran belum dikenali dari sheet Mapel.")
    if not resolved["kelas"]:
        errors.append("Kelas belum terbaca. Contoh: VII A, 7A, atau kelas VII.")
    if not resolved["total_jp"]:
        errors.append("Jumlah JP belum terbaca. Contoh: 5 JP.")
    if errors:
        return {"status": "needs_clarification", "message": " ".join(errors), "resolved": resolved}
    explicit_each = bool(re.search(r"\b(masing-masing|setiap\s+kelas|tiap\s+kelas|per\s+kelas)\b", text, re.I))
    if len(resolved["kelas"]) > 1 and not explicit_each:
        return {"status": "needs_clarification",
                "message": "Kamu menyebut beberapa kelas. Tegaskan apakah jumlah JP berlaku untuk masing-masing kelas, misalnya 'masing-masing 5 JP'.",
                "resolved": resolved}
    jp = resolved["total_jp"]
    rows = [{"kode": resolved["kode"], "nip": resolved["nip"] or "", "guru": resolved["guru"],
             "mapel": resolved["mapel"], "kelas": k, "jp": jp} for k in resolved["kelas"]]
    return {"status": "success", "rows": rows, "resolved": resolved}
