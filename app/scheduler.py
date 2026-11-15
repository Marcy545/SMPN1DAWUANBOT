import random
import re
import time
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
# 2. PEMBAGIAN PERTEMUAN (MEETING) PER PENUGASAN
# =========================================================
def split_meetings(jp):
    """
    Membagi total JP penugasan menjadi daftar pertemuan (1 pertemuan = 1 hari):
    - 3 JP -> [3]       (1 hari)
    - 4 JP -> [2, 2]    (2 hari berbeda)
    - 5 JP -> [3, 2]    (2 hari berbeda)
    - 6 JP -> [3, 3]    (2 hari berbeda)
    """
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
    return result + split_meetings(jp)


# =========================================================
# 3. NORMALISASI SLOT & BITMASK ENGINE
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


def _popcount(x):
    return bin(x).count("1")


def _build_bitmask_structures(slots, allow_split_3_same_day):
    day_names = list(slots.keys())
    flat_slots = []
    day_masks = []
    day_slot_indices = []

    idx = 0
    for d_idx, day in enumerate(day_names):
        d_mask = 0
        indices = []
        for s in slots[day]:
            flat_slots.append({**s, "day": day, "day_idx": d_idx, "g_idx": idx})
            d_mask |= (1 << idx)
            indices.append(idx)
            idx += 1
        day_masks.append(d_mask)
        day_slot_indices.append(indices)

    total_slots = len(flat_slots)

    slot_conflict_mask = [0] * total_slots
    for i in range(total_slots):
        cm = 0
        for j in range(total_slots):
            if flat_slots[i]["day_idx"] == flat_slots[j]["day_idx"]:
                if overlaps(flat_slots[i]["start"], flat_slots[i]["end"],
                            flat_slots[j]["start"], flat_slots[j]["end"]):
                    cm |= (1 << j)
        slot_conflict_mask[i] = cm

    # Setiap item kandidat: (d_idx, occ_mask, conf_mask, g_idxs, split_penalty)
    candidate_pool = defaultdict(list)

    for d_idx, day in enumerate(day_names):
        d_slots = slots[day]
        d_indices = day_slot_indices[d_idx]

        # 1. Blok berurutan jam_ke (boleh melewati jam istirahat) untuk ukuran 1..6 JP
        contiguous_by_size = defaultdict(list)
        for size in range(1, 7):
            for i in range(len(d_slots) - size + 1):
                block = d_slots[i:i + size]
                if all(block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1 for j in range(size - 1)):
                    g_idxs = tuple(d_indices[i:i + size])
                    occ_mask = 0
                    conf_mask = 0
                    for gi in g_idxs:
                        occ_mask |= (1 << gi)
                        conf_mask |= slot_conflict_mask[gi]
                    entry = (d_idx, occ_mask, conf_mask, g_idxs, 0)
                    candidate_pool[size].append(entry)
                    contiguous_by_size[size].append(entry)

        # 2. Tahap 2: Pertemuan 3 JP boleh dipecah (2 JP + 1 JP) DI HARI YANG SAMA
        if allow_split_3_same_day:
            for _, occ2, conf2, g2, _ in contiguous_by_size[2]:
                for _, occ1, conf1, g1, _ in contiguous_by_size[1]:
                    if (conf2 & occ1) != 0 or (conf1 & occ2) != 0:
                        continue
                    jk2_start = flat_slots[g2[0]]["jam_ke"]
                    jk2_end = flat_slots[g2[-1]]["jam_ke"]
                    jk1 = flat_slots[g1[0]]["jam_ke"]
                    # Skip jika bersebelahan langsung karena sudah ada di blok 3 JP utuh
                    if jk1 == jk2_start - 1 or jk1 == jk2_end + 1:
                        continue

                    combined_g = tuple(sorted(g2 + g1))
                    candidate_pool[3].append((
                        d_idx,
                        occ2 | occ1,
                        conf2 | conf1,
                        combined_g,
                        6
                    ))

    return day_names, flat_slots, day_masks, total_slots, candidate_pool


def _count_total_isolated_holes(occ_mask, day_masks):
    holes = 0
    for dm in day_masks:
        free = dm & ~occ_mask
        if free:
            isolated = free & ~((free << 1) & dm) & ~((free >> 1) & dm)
            holes += _popcount(isolated)
    return holes


