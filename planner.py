# planner.py
import config as C

def build_targets(resolved):
    warnings = list(resolved.get("warnings", []))
    kode, mapel = resolved.get("kode"), resolved.get("mapel")

    # 1. Validasi Guru
    if not kode:
        return {"status": "needs_clarification", "message": "Guru belum dikenali. Sebutkan nama atau NIP guru.", "warnings": warnings}

    asg_guru = C.penugasan_guru(kode, mapel)
    nama = C.GURU.get(kode, {}).get("nama", kode)
    
    if not asg_guru:
        return {"status": "error", "message": f"Guru {nama} tidak memiliki beban tugas mengajar di sistem Master.", "warnings": warnings}

    # 2. Validasi Mapel
    daftar_mapel = sorted({a["mapel"] for a in asg_guru})
    if not mapel:
        if len(daftar_mapel) == 1:
            mapel = daftar_mapel[0]
        else:
            return {"status": "needs_clarification", "message": f"{nama} mengajar lebih dari 1 mapel. Mohon sebutkan mapelnya.", "options": daftar_mapel, "warnings": warnings}
            
    # Sinkronisasi dengan Master Penugasan (Jika ada beda jam per kelas spesifik)
    master_jp = {}
    for a in asg_guru:
        if a["mapel"] == mapel:
            for k, jp in zip(a["kelas"], a["jp_per_kelas"]):
                master_jp[k] = jp

    # 3. Validasi Kelas (Tunggal, 5 Kelas Angkatan, atau Seluruh Kelas)
    # Jika admin tidak menyebutkan kelas sama sekali, ambil semua kelas penugasan guru tersebut
    kelas = resolved.get("kelas") or list(master_jp)
    kelas = sorted(set(kelas), key=C.KELAS.index)
    
    # Cek jika ada kelas yang diminta tapi bukan penugasan resmi guru tersebut
    di_luar = [k for k in kelas if k not in master_jp]
    if di_luar:
        warnings.append(f"Catatan: Kelas {', '.join(di_luar)} sebenarnya bukan penugasan resmi {nama} di sistem Master.")

    # 4. AUTO-KOREKSI JAM PELAJARAN (JP) BERDASARKAN MASTER KURIKULUM
    # Ambil standar jam mapel dari config.py (Misal: MTK = 5, B.Indo = 6)
    std_mapel = C.MAPEL_JP.get(mapel, 2) 
    
    # Hitung target seharusnya menurut sistem
    quotas_standar = {k: master_jp.get(k, std_mapel) for k in kelas}
    total_standar = sum(quotas_standar.values())

    total_req = resolved.get("total_jp")
    
    # Jika admin menginput jam, tapi tidak cocok dengan hitungan master kurikulum
    if total_req and total_req != total_standar:
        warnings.append(f"Auto-Koreksi: Anda meminta {total_req} JP. Sistem mengubahnya jadi {total_standar} JP menyesuaikan standar kurikulum ({std_mapel} JP untuk {len(kelas)} kelas).")
        quotas = quotas_standar
    else:
        # Jika admin menginput jam yang pas, ATAU admin tidak nyebut jam sama sekali (otomatis pakai standar)
        quotas = quotas_standar

    return {"status": "ok", "kode": kode, "mapel": mapel, "quotas": quotas, "warnings": warnings}