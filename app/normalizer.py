import re
from rapidfuzz import process, fuzz

ROMAN = {"7": "VII", "8": "VIII", "9": "IX", "VII": "VII", "VIII": "VIII", "IX": "IX"}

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
    text = re.sub(r"\b(s pd|s ag|s kom|s psi|s e|m pd|am keb)\b", " ", text)
    return re.sub(r"[^a-z0-9 ]", " ", text).strip()


def normalize_grade(value):
    return ROMAN.get(str(value).upper().strip())


def normalize_kelas(value):
    value = re.sub(r"[\s.-]+", "", str(value).upper())
    match = re.fullmatch(r"(VII|VIII|IX|7|8|9)([A-E])", value)

    if not match:
        return None

    return f"{normalize_grade(match.group(1))} {match.group(2)}"


def get_master_classes(master):
    classes = master.get("kelas", [])

    if not isinstance(classes, list) or not classes:
        return [
            f"{grade} {letter}" for grade in ("VII", "VIII", "IX") for letter in LETTERS
        ]

    return [kelas for item in classes if (kelas := normalize_kelas(item))]


GRADE = r"(?:VIII|VII|IX|[789])"
JP = re.compile(r"\b(\d{1,2})\s*(?:jp|jam(?:\s+pelajaran)?)\b", re.I)


def parse_kelas(text, master=None):
    """Terima ekspresi kelas atau kalimat dengan penanda kelas."""
    t = re.split(r"\b(?:kelas|kls)\b", str(text), maxsplit=1, flags=re.I)[-1].upper()
    t = JP.split(t)[0]
    t = re.sub(r"\b(?:MASING[- ]MASING|PER KELAS|SEBANYAK|DENGAN ALOKASI)\b", "", t)
    t = re.sub(r"\b(?:SAMPAI|HINGGA|S/D|SD)\b|[–—]", "-", t)
    t = re.sub(r"\s*-\s*", "-", t.strip(" ,.:"))
    t = re.sub(r"\b(" + GRADE + r")[.-]([A-E])\b", r"\1\2", t)
    t = re.sub(r",?\s*\b(?:DAN|SERTA)\b\s*|&", ",", t)
    allowed = get_master_classes(master or {})
    result, prev = [], None
    for part in t.split(","):
        part = part.strip()
        rng = re.fullmatch(rf"({GRADE})-({GRADE})", part)
        if rng:
            first, last = [("VII", "VIII", "IX").index(ROMAN[x]) for x in rng.groups()]
            if first > last:
                raise ValueError("Urutan tingkat kelas terbalik.")
            items = [
                f"{g} {l}"
                for g in ("VII", "VIII", "IX")[first : last + 1]
                for l in LETTERS
                if f"{g} {l}" in allowed
            ]
            prev = None
        else:
            m = re.fullmatch(rf"({GRADE})?\s*([A-E])?(?:-({GRADE})?\s*([A-E]))?", part)
            if not m or not part or not (m[1] or (prev and m[2])):
                raise ValueError(
                    "Kelas tidak valid. Gunakan VII A, VII A dan B, VII A-E, atau VII–IX."
                )
            prev = ROMAN[m[1]] if m[1] else prev
            if m[4] and (not m[2] or (m[3] and ROMAN[m[3]] != prev) or m[2] > m[4]):
                raise ValueError("Rentang rombel tidak valid.")
            letters = (
                LETTERS[LETTERS.index(m[2]) : LETTERS.index(m[4] or m[2]) + 1]
                if m[2]
                else LETTERS
            )
            items = [f"{prev} {l}" for l in letters if m[2] or f"{prev} {l}" in allowed]
        if not items or any(k not in allowed for k in items):
            raise ValueError("Kelas tidak tersedia pada data master.")
        if set(result).intersection(items):
            raise ValueError("Kelas disebut lebih dari sekali.")
        result.extend(items)
    return result


