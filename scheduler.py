# scheduler.py
import random
import config as C

def is_conflict(hari, waktu, nip, kelas, current_schedules):
    """Mengecek apakah ada bentrok pada jam dan hari tertentu."""
    for j in current_schedules:
        if j["hari"] == hari and j["waktu"] == waktu:
            if j["nip"] == nip or j["kelas"] == kelas:
                return True
    return False

def get_chunks(total_jp):
    """
    Memecah total JP menjadi blok jam berurutan (maksimal 3 jam berturut-turut agar siswa tidak jenuh).
    """
    if total_jp == 6: return [3, 3]
    if total_jp == 5: return [3, 2] 
    if total_jp == 4: return [2, 2]
    if total_jp == 3: return [3]
    if total_jp == 2: return [2]
    if total_jp == 1: return [1]
    
    # Fallback untuk beban jam tak terduga (di atas 6 JP)
    chunks = []
    while total_jp > 0:
        if total_jp >= 3:
            chunks.append(3)
            total_jp -= 3
        elif total_jp == 2:
            chunks.append(2)
            total_jp -= 2
        else:
            chunks.append(1)
            total_jp -= 1
    return chunks

def plot(kode, mapel, quotas, existing=None, seed=None):
    if seed: random.seed(seed)
    
    schedules = (existing or []) + C.default_schedule_rows()
    results = []
    warnings = []
    
    for kelas, req_jp in quotas.items():
        # 1. Pecah beban JP ke dalam blok berurutan (Contoh: 5 JP -> [3, 2])
        chunks = get_chunks(req_jp)
        random.shuffle(chunks) # Acak urutan blok agar tidak selalu [3, 2], bisa [2, 3]
        
        hari_list = list(C.SLOTS.keys())
        random.shuffle(hari_list)
        
        terplot = 0
        
        for chunk in chunks:
            chunk_plotted = False
            
            # 2. Cari hari yang memiliki kapasitas berurutan sebanyak nilai chunk (misal: butuh 3 berurutan)
            for hari in hari_list:
                slots = C.SLOTS[hari]
                
                # Cari semua kemungkinan indeks waktu berurutan di hari tersebut
                # Jika hari ini punya 8 slot dan kita butuh 3 berurutan, batas awal pencarian adalah indeks ke-5.
                start_indices = list(range(len(slots) - chunk + 1))
                random.shuffle(start_indices)
                
                for start_idx in start_indices:
                    is_free = True
                    # Ambil paket slot waktu secara berurutan sesuai ukuran chunk
                    block_slots = slots[start_idx : start_idx + chunk]
                    
                    # 3. Validasi: Apakah di paket waktu ini ada yang bentrok?
                    for waktu in block_slots:
                        if is_conflict(hari, waktu, kode, kelas, schedules):
                            is_free = False
                            break
                            
                    # 4. Jika seluruh jam di paket ini AMAN, maka plot semuanya
                    if is_free:
                        for waktu in block_slots:
                            new_plot = {"hari": hari, "waktu": waktu, "nip": kode, "mapel": mapel, "kelas": kelas}
                            results.append(new_plot)
                            schedules.append(new_plot)
                            terplot += 1
                        
                        chunk_plotted = True
                        break # Selesai plot blok ini, hentikan pencarian index waktu
                        
                if chunk_plotted:
                    break # Pindah ke blok (chunk) selanjutnya, cari di hari yang baru
            
            if not chunk_plotted:
                warnings.append(f"Gagal memplot {chunk} JP berurutan untuk {kelas}. Terhalang bentrok atau jadwal kegiatan.")
        
        # Validasi kegagalan plotting per kelas
        if terplot == 0:
            return {"status": "failed", "message": f"Gagal total memplot jadwal {kelas}.", "warnings": warnings}
            
    # Merapikan output berdasarkan urutan hari dan waktu agar cantik saat disajikan ke Google Sheets
    results.sort(key=lambda x: (list(C.SLOTS.keys()).index(x['hari']), C.SLOTS[x['hari']].index(x['waktu'])))
    
    return {
        "status": "success", 
        "rows": results, 
        "summary": {"total_kelas": len(quotas), "total_jp": sum(quotas.values())}, 
        "warnings": warnings, 
        "level": 1
    }