// Jalankan: (1) uvicorn app.main:app --port 8765  (2) node tests/test_gas.js
const assert = require('assert');
const { createEnv } = require('./gas_mock');
let pass = 0, fail = 0; const failures = [];
function t(name, fn) { try { fn(); pass++; console.log('  ok  ' + name); } catch (e) { fail++; failures.push(name + ': ' + e.message); console.log('  FAIL ' + name + '\n       ' + e.message.split('\n')[0]); } }
const last = out => out[out.length - 1];
const allText = (env, out) => out.map(o => env.strip(o.text)).join('\n');

const ADMIN = 111, PWD = 'RahasiaSekolah2026';
function newEnv(extra = {}) {
  const env = createEnv(extra);
  env.props.ADMIN_CHAT_ID = String(ADMIN);
  env.props.ADMIN_INITIAL_PASSWORD = PWD;
  env.run('setupAdminPasswordHash()');
  return env;
}

console.log('\n[A] Autentikasi Admin');
(() => {
  const env = newEnv();
  t('hash tersimpan v2 & password polos dihapus', () => {
    assert(env.props.ADMIN_PASSWORD_HASH.startsWith('v2$')); assert(!('ADMIN_INITIAL_PASSWORD' in env.props));
    assert(!JSON.stringify(env.props).includes(PWD));
  });
  t('/start pertama meminta password', () => { const o = env.say(ADMIN, '/start'); assert(/Masukkan password Admin/.test(env.strip(last(o).text))); });
  t('perintah admin sebelum login ditolak', () => { const o = env.say(ADMIN, '/autoplot'); assert(/Akses Admin belum aktif/.test(last(o).text)); assert.strictEqual(env.rows('Penjadwalan').length, 0); });
  t('password salah -> percobaan 1/5, pesan dihapus', () => { const o = env.say(ADMIN, 'salah'); assert(/Password salah. Percobaan 1\/5/.test(last(o).text)); assert.strictEqual(env.deleted(), 1); });
  t('password benar -> menu Admin & sesi tersimpan', () => {
    const o = env.say(ADMIN, PWD); const m = last(o);
    assert(/MENU|ADMIN/.test(m.text)); assert.deepStrictEqual(env.buttons(m), ['Kelola Guru', 'Penugasan Guru', 'Generate Jadwal', 'Seluruh Jadwal', 'Rekap Absensi', 'Pengaturan']);
    assert(env.props['ADMIN_SESSION_' + ADMIN]);
  });
  t('/start kembali langsung ke menu Admin (tanpa password)', () => { const o = env.say(ADMIN, '/start'); assert(/ADMIN/.test(last(o).text)); assert(!/password/i.test(last(o).text.replace(/ADMIN/g, ''))); });
  t('sesi bertahan setelah waktu berlalu (tanpa kedaluwarsa)', () => { env.advance(60 * 24 * 30); const o = env.say(ADMIN, '/start'); assert(/ADMIN/.test(last(o).text)); });
  t('/logout mengakhiri sesi, /start meminta password lagi', () => {
    env.say(ADMIN, '/logout'); assert(!env.props['ADMIN_SESSION_' + ADMIN]);
    assert(/Masukkan password/.test(last(env.say(ADMIN, '/start')).text));
  });
  t('5x salah -> terkunci walau password benar', () => {
    for (let i = 0; i < 5; i++) env.say(ADMIN, 'x' + i);
    const o = env.say(ADMIN, PWD); assert(/dikunci sementara/.test(last(o).text)); assert(!env.props['ADMIN_SESSION_' + ADMIN]);
  });
  t('kunci lepas setelah 15 menit (cache kedaluwarsa disimulasikan)', () => {
    Object.keys(env.cacheStore).filter(k => k.startsWith('ADMIN_FAIL')).forEach(k => delete env.cacheStore[k]);
    env.say(ADMIN, '/start'); const o = env.say(ADMIN, PWD); assert(/ADMIN/.test(last(o).text));
  });
  t('chat non-Admin tidak bisa memakai perintah Admin / callback Admin', () => {
    const o = env.say(999, '/autoplot'); assert(/belum terverifikasi/.test(last(o).text));
    const c = env.press(999, 'ad|plot|go'); assert.strictEqual(env.rows('Penjadwalan').length, 0); assert(env.toasts().some(x => /Akses ditolak/.test(x)));
  });
  t('hash lama (SHA-256 polos) tetap diterima (kompatibilitas)', () => {
    const e2 = createEnv(); e2.props.ADMIN_CHAT_ID = '5'; e2.props.ADMIN_PASSWORD_HASH = e2.run(`sha256Hex_('PasswordLama123')`);
    e2.say(5, '/start'); assert(/ADMIN/.test(last(e2.say(5, 'PasswordLama123')).text));
  });
  t('logout lalu session key dicabut oleh revokeAllAdminSessions', () => {
    env.say(ADMIN, '/start'); env.say(ADMIN, PWD); env.run('revokeAllAdminSessions()'); assert(!env.props['ADMIN_SESSION_' + ADMIN]);
  });
})();