def teacher_for(value, master):
    teachers = master.get("guru", [])
    name = re.sub(r"^(pak|bu|bapak|ibu|guru)\s+", "", value.strip(), flags=re.I)
    ident = re.fullmatch(r"(?:(nip|kode)\s*:?\s*)?(\d+)", name, re.I)
    if ident:
        key = "kode" if (ident[1] or "").lower() == "kode" else "nip"
        hits = [g for g in teachers if str(g.get(key) or "") == ident[2]]
    else:
        key = normalize_name(name)
        if not key or re.search(r"\b(?:dan|serta)\b", key):
            raise ValueError("Tuliskan satu nama guru atau kode guru.")
        pairs = [(normalize_name(g["nama"]), g) for g in teachers if g.get("nama")]
        hits = [g for label, g in pairs if key == label]
        if not hits:
            hits = [g for label, g in pairs if " " + key + " " in " " + label + " "]
        if not hits and len(key) >= 5:
            hints = process.extract(
                key, [n for n, _ in pairs], scorer=fuzz.ratio, score_cutoff=85, limit=2
            )
            if hints:
                raise ValueError(
                    "Periksa nama guru. Kandidat: "
                    + ", ".join(pairs[i][1]["nama"] for _, _, i in hints)
                    + ". Kirim ulang dengan nama lengkap."
                )
    if len(hits) != 1:
        raise ValueError(
            "Guru ambigu. Gunakan kode guru."
            if hits
            else "Guru tidak ditemukan. Periksa nama atau kode."
        )
    return hits[0]


def parse_one(text, master, previous=None, raw=None):
    raw = raw or {}
    t = text.strip(" ,.;\n")
    if re.search(r"(?:[-+]\s*|\d[.,])\d+\s*(jp|jam)\b", t, re.I):
        raise ValueError("JP harus berupa bilangan bulat positif.")
    if not master.get("kelas"):
        raise ValueError("Data kelas belum tersedia.")
    matches = list(JP.finditer(t))
    if len(matches) != 1 or matches[0].end() != len(t):
        raise ValueError("Akhiri tiap penugasan dengan satu jumlah JP, misalnya 5 JP.")
    jp = int(matches[0][1])
    t = re.sub(
        r"\s*(?:masing[- ]masing|per kelas|sebanyak|dengan alokasi|selama)\s*$",
        "",
        t[: matches[0].start()].strip(" ,"),
        flags=re.I,
    )
    t = re.sub(r"^/?input\s*penugasan\s+", "", t, flags=re.I)
    marker = re.search(rf"\b(?:kelas|kls)\b|\b{GRADE}(?=\b|[a-e]\b)", t, re.I)
    if not marker:
        raise ValueError("Sebutkan kelas, misalnya VII A.")
    classes = parse_kelas(t[marker.start() :], master)
    head = re.sub(
        r"\b(?:di|untuk)\s*$", "", t[: marker.start()].strip(), flags=re.I
    ).strip()
    subjects = master.get("mapel_jp", {})
    names = {normalize_text(k): k for k in subjects}
    aliases = {
        normalize_text(a): names[normalize_text(b)]
        for a, b in MAPEL_ALIASES.items()
        if normalize_text(b) in names
    }
    aliases.update(names)
    head = normalize_text(head)
    # Validasi kandidat NER terhadap teks dan master. Hindari pemilihan otomatis jika bertentangan.
    hint = normalize_text(raw.get("MAPEL"))
    choices = [a for a in aliases if head == a or head.endswith(" " + a)]
    if not choices:
        candidate = re.split(r"\b(?:mengajar|mengampu|mapel|ngajar)\b", head)[
            -1
        ].strip()
        near = process.extractOne(
            candidate, list(names), scorer=fuzz.ratio, score_cutoff=85
        )
        if near:
            raise ValueError(
                f"Apakah maksud Anda {names[near[0]]}? Kirim ulang nama mapel yang tepat."
            )
        raise ValueError("Mapel belum dikenali. Gunakan nama mapel sesuai master.")
    alias = max(choices, key=len)
    if hint in aliases and aliases[hint] != aliases[alias]:
        raise ValueError(
            "Mapel ambigu. Gunakan nama sesuai master dan pisahkan setiap mapel."
        )
    subject = aliases[alias]
    who = re.sub(
        r"\b(?:(?:mengajar|ngajar|mengampu|ampu)\s*)?(?:mapel|mata pelajaran)?$",
        "",
        head[: -len(alias)].strip(),
    ).strip()
    who = re.sub(r"\b(?:mengajar|ngajar|mengampu|ampu)$", "", who).strip()
    if who and re.search(r"\b(?:mengajar|ngajar|mengampu|ampu|dan|serta)\b", who):
        raise ValueError("Pisahkan setiap mapel beserta kelas dan JP.")
    teacher = teacher_for(who, master) if who else previous
    if not teacher:
        raise ValueError("Tuliskan guru di awal pesan.")
    try:
        maximum = int(subjects[subject])
    except (TypeError, ValueError):
        raise ValueError("Batas JP pada data master belum valid.") from None
    if not jp or jp > maximum:
        raise ValueError(f"Periksa batas JP {subject} pada data master.")
    return dict(
        guru_data=teacher,
        guru=teacher["nama"],
        kode=teacher["kode"],
        nip=teacher.get("nip"),
        mapel=subject,
        kelas=classes,
        total_jp=jp,
        warnings=[],
    )


