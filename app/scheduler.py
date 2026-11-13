
import random
import re
from collections import defaultdict


# =========================================================
# 1. KONVERSI WAKTU
# =========================================================

def to_minutes(value):
    """
    Mengubah waktu HH.MM atau HH:MM menjadi menit.
    Contoh:
    07.40 -> 460
    08:20 -> 500
    """
    if isinstance(value, (int, float)):
        return int(value)

    text = str(value).strip()

    match = re.fullmatch(
        r"(\d{1,2})[.:](\d{2})",
        text
    )

    if not match:
        raise ValueError(f"Format waktu tidak valid: {value}")

    hour = int(match.group(1))
    minute = int(match.group(2))

    if hour > 23 or minute > 59:
        raise ValueError(f"Waktu di luar batas: {value}")

    return hour * 60 + minute


def parse_interval(value):
    """
    Mengubah:
    07.40-08.20
    menjadi:
    (460, 500)
    """
    if isinstance(value, (tuple, list)) and len(value) == 2:
        start = to_minutes(value[0])
        end = to_minutes(value[1])
    else:
        parts = re.split(r"\s*[-–]\s*", str(value).strip())

        if len(parts) != 2:
            raise ValueError(
                f"Format interval tidak valid: {value}"
            )

        start = to_minutes(parts[0])
        end = to_minutes(parts[1])

    if end <= start:
        raise ValueError(
            f"Waktu selesai harus setelah waktu mulai: {value}"
        )

    return start, end


# =========================================================
# 2. PEMBAGIAN JUMLAH JP
# =========================================================

def chunks(jp):
    """
    Membagi jumlah JP menjadi blok 2 atau 3 JP.

    Contoh:
    2 -> [2]
    3 -> [3]
    4 -> [2, 2]
    5 -> [3, 2]
    6 -> [3, 3]
    7 -> [3, 2, 2]
    8 -> [3, 3, 2]
    """
    jp = int(jp)

    if jp < 1:
        raise ValueError("Jumlah JP harus minimal 1.")

    if jp == 1:
        return [1]

    result = []

    while jp > 0:
        if jp == 4:
            result.extend([2, 2])
            break

        if jp == 5:
            result.extend([3, 2])
            break

        if jp >= 6:
            result.append(3)
            jp -= 3
        else:
            result.append(jp)
            break

    return result


# =========================================================
# 3. NORMALISASI SLOT JADWAL
# =========================================================

def normalise_slots(slots_by_day):
    """
    Mendukung dua format:

    Format dictionary:
    {
        "Senin": [
            {"jam_ke": 1, "waktu": "07.40-08.20"}
        ]
    }

    Format list:
    [
        {
            "hari": "Senin",
            "jam_ke": 1,
            "waktu": "07.40-08.20"
        }
    ]
    """
    grouped = defaultdict(list)

    if isinstance(slots_by_day, dict):
        for hari, slots in slots_by_day.items():
            for slot in slots:
                grouped[str(hari)].append(slot)

    elif isinstance(slots_by_day, list):
        for slot in slots_by_day:
            hari = slot.get("hari")

            if not hari:
                raise ValueError(
                    "Slot tidak memiliki informasi hari."
                )

            grouped[str(hari)].append(slot)

    else:
        raise ValueError(
            "Format slots harus berupa list atau dictionary."
        )

    result = {}

    for hari, slots in grouped.items():
        normalised = []
        used_jam = set()

        for slot in slots:
            jam_ke = int(slot.get("jam_ke"))

            waktu = (
                slot.get("waktu")
                or slot.get("jam")
                or slot.get("interval")
            )

            if not waktu:
                raise ValueError(
                    f"Waktu slot tidak ditemukan: {hari}, jam {jam_ke}"
                )

            start, end = parse_interval(waktu)

            if jam_ke in used_jam:
                raise ValueError(
                    f"Jam ke-{jam_ke} duplikat pada hari {hari}."
                )

            used_jam.add(jam_ke)

            normalised.append({
                "hari": hari,
                "jam_ke": jam_ke,
                "waktu": f"{start // 60:02d}.{start % 60:02d}-"
                         f"{end // 60:02d}.{end % 60:02d}",
                "start": start,
                "end": end
            })

        normalised.sort(key=lambda x: x["jam_ke"])

        result[hari] = normalised

    return result


# =========================================================
# 4. MEMBENTUK BLOK PENUGASAN
# =========================================================