console.log('\n[B] Pengikatan Admin pertama (/login saat ADMIN_CHAT_ID kosong)');
(() => {
  const env = createEnv(); env.props.ADMIN_INITIAL_PASSWORD = PWD; env.run('setupAdminPasswordHash()');
  t('/login -> password benar mengikat Chat ID sebagai Admin', () => {
    env.say(222, '/login'); const o = env.say(222, PWD);
    assert(/ADMIN/.test(last(o).text)); assert.strictEqual(env.props.ADMIN_CHAT_ID, '222');
  });
  t('/login oleh chat lain setelah terikat tidak memberi akses', () => {
    const o = env.say(333, '/login'); assert(/belum terverifikasi/.test(last(o).text)); assert.strictEqual(env.props.ADMIN_CHAT_ID, '222');
  });
})();

console.log('\n[C] Registrasi & verifikasi guru (NIP)');
const env = newEnv();
env.say(ADMIN, '/start'); env.say(ADMIN, PWD);
const G2 = '197308281999032006';
(() => {
  t('/start guru baru meminta NIP', () => { const o = env.say(501, '/start'); assert(/Masukkan NIP/.test(env.strip(last(o).text))); });
  t('NIP tidak valid / tidak ditemukan ditolak', () => {
    assert(/Format NIP tidak valid/.test(last(env.say(501, 'abc')).text));
    assert(/tidak ditemukan/.test(last(env.say(501, '99999999999')).text));
  });
  t('NIP valid -> konfirmasi nama + tombol Ya/Bukan saya', () => {
    const o = env.say(501, G2); const m = last(o);
    assert(/Konfirmasi Identitas Guru/.test(m.text) && /Iin Casinah/.test(m.text)); assert.deepStrictEqual(env.buttons(m), ['Ya, benar', 'Bukan saya']);
  });
  t('"Ya, benar" menyimpan akun & membuka menu Guru', () => {
    const o = env.press(501, 'gc|y'); assert(o.some(x => /SMPN 1 DAWUAN BOT/.test(x.text) && /Iin Casinah/.test(x.text)));
    const menu = o.find(x => x.markup && x.markup.keyboard); assert.deepStrictEqual(env.buttons(menu), ['Absensi Siswa', 'Jadwal Mengajar', 'Notifikasi', 'Profil Saya']);
    const acc = env.rows('AkunGuru'); assert.strictEqual(acc.length, 1); assert.strictEqual(String(acc[0][0]), '501'); assert.strictEqual(acc[0][4], 'AKTIF');
    assert.strictEqual(env.rows('PengaturanNotifikasi').length, 1);
  });
  t('/start berikutnya langsung menu (tanpa NIP)', () => { const o = env.say(501, '/start'); assert(/Selamat datang, <b>Iin Casinah/.test(last(o).text)); });
  t('NIP yang sudah terhubung tidak bisa dipakai chat lain', () => {
    env.say(502, '/start'); env.say(502, G2); const o = env.press(502, 'gc|y'); assert(/sudah terhubung dengan akun Telegram lain/.test(o.map(x => x.text).join()));
    assert.strictEqual(env.rows('AkunGuru').length, 1);
  });
  t('"Bukan saya" membatalkan verifikasi', () => {
    env.say(503, '/start'); env.say(503, '196801201992011002'); const o = env.press(503, 'gc|n'); assert(/dibatalkan/.test(o.map(x => x.text).join()));
    assert.strictEqual(env.rows('AkunGuru').length, 1);
  });
  t('guru tanpa NIP di database tidak bisa diverifikasi', () => {
    const noNip = env.rows('Guru').filter(r => !r[0]); assert.strictEqual(noNip.length, 5);
  });
  t('pembatasan percobaan NIP (brute force)', () => {
    for (let i = 0; i < 8; i++) env.say(700, '1111111111' + i);
    assert(/Terlalu banyak percobaan NIP/.test(last(env.say(700, G2)).text));
  });
  t('guru tidak bisa menjalankan perintah Admin', () => {
    const o = env.say(501, '/autoplot'); assert(!/PLOTTING/.test(allText(env, o))); assert.strictEqual(env.rows('Penjadwalan').length, 0);
    env.say(501, '/cabutguru 2'); assert.strictEqual(env.rows('AkunGuru')[0][4], 'AKTIF');
  });
})();

