# Bot SMPN 1 Dawuan — v4 (Admin tunggal + Guru terverifikasi NIP)

Telegram Bot + Google Apps Script (GAS) + Google Sheets + Python FastAPI.
Revisi ini **menambahkan** sistem hak akses dan antarmuka menu; mekanisme penjadwalan yang sudah ada
(`/inputpenugasan`, `/konfirmasi`, `/autoplot`, `/cek`, `/hapus`, `/autoabsen`, `/absensi`) tetap berjalan.

## Isi paket

| Berkas | Keterangan |
| --- | --- |
| `Code.gs` | Seluruh logika bot di GAS: login Admin, verifikasi NIP, sesi, menu, callback tombol, notifikasi, absensi |
| `Integrasi_ke_Bot_v4_Admin_Guru.xlsx` | Workbook (data lama utuh) + sheet `AkunGuru`, `PengaturanNotifikasi`, `LogNotifikasi` dengan validasi |
| `app/main.py` | Backend FastAPI. Baru: parameter `kode` (guru terautentikasi) dan `now` pada `/auto-absensi`; `spacy` opsional |
| `app/absensi.py` | Ekstraksi status siswa dari kalimat guru (diperbaiki, lihat "Perubahan") |
| `app/config.py`, `normalizer.py`, `planner.py`, `scheduler.py` | Tidak berubah secara fungsi (disalin dari kode sebelumnya) |
| `requirements.txt` | Dependensi backend |
| `tests/` | Uji otomatis backend (pytest) dan simulasi Telegram+Sheets untuk `Code.gs` (Node) — lihat `TESTING.md` |

`trainer.py`, `data/ner_train.jsonl`, dan `app/model_nlp/` tidak berubah dan tidak disertakan.

## Alur pengguna

| Kondisi | Respons bot |
| --- | --- |
| Admin pertama kali `/start` | Meminta password Admin |
| Password benar | Membuka menu Admin dan menyimpan sesi (tetap aktif) |
| Admin `/start` lagi | Langsung menu Admin |
| Admin `/logout` | Mengakhiri sesi |
| Guru pertama kali `/start` | Meminta NIP → menampilkan nama + tombol **Ya, benar / Bukan saya** |
| Guru sudah terdaftar | Langsung menu Guru |

**Menu Admin:** Kelola Guru · Penugasan Guru · Generate Jadwal · Seluruh Jadwal · Rekap Absensi · Pengaturan
**Menu Guru:** Absensi Siswa · Jadwal Mengajar · Notifikasi · Profil Saya

### Absensi (Guru)
Kirim satu kalimat, atau pilih kelas dari menu **Absensi Siswa**:

```
Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir
```

Bot menampilkan draf (jumlah Hadir/Izin/Sakit/Alpa/Total, nama per status, peringatan nama tidak cocok/ambigu)
dengan tombol **Simpan Absensi**, **Ubah Data** (ketuk nama untuk mengganti status Hadir→Izin→Sakit→Alpa), **Batal**.
Draf berlaku 30 menit. Data baru masuk sheet `Absensi` setelah **Simpan**. Menyimpan sesi yang sama (kelas+mapel+jam mulai,
tanggal sama) **menggantikan** catatan lama, bukan menggandakan. Alur 5 tahap berbasis NISN tetap ada: `/absensi`.

### Notifikasi (Guru)
Time-driven trigger tiap 5 menit membaca sheet `Penjadwalan`:
- **Pengingat jadwal** X menit sebelum kelas (5/10/15 via tombol, atau `/pengingat 1–60`), berisi kelas, mapel, waktu, alokasi JP, tombol *Lihat Jadwal Mengajar*.
- **Pengingat absensi** saat kelas dimulai, berisi jumlah siswa dan tombol *Isi Absensi Siswa <kelas>*.
- Hanya jadwal guru yang bersangkutan; tidak dobel (dicatat di `LogNotifikasi`); jendela pengingat tetap berlaku bila trigger terlambat.

## Pemasangan

### 1. Backend (Render/hosting Python)
```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```
Opsional: environment `BACKEND_API_KEY` (GAS mengirimnya sebagai header `X-API-Key`). Letakkan `model_nlp/` di `app/` bila memakai NER;
tanpa model, backend memakai regex (`/health` menampilkan `ner_loaded`).
Backend **tidak** menangani autentikasi Telegram; hak akses diperiksa di GAS sebelum request dikirim.

### 2. Spreadsheet
Unggah `Integrasi_ke_Bot_v4_Admin_Guru.xlsx` ke Google Drive → buka sebagai Google Sheets. **Isi kolom NIP semua guru**
(saat ini 5 dari 27 guru belum punya NIP, sehingga tidak bisa verifikasi). Isi sheet `Siswa` dengan data kelas (kolom Kelas format `7A`).

### 3. Google Apps Script
Buat project, tempel `Code.gs`, **Project Settings → Time zone = (GMT+07:00) Asia/Jakarta**, lalu isi *Script Properties*:

