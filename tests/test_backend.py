"""Uji backend: jalankan dari root proyek dengan `python -m pytest tests -q`."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient
from app.main import app
from app import absensi as A

client = TestClient(app)

MASTER = {
    "guru": [{"nip": "197308281999032006", "nama": "Iin Casinah", "kode": 2},
             {"nip": "196801201992011002", "nama": "Cece Cahyat", "kode": 3}],
    "mapel_jp": {"Matematika": 5, "IPA": 5, "IPS": 4},
    "kelas": ["VII A", "VII B"],
    "penugasan": [{"kode": 2, "mapel": "IPA", "kelas": "VII A", "jp": 5},
                  {"kode": 3, "mapel": "Matematika", "kelas": "VII A", "jp": 5}],
    "slots": {"Senin": [{"jam_ke": i + 1, "waktu": w} for i, w in enumerate(
        ["07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40", "10.40-11.20"])],
              "Selasa": [{"jam_ke": i + 1, "waktu": w} for i, w in enumerate(
        ["07.00-07.40", "07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40"])],
              "Rabu": [{"jam_ke": i + 1, "waktu": w} for i, w in enumerate(
        ["07.00-07.40", "07.40-08.20", "08.20-09.00", "09.00-09.40", "10.00-10.40"])]},
}
EXIST = [{"hari": "Senin", "waktu": "07.40-08.20", "kelas": "VII A", "mapel": "IPA", "jam_ke": 1, "kode": 2},
         {"hari": "Senin", "waktu": "08.20-09.00", "kelas": "VII A", "mapel": "IPA", "jam_ke": 2, "kode": 2}]


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_parse_status_gambaran():
    r = A.parse_status("Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir", buang=["VII A"])
    assert r == {"izin": ["andi", "rina"], "sakit": ["budi"], "alfa": ["deni"]}


def test_parse_status_variants():
    assert A.parse_status("absen 7A sion dan riku izin, yushi sakit")["izin"] == ["sion", "riku"]
    assert A.parse_status("Andi izin dan Rina sakit") == {"izin": ["andi"], "sakit": ["rina"], "alfa": []}
    assert A.parse_status("izin Andi, Rina; sakit Budi") == {"izin": ["andi", "rina"], "sakit": ["budi"], "alfa": []}
    assert A.parse_status("semua hadir") == {"izin": [], "sakit": [], "alfa": []}
    assert A.parse_status("Dewi tanpa keterangan")["alfa"] == ["dewi"]


def test_pilih_slot_menggabungkan_jp():
    assert A.pilih_slot(EXIST, 2, "VII A", "Senin", 8 * 60 + 30) == ("07.40", "09.00", "IPA")
    assert A.pilih_slot(EXIST, 2, "VII A", "Senin", 9 * 60 + 30) == (None, None, None)


def test_auto_absensi_dengan_kode_terautentikasi():
    r = client.post("/auto-absensi", json={
        "text": "Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir",
        "kode": 2, "master": MASTER, "existing": EXIST, "now": "Senin 08.30"}).json()
    d = r["data"]
    assert d["kode"] == 2 and d["kelas"] == "7A" and d["mapel"] == "IPA"
    assert (d["jamMulai"], d["jamSelesai"]) == ("07.40", "09.00")
    assert d["izin"] == ["andi", "rina"] and d["sakit"] == ["budi"] and d["alfa"] == ["deni"]


def test_auto_absensi_jam_manual_dan_tanpa_jadwal():
    r = client.post("/auto-absensi", json={
        "text": "absen 7A matematika 07.15-08.35, rina izin", "kode": 3,
        "master": MASTER, "existing": EXIST, "now": "Rabu 12.00"}).json()["data"]
    assert (r["jamMulai"], r["jamSelesai"], r["mapel"]) == ("07.15", "08.35", "Matematika")
    assert r["izin"] == ["rina"]


def test_input_penugasan():
    r = client.post("/input-penugasan", json={
        "text": "Bu Iin Casinah mengajar IPA kelas VII A dan VII B, masing-masing 5 JP", "master": MASTER}).json()
    assert r["status"] == "success" and len(r["rows"]) == 2 and r["rows"][0]["kode"] == 2


def test_input_penugasan_ambigu_jp():
    r = client.post("/input-penugasan", json={
        "text": "Bu Iin Casinah mengajar IPA kelas VII A dan VII B 5 JP", "master": MASTER}).json()
    assert r["status"] == "needs_clarification"


def test_auto_plot_tanpa_bentrok():
    r = client.post("/auto-plot", json={"master": MASTER, "seed": 1}).json()
    assert r["status"] == "success"
    rows = r["data"]
    assert len(rows) == 10
    seen = set()
    for x in rows:
        for who in (("kelas", x["kelas"]), ("kode", x["kode"])):
            k = (x["hari"], x["waktu"]) + who
            assert k not in seen
            seen.add(k)


def test_api_key_dilindungi(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "BACKEND_API_KEY", "rahasia")
    assert client.post("/auto-plot", json={"master": MASTER}).status_code == 401
    assert client.post("/auto-plot", json={"master": MASTER}, headers={"X-API-Key": "rahasia"}).status_code == 200
    assert client.get("/health").status_code == 200