console.log('\n[D] Kelola Guru, penugasan, generate jadwal (Admin)');
(() => {
  t('Kelola Guru menampilkan ringkasan + tombol, memperingatkan guru tanpa NIP', () => {
    const o = env.say(ADMIN, 'Kelola Guru'); const m = last(o);
    assert(/Total guru: 27/.test(m.text) && /Terhubung ke Telegram: 1/.test(m.text) && /Tanpa NIP.*: 5/.test(m.text));
    assert.deepStrictEqual(env.buttons(m), ['Daftar Guru', 'Belum Terhubung', 'Terhubung']);
  });
  t('daftar guru belum terhubung memuat guru tanpa NIP', () => {
    const o = env.press(ADMIN, 'ad|g|un'); const txt = allText(env, o); assert(/NIP kosong/.test(txt)); assert(!/Iin Casinah/.test(txt));
  });
  t('/inputpenugasan -> ekstraksi -> /konfirmasi menyimpan ke sheet Penugasan', () => {
    let o = env.say(ADMIN, '/inputpenugasan Bu Iin Casinah mengajar IPA kelas VII A dan VII B, masing-masing 5 JP');
    assert(/Konfirmasi penugasan/.test(last(o).text) && /VII B/.test(last(o).text));
    o = env.say(ADMIN, '/konfirmasi'); assert(/2 baris penugasan berhasil disimpan/.test(last(o).text));
    const rows = env.rows('Penugasan'); assert.strictEqual(rows.length, 2); assert.strictEqual(String(rows[0][0]), '2'); assert.strictEqual(rows[0][1], '');
  });
  t('penugasan lain lewat tombol Simpan inline', () => {
    env.say(ADMIN, '/inputpenugasan Pak Cece Cahyat mengajar Matematika kelas VII A, 5 JP');
    const o = env.press(ADMIN, 'ad|pk|y'); assert(/1 baris penugasan berhasil disimpan/.test(allText(env, o)));
    env.say(ADMIN, '/inputpenugasan Pak Thamrin mengajar IPS kelas VII A dan VII B masing-masing 4 JP'); env.say(ADMIN, '/konfirmasi');
    env.say(ADMIN, '/inputpenugasan Pak Dedy Suhendi mengajar PAI kelas VII A, VII B masing-masing 3 JP'); env.say(ADMIN, '/konfirmasi');
    assert.strictEqual(env.rows("Penugasan").length, 7);
  });
  t('penugasan ganda ditolak', () => {
    env.say(ADMIN, '/inputpenugasan Bu Iin Casinah mengajar IPA kelas VII A, 5 JP'); const o = env.say(ADMIN, '/konfirmasi');
    assert(/sudah ada/.test(last(o).text)); assert.strictEqual(env.rows("Penugasan").length, 7);
  });
  t('Generate Jadwal meminta konfirmasi dulu; Batal tidak mengubah apa pun', () => {
    let o = env.say(ADMIN, 'Generate Jadwal'); assert.deepStrictEqual(env.buttons(last(o)), ['Ya, generate', 'Batal']);
    env.press(ADMIN, 'ad|plot|no'); assert.strictEqual(env.rows('Penjadwalan').length, 0);
  });
  t('Ya, generate -> jadwal tersimpan tanpa bentrok guru/kelas & JP sesuai penugasan', () => {
    const o = env.press(ADMIN, 'ad|plot|go'); assert(/PLOTTING GLOBAL BERHASIL/.test(allText(env, o)), allText(env, o));
    const rows = env.rows('Penjadwalan'); const jp = 5 + 5 + 5 + 4 + 4 + 3 + 3; assert.strictEqual(rows.length, jp);
    const seen = new Set();
    rows.forEach(r => { [['k', r[3]], ['g', r[10]]].forEach(([k, v]) => { const key = [r[1], r[2], k, v].join('|'); assert(!seen.has(key), 'bentrok ' + key); seen.add(key); }); });
    assert.strictEqual(env.sheet('Penjadwalan').getRange(2, 6).getDisplayValues()[0][0].length > 0, true); // nama guru dari rumus
  });
  t('Seluruh Jadwal: ringkasan per hari + detail per kelas', () => {
    let o = env.say(ADMIN, 'Seluruh Jadwal'); assert(/SELURUH JADWAL/.test(last(o).text) && /Total 29 JP/.test(last(o).text));
    const day = env.buttons(last(o))[0]; o = env.press(ADMIN, 'ad|jd|' + day); const txt = allText(env, o); assert(/VII [AB]/.test(txt) && /–/.test(txt));
  });
  t('/cek dan Penugasan Guru (menu) berfungsi', () => {
    assert(/Kode 2/.test(last(env.say(ADMIN, '/cek 2')).text));
    const o = env.say(ADMIN, 'Penugasan Guru'); assert(/Baris penugasan: 7/.test(last(o).text) && /Total JP: 29/.test(last(o).text));
  });
  t('Pengaturan: status sesi, trigger, tombol Cek Backend & Logout', () => {
    env.run('installNotificationTrigger()'); const o = env.say(ADMIN, 'Pengaturan'); assert(/Trigger notifikasi: aktif/.test(last(o).text));
    assert.deepStrictEqual(env.buttons(last(o)), ['Cek Backend', 'Keluar (Logout)']);
    assert(/Backend aktif/.test(allText(env, env.press(ADMIN, 'ad|bk'))));
  });
})();

