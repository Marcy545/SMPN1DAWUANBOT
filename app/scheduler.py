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
# 1. KONVERSI WAKTU & ATURAN PEMBAGIAN PERTEMUAN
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


def meeting_bounds(jp):
    """
    Mengembalikan (jumlah_hari_pertemuan, min_jp_per_hari, max_jp_per_hari):
    - 1 JP -> (1 hari, 1, 1)
    - 2 JP -> (1 hari, 2, 2)
    - 3 JP -> (1 hari, 3, 3)
    - 4 JP -> (2 hari, 2, 2) -> [2, 2]
    - 5 JP -> (2 hari, 2, 3) -> [3, 2]
    - 6 JP -> (2 hari, 3, 3) -> [3, 3]
    """
    if jp <= 0:
        return 0, 0, 0
    days = math.ceil(jp / 3)
    return days, jp // days, math.ceil(jp / days)


def split_meetings(jp):
    days, min_d, max_d = meeting_bounds(jp)
    if days == 0:
        return []
    rem = jp - min_d * days
    return [max_d] * rem + [min_d] * (days - rem)


# =========================================================
# 2. NORMALISASI SLOT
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


def _build_slot_structures(slots):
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

    conflict_pairs = []
    for i in range(total_slots):
        for j in range(i + 1, total_slots):
            if flat_slots[i]["day_idx"] == flat_slots[j]["day_idx"]:
                if overlaps(flat_slots[i]["start"], flat_slots[i]["end"],
                            flat_slots[j]["start"], flat_slots[j]["end"]):
                    conflict_pairs.append((i, j))

    return day_names, flat_slots, day_slot_indices, total_slots, conflict_pairs


