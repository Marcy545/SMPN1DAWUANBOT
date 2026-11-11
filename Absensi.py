# absensi.py
"""
Fungsi murni (tanpa FastAPI) untuk fitur auto-absensi, agar mudah diuji:
  - parse_status : "sion dan riku izin, yushi sakit" -> {izin:[sion,riku], sakit:[yushi], alfa:[]}
  - pilih_slot   : tentukan jam mulai/selesai dari jadwal guru hari ini
  - to_format_siswa : "VII A" -> "7A" (format kolom Kelas di sheet Siswa)
"""
import re

ANGKA = {"VII": "7", "VIII": "8", "IX": "9"}

STATUS_KATA = {"izin": ["izin"], "sakit": ["sakit"], "alfa": ["alfa", "alpha", "alpa"]}
STOP = {"absen", "absensi", "kelas", "kls", "siswa", "pak", "bu", "bapak", "ibu", "dan", "serta", "yang",
        "tidak", "masuk", "hari", "ini", "guru", "mapel", "pelajaran", "mata", "dengan", "untuk", "ada",
        "nihil", "kosong", "lainnya", "hadir", "jam"}
RE_JAM_MANUAL = re.compile(r"(\d{1,2}[:.]\d{2})\s*(?:-|s/d|sampai)\s*(\d{1,2}[:.]\d{2})")


def to_format_siswa(kelas_resmi):
    """'VII A' -> '7A'. Sesuaikan jika kolom Kelas di sheet Siswa memakai format lain."""
    if not kelas_resmi:
        return None
    t, r = kelas_resmi.split()
    return f"{ANGKA[t]}{r}"


def parse_status(text, buang=()):
    """Ambil nama siswa per status. `buang` = potongan teks yang bukan nama siswa
    (nama guru, kelas, mapel hasil NLP) agar tidak ikut terbaca sebagai nama.
    Pisahkan nama dengan koma atau 'dan'. Mendukung 'riku izin' maupun 'izin riku'."""
    t = text.lower()
    for b in buang:
        if b:
            t = re.sub(rf"(?<!\w){re.escape(str(b).lower())}(?!\w)", " ", t)
    t = RE_JAM_MANUAL.sub(" ", t)

    out = {"izin": [], "sakit": [], "alfa": []}
    for seg in re.split(r"[,;\n]", t):
        for status, kws in STATUS_KATA.items():
            pola = r"\b(?:%s)\b" % "|".join(kws)
            if re.search(pola, seg):
                rest = re.sub(pola, " ", seg)
                for chunk in re.split(r"\bdan\b|\bserta\b|&|\+", rest):
                    kata = [w for w in re.findall(r"[a-z']+", chunk) if w not in STOP]
                    nama = " ".join(kata).strip()
                    if len(nama) > 1 and nama not in out[status]:
                        out[status].append(nama)
                break
    return out


def _menit(hhmm):
    h, m = re.split(r"[.:]", hhmm)
    return int(h) * 60 + int(m)


def pilih_slot(jadwal, kode, kelas, hari, menit_sekarang):
    """
    jadwal: baris jadwal [{kode, kelas, hari, waktu 'HH.MM-HH.MM', jam_ke, mapel}]
    Pilih satu 'rangkaian jam berurutan' milik guru di kelas itu hari ini:
    yang sedang berlangsung, atau yang terakhir mulai sebelum sekarang, atau yang pertama.
    Return (jam_mulai, jam_selesai, mapel) atau (None, None, None).
    """
    rows = [j for j in jadwal
            if str(j.get("kode")) == str(kode) and j.get("kelas") == kelas and j.get("hari") == hari]
    if not rows:
        return None, None, None
    rows.sort(key=lambda j: _menit(j["waktu"].split("-")[0]))

    runs, cur = [], [rows[0]]
    for a, b in zip(rows, rows[1:]):
        try:
            berurutan = int(b["jam_ke"]) == int(a["jam_ke"]) + 1
        except (KeyError, TypeError, ValueError):
            berurutan = True
        if berurutan:
            cur.append(b)
        else:
            runs.append(cur)
            cur = [b]
    runs.append(cur)

    def batas(run):
        return _menit(run[0]["waktu"].split("-")[0]), _menit(run[-1]["waktu"].split("-")[1])

    pilihan = None
    for run in runs:
        s, e = batas(run)
        if s <= menit_sekarang <= e:
            pilihan = run
            break
    if pilihan is None:
        sebelum = [r for r in runs if batas(r)[0] <= menit_sekarang]
        pilihan = sebelum[-1] if sebelum else runs[0]
    return (pilihan[0]["waktu"].split("-")[0], pilihan[-1]["waktu"].split("-")[1], pilihan[0].get("mapel"))