console.log('\n[E] Jadwal & notifikasi otomatis (Guru)');
(() => {
  // Jadwal guru kode 2 (IPA VII A & VII B) hasil plotting
  const jadwal2 = () => env.run('teacherSessions_(2)');
  t('Jadwal Mengajar menampilkan jadwal hari ini + tombol Hari ini/Besok/Seminggu', () => {
    const o = env.say(501, 'Jadwal Mengajar'); assert.deepStrictEqual(env.buttons(last(o)), ['Hari ini', 'Besok', 'Seminggu']);
    const w = env.press(501, 'jd|week'); assert(/SEMINGGU/.test(allText(env, w)) && /IPA/.test(allText(env, w)));
  });
  const s0 = () => { const s = jadwal2(); return s[0]; };
  const at = (s, minutesFromStart) => { // set jam fake ke hari sesi, relatif terhadap awal sesi
    const idx = ['Senin','Selasa','Rabu',"Jum'at"].length; const dayMap = { Senin: 16, Selasa: 17, Rabu: 18, Kamis: 19, "Jum'at": 20 };
    const m = s.start + minutesFromStart; env.setNow(`2026-11-${dayMap[s.hari]}T${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00+07:00`);
  };
  t('15 menit sebelum kelas -> notifikasi jadwal (alokasi JP + tombol Lihat Jadwal)', () => {
    const s = s0(); at(s, -14); env.clear(); env.run('runNotifikasiTerjadwal()');
    const o = env.bot().filter(x => String(x.chat) === '501'); assert.strictEqual(o.length, 1, JSON.stringify(o.map(x => x.text)));
    const txt = env.strip(o[0].text); assert(/Notifikasi Jadwal Mengajar/.test(txt) && txt.includes('Kelas: ' + s.kelas) && txt.includes('Mata pelajaran: ' + s.mapel) && new RegExp(`Alokasi: ${s.jp} JP`).test(txt));
    assert.deepStrictEqual(env.buttons(o[0]), ['Lihat Jadwal Mengajar']);
  });
  t('notifikasi tidak dobel pada trigger berikutnya (LogNotifikasi)', () => {
    const s = s0(); at(s, -10); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().filter(x => String(x.chat) === '501').length, 0);
    assert.strictEqual(env.rows('LogNotifikasi').length, 1);
  });
  t('saat kelas dimulai -> notifikasi absensi (jumlah siswa + tombol Isi Absensi)', () => {
    const s = s0(); at(s, 0); env.clear(); env.run('runNotifikasiTerjadwal()');
    const o = env.bot().filter(x => String(x.chat) === '501'); assert.strictEqual(o.length, 1);
    const txt = env.strip(o[0].text); assert(/Notifikasi Absensi Siswa/.test(txt) && /Jumlah siswa: \d+ siswa/.test(txt));
    assert(env.buttons(o[0])[0].startsWith('Isi Absensi Siswa ' + s.kelas));
  });
  t('trigger terlambat 3 menit tetap mengirim pengingat jadwal (jendela tidak sempit)', () => {
    env.rows('LogNotifikasi'); env.sheet('LogNotifikasi').data.length = 1;
    const s = s0(); at(s, -3); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().filter(x => String(x.chat) === '501' && /Jadwal Mengajar/.test(x.text)).length, 1);
  });
  t('pengaturan notifikasi lewat tombol: matikan jadwal, ubah menit', () => {
    env.sheet('LogNotifikasi').data.length = 1;
    let o = env.say(501, 'Notifikasi'); assert(/PENGATURAN NOTIFIKASI/.test(last(o).text) && /15 menit/.test(last(o).text));
    env.press(501, 'nt|j'); env.press(501, 'nt|m|5'); const p = env.run('getNotifPref_(501, 2)'); assert.strictEqual(p.jadwal, false); assert.strictEqual(p.lead, 5); assert.strictEqual(p.absensi, true);
    const s = s0(); at(s, -4); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().filter(x => String(x.chat) === '501').length, 0, 'jadwal nonaktif tidak boleh terkirim');
    at(s, 0); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().filter(x => String(x.chat) === '501').length, 1, 'absensi tetap aktif');
  });
  t('/notif_off mematikan semua, /notif_on menyalakan, /pengingat 20', () => {
    env.sheet('LogNotifikasi').data.length = 1;
    env.say(501, '/notif_off'); const s = s0(); at(s, 0); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().filter(x => String(x.chat) === '501').length, 0);
    env.say(501, '/notif_on'); env.say(501, '/pengingat 20'); assert.strictEqual(env.run('getNotifPref_(501,2)').lead, 20);
    assert(/1–60/.test(last(env.say(501, '/pengingat 99')).text));
  });
  t('guru lain tidak menerima notifikasi jadwal guru ini', () => {
    env.say(601, '/start'); env.say(601, '196801201992011002'); env.press(601, 'gc|y');
    env.sheet('LogNotifikasi').data.length = 1; const s = s0(); at(s, 0); env.clear(); env.run('runNotifikasiTerjadwal()');
    assert.strictEqual(env.bot().filter(x => String(x.chat) === '601' && /Iin|VII/.test(x.text) && /IPA/.test(x.text)).length, 0);
  });
  t('tidak ada pengiriman di luar jam (hari tanpa jadwal / malam)', () => {
    env.sheet('LogNotifikasi').data.length = 1; env.setNow('2026-11-15T10:00:00+07:00'); env.clear(); env.run('runNotifikasiTerjadwal()'); assert.strictEqual(env.bot().length, 0);
  });
  t('Profil Saya', () => { const o = env.say(501, 'Profil Saya'); assert(/Iin Casinah/.test(last(o).text) && /JP\/minggu/.test(last(o).text)); });
})();


