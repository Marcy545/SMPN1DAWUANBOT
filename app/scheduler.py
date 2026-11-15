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


def _build_candidates(slots, allow_split_3_same_day=False):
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

    # Kandidat per ukuran pertemuan: list of (d_idx, g_idxs_tuple, penalty)
    candidate_pool = defaultdict(list)

    for d_idx, day in enumerate(day_names):
        d_slots = slots[day]
        d_indices = day_slot_indices[d_idx]

        contiguous_by_size = defaultdict(list)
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
                    entry = (d_idx, g_idxs, 0)
                    candidate_pool[size].append(entry)
                    contiguous_by_size[size].append(entry)

        # Fallback opsional: 1 pertemuan 3 JP dipecah jadi 2 JP + 1 JP di HARI YANG SAMA
        # (masing-masing segmen tetap tidak melintasi jam istirahat)
        if allow_split_3_same_day:
            for _, g2, _ in contiguous_by_size[2]:
                for _, g1, _ in contiguous_by_size[1]:
                    if any(s1 in overlapping_slots[s2] for s2 in g2 for s1 in g1):
                        continue
                    jk2_start = flat_slots[g2[0]]["jam_ke"]
                    jk2_end = flat_slots[g2[-1]]["jam_ke"]
                    jk1 = flat_slots[g1[0]]["jam_ke"]
                    # Skip jika bersebelahan dan waktunya menyambung (sudah ada di blok 3 JP utuh)
                    if (jk1 == jk2_start - 1 and flat_slots[g1[0]]["end"] == flat_slots[g2[0]]["start"]) or \
                       (jk1 == jk2_end + 1 and flat_slots[g2[-1]]["end"] == flat_slots[g1[0]]["start"]):
                        continue
                    combined_g = tuple(sorted(g2 + g1))
                    candidate_pool[3].append((d_idx, combined_g, 10))

    return day_names, flat_slots, total_slots, overlapping_slots, candidate_pool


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
# 3. SOLVER UTAMA: GOOGLE OR-TOOLS CP-SAT
# =========================================================
def _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day, time_limit_sec=20.0):
    day_names, flat_slots, total_slots, overlapping_slots, candidate_pool = _build_candidates(
        slots, allow_split_3_same_day=allow_split_3_same_day
    )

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

    for m in meetings:
        if not candidate_pool[m["size"]]:
            return {
                "status": "failed",
                "message": (
                    f"Master slot tidak memiliki {m['size']} JP berurutan tanpa istirahat "
                    f"untuk {m['mapel']} kelas {m['kelas']}."
                ),
                "rows": []
            }

    model = cp_model.CpModel()
    rng = random.Random(seed)

    x_vars = {}
    teacher_slot_vars = defaultdict(list)
    class_slot_vars = defaultdict(list)
    subj_day_vars = defaultdict(list)
    subj_meeting_count = defaultdict(int)
    objective_terms = []

    for m_idx, m in enumerate(meetings):
        subj_key = (m["kelas_key"], m["mapel_key"])
        subj_meeting_count[subj_key] += 1
        m_vars = []

        for c_idx, (d_idx, g_idxs, penalty) in enumerate(candidate_pool[m["size"]]):
            v = model.NewBoolVar(f"x_{m_idx}_{c_idx}")
            x_vars[(m_idx, c_idx)] = v
            m_vars.append(v)

            subj_day_vars[(subj_key, d_idx)].append(v)

            # Daftarkan ke semua slot yang terpakai (termasuk slot beririsan waktu)
            occupied_expanded = set()
            for gi in g_idxs:
                occupied_expanded.update(overlapping_slots[gi])
            for gi in occupied_expanded:
                teacher_slot_vars[(m["kode"], gi)].append(v)
                class_slot_vars[(m["kelas_key"], gi)].append(v)

            # Bobot kecil acak untuk variasi jadwal + penalti jika memakai split 2+1
            weight = penalty * 100 + rng.randint(0, 7)
            if weight > 0:
                objective_terms.append(weight * v)

        # Setiap pertemuan wajib ditempatkan tepat 1 kali
        model.AddExactlyOne(m_vars)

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

    if objective_terms:
        model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_sec)
    # 1 worker menjaga penggunaan memori tetap rendah di Render free tier (512 MB)
    solver.parameters.num_search_workers = 1
    if seed is not None:
        solver.parameters.random_seed = int(seed)

    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        solution_pairs = []
        for m_idx, m in enumerate(meetings):
            for c_idx, (_d_idx, g_idxs, _pen) in enumerate(candidate_pool[m["size"]]):
                if solver.BooleanValue(x_vars[(m_idx, c_idx)]):
                    solution_pairs.append((m_idx, g_idxs))
                    break

        res = _format_success(solution_pairs, meetings, flat_slots, day_names, assignments)
        del solver, model
        gc.collect()
        return res

    del solver, model
    gc.collect()

    if status == cp_model.INFEASIBLE:
        # Diagnosa cepat jika jumlah blok 3 JP melebihi kapasitas blok 3 JP non-istirahat
        cap_3 = len(candidate_pool[3])
        class_3_counts = defaultdict(int)
        class_names = {}
        for m in meetings:
            if m["size"] == 3:
                class_3_counts[m["kelas_key"]] += 1
                class_names[m["kelas_key"]] = m["kelas"]
        for ck, cnt in class_3_counts.items():
            if cnt > cap_3:
                return {
                    "status": "failed",
                    "message": (
                        f"Kelas {class_names[ck]} membutuhkan {cnt} blok 3 JP, "
                        f"sedangkan slot sekolah tanpa istirahat hanya menyediakan {cap_3} blok 3 JP."
                    ),
                    "rows": []
                }
        return {
            "status": "failed",
            "message": (
                "Kombinasi penugasan tidak memiliki solusi valid tanpa bentrok guru/kelas "
                "dan tanpa melintasi jam istirahat. Periksa pembagian JP di sheet Penugasan."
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
    day_names, flat_slots, total_slots, overlapping_slots, candidate_pool = _build_candidates(
        slots, allow_split_3_same_day=allow_split_3_same_day
    )

    conf_masks = []
    for i in range(total_slots):
        cm = 0
        for j in overlapping_slots[i]:
            cm |= (1 << j)
        conf_masks.append(cm)

    encoded_pool = defaultdict(list)
    for size, entries in candidate_pool.items():
        for d_idx, g_idxs, pen in entries:
            occ_m = 0
            conf_m = 0
            for gi in g_idxs:
                occ_m |= (1 << gi)
                conf_m |= conf_masks[gi]
            encoded_pool[size].append((d_idx, occ_m, conf_m, g_idxs, pen))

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

        # Cache opsi valid per pertemuan, hanya hitung ulang jika guru/kelas terdampak
        valid_cache = {}
        for i in range(num_m):
            m = meetings[i]
            valid_cache[i] = list(encoded_pool[m["size"]])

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
        # Tahap 1: Wajib blok utuh tanpa melintasi istirahat, antarpertemuan beda hari
        res1 = _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day=False, time_limit_sec=20.0)
        if res1["status"] == "success":
            res1["warnings"] = []
            return res1

        # Tahap 2: Pertemuan 3 JP boleh dibagi 2 JP + 1 JP di hari yang sama (tetap tidak lintas istirahat)
        res2 = _solve_with_cpsat(assignments, slots, seed, allow_split_3_same_day=True, time_limit_sec=20.0)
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

    res2 = _solve_fallback_cached(assignments, slots, seed, allow_split_3_same_day=True, deadline=now + 22.0)
    if res2["status"] == "success":
        res2["warnings"] = ["Beberapa pertemuan 3 JP dibagi 2+1 JP di hari sama (fallback solver)."]
        return res2

    return {
        "status": "failed",
        "message": res2["message"],
        "rows": [],
        "warnings": []
    }