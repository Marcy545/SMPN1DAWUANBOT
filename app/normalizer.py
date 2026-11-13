
import re
from rapidfuzz import process, fuzz

ROMAN = {
    "7": "VII", "8": "VIII", "9": "IX",
    "VII": "VII", "VIII": "VIII", "IX": "IX"
}

LETTERS = "ABCDE"

MAPEL_ALIASES = {
    "mtk": "Matematika",
    "mat": "Matematika",
    "matematika": "Matematika",
    "ipa": "IPA",
    "sains": "IPA",
    "ips": "IPS",
    "pp": "Pendidikan Pancasila",
    "pkn": "Pendidikan Pancasila",
    "ppkn": "Pendidikan Pancasila",
    "pai": "PAI",
    "b indo": "Bahasa Indonesia",
    "b. indo": "Bahasa Indonesia",
    "bindo": "Bahasa Indonesia",
    "bahasa indonesia": "Bahasa Indonesia",
    "b inggris": "Bahasa Inggris",
    "b. inggris": "Bahasa Inggris",
    "b ing": "Bahasa Inggris",
    "bing": "Bahasa Inggris",
    "bahasa inggris": "Bahasa Inggris",
    "b sunda": "Bahasa Sunda",
    "b. sunda": "Bahasa Sunda",
    "basa sunda": "Bahasa Sunda",
    "bahasa sunda": "Bahasa Sunda",
    "pjok": "PJOK",
    "penjas": "PJOK",
    "penjaskes": "PJOK",
    "tik": "TIK",
    "informatika": "TIK",
    "komputer": "TIK",
    "sbk": "Seni Musik",
    "seni musik": "Seni Musik",
    "bk": "BP/BK",
    "bp": "BP/BK",
    "bp/bk": "BP/BK",
    "bimbingan konseling": "BP/BK",
}


