import random
import re
from collections import defaultdict

# =========================================================
# 1. KONVERSI WAKTU
# =========================================================
def to_minutes(value):
    m = re.fullmatch(r"\s*(\d{1,2})[.:](\d{2})\s*", str(value))
    if not m:
        raise ValueError(f"Format waktu tidak valid: {value}")
    return int(m.group(1)) * 60 + int(m.group(2))

def parse_interval(value):
    p = re.split(r"\s*[-–]\s*", str(value).strip())
    if len(p) != 2:
        raise ValueError(f"Format slot tidak valid: {value}")
    a, b = map(to_minutes, p)
    if b <= a:
        raise ValueError(f"Waktu selesai harus setelah mulai: {value}")
    return a, b


# =========================================================
# 2. PEMBAGIAN JUMLAH JP (STRICT & FLEXIBLE)
# =========================================================
def chunks_strict(jp):
    """
    Aturan KETAT: Mempertahankan blok 3 JP jika memungkinkan.
    """
    if jp <= 0: return []
    if jp == 1: return [1]
    if jp == 2: return [2]
    if jp == 3: return [3]
    if jp == 4: return [2, 2]
    if jp == 5: return [3, 2]
    if jp == 6: return [3, 3]
    result = []
    while jp > 6:
        result.append(3)
        jp -= 3
    return result + chunks_strict(jp)

def chunks_flexible(jp):
    """
    Aturan LONGGAR: Maksimal 2 JP (Dipakai sebagai cadangan penyelamat/fallback 
    jika sistem terjebak di sisa jam hari seperti Jam 7-8).
    """
    if jp <= 0: return []
    result = []
    while jp > 0:
        if jp >= 2:
            result.append(2)
            jp -= 2
        else:
            result.append(1)
            jp -= 1
    return result


# =========================================================
# 3. NORMALISASI SLOT JADWAL
# =========================================================
def normalise_slots(slots_by_day):
    result = {}
    for day, values in slots_by_day.items():
        day_rows = []
        for idx, item in enumerate(values, start=1):
            if isinstance(item, dict):
                waktu_str = item["waktu"]
                jam_ke = int(item.get("jam_ke") or idx)
            else:
                waktu_str = str(item)
                jam_ke = idx
            
            start, end = parse_interval(waktu_str)
            day_rows.append({
                "jam_ke": jam_ke, 
                "waktu": waktu_str,
                "start": start, 
                "end": end
            })
        day_rows.sort(key=lambda x: x["jam_ke"])
        result[day] = day_rows
    return result


# =========================================================
# 4. CEK BENTROK & PENCARIAN KANDIDAT
# =========================================================
def overlaps(start_a, end_a, start_b, end_b):
    return start_a < end_b and start_b < end_a

def candidates_for(day, slots, size):
    out = []
    for i in range(len(slots) - size + 1):
        block = slots[i:i + size]
        # Syarat Utama: Jam_ke berurutan secara logis. 
        # Boleh terpotong jam istirahat sekolah tanpa menyebabkan error.
        if all(block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1 for j in range(size - 1)):
            out.append(block)
    return out