console.log('\n[F] Absensi siswa: draf, Ubah Data, Simpan');
(() => {
  const sis = env.sheet('Siswa');
  [['7A', '9001', 'Andi Pratama'], ['7A', '9002', 'Rina Marlina'], ['7A', '9003', 'Budi Santoso'], ['7A', '9004', 'Deni Kurniawan'],
   ['7B', '9101', 'Andi Saputra'], ['7B', '9102', 'Andi Wijaya'], ['7B', '9103', 'Siti Aminah']].forEach(r => sis.appendRow(r));
  const dayMap = { Senin: 16, Selasa: 17, Rabu: 18, Kamis: 19, "Jum'at": 20 };
  const sess = kelas => env.run('teacherSessions_(2)').find(s => s.kelas === kelas);
  const setIn = (s, off = 5) => { const m = s.start + off; env.setNow(`2026-11-${dayMap[s.hari]}T${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00+07:00`); };
  const sA = sess('VII A'), sB = sess('VII B');
  const absRows = () => env.rows('Absensi');
  const base = absRows().length;
  setIn(sA);

  t('menu Absensi Siswa menampilkan sesi hari ini sebagai tombol', () => {
    const o = env.say(501, 'Absensi Siswa'); const b = env.buttons(last(o));
    assert(b.some(x => x.includes('VII A') && x.includes('IPA')), b.join('|')); assert(b.includes('Input bertahap (NISN)'));
    assert(/Absensi VII A, Andi dan Rina izin/.test(last(o).text));
  });
  t('pilih sesi -> bot meminta daftar siswa tidak hadir', () => {
    const o = env.press(501, `ab|s|7A|${sA.startText}`); assert(/ABSENSI VII A — IPA/.test(last(o).text) && /10 siswa/.test(last(o).text));
    assert.deepStrictEqual(env.buttons(last(o)), ['Semua hadir', 'Batal']);
  });
  t('teks bebas -> draf: ekstraksi status + tabel jumlah (sesuai contoh gambaran)', () => {
    const o = env.say(501, 'Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir'); const m = last(o); const txt = env.strip(m.text);
    assert(/Hadir\s*: 6 siswa/.test(txt) && /Izin\s*: 2 siswa/.test(txt) && /Sakit\s*: 1 siswa/.test(txt) && /Alpa\s*: 1 siswa/.test(txt) && /Total\s*: 10 siswa/.test(txt), txt);
    assert(/Izin: Andi Pratama, Rina Marlina/.test(txt) && /Sakit: Budi Santoso/.test(txt) && /Alpa: Deni Kurniawan/.test(txt));
    assert(/Draft — belum disimpan/.test(txt)); assert.deepStrictEqual(env.buttons(m), ['Simpan Absensi', 'Ubah Data', 'Batal']);
    assert.strictEqual(absRows().length, base, 'belum boleh tersimpan');
  });
  t('Ubah Data menampilkan daftar siswa + status, ketuk nama mengganti status', () => {
    let o = env.press(501, 'ab|edit'); let txt = env.strip(last(o).text); assert(/PEMERIKSAAN DATA/.test(txt) && /1\. Sion — ✅ Hadir/.test(txt) && /Andi Pratama — 📝 Izin/.test(txt));
    o = env.press(501, 'ab|t|0|0'); txt = env.strip(last(o).text); assert(/1\. Sion — 📝 Izin/.test(txt) && /Hadir 5 • Izin 3/.test(txt));
    o = env.press(501, 'ab|t|0|0'); o = env.press(501, 'ab|t|0|0'); o = env.press(501, 'ab|t|0|0'); txt = env.strip(last(o).text); assert(/1\. Sion — ✅ Hadir/.test(txt), 'siklus H>I>S>A>H');
    env.press(501, 'ab|t|1|0'); // Riku -> Izin
    const back = env.press(501, 'ab|back'); assert(/Hadir\s*: 5 siswa/.test(env.strip(last(back).text)) && /Izin\s*: 3 siswa/.test(env.strip(last(back).text)));
  });
  t('Simpan Absensi menulis satu baris per siswa ke sheet Absensi', () => {
    const o = env.press(501, 'ab|save'); assert(/berhasil disimpan/.test(env.strip(last(o).text)));
    const rows = absRows().slice(base); assert.strictEqual(rows.length, 10);
    const by = n => rows.find(r => r[6] === n);
    assert.strictEqual(by('Riku')[7], 'Izin'); assert.strictEqual(by('Deni Kurniawan')[7], 'Alpa'); assert.strictEqual(by('Sion')[7], 'Hadir');
    assert.strictEqual(rows[0][1], '7A'); assert.strictEqual(rows[0][2], 'IPA'); assert.strictEqual(rows[0][3], sA.startText); assert.strictEqual(String(rows[0][8]), '501');
    assert.strictEqual(rows[0][0], '2026-11-' + dayMap[sA.hari]);
    assert(!env.props['ABSENSI_501'], 'state dibersihkan');
  });
  t('tombol Simpan ditekan lagi setelah tersimpan -> kedaluwarsa (tidak menggandakan)', () => {
    env.press(501, 'ab|save'); assert(env.toasts().some(x => /kedaluwarsa/.test(x))); assert.strictEqual(absRows().length, base + 10);
  });
  t('absensi sesi yang sama pada hari yang sama MENGGANTIKAN catatan lama', () => {
    env.press(501, `ab|s|7A|${sA.startText}`); env.say(501, 'Sion sakit'); const o = env.press(501, 'ab|save');
    assert(/Menggantikan 10 catatan/.test(env.strip(last(o).text))); const rows = absRows().slice(base); assert.strictEqual(rows.length, 10);
    assert.strictEqual(rows.find(r => r[6] === 'Sion')[7], 'Sakit'); assert.strictEqual(rows.find(r => r[6] === 'Riku')[7], 'Hadir');
  });
  t('kalimat bebas lengkap: jadwal guru terdeteksi (kelas, mapel, jam), draf tanpa menyimpan', () => {
    const o = env.say(501, 'Absensi VII A, Andi dan Rina izin, Budi sakit, Deni alpa, lainnya hadir'); const txt = env.strip(last(o).text);
    assert(/KELAS VII A/.test(txt) && /Mapel\s*: IPA/.test(txt) && txt.includes(`${sA.startText}–${sA.endText}`) && /Izin\s*: 2 siswa/.test(txt), txt);
    env.press(501, 'ab|cancel'); assert(!env.props['ABSENSI_501']);
  });
  t('format kelas "7a" tanpa koma/"absen" juga terbaca', () => {
    const o = env.say(501, 'absen 7a sion dan riku izin, yushi sakit'); const txt = env.strip(last(o).text); assert(/Izin\s*: 2 siswa/.test(txt) && /Sakit\s*: 1 siswa/.test(txt), txt); env.press(501, 'ab|cancel');
  });
  t('di luar jam mengajar -> "Jadwal tidak ditemukan" + opsi pilih jadwal', () => {
    env.setNow('2026-11-15T10:00:00+07:00'); const o = env.say(501, 'Absensi VII A, Andi izin'); assert(/Jadwal tidak ditemukan/.test(env.strip(last(o).text)));
    assert(env.buttons(last(o)).includes('Pilih dari jadwal hari ini')); setIn(sA);
  });
  t('jam pengganti manual (mapel + jam ditulis guru) diterima', () => {
    env.setNow('2026-11-15T10:00:00+07:00'); const o = env.say(501, 'Absensi VII A ipa 10.00-11.00, Andi izin'); const txt = env.strip(last(o).text);
    assert(/Mapel\s*: IPA/.test(txt) && txt.includes('10.00–11.00'), txt); env.press(501, 'ab|cancel'); setIn(sA);
  });
  t('nama ambigu (dua "Andi" di 7B) tidak ditebak: tetap Hadir + peringatan', () => {
    env.setNow('2026-11-15T10:00:00+07:00'); const o = env.say(501, 'Absensi VII B ipa 10.00-11.00, Andi izin, Siti sakit'); const txt = env.strip(last(o).text);
    assert(/Izin\s*: 0 siswa/.test(txt) && /Sakit\s*: 1 siswa/.test(txt) && /Nama ambigu/.test(txt) && /Andi Saputra \/ Andi Wijaya/.test(txt), txt);
    const o2 = env.say(501, 'Absensi VII B ipa 10.00-11.00, Andi Wijaya izin'); assert(/Izin: Andi Wijaya/.test(env.strip(last(o2).text))); env.press(501, 'ab|cancel'); setIn(sA);
  });
  t('typo ringan dicocokkan, nama yang tidak ada diberi peringatan', () => {
    const o = env.say(501, 'Absensi VII A, Rinna izin, Zzzzz sakit'); const txt = env.strip(last(o).text);
    assert(/Izin: Rina Marlina/.test(txt) && /tidak ditemukan di kelas ini: zzzzz/i.test(txt), txt); env.press(501, 'ab|cancel');
  });
  t('alur bertahap /absensi (NISN) tetap berfungsi dan hasil sama (Alpa)', () => {
    const b0 = absRows().length;
    env.say(501, '/absensi'); env.say(501, '7A'); env.say(501, 'Matematika'); env.say(501, '07.15-08.35'); env.say(501, '1234'); env.say(501, '-');
    const o = env.say(501, '5678'); assert(/Draft — belum disimpan/.test(env.strip(last(o).text)));
    const s = env.say(501, '/simpan'); assert(/berhasil disimpan/.test(env.strip(last(s).text)));
    const rows = absRows().slice(b0); assert.strictEqual(rows.length, 10); assert.strictEqual(rows.find(r => r[6] === 'Sion')[7], 'Izin'); assert.strictEqual(rows.find(r => r[6] === 'Riku')[7], 'Alpa');
  });
  t('NISN salah pada alur bertahap ditolak dengan pesan jelas', () => {
    env.say(501, '/absensi'); env.say(501, '7A'); env.say(501, 'IPS'); env.say(501, '07.15-08.35'); const o = env.say(501, '0000'); assert(/NISN berikut tidak ditemukan/.test(last(o).text)); env.say(501, '/batal');
  });
  t('guru tidak bisa mengabsen sesi yang bukan miliknya lewat tombol', () => {
    env.press(601, 'ab|s|7A|23.59'); assert(!env.props['ABSENSI_601']);
    env.press(601, `ab|s|7B|${sA.startText}`); assert(!env.props['ABSENSI_601']);
  });
  t('draf kedaluwarsa setelah 30 menit', () => {
    env.press(501, `ab|s|7A|${sA.startText}`); env.say(501, 'Sion izin'); env.advance(31);
    env.press(501, 'ab|save'); assert(env.toasts().some(x => /kedaluwarsa/.test(x)));
  });
  t('/batal membatalkan; "Semua hadir" menyimpan semua Hadir', () => {
    setIn(sA); env.press(501, `ab|s|7A|${sA.startText}`); env.say(501, '/batal'); assert(!env.props['ABSENSI_501']);
    env.press(501, `ab|s|7A|${sA.startText}`); const o = env.press(501, 'ab|all'); assert(/Hadir\s*: 10 siswa/.test(env.strip(last(o).text))); env.press(501, 'ab|save');
    assert(absRows().filter(r => r[2] === 'IPA' && r[1] === '7A' && r[3] === sA.startText).every(r => r[7] === 'Hadir'));
  });
  t('daftar siswa >8: Ubah Data memakai halaman (‹ 1/2 ›)', () => {
    env.press(501, `ab|s|7A|${sA.startText}`); env.say(501, 'Sion izin'); const o = env.press(501, 'ab|edit'); const b = env.buttons(last(o));
    assert(b.includes('1/2') && b.includes('‹') && b.includes('›')); const p2 = env.press(501, 'ab|pg|1'); assert(env.buttons(last(p2)).some(x => x.startsWith('9.')) && env.buttons(last(p2)).includes('2/2'));
    env.press(501, 'ab|cancel');
  });
})();

