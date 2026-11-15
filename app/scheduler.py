import gc
import random
import re
import time
from collections import defaultdict

try:
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except ImportError:
    cp_model = None
    HAS_ORTOOLS = False


# =========================================================
# 1. KONVERSI WAKTU & PEMBAGIAN PERTEMUAN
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
# 2. NORMALISASI SLOT & KANDIDAT TANPA MELINTASI ISTIRAHAT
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


def _build_candidates(slots):
    day_names = list(slots.keys())
    flat_slots = []
    day_slot_indices = []

    idx = 0
    for d_idx, day in enumerate(day_names):
        indices = []
        for s in slots[day]:
            flat_slots.append({**s, "day": day, "day_idx": d_idx, "g_idx": idx})
            indices.append(idx)
            idx += 1
        day_slot_indices.append(indices)

    total_slots = len(flat_slots)

    # Peta slot yang waktunya beririsan pada hari yang sama
    overlapping_slots = defaultdict(set)
    for i in range(total_slots):
        overlapping_slots[i].add(i)
        for j in range(i + 1, total_slots):
            if flat_slots[i]["day_idx"] == flat_slots[j]["day_idx"]:
                if overlaps(flat_slots[i]["start"], flat_slots[i]["end"],
                            flat_slots[j]["start"], flat_slots[j]["end"]):
                    overlapping_slots[i].add(j)
                    overlapping_slots[j].add(i)

    # Kandidat blok berurutan tanpa melintasi istirahat:
    # candidate_pool[size] -> list of (d_idx, g_idxs_tuple)
    # candidate_by_day[(size, d_idx)] -> list of g_idxs_tuple
    candidate_pool = defaultdict(list)
    candidate_by_day = defaultdict(list)

    for d_idx, day in enumerate(day_names):
        d_slots = slots[day]
        d_indices = day_slot_indices[d_idx]

        for size in range(1, 7):
            for i in range(len(d_slots) - size + 1):
                block = d_slots[i:i + size]
                # Wajib jam_ke berurutan DAN waktu menyambung (tidak melintasi jam istirahat)
                if all(
                    block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1
                    and block[j + 1]["start"] == block[j]["end"]
                    for j in range(size - 1)
                ):
                    g_idxs = tuple(d_indices[i:i + size])
                    candidate_pool[size].append((d_idx, g_idxs))
                    candidate_by_day[(size, d_idx)].append(g_idxs)

    return day_names, flat_slots, total_slots, overlapping_slots, candidate_pool, candidate_by_day


def _format_success(solution_pairs, meetings, flat_slots, day_names, assignments):
    placed = []
    for m_idx, g_idxs in solution_pairs:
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


