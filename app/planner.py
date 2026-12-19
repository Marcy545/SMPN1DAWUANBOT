from collections import defaultdict

NON_PLOTTED_SUBJECTS = {
    "bk",
    "bp",
    "bp/bk",
    "bimbingan konseling",
    "bimbingan dan konseling",
}


def validate_assignments(master):
    teachers = {
        int(g["kode"]): g
        for g in master.get("guru", [])
        if str(g.get("kode", "")).strip().isdigit()
    }

    subject_map = {}
    for name, std_jp in (master.get("mapel_jp") or {}).items():
        clean_name = str(name).strip()
        if clean_name and int(std_jp) >= 0:
            subject_map[clean_name.lower()] = (clean_name, int(std_jp))

    class_map = {
        str(kelas).strip().lower(): str(kelas).strip()
        for kelas in master.get("kelas", [])
        if str(kelas).strip()
    }

    assignments = master.get("penugasan", [])

    if not assignments:
        return {
            "status": "failed",
            "message": (
                "Sheet Penugasan masih kosong. "
                "Input penugasan guru melalui Telegram terlebih dahulu."
            )
        }

    seen_teacher_assignment = set()
    seen_subject_class = {}
    teacher_totals = defaultdict(int)
    class_totals = defaultdict(int)

    clean = []

    for i, assignment in enumerate(assignments, start=2):
        try:
            kode = int(assignment.get("kode"))
            jp = int(assignment.get("jp"))
        except (TypeError, ValueError):
            return {
                "status": "failed",
                "message": (
                    f"Baris Penugasan {i}: "
                    "Kode guru dan JP harus berupa angka."
                )
            }

        mapel_input = str(assignment.get("mapel", "")).strip()
        kelas_input = str(assignment.get("kelas", "")).strip()

        mapel_key = mapel_input.lower()
        kelas_key = kelas_input.lower()

        if kode not in teachers:
            return {
                "status": "failed",
                "message": (
                    f"Baris Penugasan {i}: "
                    f"Kode guru {kode} tidak ditemukan."
                )
            }

        if jp == 0:
            continue

        if mapel_key not in subject_map:
            return {
                "status": "failed",
                "message": (
                    f"Baris Penugasan {i}: "
                    f"Mapel '{mapel_input}' tidak ditemukan di sheet Mapel."
                )
            }

        if kelas_key not in class_map:
            return {
                "status": "failed",
                "message": (
                    f"Baris Penugasan {i}: "
                    f"Kelas '{kelas_input}' tidak ditemukan di sheet Kelas."
                )
            }

        mapel, expected_jp = subject_map[mapel_key]
        kelas = class_map[kelas_key]

        if jp != expected_jp:
            return {
                "status": "failed",
                "message": (
                    f"Baris Penugasan {i}: JP {mapel} kelas {kelas} "
                    f"tercatat {jp} JP, seharusnya {expected_jp} JP sesuai sheet Mapel."
                )
            }

        teacher_key = (kode, mapel_key, kelas_key)
        if teacher_key in seen_teacher_assignment:
            return {
                "status": "failed",
                "message": (
                    f"Penugasan ganda: guru kode {kode}, "
                    f"mapel {mapel}, kelas {kelas}. "
                    "Periksa Sheet Penugasan."
                )
            }
        seen_teacher_assignment.add(teacher_key)

        subject_class_key = (mapel_key, kelas_key)
        if subject_class_key in seen_subject_class:
            previous_teacher = seen_subject_class[subject_class_key]
            if previous_teacher != kode:
                return {
                    "status": "failed",
                    "message": (
                        f"Konflik penugasan: {mapel} kelas {kelas} "
                        f"terdaftar untuk guru kode {previous_teacher} "
                        f"dan {kode}. Periksa pembagian guru."
                    )
                }
        seen_subject_class[subject_class_key] = kode

        if mapel_key in NON_PLOTTED_SUBJECTS:
            continue

        teacher = teachers[kode]
        teacher_totals[kode] += jp
        class_totals[kelas] += jp

        clean.append({
            "kode": kode,
            "nip": str(teacher.get("nip") or ""),
            "guru": str(teacher.get("nama") or ""),
            "mapel": mapel,
            "kelas": kelas,
            "jp": jp
        })

    slots = master.get("slots") or {}
    if slots:
        total_weekly_slots = sum(len(v) for v in slots.values())
        for kode, total in teacher_totals.items():
            if total > total_weekly_slots:
                nama_guru = teachers[kode].get("nama", f"Kode {kode}")
                return {
                    "status": "failed",
                    "message": (
                        f"Beban guru {nama_guru} ({total} JP) melebihi "
                        f"total slot seminggu ({total_weekly_slots} JP)."
                    )
                }
        for kelas, total in class_totals.items():
            if total > total_weekly_slots:
                return {
                    "status": "failed",
                    "message": (
                        f"Total pelajaran kelas {kelas} ({total} JP) melebihi "
                        f"total slot seminggu ({total_weekly_slots} JP)."
                    )
                }

    return {
        "status": "success",
        "assignments": clean,
        "summary": {
            "total_penugasan": len(clean),
            "total_jp": sum(x["jp"] for x in clean),
            "total_guru": len({x["kode"] for x in clean}),
            "total_kelas": len({x["kelas"] for x in clean})
        }
    }