def resolve_entities(raw=None, text=None, master=None):
    # Endpoint diagnostik tetap mengizinkan entitas parsial.
    raw, text, master = raw or {}, text or "", master or {}
    try:
        return parse_one(text, master, raw=raw)
    except ValueError as exc:
        notes = [str(exc)]
    try:
        teacher = teacher_for(raw.get("NIP") or raw.get("GURU") or "", master)
    except ValueError:
        teacher = {}
    try:
        classes = parse_kelas(text, master)
    except ValueError:
        classes = []
    counts = JP.findall(text)
    label = normalize_text(raw.get("MAPEL"))
    target = MAPEL_ALIASES.get(label, label)
    mp = next(
        (
            k
            for k in master.get("mapel_jp", {})
            if normalize_text(k) == normalize_text(target)
        ),
        None,
    )
    return dict(
        guru_data=teacher or None,
        guru=teacher.get("nama"),
        nip=teacher.get("nip"),
        kode=teacher.get("kode"),
        kelas=classes,
        mapel=mp,
        total_jp=int(counts[0]) if len(counts) == 1 else None,
        warnings=notes,
    )


def parse_batch(text, master, extract):
    if len(text) > 4096:
        raise ValueError("Pesan terlalu panjang. Bagi menjadi beberapa pesan.")
    clauses = []
    for line in re.split(r"[;\n]+", text):
        if not line.strip():
            continue
        start = 0
        for m in JP.finditer(line):
            piece = line[start : m.end()].strip()
            if start:
                piece = re.sub(r"^,?\s*(?:dan |serta |lalu )?", "", piece, flags=re.I)
            clauses.append(piece)
            start = m.end()
        if not start or line[start:].strip(" ."):
            raise ValueError(
                "Ada bagian tanpa JP. Gunakan satu jumlah JP di akhir setiap penugasan."
            )
    if not clauses:
        raise ValueError("Penugasan kosong.")
    rows, details, seen, last_teacher = [], [], set(), None
    for i, piece in enumerate(clauses, 1):
        raw = extract(piece)
        try:
            d = parse_one(piece, master, last_teacher, raw)
        except ValueError as exc:
            raise ValueError(f"Bagian {i}. {exc}") from exc
        last_teacher = d["guru_data"]
        details.append(d)
        for k in d["kelas"]:
            key = (k, d["mapel"])
            if key in seen:
                raise ValueError(f"Penugasan ganda untuk {k} {d['mapel']}.")
            seen.add(key)
            rows.append(
                dict(
                    kode=d["kode"],
                    nip=d["nip"] or "",
                    guru=d["guru"],
                    mapel=d["mapel"],
                    kelas=k,
                    jp=d["total_jp"],
                )
            )
    result = dict(
        status="success",
        message="Periksa draf sebelum menyimpan.",
        rows=rows,
        items=details,
        jumlah_rombel=len({r["kelas"] for r in rows}),
        jumlah_penugasan=len(rows),
    )
    if len(details) == 1:
        result.update({k: d[k] for k in ("guru", "kode", "nip", "mapel", "total_jp")})
        result.update(resolved=d, raw=raw)
    return result