# =========================================================
# 3. SOLVER UTAMA: GOOGLE OR-TOOLS CP-SAT (LINEAR & PURE FEASIBILITY)
# =========================================================
def _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day, time_limit_sec=20.0):
    (
        day_names,
        flat_slots,
        total_slots,
        overlapping_slots,
        candidate_pool,
        candidate_by_day,
    ) = _build_candidates(slots)

    num_days = len(day_names)
    meetings = []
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

    # Pre-check cepat: jika tidak split 3 JP, cek apakah jumlah pertemuan 3 JP melebihi blok 3 JP utuh
    if not allow_split_3_same_day:
        cap_3 = len(candidate_pool[3])
        if cap_3 == 0 and any(m["size"] == 3 for m in meetings):
            return {
                "status": "failed",
                "message": "Tidak tersedia blok 3 JP utuh tanpa melintasi istirahat.",
                "rows": []
            }
        t3_counts = defaultdict(int)
        c3_counts = defaultdict(int)
        for m in meetings:
            if m["size"] == 3:
                t3_counts[m["kode"]] += 1
                c3_counts[m["kelas_key"]] += 1
        if any(cnt > cap_3 for cnt in t3_counts.values()) or any(cnt > cap_3 for cnt in c3_counts.values()):
            return {
                "status": "failed",
                "message": f"Kebutuhan pertemuan 3 JP melebihi kapasitas blok 3 JP utuh ({cap_3} blok/minggu).",
                "rows": []
            }

    model = cp_model.CpModel()
    rng = random.Random(seed)

    # Urutkan pertemuan paling padat lebih dulu agar CP-SAT membentuk cabang pohon yang tajam
    teacher_jp = defaultdict(int)
    class_jp = defaultdict(int)
    for m in meetings:
        teacher_jp[m["kode"]] += m["size"]
        class_jp[m["kelas_key"]] += m["size"]

    meeting_order = list(range(len(meetings)))
    rng.shuffle(meeting_order)
    meeting_order.sort(
        key=lambda idx: (
            -max(teacher_jp[meetings[idx]["kode"]], class_jp[meetings[idx]["kelas_key"]]),
            -(teacher_jp[meetings[idx]["kode"]] + class_jp[meetings[idx]["kelas_key"]]),
            -meetings[idx]["size"],
        )
    )

    intact_vars = {}        # (m_idx, d_idx, g_idxs) -> BoolVar
    split_day_vars = {}     # (m_idx, d_idx) -> BoolVar
    split_p2_vars = {}      # (m_idx, d_idx, g_idxs) -> BoolVar
    split_p1_vars = {}      # (m_idx, d_idx, g_idxs) -> BoolVar

    teacher_slot_vars = defaultdict(list)
    class_slot_vars = defaultdict(list)
    subj_day_vars = defaultdict(list)
    subj_meeting_count = defaultdict(int)

    def register_usage(var, kode, kelas_key, g_idxs):
        occupied_expanded = set()
        for gi in g_idxs:
            occupied_expanded.update(overlapping_slots[gi])
        for gi in occupied_expanded:
            teacher_slot_vars[(kode, gi)].append(var)
            class_slot_vars[(kelas_key, gi)].append(var)

    for m_idx in meeting_order:
        m = meetings[m_idx]
        size = m["size"]
        kode = m["kode"]
        kelas_key = m["kelas_key"]
        subj_key = (kelas_key, m["mapel_key"])
        subj_meeting_count[subj_key] += 1

        choice_vars = []

        # 1. Kandidat blok utuh pada 1 hari
        cands = list(candidate_pool[size])
        rng.shuffle(cands)
        for d_idx, g_idxs in cands:
            v = model.NewBoolVar(f"i_{m_idx}_{d_idx}_{g_idxs[0]}")
            intact_vars[(m_idx, d_idx, g_idxs)] = v
            choice_vars.append(v)
            subj_day_vars[(subj_key, d_idx)].append(v)
            register_usage(v, kode, kelas_key, g_idxs)

        # 2. Tahap 2 (Dekomposisi Linear): pertemuan 3 JP boleh dibagi 2 JP + 1 JP di hari yang sama
        if allow_split_3_same_day and size == 3:
            days_shuffled = list(range(num_days))
            rng.shuffle(days_shuffled)
            for d_idx in days_shuffled:
                cands_2 = list(candidate_by_day[(2, d_idx)])
                cands_1 = list(candidate_by_day[(1, d_idx)])
                if not cands_2 or not cands_1:
                    continue

                v_day = model.NewBoolVar(f"sd_{m_idx}_{d_idx}")
                split_day_vars[(m_idx, d_idx)] = v_day
                choice_vars.append(v_day)
                subj_day_vars[(subj_key, d_idx)].append(v_day)

                rng.shuffle(cands_2)
                p2_list = []
                for g2 in cands_2:
                    vp2 = model.NewBoolVar(f"p2_{m_idx}_{d_idx}_{g2[0]}")
                    split_p2_vars[(m_idx, d_idx, g2)] = vp2
                    p2_list.append(vp2)
                    register_usage(vp2, kode, kelas_key, g2)
                model.Add(sum(p2_list) == v_day)

                rng.shuffle(cands_1)
                p1_list = []
                for g1 in cands_1:
                    vp1 = model.NewBoolVar(f"p1_{m_idx}_{d_idx}_{g1[0]}")
                    split_p1_vars[(m_idx, d_idx, g1)] = vp1
                    p1_list.append(vp1)
                    register_usage(vp1, kode, kelas_key, g1)
                model.Add(sum(p1_list) == v_day)

        if not choice_vars:
            return {
                "status": "failed",
                "message": (
                    f"Tidak ada slot kandidat untuk {m['mapel']} kelas {m['kelas']} "
                    f"(pertemuan {size} JP)."
                ),
                "rows": []
            }

        model.AddExactlyOne(choice_vars)

    # Pertemuan berbeda untuk (kelas, mapel) yang sama wajib di hari berbeda
    for (subj_key, _d_idx), vars_list in subj_day_vars.items():
        if subj_meeting_count[subj_key] > 1 and len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    # Satu guru maksimal 1 kelas pada waktu yang sama
    for vars_list in teacher_slot_vars.values():
        if len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    # Satu kelas maksimal 1 pelajaran pada waktu yang sama
    for vars_list in class_slot_vars.values():
        if len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    # Pure feasibility search (tanpa Minimize): berhenti seketika saat solusi valid pertama ditemukan
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_sec)
    solver.parameters.num_search_workers = 1
    if seed is not None:
        solver.parameters.random_seed = int(seed)

    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        intact_by_m = defaultdict(list)
        for (m_idx, d_idx, g_idxs), v in intact_vars.items():
            intact_by_m[m_idx].append((g_idxs, v))

        p2_by_md = defaultdict(list)
        for (m_idx, d_idx, g2), v in split_p2_vars.items():
            p2_by_md[(m_idx, d_idx)].append((g2, v))

        p1_by_md = defaultdict(list)
        for (m_idx, d_idx, g1), v in split_p1_vars.items():
            p1_by_md[(m_idx, d_idx)].append((g1, v))

        solution_pairs = []
        for m_idx in range(len(meetings)):
            chosen_g = None
            for g_idxs, v in intact_by_m[m_idx]:
                if solver.BooleanValue(v):
                    chosen_g = g_idxs
                    break

            if chosen_g is None:
                for d_idx in range(num_days):
                    v_day = split_day_vars.get((m_idx, d_idx))
                    if v_day is not None and solver.BooleanValue(v_day):
                        g2_chosen = next(g2 for g2, v in p2_by_md[(m_idx, d_idx)] if solver.BooleanValue(v))
                        g1_chosen = next(g1 for g1, v in p1_by_md[(m_idx, d_idx)] if solver.BooleanValue(v))
                        chosen_g = tuple(sorted(g2_chosen + g1_chosen))
                        break

            solution_pairs.append((m_idx, chosen_g))

        res = _format_success(solution_pairs, meetings, flat_slots, day_names, assignments)
        del solver, model
        gc.collect()
        return res

    del solver, model
    gc.collect()

    if status == cp_model.INFEASIBLE:
        return {
            "status": "failed",
            "message": (
                "Kombinasi penugasan tidak memiliki solusi valid tanpa bentrok guru/kelas "
                "dan tanpa melintasi jam istirahat. Periksa distribusi JP guru dan kelas."
            ),
            "rows": []
        }

    return {
        "status": "failed",
        "message": "Batas waktu optimasi CP-SAT tercapai sebelum solusi ditemukan.",
        "rows": []
    }