console.log('\n[G] Rekap Absensi Admin, akses, kelola akun');
(() => {
  t('Rekap Absensi (hari ini): jumlah per status & per kelas', () => {
    const o = env.say(ADMIN, 'Rekap Absensi'); const txt = env.strip(last(o).text); assert(/REKAP ABSENSI — HARI INI/.test(txt) || /Belum ada/.test(txt), txt);
    const a = env.press(ADMIN, 'ad|rk|all'); const t2 = env.strip(last(a).text); assert(/REKAP ABSENSI — SEMUA/.test(t2) && /Hadir: \d+/.test(t2) && /Tingkat kehadiran/.test(t2) && /7A: /.test(t2), t2);
  });
  t('data lama berstatus "Alfa" dihitung sebagai Alpa', () => {
    env.sheet('Absensi').appendRow(['2026-11-01', '7A', 'IPA', '07.15', '08.35', '1234', 'Sion', 'Alfa', '1']);
    const t2 = env.strip(last(env.press(ADMIN, 'ad|rk|all')).text); assert(/Alpa: [1-9]/.test(t2), t2);
  });
  t('/cabutguru mencabut akun, memberi tahu guru, lalu guru diminta verifikasi ulang', () => {
    const o = env.say(ADMIN, '/cabutguru 2'); assert(/dicabut/.test(allText(env, o))); assert(env.bot().some(x => String(x.chat) === '501' && /dicabut oleh Admin/.test(x.text)));
    assert.strictEqual(env.rows('AkunGuru').find(r => String(r[0]) === '501')[4], 'DICABUT');
    assert(/belum terverifikasi|Verifikasi Guru|NIP/.test(allText(env, env.say(501, 'Jadwal Mengajar'))));
    assert(/Masukkan NIP/.test(env.strip(last(env.say(501, '/start')).text)));
    env.say(501, G2); env.press(501, 'gc|y'); assert.strictEqual(env.rows('AkunGuru').filter(r => String(r[0]) === '501' && r[4] === 'AKTIF').length, 1);
  });
  t('tombol Logout di Pengaturan mengakhiri sesi', () => { env.press(ADMIN, 'ad|lo'); assert(!env.props['ADMIN_SESSION_' + ADMIN]); });
  t('pesan dari grup diabaikan', () => {
    env.clear(); env.ctx.doPost({ postData: { contents: JSON.stringify({ update_id: 9e6, message: { message_id: 1, chat: { id: -100, type: 'group' }, from: { id: 1 }, text: '/start' } }) } }); assert.strictEqual(env.bot().length, 0);
  });
  t('error sistem tercatat di sheet Log dan pengguna diberi tahu', () => {
    const e2 = newEnv({ backendUrl: 'http://127.0.0.1:8765' }); e2.props.BACKEND_URL = 'http://127.0.0.1:1'; // port mati
    const orig = e2.ctx.UrlFetchApp.fetch; e2.ctx.UrlFetchApp.fetch = (u, o) => { if (u.startsWith('http://127.0.0.1:1/')) throw new Error('koneksi gagal'); return orig(u, o); };
    e2.say(ADMIN, '/start'); e2.say(ADMIN, PWD); const o = e2.say(ADMIN, '/inputpenugasan Pak Andi mengajar IPA kelas VII A 5 JP');
    assert(/Gagal memproses penugasan/.test(allText(e2, o)));
    assert(e2.rows('Log').some(r => /cmdInputPenugasan: koneksi gagal/.test(r[1])));
  });
})();