def build_blocks(assignments):
    """
    Mengubah setiap penugasan menjadi beberapa blok JP.
    Satu blok nantinya ditempatkan dalam slot berurutan.
    """
    blocks = []

    for index, assignment in enumerate(assignments):
        jp = int(assignment.get("jp", 0))

        if jp < 1:
            raise ValueError(
                f"JP tidak valid pada penugasan ke-{index + 1}."
            )

        kode = assignment.get("kode")
        guru = assignment.get("guru")
        mapel = assignment.get("mapel")
        kelas = assignment.get("kelas")

        if kode is None or not guru or not mapel or not kelas:
            raise ValueError(
                f"Data penugasan tidak lengkap pada baris "
                f"{index + 1}."
            )

        for bagian, jumlah_jp in enumerate(chunks(jp), start=1):
            blocks.append({
                "assignment_id": index,
                "bagian": bagian,
                "kode": int(kode),
                "guru": str(guru).strip(),
                "mapel": str(mapel).strip(),
                "kelas": str(kelas).strip(),
                "jp": jumlah_jp
            })

    return blocks


# =========================================================
# 5. PEMERIKSAAN KONFLIK
# =========================================================

def overlaps(start_a, end_a, start_b, end_b):
    """
    Memeriksa apakah dua interval waktu bertumpang tindih.
    """
    return start_a < end_b and start_b < end_a


def conflicts(row, occupied):
    """
    Mencegah:
    1. Guru mengajar dua kelas pada waktu bersamaan.
    2. Kelas menerima dua mata pelajaran pada waktu bersamaan.
    """
    for existing in occupied:
        if existing["hari"] != row["hari"]:
            continue

        same_time = overlaps(
            row["start"],
            row["end"],
            existing["start"],
            existing["end"]
        )

        if not same_time:
            continue

        same_teacher = (
            int(row["kode"]) == int(existing["kode"])
        )

        same_class = (
            row["kelas"].strip().lower()
            == existing["kelas"].strip().lower()
        )

        if same_teacher or same_class:
            return True

    return False


# =========================================================
# 6. MENCARI KANDIDAT SLOT
# =========================================================

def candidates_for(day, slots, size):
    """
    Mencari slot berurutan dengan jumlah JP sesuai kebutuhan.

    Blok tidak boleh melewati:
    - Jam kosong.
    - Istirahat.
    - Perubahan waktu yang tidak berkesinambungan.
    """
    candidates = []

    if size < 1:
        return candidates

    for start_index in range(len(slots)):
        selected = slots[start_index:start_index + size]

        if len(selected) != size:
            continue

        valid = True

        for i in range(1, len(selected)):
            previous = selected[i - 1]
            current = selected[i]

            consecutive_jam = (
                current["jam_ke"] == previous["jam_ke"] + 1
            )

            continuous_time = (
                current["start"] == previous["end"]
            )

            if not consecutive_jam or not continuous_time:
                valid = False
                break

        if not valid:
            continue

        candidates.append({
            "hari": day,
            "slots": selected,
            "start": selected[0]["start"],
            "end": selected[-1]["end"]
        })

    return candidates


# =========================================================
# 7. MEMBENTUK HASIL PENJADWALAN
# =========================================================

def make_rows(block, candidate):
    """
    Mengubah blok penugasan menjadi baris jadwal.
    """
    rows = []

    for slot in candidate["slots"]:
        rows.append({
            "hari": candidate["hari"],
            "jam_ke": slot["jam_ke"],
            "waktu": slot["waktu"],
            "kode": block["kode"],
            "guru": block["guru"],
            "mapel": block["mapel"],
            "kelas": block["kelas"],
            "jp": 1,
            "start": slot["start"],
            "end": slot["end"]
        })

    return rows


# =========================================================
# 8. VALIDASI KANDIDAT
# =========================================================

def candidate_is_valid(block, candidate, occupied):
    """
    Memastikan seluruh slot dalam satu kandidat
    tidak bertabrakan dengan jadwal yang sudah terisi.
    """
    rows = make_rows(block, candidate)

    temporary = []

    for row in rows:
        if conflicts(row, occupied + temporary):
            return False

        temporary.append(row)

    return True


# =========================================================
# 9. PENJADWALAN GLOBAL
# =========================================================