# =========================================================
# 3. SOLVER UTAMA: CP-SAT MATRIKS SLOT BEBAS SIMETRI
# =========================================================
def _solve_matrix_cpsat(
    assignments,
    slots,
    seed,
    allow_split_3_same_day,
    time_limit_sec=15.0,
):
    day_names, flat_slots, day_slot_indices, total_slots, conflict_pairs = _build_slot_structures(slots)
    num_days = len(day_names)
    num_assign = len(assignments)

    model = cp_model.CpModel()
    rng = random.Random(seed)

    teacher_jp = defaultdict(int)
    class_jp = defaultdict(int)
    for a in assignments:
        jp = int(a["jp"])
        teacher_jp[int(a["kode"])] += jp
        class_jp[a["kelas"].strip().lower()] += jp

    assign_order = list(range(num_assign))
    rng.shuffle(assign_order)
    assign_order.sort(
        key=lambda idx: (
            -max(teacher_jp[int(assignments[idx]["kode"])], class_jp[assignments[idx]["kelas"].strip().lower()]),
            -(teacher_jp[int(assignments[idx]["kode"])] + class_jp[assignments[idx]["kelas"].strip().lower()]),
            -int(assignments[idx]["jp"]),
        )
    )

    x = {}
    y = {}

    teacher_at_slot = defaultdict(list)
    class_at_slot = defaultdict(list)
    class_subj_at_day = defaultdict(list)

    for a_idx in assign_order:
        a = assignments[a_idx]
        jp = int(a["jp"])
        kode = int(a["kode"])
        kelas_k = a["kelas"].strip().lower()
        mapel_k = a["mapel"].strip().lower()
        req_days, min_day_jp, max_day_jp = meeting_bounds(jp)

        all_x_for_a = []
        all_y_for_a = []

        for d_idx in range(num_days):
            d_slots = day_slot_indices[d_idx]
            yd = model.NewBoolVar(f"y_{a_idx}_{d_idx}")
            y[(a_idx, d_idx)] = yd
            all_y_for_a.append(yd)
            class_subj_at_day[(kelas_k, mapel_k, d_idx)].append(yd)

            day_x = []
            day_starts = []

            for pos, s_idx in enumerate(d_slots):
                xs = model.NewBoolVar(f"x_{a_idx}_{s_idx}")
                x[(a_idx, s_idx)] = xs
                day_x.append(xs)
                all_x_for_a.append(xs)
                teacher_at_slot[(kode, s_idx)].append(xs)
                class_at_slot[(kelas_k, s_idx)].append(xs)

                # Menyambung berdasarkan urutan jam_ke (boleh melintasi jam istirahat)
                if pos == 0:
                    is_contiguous_from_prev = False
                else:
                    prev_slot = flat_slots[d_slots[pos - 1]]
                    curr_slot = flat_slots[s_idx]
                    is_contiguous_from_prev = (curr_slot["jam_ke"] == prev_slot["jam_ke"] + 1)

                if not is_contiguous_from_prev:
                    day_starts.append(xs)
                else:
                    prev_xs = x[(a_idx, d_slots[pos - 1])]
                    st = model.NewBoolVar(f"st_{a_idx}_{s_idx}")
                    model.Add(st >= xs - prev_xs)
                    model.Add(st <= xs)
                    model.Add(st <= 1 - prev_xs)
                    day_starts.append(st)

            day_jp_sum = sum(day_x)
            day_runs_sum = sum(day_starts)

            model.Add(day_jp_sum >= min_day_jp * yd)
            model.Add(day_jp_sum <= max_day_jp * yd)

            # Tahap 1: 1 blok jam_ke utuh per hari pertemuan
            # Tahap 2: pertemuan 3 JP boleh terbagi 2 blok (2 JP + 1 JP) di hari yang sama,
            # sedangkan pertemuan 1 JP atau 2 JP tetap 1 blok utuh.
            model.Add(day_runs_sum >= yd)
            if allow_split_3_same_day and max_day_jp >= 3:
                model.Add(day_runs_sum <= day_jp_sum - yd)
            else:
                model.Add(day_runs_sum == yd)

        model.Add(sum(all_x_for_a) == jp)
        model.Add(sum(all_y_for_a) == req_days)

    for vars_list in class_subj_at_day.values():
        if len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    for (kode, _s_idx), vars_list in teacher_at_slot.items():
        if not vars_list:
            continue
        if teacher_jp[kode] == total_slots:
            model.AddExactlyOne(vars_list)
        elif len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    for (kelas_k, _s_idx), vars_list in class_at_slot.items():
        if not vars_list:
            continue
        if class_jp[kelas_k] == total_slots:
            model.AddExactlyOne(vars_list)
        elif len(vars_list) > 1:
            model.AddAtMostOne(vars_list)

    for s1, s2 in conflict_pairs:
        for kode in teacher_jp:
            v1 = teacher_at_slot.get((kode, s1), [])
            v2 = teacher_at_slot.get((kode, s2), [])
            if v1 and v2:
                model.Add(sum(v1) + sum(v2) <= 1)
        for kelas_k in class_jp:
            v1 = class_at_slot.get((kelas_k, s1), [])
            v2 = class_at_slot.get((kelas_k, s2), [])
            if v1 and v2:
                model.Add(sum(v1) + sum(v2) <= 1)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_sec)
    solver.parameters.num_search_workers = 1
    solver.parameters.randomize_search = True
    safe_seed = (int(seed) if seed is not None else random.randint(1, 2_000_000_000)) % 2_147_483_647
    solver.parameters.random_seed = max(1, safe_seed)

    status = solver.Solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placed = []
        for a_idx, a in enumerate(assignments):
            jp = int(a["jp"])
            kode = int(a["kode"])
            for s_idx, s in enumerate(flat_slots):
                if solver.BooleanValue(x[(a_idx, s_idx)]):
                    placed.append({
                        "hari": s["day"],
                        "waktu": s["waktu"],
                        "kelas": a["kelas"],
                        "nip": a.get("nip", ""),
                        "kode": kode,
                        "guru": a.get("guru", ""),
                        "mapel": a["mapel"],
                        "jam_ke": s["jam_ke"],
                        "jumlah_jam": jp
                    })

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
            "message": "Tidak ada solusi yang memenuhi seluruh batasan pada tahap ini.",
            "rows": []
        }

    return {
        "status": "failed",
        "message": "Batas waktu optimasi CP-SAT tercapai sebelum solusi ditemukan.",
        "rows": []
    }


# =========================================================
# 4. ENTRY POINT UTAMA (2 TAHAP: UTUH LALU PECAH 2+1 HARI SAMA)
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
        req_days, _, _ = meeting_bounds(jp)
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
    res1 = _solve_matrix_cpsat(
        assignments,
        slots,
        seed=seed,
        allow_split_3_same_day=False,
        time_limit_sec=10.0,
    )
    if res1["status"] == "success":
        res1["warnings"] = []
        return res1

    # TAHAP 2: Pertemuan 3 JP boleh dibagi 2 JP + 1 JP di hari yang sama (tidak pernah beda hari)
    res2 = _solve_matrix_cpsat(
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
        "message": (
            "Kombinasi penugasan saat ini tidak memiliki solusi bebas bentrok "
            "(periksa kemungkinan guru yang mengajar terlalu banyak kelas penuh secara bersamaan)."
        ),
        "rows": [],
        "warnings": []
    }