# =========================================================
# 4. CADANGAN JIKA ORTOOLS BELUM TERPASANG (CACHED BITMASK)
# =========================================================
def _solve_fallback_cached(assignments, slots, seed, allow_split_3_same_day, deadline):
    day_names, flat_slots, total_slots, overlapping_slots, candidate_pool, candidate_by_day = _build_candidates(slots)

    conf_masks = []
    for i in range(total_slots):
        cm = 0
        for j in overlapping_slots[i]:
            cm |= (1 << j)
        conf_masks.append(cm)

    encoded_pool = defaultdict(list)
    for size, entries in candidate_pool.items():
        for d_idx, g_idxs in entries:
            occ_m = 0
            conf_m = 0
            for gi in g_idxs:
                occ_m |= (1 << gi)
                conf_m |= conf_masks[gi]
            encoded_pool[size].append((d_idx, occ_m, conf_m, g_idxs, 0))

    if allow_split_3_same_day:
        for d_idx in range(len(day_names)):
            for g2 in candidate_by_day[(2, d_idx)]:
                for g1 in candidate_by_day[(1, d_idx)]:
                    if any(s1 in overlapping_slots[s2] for s2 in g2 for s1 in g1):
                        continue
                    combined_g = tuple(sorted(g2 + g1))
                    occ_m = 0
                    conf_m = 0
                    for gi in combined_g:
                        occ_m |= (1 << gi)
                        conf_m |= conf_masks[gi]
                    encoded_pool[3].append((d_idx, occ_m, conf_m, combined_g, 10))

    meetings = []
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

    rng = random.Random(seed)
    num_m = len(meetings)

    while time.time() < deadline:
        teacher_mask = defaultdict(int)
        class_mask = defaultdict(int)
        subj_days = defaultdict(int)
        solution = [None] * num_m
        unplaced = set(range(num_m))
        valid_cache = {}

        def refresh_meeting(idx):
            m = meetings[idx]
            tm = teacher_mask[m["kode"]]
            cm = class_mask[m["kelas_key"]]
            sdm = subj_days[(m["kelas_key"], m["mapel_key"])]
            opts = [
                opt for opt in encoded_pool[m["size"]]
                if not (sdm & (1 << opt[0])) and not (tm & opt[2]) and not (cm & opt[2])
            ]
            rng.shuffle(opts)
            opts.sort(key=lambda o: o[4])
            valid_cache[idx] = opts

        for i in range(num_m):
            refresh_meeting(i)

        nodes = 0
        def dfs():
            nonlocal nodes
            if not unplaced:
                return True
            nodes += 1
            if nodes > 4000 or time.time() > deadline:
                return False

            chosen = min(unplaced, key=lambda idx: len(valid_cache[idx]))
            opts = list(valid_cache[chosen])
            if not opts:
                return False

            m = meetings[chosen]
            kode = m["kode"]
            kelas_k = m["kelas_key"]
            subj_k = (kelas_k, m["mapel_key"])

            unplaced.remove(chosen)
            affected = [
                idx for idx in unplaced
                if meetings[idx]["kode"] == kode or meetings[idx]["kelas_key"] == kelas_k
            ]

            for d_idx, occ_m, _conf_m, g_idxs, _pen in opts:
                prev_tm = teacher_mask[kode]
                prev_cm = class_mask[kelas_k]
                prev_sdm = subj_days[subj_k]

                teacher_mask[kode] = prev_tm | occ_m
                class_mask[kelas_k] = prev_cm | occ_m
                subj_days[subj_k] = prev_sdm | (1 << d_idx)
                solution[chosen] = (chosen, g_idxs)

                feasible = True
                for idx in affected:
                    refresh_meeting(idx)
                    if not valid_cache[idx]:
                        feasible = False
                        break

                if feasible and dfs():
                    return True

                teacher_mask[kode] = prev_tm
                class_mask[kelas_k] = prev_cm
                subj_days[subj_k] = prev_sdm
                solution[chosen] = None
                for idx in affected:
                    refresh_meeting(idx)

            unplaced.add(chosen)
            return False

        if dfs():
            return _format_success(solution, meetings, flat_slots, day_names, assignments)

    return {
        "status": "failed",
        "message": "Tidak ditemukan solusi jadwal dalam batas waktu (fallback solver).",
        "rows": []
    }