# =========================================================
# 4. SOLVER BACKTRACKING (MEETING-LEVEL MRV + ANTI-LUBANG)
# =========================================================
def _solve_csp(assignments, slots, seed, max_restarts, allow_split_3_same_day, deadline):
    day_names, flat_slots, day_masks, total_slots, candidate_pool = _build_bitmask_structures(
        slots, allow_split_3_same_day
    )

    meetings = []
    teacher_total_jp = defaultdict(int)
    class_total_jp = defaultdict(int)

    for a in assignments:
        jp = int(a["jp"])
        kode = int(a["kode"])
        kelas_key = a["kelas"].strip().lower()
        mapel_key = a["mapel"].strip().lower()
        for size in split_meetings(jp):
            meetings.append({
                "kode": kode,
                "nip": a.get("nip", ""),
                "guru": a.get("guru", ""),
                "mapel": a["mapel"],
                "mapel_key": mapel_key,
                "kelas": a["kelas"],
                "kelas_key": kelas_key,
                "jp": jp,
                "size": size
            })
            teacher_total_jp[kode] += size
            class_total_jp[kelas_key] += size

    num_meetings = len(meetings)
    rng = random.Random(seed)

    best_message = "Tidak ditemukan kombinasi slot yang memenuhi seluruh penugasan."
    best_depth = -1

    for _ in range(max_restarts):
        if time.time() > deadline:
            break

        teacher_mask = defaultdict(int)
        class_mask = defaultdict(int)
        class_subj_day = defaultdict(int)

        t_rem_jp = dict(teacher_total_jp)
        c_rem_jp = dict(class_total_jp)

        t_hole_fillers = defaultdict(int)
        c_hole_fillers = defaultdict(int)
        for m in meetings:
            if m["size"] == 1 or (allow_split_3_same_day and m["size"] == 3):
                t_hole_fillers[m["kode"]] += 1
                c_hole_fillers[m["kelas_key"]] += 1

        unplaced = set(range(num_meetings))
        solution = [None] * num_meetings
        nodes_visited = 0
        max_nodes = 3000

        def valid_options_for(m_idx):
            m = meetings[m_idx]
            kode = m["kode"]
            kelas_k = m["kelas_key"]
            subj_k = (kelas_k, m["mapel_key"])
            size = m["size"]
            is_filler = (size == 1) or (allow_split_3_same_day and size == 3)

            tm = teacher_mask[kode]
            cm = class_mask[kelas_k]
            sdm = class_subj_day[subj_k]

            rem_t_after = t_rem_jp[kode] - size
            rem_c_after = c_rem_jp[kelas_k] - size
            rem_t_fillers = t_hole_fillers[kode] - (1 if is_filler else 0)
            rem_c_fillers = c_hole_fillers[kelas_k] - (1 if is_filler else 0)

            opts = []
            for d_idx, occ_m, conf_m, g_idxs, split_pen in candidate_pool[size]:
                # Antarpertemuan berbeda untuk mapel & kelas yang sama wajib beda hari
                if sdm & (1 << d_idx):
                    continue
                if (tm & conf_m) != 0 or (cm & conf_m) != 0:
                    continue

                nt = tm | occ_m
                nc = cm | occ_m

                t_free_after = total_slots - _popcount(nt)
                if rem_t_after > t_free_after:
                    continue

                c_free_after = total_slots - _popcount(nc)
                if rem_c_after > c_free_after:
                    continue

                t_holes = _count_total_isolated_holes(nt, day_masks)
                usable_t_free = t_free_after - max(0, t_holes - rem_t_fillers)
                if rem_t_after > usable_t_free:
                    continue

                c_holes = _count_total_isolated_holes(nc, day_masks)
                usable_c_free = c_free_after - max(0, c_holes - rem_c_fillers)
                if rem_c_after > usable_c_free:
                    continue

                score = (t_holes + c_holes) * 12 + split_pen + rng.random() * 2.0
                opts.append((score, d_idx, occ_m, g_idxs))

            opts.sort(key=lambda x: x[0])
            return opts

        def backtrack(depth):
            nonlocal nodes_visited, best_depth, best_message
            if depth == num_meetings:
                return True

            nodes_visited += 1
            if nodes_visited > max_nodes or time.time() > deadline:
                return False

            chosen_m = -1
            chosen_opts = None
            best_key = None

            for m_idx in unplaced:
                opts = valid_options_for(m_idx)
                n_opts = len(opts)
                if n_opts == 0:
                    if depth >= best_depth:
                        best_depth = depth
                        m = meetings[m_idx]
                        best_message = (
                            f"Tidak ditemukan slot untuk guru {m['guru']} "
                            f"({m['mapel']}, kelas {m['kelas']}, pertemuan {m['size']} JP)."
                        )
                    return False

                m = meetings[m_idx]
                t_slack = (total_slots - _popcount(teacher_mask[m["kode"]])) - t_rem_jp[m["kode"]]
                c_slack = (total_slots - _popcount(class_mask[m["kelas_key"]])) - c_rem_jp[m["kelas_key"]]
                key = (n_opts, min(t_slack, c_slack), -m["size"])
                if best_key is None or key < best_key:
                    best_key = key
                    chosen_m = m_idx
                    chosen_opts = opts

            m = meetings[chosen_m]
            kode = m["kode"]
            kelas_k = m["kelas_key"]
            subj_k = (kelas_k, m["mapel_key"])
            size = m["size"]
            is_filler = (size == 1) or (allow_split_3_same_day and size == 3)

            unplaced.remove(chosen_m)
            t_rem_jp[kode] -= size
            c_rem_jp[kelas_k] -= size
            if is_filler:
                t_hole_fillers[kode] -= 1
                c_hole_fillers[kelas_k] -= 1

            for _, d_idx, occ_m, g_idxs in chosen_opts:
                prev_tm = teacher_mask[kode]
                prev_cm = class_mask[kelas_k]
                prev_sdm = class_subj_day[subj_k]

                teacher_mask[kode] = prev_tm | occ_m
                class_mask[kelas_k] = prev_cm | occ_m
                class_subj_day[subj_k] = prev_sdm | (1 << d_idx)
                solution[chosen_m] = g_idxs

                if backtrack(depth + 1):
                    return True

                teacher_mask[kode] = prev_tm
                class_mask[kelas_k] = prev_cm
                class_subj_day[subj_k] = prev_sdm
                solution[chosen_m] = None

            if is_filler:
                t_hole_fillers[kode] += 1
                c_hole_fillers[kelas_k] += 1
            c_rem_jp[kelas_k] += size
            t_rem_jp[kode] += size
            unplaced.add(chosen_m)
            return False

        if backtrack(0):
            placed = []
            for m_idx, g_idxs in enumerate(solution):
                m = meetings[m_idx]
                for gi in g_idxs:
                    s = flat_slots[gi]
                    placed.append({
                        "hari": s["day"],
                        "waktu": s["waktu"],
                        "kelas": m["kelas"],
                        "nip": m["nip"],
                        "kode": m["kode"],
                        "guru": m["guru"],
                        "mapel": m["mapel"],
                        "jam_ke": s["jam_ke"],
                        "jumlah_jam": m["jp"]
                    })

            placed.sort(key=lambda r: (day_names.index(r["hari"]), r["jam_ke"], r["kelas"], r["kode"]))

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
# 5. EXECUTOR UTAMA (TAHAP 1 UTUH, TAHAP 2 PECAH 2+1 HARI YANG SAMA)
# =========================================================
def plot_all(assignments, slots_by_day, seed=None, attempts=1000):
    slots = normalise_slots(slots_by_day)
    if not slots or not assignments:
        return {"status": "failed", "message": "Master slot atau penugasan kosong.", "rows": []}

    total_weekly_slots = sum(len(v) for v in slots.values())
    num_days = len(slots)
    teacher_totals = defaultdict(int)
    teacher_names = {}
    class_totals = defaultdict(int)

    for a in assignments:
        jp = int(a["jp"])
        kode = int(a["kode"])
        teacher_totals[kode] += jp
        teacher_names[kode] = a.get("guru", f"Kode {kode}")
        class_totals[a["kelas"].strip()] += jp
        if len(split_meetings(jp)) > num_days:
            return {
                "status": "failed",
                "message": f"Penugasan {a['mapel']} kelas {a['kelas']} ({jp} JP) membutuhkan lebih banyak hari daripada hari aktif ({num_days} hari).",
                "rows": []
            }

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

    now = time.time()
    restarts = max(150, min(350, attempts // 2))

    # TAHAP 1: Pertemuan 3 JP utuh berurutan (1 hari), antarpertemuan beda hari
    res1 = _solve_csp(assignments, slots, seed, restarts, allow_split_3_same_day=False, deadline=now + 12.0)
    if res1["status"] == "success":
        res1["warnings"] = []
        return res1

    # TAHAP 2: Pertemuan 3 JP boleh dipecah 2 JP + 1 JP DI HARI YANG SAMA, antarpertemuan tetap beda hari
    res2 = _solve_csp(assignments, slots, seed, restarts, allow_split_3_same_day=True, deadline=now + 25.0)
    if res2["status"] == "success":
        res2["warnings"] = ["Beberapa pertemuan 3 JP dibagi menjadi 2 JP + 1 JP pada hari yang sama agar muat ke slot sekolah."]
        return res2

    return {
        "status": "failed",
        "message": res2["message"],
        "rows": [],
        "warnings": ["Gagal menyusun jadwal tanpa memecah pertemuan lintas hari. Periksa kecocokan slot guru dan kelas."]
    }