def normalize_text(text):
    text = str(text or "").lower().strip()
    text = text.replace("’", "'")
    text = re.sub(r"[.,;:!?]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_name(text):
    text = normalize_text(text)
    text = re.sub(
        r"\b(s pd|s ag|s kom|s psi|s e|m pd|am keb)\b",
        " ",
        text
    )
    return re.sub(r"[^a-z0-9 ]", " ", text).strip()


def normalize_grade(value):
    return ROMAN.get(str(value).upper().strip())


def normalize_kelas(value):
    value = re.sub(r"\s+", "", str(value).upper())
    match = re.fullmatch(r"(VII|VIII|IX|7|8|9)([A-E])", value)

    if not match:
        return None

    return f"{normalize_grade(match.group(1))} {match.group(2)}"


def get_master_classes(master):
    classes = master.get("kelas", [])

    if not isinstance(classes, list) or not classes:
        return [
            f"{grade} {letter}"
            for grade in ("VII", "VIII", "IX")
            for letter in LETTERS
        ]

    return [
        kelas for item in classes
        if (kelas := normalize_kelas(item))
    ]


def parse_kelas(text, master=None):
    text = str(text or "").upper()
    found = set()

    # Rentang kelas: VII A sampai VII E, VIII A-E.
    pattern_range = re.compile(
        r"\b(VII|VIII|IX|7|8|9)\s*([A-E])"
        r"\s*(?:SAMPAI|HINGGA|S/D|SD|-)\s*"
        r"(?:(VII|VIII|IX|7|8|9)\s*)?([A-E])\b"
    )

    spans = []

    for match in pattern_range.finditer(text):
        grade = normalize_grade(match.group(1))
        grade_end = normalize_grade(match.group(3) or match.group(1))
        start = LETTERS.index(match.group(2))
        end = LETTERS.index(match.group(4))

        if grade == grade_end and start <= end:
            for letter in LETTERS[start:end + 1]:
                found.add(f"{grade} {letter}")
            spans.append(match.span())

    for start, end in reversed(spans):
        text = text[:start] + " " * (end - start) + text[end:]

    # Kelas spesifik: VII A, VIII B, IX C.
    pattern_specific = re.compile(
        r"\b(VII|VIII|IX|7|8|9)\s*([A-E])\b"
    )

    spans = []

    for match in pattern_specific.finditer(text):
        found.add(
            f"{normalize_grade(match.group(1))} {match.group(2)}"
        )
        spans.append(match.span())

    for start, end in reversed(spans):
        text = text[:start] + " " * (end - start) + text[end:]

    # Tingkat tanpa huruf otomatis menjadi A-E.
    for match in re.finditer(r"\b(VII|VIII|IX|7|8|9)\b", text):
        grade = normalize_grade(match.group(1))

        for letter in LETTERS:
            found.add(f"{grade} {letter}")

    return [
        kelas for kelas in get_master_classes(master or {})
        if kelas in found
    ]


def match_teacher(text, master, raw=None):
    teachers = master.get("guru", [])
    raw = raw or {}

    nip = str(raw.get("NIP") or "").strip()

    if not nip:
        match = re.search(r"(?<!\d)\d{8,20}(?!\d)", str(text))
        nip = match.group(0) if match else ""

    if nip:
        for teacher in teachers:
            if str(teacher.get("nip") or "").strip() == nip:
                return teacher

    raw_name = normalize_name(raw.get("GURU") or "")
    clean_text = normalize_name(text)

    for teacher in teachers:
        name = normalize_name(teacher.get("nama", ""))

        if name and (
            name in clean_text
            or (raw_name and name == raw_name)
        ):
            return teacher

    candidates = {
        normalize_name(g.get("nama", "")): g
        for g in teachers if g.get("nama")
    }

    if not candidates:
        return None

    result = process.extractOne(
        clean_text,
        list(candidates.keys()),
        scorer=fuzz.partial_ratio
    )

    return candidates[result[0]] if result and result[1] >= 88 else None


def match_mapel(text, master, raw=None):
    mapel_master = master.get("mapel_jp", {})

    if not isinstance(mapel_master, dict):
        return None

    raw_mapel = str((raw or {}).get("MAPEL") or "").strip()

    if raw_mapel in mapel_master:
        return raw_mapel

    clean_text = normalize_text(text)

    for alias in sorted(MAPEL_ALIASES, key=len, reverse=True):
        pattern = (
            r"(?<![a-z0-9])" + re.escape(alias)
            + r"(?![a-z0-9])"
        )

        if re.search(pattern, clean_text):
            canonical = MAPEL_ALIASES[alias]

            if canonical in mapel_master:
                return canonical

            result = process.extractOne(
                canonical,
                list(mapel_master.keys()),
                scorer=fuzz.ratio
            )

            return result[0] if result and result[1] >= 85 else None

    for candidate in sorted(mapel_master, key=len, reverse=True):
        pattern = (
            r"(?<![a-z0-9])"
            + re.escape(normalize_text(candidate))
            + r"(?![a-z0-9])"
        )

        if re.search(pattern, clean_text):
            return candidate

    return None


def parse_jp(text, raw=None):
    raw = raw or {}
    raw_jp = raw.get("JUMLAH_JAM")

    if raw_jp is not None:
        match = re.search(r"\d+", str(raw_jp))
        if match:
            return int(match.group(0))

    matches = re.findall(
        r"\b(\d{1,2})\s*(?:JP|JAM(?:\s+PELAJARAN)?)\b",
        str(text),
        re.I
    )

    if not matches:
        return None

    values = set(map(int, matches))

    return values.pop() if len(values) == 1 else None


def resolve_entities(raw=None, text=None, master=None):
    # Kompatibilitas dengan pemanggilan lama:
    # resolve_entities(text, master)
    if isinstance(raw, str) and isinstance(text, dict) and master is None:
        master = text
        text = raw
        raw = {}

    raw = raw or {}
    text = str(text or "")
    master = master or {}

    guru = match_teacher(text, master, raw)
    mapel = match_mapel(text, master, raw)
    kelas = parse_kelas(text, master)
    total_jp = parse_jp(text, raw)

    warnings = []

    if not guru:
        warnings.append("Nama guru belum teridentifikasi.")
    if not mapel:
        warnings.append("Mata pelajaran belum teridentifikasi.")
    if not kelas:
        warnings.append("Kelas belum teridentifikasi.")
    if total_jp is None:
        warnings.append("Jumlah JP belum teridentifikasi.")

    return {
        "guru_data": guru,
        "guru": guru.get("nama") if guru else None,
        "kode": guru.get("kode") if guru else None,
        "nip": guru.get("nip") if guru else None,
        "mapel": mapel,
        "kelas": kelas,
        "total_jp": total_jp,
        "warnings": warnings,
    }


def parse_penugasan(text, master, raw=None):
    resolved = resolve_entities(raw, text, master)

    if not resolved["guru_data"]:
        return {
            "status": "error",
            "message": "Nama guru tidak ditemukan.",
            "resolved": resolved,
        }

    if not resolved["mapel"]:
        return {
            "status": "error",
            "message": "Mata pelajaran belum terbaca. Periksa nama atau singkatannya.",
            "resolved": resolved,
        }

    if not resolved["kelas"]:
        return {
            "status": "error",
            "message": "Kelas belum terbaca. Contoh: kelas VII, VIII, dan IX.",
            "resolved": resolved,
        }

    jp = resolved["total_jp"]

    if jp is None or jp <= 0:
        return {
            "status": "error",
            "message": "Jumlah JP belum terbaca. Contoh: 5 JP.",
            "resolved": resolved,
        }

    max_jp = master.get("mapel_jp", {}).get(resolved["mapel"])

    if max_jp is not None:
        try:
            if jp > int(max_jp):
                return {
                    "status": "error",
                    "message": (
                        f"Jumlah JP {jp} melebihi batas "
                        f"{resolved['mapel']} ({max_jp} JP)."
                    ),
                    "resolved": resolved,
                }
        except (ValueError, TypeError):
            pass

    rows = [
        {
            "kode": resolved["kode"],
            "nip": resolved["nip"] or "",
            "guru": resolved["guru"],
            "mapel": resolved["mapel"],
            "kelas": kelas,
            "jp": jp,
        }
        for kelas in resolved["kelas"]
    ]

    return {
        "status": "success",
        "message": f"Penugasan {resolved['guru']} berhasil dibaca.",
        "guru": resolved["guru"],
        "kode": resolved["kode"],
        "nip": resolved["nip"],
        "mapel": resolved["mapel"],
        "total_jp": jp,
        "jumlah_rombel": len(rows),
        "rows": rows,
        "resolved": resolved,
    }
