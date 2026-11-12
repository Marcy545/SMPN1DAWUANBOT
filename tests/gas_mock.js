// Simulasi layanan Google Apps Script + Telegram untuk menguji Code.gs di Node (tanpa akses internet).
const vm = require('vm'), fs = require('fs'), path = require('path'), crypto = require('crypto');
const { spawnSync } = require('child_process');

function colLetterToIdx(l) { let n = 0; for (const ch of l) n = n * 26 + (ch.charCodeAt(0) - 64); return n; }

class Range {
  constructor(sh, r, c, nr, nc) { Object.assign(this, { sh, r, c, nr, nc }); }
  _cell(i, j) { return this.sh._get(this.r + i, this.c + j); }
  getValues() { return Array.from({ length: this.nr }, (_, i) => Array.from({ length: this.nc }, (_, j) => this.sh._val(this.r + i, this.c + j))); }
  getDisplayValues() { return this.getValues().map(row => row.map(v => this.sh._disp(v))); }
  getFormulas() { return Array.from({ length: this.nr }, (_, i) => Array.from({ length: this.nc }, (_, j) => this.sh.formulas[(this.r + i) + ',' + (this.c + j)] || '')); }
  setValues(v) { v.forEach((row, i) => row.forEach((x, j) => this.sh._set(this.r + i, this.c + j, x))); return this; }
  setValue(x) { for (let i = 0; i < this.nr; i++) for (let j = 0; j < this.nc; j++) this.sh._set(this.r + i, this.c + j, x); return this; }
  setFormula(f) { this.sh.formulas[this.r + ',' + this.c] = f; this.sh._ensure(this.r, this.c); return this; }
  setFormulas(f) { f.forEach((row, i) => row.forEach((x, j) => { this.sh.formulas[(this.r + i) + ',' + (this.c + j)] = x; this.sh._ensure(this.r + i, this.c + j); })); return this; }
  setNumberFormat() { return this; }
  clearContent() { for (let i = 0; i < this.nr; i++) for (let j = 0; j < this.nc; j++) { this.sh._set(this.r + i, this.c + j, ''); delete this.sh.formulas[(this.r + i) + ',' + (this.c + j)]; } return this; }
  getCell(i, j) { return new Range(this.sh, this.r + i - 1, this.c + j - 1, 1, 1); }
  getRow() { return this.r; }
}
class Sheet {
  constructor(book, name, rows) { this.book = book; this.name = name; this.data = (rows || []).map(r => r.slice()); this.formulas = {}; }
  _ensure(r, c) { while (this.data.length < r) this.data.push([]); const row = this.data[r - 1]; while (row.length < c) row.push(''); }
  _set(r, c, v) { this._ensure(r, c); this.data[r - 1][c - 1] = v === undefined || v === null ? '' : v; }
  _get(r, c) { return (this.data[r - 1] || [])[c - 1]; }
  _val(r, c) {
    const f = this.formulas[r + ',' + c];
    if (f) {
      let m = f.match(/INDEX\(Guru!\$B:\$B,MATCH\(\$?([A-Z]+)(\d+),Guru!\$C:\$C,0\)\)/);
      if (m) { const key = String(this._val(Number(m[2]), colLetterToIdx(m[1]))); const g = this.book.sheets.Guru.data.find(x => String(x[2]) === key); return g ? g[1] : ''; }
      return 1;
    }
    const v = this._get(r, c); return v === undefined ? '' : v;
  }
  _disp(v) { return v === true ? 'TRUE' : v === false ? 'FALSE' : v instanceof Date ? v.toISOString().slice(0, 19).replace('T', ' ') : String(v === undefined || v === null ? '' : v); }
  getLastRow() { for (let i = this.data.length; i >= 1; i--) if (this.data[i - 1].some(x => x !== '' && x !== undefined) || Object.keys(this.formulas).some(k => k.startsWith(i + ','))) return i; return 0; }
  getLastColumn() { return this.data.reduce((m, r) => Math.max(m, r.length), 0); }
  getMaxRows() { return Math.max(this.data.length, 1000); }
  getRange(r, c, nr = 1, nc = 1) { return new Range(this, r, c, nr, nc); }
  getDataRange() { return new Range(this, 1, 1, this.getLastRow(), this.getLastColumn()); }
  appendRow(a) { const r = this.getLastRow() + 1; a.forEach((x, j) => this._set(r, j + 1, x)); }
  deleteRow(n) { this.data.splice(n - 1, 1); this._shiftFormulas(n, 1); }
  deleteRows(n, k) { this.data.splice(n - 1, k); this._shiftFormulas(n, k); }
  _shiftFormulas(n, k) { const nf = {}; Object.keys(this.formulas).forEach(key => { const [r, c] = key.split(',').map(Number); if (r < n) nf[key] = this.formulas[key]; else if (r >= n + k) nf[(r - k) + ',' + c] = this.formulas[key]; }); this.formulas = nf; }
}
class Book {
  constructor(seed) { this.sheets = {}; Object.keys(seed).forEach(n => { this.sheets[n] = new Sheet(this, n, seed[n]); }); }
  getSheetByName(n) { return this.sheets[n] || null; }
  insertSheet(n) { this.sheets[n] = new Sheet(this, n, []); return this.sheets[n]; }
}

