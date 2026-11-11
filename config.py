# config.py
import gspread
from google.oauth2.service_account import Credentials

# --- KONEKSI KE GOOGLE SHEETS ---
SCOPES = ['https://www.googleapis.com/auth/spreadsheets.readonly']
creds = Credentials.from_service_account_file('credentials.json', scopes=SCOPES)
gc = gspread.authorize(creds)

# ID Spreadsheet milikmu
SPREADSHEET_ID = '1k8RosrAPbFgATxafArPfzZWm-JhR8EVpHmquj7mzEOs'
sh = gc.open_by_key(SPREADSHEET_ID)

# 1. FUNGSI TARIK DATA GURU (Real-time dari Sheet "Guru")
def get_master_guru():
    try:
        ws = sh.worksheet("Guru")
        data = ws.get_all_values()
        guru_dict = {}
        for row in data[1:]: # Skip baris ke-1 (Header)
            if len(row) >= 2:
                nip, nama = str(row[0]).strip(), row[1].strip()
                if nip:
                    guru_dict[nip] = {"nama": nama, "nip": nip}
        return guru_dict
    except Exception as e:
        print("Gagal memuat data Guru dari Spreadsheet:", e)
        return {}

# 2. FUNGSI TARIK DATA JADWAL (Mencegah Bentrok dengan Jadwal yang sudah masuk)
def get_existing_schedules():
    try:
        ws = sh.worksheet("Jadwal")
        data = ws.get_all_values()
        existing = []
        # Index Array GAS: A=ID(0), B=Timestamp(1), C=NIP(2), D=Mapel(3), E=Kelas(4), F=Hari(5), G=Waktu(6)
        for row in data[1:]:
            if len(row) >= 7:
                existing.append({
                    "nip": str(row[2]).strip(),
                    "mapel": row[3].strip(),
                    "kelas": row[4].strip(),
                    "hari": row[5].strip(),
                    "waktu": row[6].strip()
                })
        return existing
    except Exception as e:
        print("Gagal memuat data Jadwal dari Spreadsheet:", e)
        return []

# Load Data Guru Pertama Kali Server Menyala
GURU = get_master_guru()
GURU_AKTIF = list(GURU.keys())


# --- MASTER DATA KURIKULUM & WAKTU (Tetap Hardcode Sesuai Standar Sekolah) ---
KELAS = [
    "VII A", "VII B", "VII C", "VII D", "VII E",
    "VIII A", "VIII B", "VIII C", "VIII D", "VIII E",
    "IX A", "IX B", "IX C", "IX D", "IX E"
]

MAPEL_JP = {
    "IPS": 4, "Pendidikan Pancasila": 3, "Bahasa Sunda": 2, 
    "Matematika": 5, "IPA": 5, "Seni Musik": 3, "PAI": 3, 
    "Bahasa Inggris": 4, "Bahasa Indonesia": 6, "PJOK": 3, "TIK": 2
}

SLOTS = {
    "Senin": ["07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40", "10.40-11.20", "11.20-12.00", "12.30-13.10", "13.10-13.50"],
    "Selasa": ["07.00-07.40", "07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40", "10.40-11.20", "11.20-12.00", "12.30-13.10", "13.10-13.50"],
    "Rabu": ["07.00-07.40", "07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40", "10.40-11.20", "11.20-12.00", "12.30-13.10", "13.10-13.50"],
    "Kamis": ["07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40", "10.40-11.20", "11.20-12.00", "12.30-13.10", "13.10-13.50"],
    "Jum'at": ["07.30-08.10", "08.10-08.50", "08.50-09.30", "09.50-10.30", "10.30-11.10", "11.10-11.50"]
}

def default_schedule_rows():
    schedules = []
    for kls in KELAS:
        schedules.extend([
            {"hari": "Senin", "waktu": "07.00-07.40", "nip": "SYS", "mapel": "UPACARA BENDERA", "kelas": kls},
            {"hari": "Senin", "waktu": "09.40-10.00", "nip": "SYS", "mapel": "ISTIRAHAT", "kelas": kls},
            {"hari": "Senin", "waktu": "12.00-12.30", "nip": "SYS", "mapel": "ISTIRAHAT / DZUHUR", "kelas": kls}
        ])
        for hari, act in [("Selasa", "SENAM CERIA"), ("Rabu", "LITERASI")]:
            schedules.extend([
                {"hari": hari, "waktu": "06.30-07.00", "nip": "SYS", "mapel": act, "kelas": kls},
                {"hari": hari, "waktu": "09.40-10.00", "nip": "SYS", "mapel": "ISTIRAHAT", "kelas": kls},
                {"hari": hari, "waktu": "12.00-12.30", "nip": "SYS", "mapel": "ISTIRAHAT / DZUHUR", "kelas": kls}
            ])
        schedules.extend([
            {"hari": "Kamis", "waktu": "06.30-07.00", "nip": "SYS", "mapel": "SHOLAT DHUHA", "kelas": kls},
            {"hari": "Kamis", "waktu": "07.00-07.40", "nip": "SYS", "mapel": "KULIAH DHUHA", "kelas": kls},
            {"hari": "Kamis", "waktu": "09.40-10.00", "nip": "SYS", "mapel": "ISTIRAHAT", "kelas": kls},
            {"hari": "Kamis", "waktu": "12.00-12.30", "nip": "SYS", "mapel": "ISTIRAHAT / DZUHUR", "kelas": kls}
        ])
        schedules.extend([
            {"hari": "Jum'at", "waktu": "06.30-07.30", "nip": "SYS", "mapel": "GEBER", "kelas": kls},
            {"hari": "Jum'at", "waktu": "09.30-09.50", "nip": "SYS", "mapel": "ISTIRAHAT", "kelas": kls},
            {"hari": "Jum'at", "waktu": "11.50-12.30", "nip": "SYS", "mapel": "SHOLAT JUM'AT", "kelas": kls}
        ])
    return schedules

def penugasan_guru(kode, req_mapel=None):
    """
    Jika mapel valid, izinkan Guru tersebut mengajar.
    Membuat sistem sangat fleksibel tanpa perlu memelihara tabel Penugasan terpisah.
    """
    if req_mapel and req_mapel in MAPEL_JP:
        return [{"mapel": req_mapel, "kelas": KELAS, "jp_per_kelas": [MAPEL_JP[req_mapel]] * len(KELAS)}]
    return []