from rapidfuzz import process, fuzz
import config as C

class MapelPredictor:
    def predict(self, text):
        match = process.extractOne(text, list(C.MAPEL_JP.keys()), scorer=fuzz.WRatio)
        if match and match[1] > 70:
            return {"label": match[0], "method": "ml", "conf": match[1] / 100.0}
        return {"label": None, "method": "ml", "conf": 0.0}

class EntityNormalizer:
    def __init__(self):
        self.mapel = MapelPredictor()

    @classmethod
    def load_or_train(cls):
        return cls()

def resolve_entities(raw, norm):
    resolved = {"kode": None, "mapel": None, "kelas": [], "total_jp": None, "warnings": []}
    nip = raw.get("NIP")
    guru = raw.get("GURU")
    if nip and nip in C.GURU_AKTIF:
        resolved["kode"] = nip
    elif guru:
        match_guru = process.extractOne(guru, [g["nama"] for g in C.GURU.values()], scorer=fuzz.partial_ratio)
        if match_guru and match_guru[1] > 65:
            for k, v in C.GURU.items():
                if v["nama"] == match_guru[0]:
                    resolved["kode"] = k
                    break

    if raw.get("MAPEL"):
        pred = norm.mapel.predict(raw["MAPEL"])
        if pred["label"]:
            resolved["mapel"] = pred["label"]

    if raw.get("KELAS"):
        k_raw = raw["KELAS"].upper().replace("KELAS", "").strip()
        
        # Deteksi panggilan angkatan secara umum (Hanya "7", "8", atau "9")
        if k_raw in ["7", "VII"]:
            resolved["kelas"] = [k for k in C.KELAS if k.startswith("VII ")]
        elif k_raw in ["8", "VIII"]:
            resolved["kelas"] = [k for k in C.KELAS if k.startswith("VIII ")]
        elif k_raw in ["9", "IX"]:
            resolved["kelas"] = [k for k in C.KELAS if k.startswith("IX ")]
        elif k_raw in ["SEMUA", "SELURUH"]:
            resolved["kelas"] = C.KELAS.copy()
        else:
            # Logika untuk kelas spesifik (misal: "7A" atau "IX C")
            for num, rom in {"7": "VII", "8": "VIII", "9": "IX"}.items():
                if k_raw.startswith(num): k_raw = k_raw.replace(num, rom, 1)
            
            match_kelas = process.extractOne(k_raw, C.KELAS, scorer=fuzz.WRatio)
            if match_kelas and match_kelas[1] > 70:
                resolved["kelas"] = [match_kelas[0]]
   
    if raw.get("JUMLAH_JAM") and raw["JUMLAH_JAM"].isdigit():
        resolved["total_jp"] = int(raw["JUMLAH_JAM"])

    return resolved