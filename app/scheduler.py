import random
import re


def to_minutes(value):
    m = re.fullmatch(r"\s*(\d{1,2})[.:](\d{2})\s*", str(value))
    if not m:
        raise ValueError(f"Format waktu tidak valid: {value}")
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_interval(value):
    p = re.split(r"\s*-\s*", str(value))
    if len(p) != 2:
        raise ValueError(f"Format slot tidak valid: {value}")
    a, b = map(to_minutes, p)
    if b <= a:
        raise ValueError(f"Waktu selesai harus setelah mulai: {value}")
    return a, b


def chunks(jp):
    # Blok 2–3 JP; hindari sisa 1 JP jika dapat dibagi menjadi 2+2.
    if jp <= 0:
        return []
    if jp == 1:
        return [1]
    if jp == 2:
        return [2]
    if jp == 3:
        return [3]
    if jp == 4:
        return [2, 2]
    if jp == 5:
        return [3, 2]
    if jp == 6:
        return [3, 3]
    result = []
    while jp > 6:
        result.append(3)
        jp -= 3
    return result + chunks(jp)


def normalise_slots(slots_by_day):
    result = {}
    for day, values in slots_by_day.items():
        day_rows = []
        for idx, item in enumerate(values, start=1):
            if isinstance(item, dict):
                day_rows.append({"jam_ke": int(item.get("jam_ke") or idx), "waktu": item["waktu"]})
            else:
                day_rows.append({"jam_ke": idx, "waktu": str(item)})
        day_rows.sort(key=lambda x: x["jam_ke"])
        result[day] = day_rows
    return result


def build_blocks(assignments):
    blocks = []
    for a in assignments:
        for size in chunks(int(a["jp"])):
            blocks.append({**a, "size": size})
    return blocks


def overlaps(a, b):
    a0, a1 = parse_interval(a["waktu"])
    b0, b1 = parse_interval(b["waktu"])
    return a0 < b1 and b0 < a1


def conflicts(row, occupied):
    for old in occupied:
        if old.get("hari") != row.get("hari") or not overlaps(row, old):
            continue
        if str(old.get("kelas", "")).upper() == str(row.get("kelas", "")).upper():
            return True
        if str(old.get("kode", "")) == str(row.get("kode", "")):
            return True
    return False


def candidates_for(day, slots, size):
    out = []
    for i in range(len(slots) - size + 1):
        block = slots[i:i + size]
        # PERBAIKAN: Blok diizinkan melewati jam istirahat (waktu tidak harus tersambung tepat di menit yang sama), 
        # asalkan urutan jam_ke tetap berurutan (misal: Jam 1, lalu Jam 2, lalu Jam 3).
        if all(block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1 for j in range(size - 1)):
            out.append((day, block))
    return out


def plot_all(assignments, slots_by_day, seed=None, attempts=80):
    slots = normalise_slots(slots_by_day)
    if not slots:
        return {"status": "failed", "message": "Master slot kosong.", "rows": []}
    if not assignments:
        return {"status": "failed", "message": "Tidak ada penugasan untuk diplot.", "rows": []}
    blocks = build_blocks(assignments)
    rng = random.Random(seed)
    best_message = "Tidak ditemukan kombinasi slot yang memenuhi seluruh penugasan."
    
    for _ in range(max(1, attempts)):
        order = blocks[:]
        rng.shuffle(order)
        # Blok panjang lebih sulit ditempatkan; prioritaskan lebih dahulu.
        order.sort(key=lambda x: x["size"], reverse=True)
        occupied, placed, failed = [], [], False
        for block in order:
            options = []
            for day, day_slots in slots.items():
                options.extend(candidates_for(day, day_slots, block["size"]))
            rng.shuffle(options)
            found = False
            for day, group in options:
                rows = [{"hari": day, "waktu": slot["waktu"], "kelas": block["kelas"],
                         "nip": block.get("nip", ""), "kode": int(block["kode"]),
                         "guru": block.get("guru", ""), "mapel": block["mapel"],
                         "jam_ke": int(slot["jam_ke"]), "jumlah_jam": int(block["jp"])} for slot in group]
                
                if all(not conflicts(r, occupied + rows[:i]) for i, r in enumerate(rows)):
                    occupied.extend(rows)
                    placed.extend(rows)
                    found = True
                    break
            
            if not found:
                failed = True
                best_message = (f"Tidak ditemukan slot untuk guru {block.get('guru')} "
                                f"({block['mapel']}, kelas {block['kelas']}, blok {block['size']} JP).")
                break
                
        if not failed:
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
            
    return {"status": "failed", "message": best_message, "rows": [],
            "warnings": ["Tidak ada jadwal parsial yang dikembalikan; jadwal lama tetap dipertahankan."]}