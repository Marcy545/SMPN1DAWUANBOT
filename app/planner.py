def validate_assignments(master):
    teachers = {int(g["kode"]): g for g in master.get("guru", []) if str(g.get("kode", "")).strip()}
    subjects = set((master.get("mapel_jp") or {}).keys())
    classes = set(master.get("kelas", []))
    assignments = master.get("penugasan", [])
    if not assignments:
        return {"status": "failed", "message": "Sheet Penugasan masih kosong. Input penugasan guru melalui Telegram terlebih dahulu."}
    seen = set()
    clean = []
    for i, a in enumerate(assignments, start=2):
        try:
            kode, jp = int(a.get("kode")), int(a.get("jp"))
        except (TypeError, ValueError):
            return {"status": "failed", "message": f"Baris Penugasan {i}: Kode dan JP harus berupa angka."}
        mapel, kelas = str(a.get("mapel", "")).strip(), str(a.get("kelas", "")).strip()
        if kode not in teachers:
            return {"status": "failed", "message": f"Baris Penugasan {i}: kode guru {kode} tidak ditemukan."}
        if mapel not in subjects:
            return {"status": "failed", "message": f"Baris Penugasan {i}: mapel '{mapel}' tidak ditemukan."}
        if kelas not in classes:
            return {"status": "failed", "message": f"Baris Penugasan {i}: kelas '{kelas}' tidak ditemukan."}
        if jp < 1 or jp > 10:
            return {"status": "failed", "message": f"Baris Penugasan {i}: JP harus 1–10."}
        key = (kode, mapel.lower(), kelas.lower())
        if key in seen:
            return {"status": "failed", "message": f"Penugasan ganda untuk kode {kode}, {mapel}, {kelas}. Hapus duplikasi sebelum plotting."}
        seen.add(key)
        teacher = teachers[kode]
        clean.append({"kode": kode, "nip": str(teacher.get("nip") or ""), "guru": teacher.get("nama", ""),
                      "mapel": mapel, "kelas": kelas, "jp": jp})
    return {"status": "success", "assignments": clean,
            "summary": {"total_penugasan": len(clean), "total_jp": sum(x["jp"] for x in clean),
                        "total_guru": len({x['kode'] for x in clean}),
                        "total_kelas": len({x['kelas'] for x in clean})}}