def plot_all(
    assignments,
    slots_by_day,
    seed=None,
    attempts=80
):
    """
    Penjadwalan seluruh penugasan menggunakan
    backtracking dan MRV.

    Parameter:
    - assignments: daftar penugasan guru.
    - slots_by_day: slot waktu setiap hari.
    - seed: seed pengacakan.
    - attempts: faktor batas pencarian.

    Output:
    - success: seluruh penugasan berhasil dijadwalkan.
    - failed: tidak ditemukan solusi dalam batas pencarian.
    """

    if not assignments:
        return {
            "status": "failed",
            "message": "Tidak ada data penugasan.",
            "warnings": []
        }

    if not isinstance(attempts, int) or attempts < 1:
        return {
            "status": "failed",
            "message": "Nilai attempts harus bilangan bulat positif.",
            "warnings": []
        }

    rng = random.Random(seed)

    try:
        slots = normalise_slots(slots_by_day)
        blocks = build_blocks(assignments)

    except (ValueError, TypeError) as exc:
        return {
            "status": "failed",
            "message": str(exc),
            "warnings": []
        }

    if not slots:
        return {
            "status": "failed",
            "message": "Slot jadwal tidak tersedia.",
            "warnings": []
        }

    # Membentuk seluruh kemungkinan penempatan.
    candidate_map = {}

    for index, block in enumerate(blocks):
        candidates = []

        for hari, day_slots in slots.items():
            candidates.extend(
                candidates_for(hari, day_slots, block["jp"])
            )

        if not candidates:
            return {
                "status": "failed",
                "message": (
                    f"Tidak ada slot berurutan untuk "
                    f"{block['guru']} - {block['mapel']} "
                    f"- {block['kelas']} ({block['jp']} JP)."
                ),
                "warnings": []
            }

        candidate_map[index] = candidates

    occupied = []
    assigned = {}
    nodes = 0
    budget_exceeded = False

    max_nodes = max(5000, attempts * 1000)

    # -----------------------------------------------------
    # BACKTRACKING DENGAN MRV
    # -----------------------------------------------------

    def search(remaining):
        nonlocal nodes, budget_exceeded

        if not remaining:
            return True

        if nodes >= max_nodes:
            budget_exceeded = True
            return False

        best_index = None
        best_candidates = None

        # MRV: pilih blok dengan kandidat valid paling sedikit.
        for index in remaining:
            block = blocks[index]

            valid_candidates = [
                candidate
                for candidate in candidate_map[index]
                if candidate_is_valid(
                    block,
                    candidate,
                    occupied
                )
            ]

            if not valid_candidates:
                return False

            if (
                best_candidates is None
                or len(valid_candidates) < len(best_candidates)
            ):
                best_index = index
                best_candidates = valid_candidates

                if len(best_candidates) == 1:
                    break

        rng.shuffle(best_candidates)

        next_remaining = [
            index for index in remaining
            if index != best_index
        ]

        block = blocks[best_index]

        for candidate in best_candidates:
            nodes += 1

            rows = make_rows(block, candidate)

            occupied.extend(rows)
            assigned[best_index] = rows

            if search(next_remaining):
                return True

            # Mengembalikan kondisi sebelum mencoba kandidat lain.
            del occupied[-len(rows):]
            assigned.pop(best_index, None)

            if budget_exceeded:
                return False

        return False

    success = search(list(range(len(blocks))))

    # -----------------------------------------------------
    # HASIL
    # -----------------------------------------------------

    if not success:
        if budget_exceeded:
            message = (
                "Batas pencarian tercapai sebelum seluruh "
                "jadwal berhasil disusun. Coba tingkatkan "
                "attempts atau periksa distribusi penugasan."
            )
        else:
            message = (
                "Tidak ditemukan kombinasi jadwal yang "
                "memenuhi seluruh batasan. Periksa konflik "
                "guru, kelas, dan ketersediaan slot."
            )

        return {
            "status": "failed",
            "message": message,
            "warnings": [],
            "diagnostics": {
                "total_blok": len(blocks),
                "node_diperiksa": nodes,
                "batas_pencarian": max_nodes
            }
        }

    # Menggabungkan semua hasil berdasarkan urutan blok.
    result_rows = []

    for index in range(len(blocks)):
        result_rows.extend(assigned[index])

    # Mengurutkan hasil berdasarkan hari dan jam.
    day_order = {
        hari: index
        for index, hari in enumerate(slots.keys())
    }

    result_rows.sort(
        key=lambda row: (
            day_order.get(row["hari"], 999),
            row["jam_ke"],
            row["kelas"]
        )
    )

    total_jp = len(result_rows)

    return {
        "status": "success",
        "rows": result_rows,
        "summary": {
            "total_penugasan": len(assignments),
            "total_blok": len(blocks),
            "total_jp": total_jp,
            "total_guru": len({
                block["kode"] for block in blocks
            }),
            "total_kelas": len({
                block["kelas"].lower() for block in blocks
            }),
            "total_hari_terpakai": len({
                row["hari"] for row in result_rows
            })
        },
        "warnings": [],
        "diagnostics": {
            "node_diperiksa": nodes,
            "batas_pencarian": max_nodes
        }
    }