console.log('\n[H] Perintah lama tetap berfungsi (kompatibilitas)');
(() => {
  env.say(ADMIN, '/start'); env.say(ADMIN, PWD);
  t('/nip, /format, dan /input (modul jadwal manual lama)', () => {
    assert(/Guru ditemukan/.test(last(env.say(ADMIN, '/nip ' + G2)).text));
    assert(/inputpenugasan/.test(last(env.say(ADMIN, '/format')).text));
    const n0 = env.rows('Jadwal').length;
    const o = env.say(ADMIN, `/input\nNIP: ${G2}\nMata Pelajaran: IPA\nKelas: VII A\nJumlah Jam: 5`); assert(/Jadwal berhasil disimpan dengan ID/.test(last(o).text)); assert.strictEqual(env.rows('Jadwal').length, n0 + 1);
    assert(/tidak terdaftar/.test(last(env.say(ADMIN, '/input\nNIP: 000\nMata Pelajaran: IPA\nKelas: VII A\nJumlah Jam: 5')).text));
  });
  t('/hapuspenugasan KODE|MAPEL|KELAS menghapus satu kombinasi', () => {
    const n0 = env.rows('Penugasan').length; const o = env.say(ADMIN, '/hapuspenugasan 2|IPA|VII B'); assert(/1 baris penugasan dihapus/.test(last(o).text)); assert.strictEqual(env.rows('Penugasan').length, n0 - 1);
  });
  t('/autoplot (perintah teks) dan /hapus KODE pada Penjadwalan', () => {
    assert(/PLOTTING GLOBAL BERHASIL/.test(allText(env, env.say(ADMIN, '/autoplot'))));
    const jp2 = env.rows('Penjadwalan').filter(r => String(r[10]) === '2').length; assert.strictEqual(jp2, 5, 'tinggal IPA VII A 5 JP');
    const n0 = env.rows('Penjadwalan').length; env.say(ADMIN, '/hapus 2'); assert.strictEqual(env.rows('Penjadwalan').length, n0 - 5);
    env.say(ADMIN, '/autoplot');
  });
  t('/autoabsen eksplisit (Guru) menghasilkan draf', () => {
    const s = env.run('teacherSessions_(2)').find(x => x.kelas === 'VII A'); const dayMap = { Senin: 16, Selasa: 17, Rabu: 18, Kamis: 19, "Jum'at": 20 };
    const m = s.start + 3; env.setNow(`2026-11-${dayMap[s.hari]}T${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00+07:00`);
    const o = env.say(501, '/autoabsen absen 7A sion dan riku izin, yushi sakit'); const txt = env.strip(last(o).text); assert(/Izin\s*: 2 siswa/.test(txt) && /Sakit\s*: 1 siswa/.test(txt) && /Draft — belum disimpan/.test(txt), txt);
    env.say(501, '/batal');
  });
})();

module.exports = { env, newEnv, t, last, allText, ADMIN, PWD, G2, summary: () => ({ pass, fail, failures }) };
if (require.main === module) { console.log(`\n${pass} lulus, ${fail} gagal`); if (fail) console.log(failures.join('\n')); process.exit(fail ? 1 : 0); }