function createEnv(opts = {}) {
  const seed = JSON.parse(fs.readFileSync(path.join(__dirname, 'workbook_seed.json'), 'utf8'));
  Object.assign(seed, opts.seedOverride || {});
  const book = new Book(seed);
  const props = {}, cacheStore = {}, tg = [];
  let fakeNow = new Date('2026-11-16T07:00:00+07:00').getTime(); // Senin
  let msgId = 1000;
  class FDate extends Date { constructor(...a) { if (a.length === 0) super(fakeNow); else super(...a); } static now() { return fakeNow; } }
  const backendUrl = opts.backendUrl || 'http://127.0.0.1:8765';
  const ctx = {
    console, Logger: { log: () => {} }, Date: FDate,
    PropertiesService: { getScriptProperties: () => ({
      getProperty: k => (k in props ? props[k] : null), setProperty: (k, v) => { props[k] = String(v); },
      deleteProperty: k => { delete props[k]; }, getProperties: () => Object.assign({}, props) }) },
    CacheService: { getScriptCache: () => ({ get: k => (k in cacheStore ? cacheStore[k] : null), put: (k, v) => { cacheStore[k] = String(v); }, remove: k => { delete cacheStore[k]; } }) },
    SpreadsheetApp: { openById: () => book },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    ScriptApp: { _t: [], getProjectTriggers() { return ctx.ScriptApp._t; }, deleteTrigger() {}, newTrigger() { return { timeBased: () => ({ everyMinutes: () => ({ create: () => { ctx.ScriptApp._t.push({ getHandlerFunction: () => 'runNotifikasiTerjadwal' }); } }) }) }; } },
    HtmlService: { createHtmlOutput: s => ({ html: s }) },
    Session: { getScriptTimeZone: () => 'Asia/Jakarta' },
    Utilities: {
      Charset: { UTF_8: 'utf8' }, DigestAlgorithm: { SHA_256: 'sha256' },
      computeDigest: (alg, v) => Array.from(crypto.createHash('sha256').update(String(v), 'utf8').digest()).map(b => (b > 127 ? b - 256 : b)),
      sleep: () => {}, getUuid: () => crypto.randomUUID(),
      formatDate: (d, tz, fmt) => {
        const t = new Date(d.getTime() + 7 * 3600e3), p = (n, l = 2) => String(n).padStart(l, '0');
        const map = { yyyy: t.getUTCFullYear(), MM: p(t.getUTCMonth() + 1), dd: p(t.getUTCDate()), HH: p(t.getUTCHours()), mm: p(t.getUTCMinutes()), ss: p(t.getUTCSeconds()), H: t.getUTCHours(), m: t.getUTCMinutes(), u: t.getUTCDay() === 0 ? 7 : t.getUTCDay() };
        return fmt.replace(/yyyy|MM|dd|HH|mm|ss|H|m|u/g, k => map[k]);
      }
    },
    UrlFetchApp: { fetch(url, o = {}) {
      if (url.startsWith('https://api.telegram.org/')) {
        const method = url.split('/').pop().split('?')[0];
        const payload = o.payload ? JSON.parse(o.payload) : {};
        tg.push({ method, payload });
        const res = { ok: true, result: { message_id: ++msgId } };
        if (opts.tgFail && opts.tgFail(method, payload)) res.ok = false;
        return { getContentText: () => JSON.stringify(res), getResponseCode: () => 200 };
      }
      if (url.startsWith(backendUrl)) {
        const args = ['-s', '-m', '60', '-w', '\n%{http_code}', '-X', o.method === 'post' ? 'POST' : 'GET', url];
        if (o.payload) args.push('-H', 'Content-Type: application/json', '-d', o.payload);
        Object.keys(o.headers || {}).forEach(h => args.push('-H', `${h}: ${o.headers[h]}`));
        const r = spawnSync('curl', args, { encoding: 'utf8' });
        const out = r.stdout || ''; const i = out.lastIndexOf('\n');
        return { getContentText: () => out.slice(0, i), getResponseCode: () => Number(out.slice(i + 1)) };
      }
      throw new Error('URL tidak dikenal: ' + url);
    } },
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'Code.gs'), 'utf8'), ctx, { filename: 'Code.gs' });
  props.BOT_TOKEN = 'TEST'; props.SPREADSHEET_ID = 'X'; props.APPS_SCRIPT_URL = 'http://x'; props.BACKEND_URL = backendUrl;
  let uid = 1;
  const env = {
    book, props, cacheStore, tg, ctx,
    setNow(iso) { fakeNow = new Date(iso).getTime(); },
    advance(min) { fakeNow += min * 60e3; },
    run(code) { return vm.runInContext(code, ctx); },
    sheet: n => book.sheets[n],
    rows: n => book.sheets[n].data.slice(1).filter(r => r.some(x => x !== '')),
    clear() { tg.length = 0; },
    // Kirim pesan teks ke webhook.
    say(chatId, text, from) {
      const update = { update_id: ++uid + 1e6, message: { message_id: ++msgId, chat: { id: chatId, type: 'private' }, from: { id: from || chatId }, text } };
      env.clear(); ctx.doPost({ postData: { contents: JSON.stringify(update) } }); return env.bot();
    },
    // Tekan tombol inline pada pesan terakhir bot (atau message_id tertentu).
    press(chatId, data, from) {
      const update = { update_id: ++uid + 1e6, callback_query: { id: 'cb' + uid, data, from: { id: from || chatId }, message: { message_id: env.lastBotMessageId || 1, chat: { id: chatId } } } };
      env.clear(); ctx.doPost({ postData: { contents: JSON.stringify(update) } }); return env.bot();
    },
    // Ringkasan keluaran bot: semua sendMessage/editMessageText sejak clear().
    bot() {
      const out = tg.filter(x => ['sendMessage', 'editMessageText'].includes(x.method)).map(x => ({ method: x.method, chat: x.payload.chat_id, text: x.payload.text, markup: x.payload.reply_markup }));
      return out;
    },
    toasts() { return tg.filter(x => x.method === 'answerCallbackQuery').map(x => x.payload.text).filter(Boolean); },
    deleted() { return tg.filter(x => x.method === 'deleteMessage').length; },
    buttons(msg) { const m = msg.markup; if (!m) return []; return (m.inline_keyboard || m.keyboard || []).flat().map(b => b.text); },
    strip: t => String(t).replace(/<[^>]+>/g, ''),
  };
  return env;
}
module.exports = { createEnv };
