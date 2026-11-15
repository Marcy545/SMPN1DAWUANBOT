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
# 2. PEMBAGIAN JUMLAH JP
# =========================================================
def chunks_strict(jp):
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
# 3. NORMALISASI SLOT & KANDIDAT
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


def overlaps(start_a, end_a, start_b, end_b):
    return start_a < end_b and start_b < end_a


def candidates_for(day, slots, size):
    out = []
    for i in range(len(slots) - size + 1):
        block = slots[i:i + size]
        if all(
            block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1
            and block[j + 1]["start"] == block[j]["end"]
            for j in range(size - 1)
        ):
            out.append(block)
    return out


# =========================================================
# 4. ALGORITMA INTI (PRIORITAS GURU TERPADAT)
# =========================================================
def _core_plot(assignments, slots, candidate_pool, seed, attempts, strict_mode, allow_same_day):
    # Hitung total beban JP per guru & per kelas untuk prioritas penempatan
    teacher_load = defaultdict(int)
    class_load = defaultdict(int)
    for a in assignments:
        jp = int(a["jp"])
        teacher_load[int(a["kode"])] += jp
        class_load[a["kelas"].strip().lower()] += jp

    blocks = []
    for a in assignments:
        sizes = chunks_strict(int(a["jp"])) if strict_mode else chunks_flexible(int(a["jp"]))
        for size in sizes:
            blocks.append({
                **a,
                "size": size,
                "t_load": teacher_load[int(a["kode"])],
                "c_load": class_load[a["kelas"].strip().lower()]
            })

    rng = random.Random(seed)
    best_message = "Tidak ditemukan kombinasi slot yang memenuhi seluruh penugasan."
    max_placed_count = -1

    for _ in range(max(1, attempts)):
        # Urutkan: Guru paling sibuk & kelas paling padat dijadwalkan LEBIH DULU,
        # lalu blok besar (3 JP), dengan sedikit acakan sebagai pemecah seri.
        order = sorted(
            blocks,
            key=lambda x: (x["t_load"], x["c_load"], x["size"], rng.random()),
            reverse=True
        )

        teacher_occupied = defaultdict(list)
        class_occupied = defaultdict(list)
        class_subject_days = set()

        placed = []
        failed = False

        for block in order:
            size = block["size"]
            kode = int(block["kode"])
            kelas = block["kelas"].strip().lower()
            mapel = block["mapel"].strip().lower()

            options = []
            for day in slots.keys():
                if not allow_same_day and (day, kelas, mapel) in class_subject_days:
                    continue
                for group in candidate_pool.get((day, size), []):
                    options.append((day, group))

            rng.shuffle(options)

            found = False
            for day, group in options:
                conflict = False
                for slot in group:
                    start, end = slot["start"], slot["end"]

                    for ex_start, ex_end in teacher_occupied[(day, kode)]:
                        if overlaps(start, end, ex_start, ex_end):
                            conflict = True
                            break
                    if conflict:
                        break

                    for ex_start, ex_end in class_occupied[(day, kelas)]:
                        if overlaps(start, end, ex_start, ex_end):
                            conflict = True
                            break
                    if conflict:
                        break

                if not conflict:
                    rows = []
                    for slot in group:
                        rows.append({
                            "hari": day,
                            "waktu": slot["waktu"],
                            "kelas": block["kelas"],
                            "nip": block.get("nip", ""),
                            "kode": kode,
                            "guru": block.get("guru", ""),
                            "mapel": block["mapel"],
                            "jam_ke": slot["jam_ke"],
                            "jumlah_jam": block["jp"],
                            "start": slot["start"],
                            "end": slot["end"]
                        })
                        teacher_occupied[(day, kode)].append((slot["start"], slot["end"]))
                        class_occupied[(day, kelas)].append((slot["start"], slot["end"]))

                    class_subject_days.add((day, kelas, mapel))
                    placed.extend(rows)
                    found = True
                    break

            if not found:
                failed = True
                if len(placed) >= max_placed_count:
                    max_placed_count = len(placed)
                    sisa_guru = sum(len(v) for (d, k), v in teacher_occupied.items() if k == kode)
                    sisa_kelas = sum(len(v) for (d, c), v in class_occupied.items() if c == kelas)
                    best_message = (
                        f"Tidak ditemukan slot untuk guru {block.get('guru')} "
                        f"({block['mapel']}, kelas {block['kelas']}, blok {size} JP). "
                        f"[Terisi: guru {sisa_guru}/{block['t_load']} JP, kelas {sisa_kelas}/{block['c_load']} JP]."
                    )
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
                per_teacher[str(r["kode"])] = per_teacher.get(str(r["kode"]), 0) + 1
                per_class[r["kelas"]] = per_class.get(r["kelas"], 0) + 1

            return {
                "status": "success",
                "rows": placed,
                "summary": {
                    "total_jp": len(placed),
                    "total_penugasan": len(assignments),
                    "total_guru": len({a["kode"] for a in assignments}),
                    "total_kelas": len({a["kelas"] for a in assignments}),
                    "per_hari": per_day,
                    "per_guru": per_teacher,
                    "per_kelas": per_class
                }
            }

    return {"status": "failed", "message": best_message, "rows": []}


