# Pengujian

## 1. Uji otomatis (tanpa Telegram sungguhan)

```bash
pip install -r requirements.txt pytest httpx
python -m pytest tests -q                              # backend: 10 uji
uvicorn app.main:app --port 8765 &                     # backend untuk simulasi
node tests/test_gas.js                                 # Code.gs: 74 uji (simulasi Telegram + Google Sheets)
```

`tests/gas_mock.js` memuat `Code.gs` ke dalam sandbox Node dengan tiruan `SpreadsheetApp`, `PropertiesService`, `CacheService`,
`UrlFetchApp` (Telegram dicatat; backend dipanggil sungguhan ke FastAPI), `LockService`, dan jam yang dapat diatur. Data awal dari
workbook (27 guru, kelas, slot). **Ini simulasi:** perilaku API Telegram dan Apps Script yang sebenarnya (kuota, latensi, format
tampilan sel) tetap harus dicek dengan skenario manual di bawah.

Cakupan otomatis: login/logout/sesi/penguncian Admin, pengikatan Admin lewat `/login`, verifikasi NIP (valid, salah, duplikat,
Bukan saya, pembatasan percobaan), otorisasi perintah & callback, penugasan → plotting tanpa bentrok, notifikasi (jadwal, absensi, tanpa dobel,
trigger terlambat, preferensi, guru lain tidak menerima), absensi (draf, Ubah Data, halaman, simpan, ganti duplikat, kedaluwarsa, nama ambigu,
typo, jam pengganti, alur NISN), rekap, `/cabutguru`, pesan grup, dan penanganan error backend.

## 2. Skenario manual (UAT) — centang setelah dicoba di bot sungguhan

### Admin & sesi
| # | Langkah | Hasil yang diharapkan |
| --- | --- | --- |
| A1 | Admin `/start` pertama kali | Diminta password |
| A2 | Kirim password salah | "Password salah. Percobaan 1/5"; pesan Anda terhapus dari chat |
| A3 | Kirim password benar | Menu Admin (6 tombol) |
| A4 | `/start` lagi, atau tutup & buka Telegram | Langsung menu Admin, tanpa password |
| A5 | `/logout`, lalu `/start` | Sesi berakhir; diminta password lagi |
| A6 | Salah password 5× | Terkunci ±15 menit |
| A7 | Dari akun lain (non-Admin) kirim `/autoplot` | Ditolak (bukan Admin) |
| A8 | Jalankan `revokeAllAdminSessions()` di editor, kirim pesan Admin | Diminta `/start` & password lagi |

### Guru & verifikasi
| # | Langkah | Hasil |
| --- | --- | --- |
| G1 | Guru `/start` pertama kali | Diminta NIP |
| G2 | NIP salah / huruf | Pesan kesalahan; >8 percobaan terkunci sementara |
| G3 | NIP benar | Kartu konfirmasi nama + [Ya, benar][Bukan saya] |
| G4 | Ya, benar | Menu Guru (4 tombol); baris baru di `AkunGuru` (AKTIF) dan `PengaturanNotifikasi` |
| G5 | `/start` lagi | Langsung menu |
| G6 | Akun lain memakai NIP yang sama | Ditolak |
| G7 | Admin `/cabutguru KODE` | Guru diberi tahu; `/start` guru minta NIP lagi |

### Penugasan & jadwal (Admin)
| # | Langkah | Hasil |
| --- | --- | --- |
| P1 | `/inputpenugasan Bu X mengajar IPA kelas VII A dan VII B, masing-masing 5 JP` | Draf 2 baris; `/konfirmasi` atau tombol menyimpan ke `Penugasan` |
| P2 | Ulangi kombinasi yang sama | Ditolak (duplikat) |
| P3 | Menu *Generate Jadwal* → Ya | Sheet `Penjadwalan` terisi; tidak ada guru/kelas bentrok; tombol Batal tidak mengubah apa pun |
| P4 | *Seluruh Jadwal* → pilih hari | Jadwal per kelas |
| P5 | *Kelola Guru* | Total/terhubung/belum, peringatan guru tanpa NIP |

### Notifikasi
| # | Langkah | Hasil |
| --- | --- | --- |
| N1 | Atur jadwal uji 20 menit ke depan, menu *Notifikasi* → 15 menit | Pengingat datang ≤15 menit sebelum kelas dengan alokasi JP |
| N2 | Saat kelas mulai | Pengingat absensi + jumlah siswa + tombol *Isi Absensi Siswa* |
| N3 | Matikan jadwal/absensi lewat tombol | Jenis itu berhenti, lainnya tetap |
| N4 | Cek `LogNotifikasi` | Satu baris per pengingat (tidak dobel) |

### Absensi
| # | Langkah | Hasil |
| --- | --- | --- |
| S1 | `Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir` | Draf dengan jumlah per status & "Draft — belum disimpan"; sheet `Absensi` belum berubah |
| S2 | *Ubah Data* → ketuk nama | Status berganti Hadir→Izin→Sakit→Alpa; *Selesai* kembali ke draf |
| S3 | *Simpan Absensi* | Satu baris per siswa; pesan "berhasil disimpan" |
| S4 | Simpan sesi yang sama lagi | Catatan lama diganti (tidak ganda) |
| S5 | Dua siswa bernama depan sama, hanya tulis nama depan | Peringatan ambigu; tidak ada yang ditandai |
| S6 | Di luar jam mengajar | "Jadwal tidak ditemukan" + opsi pilih jadwal / tulis jam manual |
| S7 | Draf dibiarkan >30 menit lalu Simpan | "Draf kedaluwarsa" |
| S8 | `/absensi` (5 tahap NISN) | Tetap berfungsi |

### Rekap
Admin → *Rekap Absensi* → Hari ini / Semua: jumlah per status, sesi, kehadiran per kelas.
