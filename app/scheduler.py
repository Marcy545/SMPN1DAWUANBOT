import gc
import math
import random
import re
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
    - 1 JP -> [1]
    - 2 JP -> [2]
    - 3 JP -> [3]       (1 hari)
    - 4 JP -> [2, 2]    (2 hari berbeda)
    - 5 JP -> [3, 2]    (2 hari berbeda)
    - 6 JP -> [3, 3]    (2 hari berbeda)
    """
    if jp <= 0:
        return []
    days = math.ceil(jp / 3)
    min_d = jp // days
    max_d = math.ceil(jp / days)
    rem = jp - min_d * days
    return [max_d] * rem + [min_d] * (days - rem)


# =========================================================
# 2. NORMALISASI SLOT & PEMBENTUKAN KANDIDAT BLOK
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


def _build_block_candidates(slots, allow_split_3_same_day=False):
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

    # candidate_pool[size] -> list of (d_idx, g_idxs_tuple)
    candidate_pool = defaultdict(list)

    for d_idx, day in enumerate(day_names):
        d_slots = slots[day]
        d_indices = day_slot_indices[d_idx]

        contiguous_by_size = defaultdict(list)
        for size in range(1, 7):
            for i in range(len(d_slots) - size + 1):
                block = d_slots[i:i + size]
                # Berurutan berdasarkan jam_ke (boleh melintasi jam istirahat)
                if all(block[j + 1]["jam_ke"] == block[j]["jam_ke"] + 1 for j in range(size - 1)):
                    g_idxs = tuple(d_indices[i:i + size])
                    candidate_pool[size].append((d_idx, g_idxs))
                    contiguous_by_size[size].append(g_idxs)

        # Tahap 2: Pertemuan 3 JP boleh terbagi menjadi 2 JP + 1 JP di HARI YANG SAMA
        if allow_split_3_same_day:
            day_splits = []
            for g2 in contiguous_by_size[2]:
                for g1 in contiguous_by_size[1]:
                    if any(s1 in overlapping_slots[s2] for s2 in g2 for s1 in g1):
                        continue
                    jk2_start = flat_slots[g2[0]]["jam_ke"]
                    jk2_end = flat_slots[g2[-1]]["jam_ke"]
                    jk1 = flat_slots[g1[0]]["jam_ke"]
                    # Lewati yang bersebelahan karena sudah ada sebagai blok 3 JP utuh
                    if jk1 == jk2_start - 1 or jk1 == jk2_end + 1:
                        continue
                    day_splits.append(tuple(sorted(g2 + g1)))

            # Ambil maksimal 8 pola split terdistribusi per hari agar jumlah variabel tetap ringan
            if len(day_splits) > 8:
                step = len(day_splits) / 8.0
                day_splits = [day_splits[int(i * step)] for i in range(8)]

            for combined_g in day_splits:
                candidate_pool[3].append((d_idx, combined_g))

    return day_names, flat_slots, total_slots, overlapping_slots, candidate_pool


# =========================================================
# 3. SOLVER UTAMA: BLOCK-BASED CP-SAT + SYMMETRY BREAKING
# =========================================================
def _solve_block_cpsat(assignments, slots, seed, allow_split_3_same_day, time_limit_sec=20.0):
    day_names, flat_slots, total_slots, overlapping_slots, candidate_pool = _build_block_candidates(
        slots, allow_split_3_same_day=allow_split_3_same_day
    )

    meetings = []
    twin_groups = defaultdict(list)  # (assign_idx, size) -> list of m_idx
    teacher_jp = defaultdict(int)
    class_jp = defaultdict(int)

    for a_idx, a in enumerate(assignments):
        jp = int(a["jp"])
        kode = int(a["kode"])
        kelas_k = a["kelas"].strip().lower()
        mapel_k = a["mapel"].strip().lower()
        for size in split_meetings(jp):
            m_idx = len(meetings)
            meetings.append({
                "a_idx": a_idx,
                "kode": kode,
                "nip": a.get("nip", ""),
                "guru": a.get("guru", ""),
                "mapel": a["mapel"],
                "mapel_key": mapel_k,
                "kelas": a["kelas"],
                "kelas_key": kelas_k,
                "jp": jp,
                "size": size
            })
            twin_groups[(a_idx, size)].append(m_idx)
            teacher_jp[kode] += size
            class_jp[kelas_k] += size

    for m in meetings:
        if not candidate_pool[m["size"]]:
            return {
                "status": "failed",
                "reason": "INFEASIBLE",
                "message": f"Master slot tidak memiliki kombinasi {m['size']} JP dalam satu hari.",
                "rows": []
            }

    model = cp_model.CpModel()
    rng = random.Random(seed)

    # Buat pemetaan urutan kandidat teracak per ukuran untuk variasi jadwal namun konsisten bagi pertemuan kembar
    shuffled_cands_by_size = {}
    for size, cands in candidate_pool.items():
        ordered = list(cands)
        rng.shuffle(ordered)
        shuffled_cands_by_size[size] = ordered

    x_vars = {}
    choice_index_expr = {}
    teacher_slot_vars = defaultdict(list)
    class_slot_vars = defaultdict(list)
    subj_day_vars = defaultdict(list)
    subj_meeting_count = defaultdict(int)

    for m_idx, m in enumerate(meetings):
        size = m["size"]
        kode = m["kode"]
        kelas_k = m["kelas_key"]
        subj_k = (kelas_k, m["mapel_key"])
        subj_meeting_count[subj_k] += 1

        cands = shuffled_cands_by_size[size]
        m_vars = []
        idx_terms = []

        for c_idx, (d_idx, g_idxs) in enumerate(cands):
            v = model.NewBoolVar(f"x_{m_idx}_{c_idx}")
            x_vars[(m_idx, c_idx)] = v
            m_vars.append(v)
            idx_terms.append(c_idx * v)

            subj_day_vars[(subj_k, d_idx)].append(v)

            occupied_expanded = set()
            for gi in g_idxs:
                occupied_expanded.update(overlapping_slots[gi])
            for gi in occupied_expanded:
                teacher_slot_vars[(kode, gi)].append(v)
                class_slot_vars[(kelas_k, gi)].append(v)

        model.AddExactlyOne(m_vars)
        choice_index_expr[m_idx] = sum(idx_terms)

    # Hapus simetri pertemuan kembar (misal [3, 3] atau [2, 2]) agar solver tidak mengulang permutasi hari
    for twin_list in twin_groups.values():
        if len(twin_list) > 1:
            for i in range(len(twin_list) - 1):
                model.Add(choice_index_expr[twin_list[i]] + 1 <= choice_index_expr[twin_list[i + 1]])

    # Pertemuan berbeda untuk (kelas, mapel) yang sama wajib di hari berbeda
    for (subj_k, _d_idx), vars_list in subj_day_vars.items():
        if subj_meeting_count[subj_k] > 1 and len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    # Satu guru maksimal 1 kelas per slot (gunakan == 1 jika guru penuh 100%)
    for (kode, _gi), vars_list in teacher_slot_vars.items():
        if not vars_list:
            continue
        if teacher_jp[kode] == total_slots:
            model.AddExactlyOne(vars_list)
        elif len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    # Satu kelas maksimal 1 mapel per slot (gunakan == 1 jika kelas penuh 100%)
    for (kelas_k, _gi), vars_list in class_slot_vars.items():
        if not vars_list:
            continue
        if class_jp[kelas_k] == total_slots:
            model.AddExactlyOne(vars_list)
        elif len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_sec)
    solver.parameters.num_search_workers = 1
    solver.parameters.randomize_search = True
    safe_seed = (int(seed) if seed is not None else random.randint(1, 2_000_000_000)) % 2_147_483_647
    solver.parameters.random_seed = max(1, safe_seed)

    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placed = []
        for m_idx, m in enumerate(meetings):
            cands = shuffled_cands_by_size[m["size"]]
            for c_idx, (_d_idx, g_idxs) in enumerate(cands):
                if solver.BooleanValue(x_vars[(m_idx, c_idx)]):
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
                    break

        placed.sort(key=lambda r: (day_names.index(r["hari"]), r["jam_ke"], r["kelas"], r["kode"]))

        per_day, per_teacher, per_class = {}, {}, {}
        for r in placed:
            per_day[r["hari"]] = per_day.get(r["hari"], 0) + 1
            per_teacher[str(r["kode"])] = per_teacher.get(str(r["kode"]), 0) + 1
            per_class[r["kelas"]] = per_class.get(r["kelas"], 0) + 1

        del solver, model
        gc.collect()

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

    del solver, model
    gc.collect()

    if status == cp_model.INFEASIBLE:
        return {
            "status": "failed",
            "reason": "INFEASIBLE",
            "message": "Tidak ditemukan kombinasi slot tanpa bentrok (periksa kemungkinan slot bertumpuk di sheet Slot).",
            "rows": []
        }

    return {
        "status": "failed",
        "reason": "TIMEOUT",
        "message": f"Batas waktu pencarian CP-SAT ({int(time_limit_sec)} detik) tercapai sebelum solusi ditemukan.",
        "rows": []
    }


# =========================================================
# 4. ENTRY POINT UTAMA (2 TAHAP: BLOK UTUH LALU PECAH 2+1 HARI SAMA)
# =========================================================
def plot_all(assignments, slots_by_day, seed=None, attempts=1000):
    slots = normalise_slots(slots_by_day)
    if not slots or not assignments:
        return {"status": "failed", "message": "Master slot atau penugasan kosong.", "rows": []}

    if not HAS_ORTOOLS:
        return {
            "status": "failed",
            "message": "Library ortools belum terpasang di backend. Pastikan ortools tercantum di requirements.txt.",
            "rows": []
        }

    num_days = len(slots)
    for a in assignments:
        jp = int(a["jp"])
        req_days = len(split_meetings(jp))
        if req_days > num_days:
            return {
                "status": "failed",
                "message": (
                    f"Penugasan {a['mapel']} kelas {a['kelas']} ({jp} JP) "
                    f"membutuhkan {req_days} hari, melebihi hari aktif ({num_days} hari)."
                ),
                "rows": []
            }

    # TAHAP 1: Pertemuan utuh (jam_ke berurutan, boleh melintasi istirahat), antarpertemuan beda hari
    res1 = _solve_block_cpsat(
        assignments,
        slots,
        seed=seed,
        allow_split_3_same_day=False,
        time_limit_sec=15.0,
    )
    if res1["status"] == "success":
        res1["warnings"] = []
        return res1

    # TAHAP 2: Pertemuan 3 JP boleh dibagi 2 JP + 1 JP di hari yang sama (tidak pernah beda hari)
    res2 = _solve_block_cpsat(
        assignments,
        slots,
        seed=seed,
        allow_split_3_same_day=True,
        time_limit_sec=25.0,
    )
    if res2["status"] == "success":
        res2["warnings"] = [
            "Beberapa pertemuan 3 JP dibagi menjadi 2 JP + 1 JP pada hari yang sama agar muat ke slot sekolah."
        ]
        return res2

    return {
        "status": "failed",
        "message": res2["message"],
        "rows": [],
        "warnings": []
    }