| Property | Isi |
| --- | --- |
| `BOT_TOKEN` | Token dari @BotFather (token lama yang pernah dibagikan sebaiknya diganti) |
| `SPREADSHEET_ID` | ID Google Sheets |
| `APPS_SCRIPT_URL` | URL Web App hasil deploy |
| `BACKEND_URL` | URL backend, tanpa `/` di akhir |
| `BACKEND_API_KEY` | (opsional) sama dengan di backend |
| `ADMIN_INITIAL_PASSWORD` | Password Admin sementara, **min. 10 karakter** — otomatis dihapus setelah di-hash |
| `ADMIN_CHAT_ID` | Telegram Chat ID Admin (lihat di bawah) |

Jalankan dari editor, berurutan, satu kali masing-masing:
1. `initializeBot()` — membuat sheet sistem bila belum ada
2. `setupAdminPasswordHash()` — menyimpan **hash** (salted) ke `ADMIN_PASSWORD_HASH`, menghapus password teks, mencabut sesi lama
3. Deploy → *New deployment* → Web app (Execute as: Me, Access: Anyone) → salin URL ke `APPS_SCRIPT_URL`
4. `setWebhook()`
5. `installNotificationTrigger()` — pengingat tiap 5 menit
6. (opsional) trigger `pingBackend` tiap 10 menit agar backend tidak tidur

> Setiap perubahan kode baru aktif setelah **Deploy → Manage deployments → New version**.

### 4. Menetapkan Admin
Pilih salah satu:
- **A.** Isi `ADMIN_CHAT_ID` dengan Chat ID Anda (mis. dari @userinfobot), lalu kirim `/start` ke bot dan masukkan password.
- **B.** Biarkan `ADMIN_CHAT_ID` kosong, kirim `/login` ke bot dari akun Admin dan masukkan password. Chat ID tersebut otomatis menjadi satu-satunya Admin; `/login` dari akun lain sesudahnya tidak berefek.

Mengganti password: isi lagi `ADMIN_INITIAL_PASSWORD`, jalankan `setupAdminPasswordHash()` (semua sesi lama otomatis dicabut).
Mencabut sesi Admin kapan saja: jalankan `revokeAllAdminSessions()`.
Akun Admin tidak dipakai sebagai akun Guru; gunakan akun Telegram terpisah untuk menguji menu Guru.

## Keamanan
- Satu Chat ID Admin; password disimpan sebagai hash di Script Properties (bukan di Excel); pesan password otomatis dihapus dari chat.
- Pembatasan percobaan: 5 gagal/chat dan 20 gagal total per 15 menit untuk password; 8 percobaan NIP per 15 menit.
- Setiap perintah dan tombol administratif memeriksa sesi Admin (`isAdmin_`) — termasuk callback inline. Guru yang menekan tombol Admin ditolak.
- Satu NIP hanya dapat terhubung ke satu akun Telegram; Admin dapat mencabut dengan `/cabutguru KODE`.
- Bot hanya melayani chat pribadi (pesan grup diabaikan).
- Catatan: NIP bukan bukti identitas yang kuat (bisa diketahui orang lain). Bila perlu, perketat dengan persetujuan Admin atau kode verifikasi.

## Perintah
**Admin:** `/start` `/menu` `/logout` `/inputpenugasan …` `/konfirmasi` `/batal` `/penugasan` `/hapuspenugasan KODE|MAPEL|KELAS` `/autoplot` `/cek KODE` `/hapus KODE` `/guru` `/cabutguru KODE` `/nip NIP` `/input` `/format`
**Guru:** `/start` `/menu` `/jadwal` `/profil` `/notifikasi` `/notif_on` `/notif_off` `/pengingat N` `/absensi` `/autoabsen …` `/simpan` `/batal`

## Perubahan dari versi sebelumnya
- Menu Admin disesuaikan (Kelola Guru, Penugasan Guru, Generate Jadwal [dengan konfirmasi], Seluruh Jadwal [per hari/kelas], Rekap Absensi [hari ini/semua], Pengaturan); menu Guru memakai tombol inline untuk jadwal, notifikasi, dan absensi.
- Absensi: draf + tombol (sebelumnya hanya `/simpan`), tombol Ubah per siswa, penggantian catatan duplikat, label **Alpa** (data lama `Alfa` tetap terbaca).
- Pencocokan nama siswa: nama lengkap → semua kata cocok → awalan → typo 1 huruf; nama kembar (mis. dua "Andi") **tidak ditebak**, ditandai ambigu.
- Backend `/auto-absensi`: menerima `kode` guru terautentikasi (tidak lagi menempelkan nama guru ke kalimat) dan `now` dari GAS; `pilih_slot` kini menggabungkan JP berurutan dari awal sesi (sebelumnya jam mulai salah bila tepat di JP tengah); parser status menangani `7A`, `ijin`, "Andi izin dan Rina sakit", "tanpa keterangan".
- Notifikasi: jendela pengingat tidak lagi 5 menit sempit; kunci `LockService` mencegah trigger tumpang tindih; pesan panjang dipecah, bukan dipotong.
- Hash password: salted + iterasi (hash lama SHA-256 polos tetap diterima).

## Batasan yang perlu diketahui
- Guru tanpa NIP di sheet `Guru` tidak dapat mendaftar sampai NIP diisi.
- Bot Telegram hanya dapat mengirim pesan pribadi ke guru yang sudah menekan `/start`.
- Trigger GAS tidak presisi ke menit; pengingat dapat datang beberapa menit lebih lambat.
- Cold start backend gratis (Render) bisa belasan detik pada permintaan pertama; GAS mencoba ulang sekali.
