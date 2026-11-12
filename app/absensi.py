"""Pengolahan teks absensi: ekstraksi nama siswa per status dan pemilihan slot jadwal aktif.

Pencocokan nama ke daftar siswa (NISN) dilakukan di Code.gs karena daftar siswa berada
di Google Sheets. Modul ini hanya mengekstrak NAMA per status dari kalimat guru, mis.:
    "Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir"
"""
import re

# Kata kunci status -> status baku. 'hadir' hanya dipakai sebagai pemutus (tidak dikembalikan).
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
    """'VII A' -> '7A' (format kolom Kelas pada sheet Siswa)."""
    if not kelas_resmi:
        return None
    parts = str(kelas_resmi).split()
    if len(parts) != 2:
        return None
    roman = {"VII": "7", "VIII": "8", "IX": "9"}
    return roman.get(parts[0].upper(), "") + parts[1].upper()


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
    """Mengembalikan {'izin': [...], 'sakit': [...], 'alfa': [...]} berisi NAMA (huruf kecil).

    Pola yang didukung:
      - nama lalu status      : "Andi dan Rina izin, Budi sakit"
      - status lalu nama      : "izin Andi, Rina; sakit Budi"
      - campuran satu kalimat : "Andi izin dan Rina sakit"
      - pemutus               : "lainnya hadir" tidak menghasilkan nama
    """
    out = {"izin": [], "sakit": [], "alfa": []}
    t = _normalise(text, buang)
    pending = None  # status yang menunggu nama (pola "izin Andi, Rina")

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
                if chunks:                 # nama sebelum kata status: "Andi izin"
                    add(status, chunks)
                    chunks = []
                    pending = None
                else:                      # kata status di depan: "izin Andi"
                    pending = status if status != "hadir" else None
            elif tok in SEPARATOR:
                flush()
            else:
                words.append(tok)
        flush()
        if chunks and pending:             # nama setelah kata status / lanjutan daftar: "izin Andi, Rina"
            add(pending, chunks)
    return out


def _minutes(value):
    m = re.fullmatch(r"\s*(\d{1,2})[.:](\d{2})\s*", str(value))
    if not m:
        raise ValueError(value)
    return int(m.group(1)) * 60 + int(m.group(2))


def _fmt(minutes):
    return f"{minutes // 60:02d}.{minutes % 60:02d}"


def pilih_slot(jadwal, kode, kelas, hari, menit_sekarang):
    """Hanya mengembalikan slot yang sedang berlangsung; tidak fallback ke slot masa lalu/depan.

    Mengembalikan (jam_mulai, jam_selesai, mapel) untuk satu sesi berurutan (JP yang
    bersambung dengan mapel yang sama digabung), atau (None, None, None).
    """
    rows = []
    for j in jadwal or []:
        try:
            if (int(j.get("kode")) == int(kode)
                    and str(j.get("kelas")).upper() == str(kelas).upper()
                    and j.get("hari") == hari):
                start, end = map(_minutes, re.split(r"\s*-\s*", j["waktu"]))
                rows.append((int(j.get("jam_ke") or 0), start, end, j.get("mapel")))
        except (TypeError, ValueError, KeyError):
            continue
    rows.sort(key=lambda x: x[1])
    active = next((i for i, r in enumerate(rows) if r[1] <= menit_sekarang < r[2]), None)
    if active is None:
        return None, None, None
    first = last = active
    # Perluas ke belakang dan ke depan selama JP bersambung dan mapel sama.
    while first > 0:
        a, b = rows[first - 1], rows[first]
        if a[2] == b[1] and (not a[0] or not b[0] or b[0] == a[0] + 1) and a[3] == b[3]:
            first -= 1
        else:
            break
    while last + 1 < len(rows):
        a, b = rows[last], rows[last + 1]
        if a[2] == b[1] and (not a[0] or not b[0] or b[0] == a[0] + 1) and a[3] == b[3]:
            last += 1
        else:
            break
    return _fmt(rows[first][1]), _fmt(rows[last][2]), rows[first][3]