# =========================================================
# 5. ALGORITMA PENJADWALAN INTI
# =========================================================
def _core_plot(assignments, slots, candidate_pool, seed, attempts, strict_mode):
    blocks = []
    for a in assignments:
        sizes = chunks_strict(int(a["jp"])) if strict_mode else chunks_flexible(int(a["jp"]))
        for size in sizes:
            blocks.append({**a, "size": size})
            
    rng = random.Random(seed)
    best_message = "Tidak ditemukan kombinasi slot yang memenuhi seluruh penugasan."
    
    for attempt in range(max(1, attempts)):
        order = blocks[:]
        rng.shuffle(order)
        order.sort(key=lambda x: x["size"], reverse=True)
        
        teacher_occupied = defaultdict(list)
        class_occupied = defaultdict(list)
        class_subject_days = set() # Anti-numpuk: 1 mapel tidak boleh diajarkan 2x di hari yang sama
        
        placed = []
        failed = False
        
        for block in order:
            size = block["size"]
            kode = int(block["kode"])
            kelas = block["kelas"].strip().lower()
            mapel = block["mapel"].strip().lower()
            
            options = []
            for day in slots.keys():
                if (day, kelas, mapel) in class_subject_days:
                    continue 
                for group in candidate_pool.get((day, size), []):
                    options.append((day, group))
            
            rng.shuffle(options)
            
            found = False
            for day, group in options:
                conflict = False
                for slot in group:
                    start, end = slot["start"], slot["end"]
                    
                    # Cek Bentrok Guru
                    for ex_start, ex_end in teacher_occupied[(day, kode)]:
                        if overlaps(start, end, ex_start, ex_end):
                            conflict = True; break
                    if conflict: break
                    
                    # Cek Bentrok Kelas
                    for ex_start, ex_end in class_occupied[(day, kelas)]:
                        if overlaps(start, end, ex_start, ex_end):
                            conflict = True; break
                    if conflict: break
                    
                if not conflict:
                    rows = []
                    for slot in group:
                        rows.append({
                            "hari": day, "waktu": slot["waktu"], "kelas": block["kelas"],
                            "nip": block.get("nip", ""), "kode": kode,
                            "guru": block.get("guru", ""), "mapel": block["mapel"],
                            "jam_ke": slot["jam_ke"], "jumlah_jam": block["jp"],
                            "start": slot["start"], "end": slot["end"]
                        })
                        teacher_occupied[(day, kode)].append((slot["start"], slot["end"]))
                        class_occupied[(day, kelas)].append((slot["start"], slot["end"]))
                    
                    class_subject_days.add((day, kelas, mapel))
                    placed.extend(rows)
                    found = True
                    break
            
            if not found:
                failed = True
                best_message = (f"Tidak ditemukan slot untuk guru {block.get('guru')} "
                                f"({block['mapel']}, kelas {block['kelas']}, blok {size} JP).")
                break
                
        if not failed:
            for r in placed:
                r.pop("start", None)
                r.pop("end", None)
                
            day_order = list(slots.keys())
            placed.sort(key=lambda r: (day_order.index(r["hari"]), r["jam_ke"], r["kelas"], r["kode"]))
            
            per_day, per_teacher, per_class = {}, {}, {}
            for r in placed:
                per_day[r["hari"]] = per_day.get(r["hari"], 0) + 1
                per_teacher.setdefault(str(r["kode"]), 0)
                per_teacher[str(r["kode"])] += 1
                per_class.setdefault(r["kelas"], 0)
                per_class[r["kelas"]] += 1
                
            return {"status": "success", "rows": placed,
                    "summary": {"total_jp": len(placed), "total_penugasan": len(assignments),
                                "total_guru": len({a['kode'] for a in assignments}),
                                "total_kelas": len({a['kelas'] for a in assignments}),
                                "per_hari": per_day, "per_guru": per_teacher, "per_kelas": per_class}}
            
    return {"status": "failed", "message": best_message, "rows": []}


# =========================================================
# 6. EXECUTOR DENGAN STRATEGI FALLBACK
# =========================================================
def plot_all(assignments, slots_by_day, seed=None, attempts=1000):
    slots = normalise_slots(slots_by_day)
    if not slots or not assignments:
        return {"status": "failed", "message": "Master data kosong.", "rows": []}
    
    # Siapkan keranjang slot hingga ukuran 6 JP
    candidate_pool = {}
    for day, day_slots in slots.items():
        for size in range(1, 7):
            candidate_pool[(day, size)] = candidates_for(day, day_slots, size)
    
    # LANGKAH 1: Coba plot dengan aturan KETAT (Wajib 3 JP dipertahankan)
    res = _core_plot(assignments, slots, candidate_pool, seed, attempts, strict_mode=True)
    if res["status"] == "success":
        return res
        
    # LANGKAH 2: Jika gagal karena Gridlock (sisa jam pendek di akhir hari), 
    # otomatis FALLBACK ke aturan LONGGAR (maksimal 2 JP).
    res_fallback = _core_plot(assignments, slots, candidate_pool, seed, attempts, strict_mode=False)
    if res_fallback["status"] == "success":
        res_fallback["warnings"] = ["Beberapa blok 3 JP otomatis dipecah menjadi 2 JP + 1 JP karena keterbatasan susunan jam kosong di sekolah."]
        return res_fallback
        
    # Jika masih gagal ekstrem, kembalikan pesan error asli
    return res