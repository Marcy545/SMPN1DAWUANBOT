import re
from . import normalizer as N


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
        if (
            str(row.get("kode", "")).strip() == k_str
            and str(row.get("kelas", "")).strip().lower() == kelas_low
        ):
            mp = str(row.get("mapel", "")).strip()
            if mp:
                return mp

    for row in penugasan or []:
        if (
            str(row.get("kode", "")).strip() == k_str
            and str(row.get("kelas", "")).strip().lower() == kelas_low
        ):
            mp = str(row.get("mapel", "")).strip()
            if mp:
                return mp

    return None


def split_attendance(text, master):
    text = re.sub(
        r"^\s*/?(?:autoabsen|absensi|absen|diabsen)\b\s*", "", text, flags=re.I
    )
    m = re.match(
        r"(?:kelas\s+|kls\s+)?((?:viii|vii|ix|[789])\s*[-.]?\s*[a-e])\b", text, re.I
    )
    if not m:
        raise ValueError("Awali dengan satu kelas, contoh VII A, Andi izin.")
    if not master.get("kelas"):
        raise ValueError("Data kelas belum tersedia.")
    kelas = N.parse_kelas(m[1], master)[0]
    rest = text[m.end() :].strip(" ,:;\n-")
    if re.search(
        r"\b(?:viii|vii|ix|[789])\s*[-.]?\s*[a-e]\b|^(?:(?:dan|sampai)\s+)?[a-e]\b",
        rest,
        re.I,
    ):
        raise ValueError("Gunakan satu kelas per pesan.")
    return kelas, rest


def parse_status(text):
    """Daftar pengecualian kehadiran. Tidak pernah menebak alasan ketidakhadiran."""
    t = text.lower().replace("’", "'").strip(" .!\n")
    out = {"izin": [], "sakit": [], "alfa": [], "semua_hadir": False}
    if re.fullmatch(r"(?:semua(?: siswa)? hadir|hadir semua|nihil|lengkap)", t):
        out["semua_hadir"] = True
        return out
    t = re.sub(r"\b(?:tidak\s+(?:masuk|hadir)\s+)?tanpa\s+keterangan\b", "alfa", t)
    t = re.sub(r"\b(?:tidak masuk|tidak hadir) karena (?=sakit\b|izin\b)", "", t)
    t = re.sub(r"\b(?:ijin|izin)\b", "izin", t)
    t = re.sub(r"\b(?:alpa|alpha)\b", "alfa", t)
    t = re.sub(r"\b(?:sedang|lagi) sakit\b", "sakit", t)
    t = re.sub(r"[,;\s]*(?:yang lain|lainnya|sisanya) hadir$", "", t).strip()
    if re.search(
        r"\b(tidak|tdk|gak|nggak|ga|bukan|kecuali|absen|hadir|belum|tanpa|jangan|nihil|semua)\b",
        t,
    ):
        raise ValueError(
            "Status belum jelas. Tuliskan nama dan izin, sakit, atau alpa. Untuk seluruh kelas, ketik semua hadir."
        )
    if re.search(r"\b(?:demam|batuk|flu|pusing|bolos)\b", t):
        raise ValueError("Konfirmasi alasan. Gunakan status izin, sakit, atau alpa.")
    status = r"\b(izin|sakit|alfa)\b"
    if not re.search(status, t):
        raise ValueError(
            "Status belum dikenali. Contoh Andi sakit, Budi izin, Deni alpa."
        )

    def add(kind, group):
        group = group.strip(" :,.\t")
        if not group or re.search(r"^(dan|serta)\b|\b(dan|serta)$", group):
            raise ValueError("Nama belum lengkap. Tuliskan nama beserta statusnya.")
        for part in re.split(
            r"\s*(?:,\s*(?:dan\s+)?|\b(?:dan|serta|sama)\b|[&+])\s*", group
        ):
            name = " ".join(part.split())
            if not re.fullmatch(r"[a-zà-ÿ][a-zà-ÿ.' -]{1,}", name):
                raise ValueError("Periksa nama siswa dan tanda pemisah antarnama.")
            for other in ("izin", "sakit", "alfa"):
                if name in out[other] and other != kind:
                    raise ValueError(f"Status ganda untuk {name}. Pilih satu status.")
            if name not in out[kind]:
                out[kind].append(name)

    for clause in re.split(r"[;\n]+", t):
        clause = clause.strip(" ,.")
        if not clause:
            continue
        matches = list(re.finditer(status, clause))
        if not matches:
            raise ValueError(
                "Ada bagian tanpa status. Ulangi nama dan status tiap baris."
            )
        prefix = matches[0].start() == 0
        for i, m in enumerate(matches):
            if prefix:
                end = matches[i + 1].start() if i + 1 < len(matches) else len(clause)
                group = clause[m.end() : end].strip(" ,")
                if i + 1 < len(matches) and not re.match(
                    r"\s*:", clause[end + len(matches[i + 1][0]) :]
                ):
                    raise ValueError(
                        "Pisahkan kelompok dengan titik koma, misalnya sakit: Andi; izin: Budi."
                    )
            else:
                start = matches[i - 1].end() if i else 0
                group = re.sub(
                    r"^\s*,?\s*(?:dan|serta)\s+", "", clause[start : m.start()]
                )
            add(m[1], group)
        if not prefix and clause[matches[-1].end() :].strip(" ,."):
            raise ValueError(
                "Ada nama atau keterangan tanpa status. Periksa kembali pesan."
            )
    return out