# =========================================================
# 5. ENTRY POINT UTAMA
# =========================================================
def plot_all(assignments, slots_by_day, seed=None, attempts=1000):
    slots = normalise_slots(slots_by_day)
    if not slots or not assignments:
        return {"status": "failed", "message": "Master slot atau penugasan kosong.", "rows": []}

    num_days = len(slots)
    for a in assignments:
        jp = int(a["jp"])
        if len(split_meetings(jp)) > num_days:
            return {
                "status": "failed",
                "message": (
                    f"Penugasan {a['mapel']} kelas {a['kelas']} ({jp} JP) "
                    f"membutuhkan lebih banyak hari daripada hari aktif ({num_days} hari)."
                ),
                "rows": []
            }

    if HAS_ORTOOLS:
        # Tahap 1: Wajib blok utuh tanpa melintasi istirahat, antarpertemuan beda hari (maks 8 detik)
        res1 = _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day=False, time_limit_sec=8.0)
        if res1["status"] == "success":
            res1["warnings"] = []
            return res1

        # Tahap 2: Pertemuan 3 JP boleh dibagi 2 JP + 1 JP di hari yang sama (maks 35 detik)
        res2 = _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day=True, time_limit_sec=35.0)
        if res2["status"] == "success":
            res2["warnings"] = [
                "Beberapa pertemuan 3 JP dibagi menjadi 2 JP + 1 JP pada hari yang sama agar muat tanpa melintasi jam istirahat."
            ]
            return res2

        return {
            "status": "failed",
            "message": res2["message"],
            "rows": [],
            "warnings": []
        }

    # Cadangan bila library ortools belum terpasang
    now = time.time()
    res1 = _solve_fallback_cached(assignments, slots, seed, allow_split_3_same_day=False, deadline=now + 12.0)
    if res1["status"] == "success":
        res1["warnings"] = ["Berjalan menggunakan fallback solver (ortools belum terpasang)."]
        return res1

    res2 = _solve_fallback_cached(assignments, slots, seed, allow_split_3_same_day=True, deadline=now + 25.0)
    if res2["status"] == "success":
        res2["warnings"] = ["Beberapa pertemuan 3 JP dibagi 2+1 JP di hari sama (fallback solver)."]
        return res2

    return {
        "status": "failed",
        "message": res2["message"],
        "rows": [],
        "warnings": []
    }