# =========================================================
# 5. EXECUTOR UTAMA (PRE-CHECK + 3-TIER FALLBACK)
# =========================================================
def plot_all(assignments, slots_by_day, seed=None, attempts=1000):
    slots = normalise_slots(slots_by_day)
    if not slots or not assignments:
        return {"status": "failed", "message": "Master slot atau penugasan kosong.", "rows": []}

    # PRE-CHECK: Pastikan total JP guru & kelas tidak melebihi total slot seminggu
    total_weekly_slots = sum(len(v) for v in slots.values())
    teacher_totals = defaultdict(int)
    teacher_names = {}
    class_totals = defaultdict(int)

    for a in assignments:
        jp = int(a["jp"])
        kode = int(a["kode"])
        teacher_totals[kode] += jp
        teacher_names[kode] = a.get("guru", f"Kode {kode}")
        class_totals[a["kelas"].strip()] += jp

    for kode, total in teacher_totals.items():
        if total > total_weekly_slots:
            return {
                "status": "failed",
                "message": f"Beban guru {teacher_names[kode]} ({total} JP) melebihi total slot seminggu ({total_weekly_slots} JP). Periksa sheet Penugasan.",
                "rows": []
            }

    for kelas, total in class_totals.items():
        if total > total_weekly_slots:
            return {
                "status": "failed",
                "message": f"Total pelajaran kelas {kelas} ({total} JP) melebihi total slot seminggu ({total_weekly_slots} JP). Periksa sheet Penugasan.",
                "rows": []
            }

    candidate_pool = {}
    for day, day_slots in slots.items():
        for size in range(1, 7):
            candidate_pool[(day, size)] = candidates_for(day, day_slots, size)

    per_tier_attempts = max(150, attempts // 3)

    # TAHAP 1: Aturan ketat (3 JP utuh + beda hari)
    res1 = _core_plot(assignments, slots, candidate_pool, seed, per_tier_attempts, strict_mode=True, allow_same_day=False)
    if res1["status"] == "success":
        res1["warnings"] = []
        return res1

    # TAHAP 2: Pecah blok 3 JP -> 2+1 JP, tetap beda hari
    res2 = _core_plot(assignments, slots, candidate_pool, seed, per_tier_attempts, strict_mode=False, allow_same_day=False)
    if res2["status"] == "success":
        res2["warnings"] = ["Beberapa blok 3 JP dipecah menjadi 2 JP + 1 JP di hari berbeda agar muat ke slot sekolah."]
        return res2

    # TAHAP 3: Pecah blok 3 JP -> 2+1 JP, izinkan di hari yang sama jika kelas sangat penuh
    res3 = _core_plot(assignments, slots, candidate_pool, seed, per_tier_attempts, strict_mode=False, allow_same_day=True)
    if res3["status"] == "success":
        res3["warnings"] = ["Jadwal sangat padat: beberapa blok dipecah (2+1 JP) dan ditempatkan pada hari yang sama."]
        return res3

    # Kembalikan error paling akurat dari Tahap 3 (bukan Tahap 1)
    return {
        "status": "failed",
        "message": res3["message"],
        "rows": [],
        "warnings": ["Gagal di seluruh tahap optimasi. Cek kecocokan slot guru dan kelas di sheet Penugasan."]
    }