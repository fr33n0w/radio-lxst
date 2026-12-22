"use strict";
// radio-lxst web control: the remote control window in a browser (same state, same commands).

const TABS = ["Listeners", "RRC Chat", "Input", "Playlist", "Schedule", "Settings", "Replies", "NomadNet", "Stats",
  "Social", "Plugins", "Console", "Log", "MASTER OUT"];
const TYPE_WAIT = 1200;  // ms after the last key before a typed field goes to the station
let K = {effects: [], beat: [], loop_n: [], loop_times: [], jingle_fades: []};  // the station's choices
const TAB_KEYS = {"RRC Chat": "chat", "Input": "input", "Playlist": "playlist", "Schedule": "schedule", "Settings": "settings",
  "Replies": "replies", "NomadNet": "page", "Stats": "stats", "Social": "social", "Plugins": "plugins", "MASTER OUT": "master"};
const STATE_EVERY = 400, SLOW_EVERY = 3000, EDIT_HOLD = 3000, TICK = 120;
const LCD_H = 179, WAVE_EXTRA = 42, BAND_Y = 118, BAND_TEXT_Y = 130, BAND_SEP_Y = 141, BAND_BAR_Y = 153;
const WAVE_Y = BAND_SEP_Y + WAVE_EXTRA / 2, WAVE_HALF = 17, LOGO_BOX = 96, COVER_BOX = 64, BAR_HALF = 5, TIMES_DY = 9;
const VU_MIN_DB = -48, VU_TOP = 10, VU_BOTTOM = 100;
// display fonts: the theme's mono font, sized to the width of the bundled one (same layout), as the station window
let F_LCD = "13px RadioLcd, Consolas, monospace", F_BIG = "bold 20px RadioLcd, Consolas, monospace",
  F_BOLD = "bold 13px RadioLcd, Consolas, monospace", F_SMALL = "11px RadioLcd, Consolas, monospace";
const MONO_FAMILIES = ["Consolas", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Menlo", "Courier New"];
const UI_FAMILIES = ["Tahoma", "Segoe UI", "DejaVu Sans", "Noto Sans", "Liberation Sans", "Helvetica"];

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

let C = {};            // theme colours
let themes = {};
let st = null;         // last state from the station
let rx = 0;            // when it came (ms)
let logSeq = null, waveKey = null, wave = null;
let tab = localStorage.getItem("rlx_tab") || "Listeners";
let tick = 0, misses = 0, polling = false, slow = false;
let vu = [0, 0], limNow = 0, bands = null;
const pending = new Map();   // command id -> {line, quiet, then}
const edited = {};           // mix control -> time moved here
let mixJob = null, askCmd = null, askJob = null, flash = ["", 0], restarting = null;
const hist = []; let histI = 0;
const view = JSON.parse(localStorage.getItem("rlx_view") || '{"cover":true,"wave":true,"spec":true,"fx":true}');
FX.on = view.fx !== false;

// ---------- server
async function api(path, body) {
  const opt = body === undefined ? {credentials: "same-origin"} :
    {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json", "X-Radio-Lxst": "1"},
     body: JSON.stringify(body)};
  const r = await fetch(path, opt);
  let d = null;
  try { d = await r.json(); } catch (e) { d = null; }
  if (r.status === 401) { showLogin(); throw new Error("login"); }
  return {status: r.status, d: d || {}};
}

async function boot() {
  let s;
  try { s = (await fetch("/api/session", {credentials: "same-origin"}).then((r) => r.json())); }
  catch (e) { $("loginErr").textContent = "The station does not answer"; $("login").hidden = false; return; }
  if (!s.logged) return showLogin();
  showApp();
}

function showLogin() {
  polling = false;
  monStop();
  $("app").hidden = true;
  $("login").hidden = false;
  document.title = "radio-lxst web control";
  setTimeout(() => $("pw").focus(), 0);
}

async function login(ev) {
  ev.preventDefault();
  $("loginErr").textContent = "";
  try {
    const r = await api("/api/login", {pw: $("pw").value});
    if (r.status !== 200) { $("loginErr").textContent = r.d.err || "refused"; return; }
  } catch (e) { $("loginErr").textContent = "The station does not answer"; return; }
  $("pw").value = "";
  showApp();
}

async function showApp() {
  $("login").hidden = true;
  api("/api/session").then((r) => setLocal(r.d.local)).catch(() => {});
  $("app").hidden = false;
  try {
    try { await document.fonts.load("13px RadioLcd"); } catch (e) { /* measured with the fallback */ }
    const t = await api("/api/theme");
    themes = t.d.themes || {};
    Object.assign(thInfo, {custom: t.d.custom || [], bars: t.d.bars || ["classic"], fx: t.d.fx || ["none"], tag: t.d.tag || thInfo.tag});
    Object.assign(TH_NAMES, t.d.labels || {});
    const sel = $("theme");
    sel.textContent = "";
    for (const n of Object.keys(themes)) sel.append(new Option(n, n));
    const want = localStorage.getItem("rlx_theme");
    sel.value = want && themes[want] ? want : t.d.current;
    applyTheme(sel.value);
    const p = await api("/api/consts");
    K = p.d;
    const dl = $("presets");
    dl.textContent = "";
    for (const c of K.presets || []) dl.append(new Option(c));
    fillChoices();
  } catch (e) { if (e.message === "login") return; }
  if (!polling) { polling = true; poll(); }
}

const COLOR_KEYS = ["BG", "PANEL", "EDGE", "TEXT", "DIM", "LCD_BG", "LCD", "LCD_DIM", "RED", "AMBER", "CYAN", "VIOLET",
  "ACTIVE", "VU_OFF"];
const famList = (fams) => fams.map((f) => (/^[\w-]+$/.test(f) ? f : JSON.stringify(f))).join(", ");

function fitFont(fams, px, bold) {
  // a wider theme font gets smaller: 20 characters as wide as the bundled font's
  const c = document.createElement("canvas").getContext("2d"), w = bold ? "bold " : "";
  c.font = `${w}${px}px RadioLcd, monospace`;
  const ref = c.measureText("0".repeat(20)).width;
  c.font = `${w}${px}px ${fams}, RadioLcd, monospace`;
  const got = c.measureText("0".repeat(20)).width;
  const size = got > ref * 1.02 ? Math.max(6, Math.floor(px * ref / got * 2) / 2) : px;
  return `${w}${size}px ${fams}, RadioLcd, monospace`;
}

function setFonts(p) {
  const mono = famList([...(p.MONO || []), ...MONO_FAMILIES]), b = !!p.BOLD;
  F_LCD = fitFont(mono, 13, b); F_BIG = fitFont(mono, 20, true); F_BOLD = fitFont(mono, 13, true); F_SMALL = fitFont(mono, 11, b);
  const ui = famList([...(p.UI || []), ...UI_FAMILIES]) + ", sans-serif";
  document.body.style.fontFamily = ui;
  document.body.style.fontWeight = b ? "bold" : "";
}

function applyTheme(name, parts) {
  const p = parts || themes[name] || themes.Classic || {};
  C = {};
  for (const k of COLOR_KEYS) if (p[k]) C[k] = p[k];
  for (const [k, v] of Object.entries(C)) document.documentElement.style.setProperty("--" + k, v);
  FX.bar = p.BAR || "classic"; FX.fx = p.FX || "none"; FX.snow = !!p.SNOW;
  setFonts(p);
  lcd.specX0 = [0, 0];
}

async function poll() {
  while (polling) {
    const t0 = performance.now();
    const req = {log: logSeq, wave: waveKey, dt: (slow ? SLOW_EVERY : STATE_EVERY) / 1000, tab: TAB_KEYS[tab] || ""};
    if (tab === "Playlist") Object.assign(req, {pl_key: PL.key, jg_key: PL.jgKey, bad_key: PL.badKey});
    if (tab === "MASTER OUT") Object.assign(req, {ms_key: MS.key, mu_key: MS.ukey});
    if (tab === "RRC Chat") Object.assign(req, {chat_seq: WK.chat_seq, hubs_key: WK.hubs_key});
    if (tab === "Schedule") req.sc_ver = WK.sc_ver;
    if (tab === "Social") Object.assign(req, {cm_key: WK.cm_key, so_key: WK.so_key});
    if (tab === "Plugins") req.pg_key = WK.pg_key;
    if (tab === "Replies") req.rep_key = WK.rep_key;
    if (tab === "Stats") req.st_key = WK.st_key;
    if (MON.on) req.mon_page = MON.page;
    let r = null;
    try { r = await api("/api/state", req); } catch (e) { if (e.message === "login") return; }
    if (!r || r.status !== 200) {
      misses += 1;
      if (misses >= 3 && st) { st = null; bands = null; }
      setStatus(restarting ? `${restarting} is restarting, reconnecting...` :
        r ? `The station answers: ${r.d.err || r.status}` : "The station does not answer, trying again", true);
    } else {
      misses = 0;
      take(r.d);
    }
    const rtt = performance.now() - t0;
    slow = rtt > 1000;
    await new Promise((ok) => setTimeout(ok, Math.max(0, (slow ? SLOW_EVERY : STATE_EVERY) - rtt)));
  }
}

function send(line, opt = {}) {
  if (!opt.quiet) out("> " + line, "cmd");
  if (!st) { out("not connected", "bad"); return; }
  api("/api/ctl", opt.order != null ? {line, order: opt.order} : {line}).then((r) => {
    if (r.d.id != null) pending.set(r.d.id, {line, ...opt});
    else out("  err " + (r.d.err || "refused"), "bad");
  }).catch(() => out("  err the station does not answer", "bad"));
}

// ---------- state
function take(d) {
  const first = st === null;
  st = d;
  rx = performance.now();
  if (first) {
    if (restarting) { setStatus(`${d.info.name} is back` + (d.snap.on_air ? " on air" : "")); restarting = null; }
    document.title = `radio-lxst web control - ${d.info.name}`;
  }
  if (typeof d.seq === "number") logSeq = d.seq;
  for (const l of d.log || []) addLine($("log"), l);
  if (d.wave) { waveKey = d.wave[0]; wave = {key: d.wave[0], pk: b64bytes(d.wave[1]), mn: b64bytes(d.wave[2])}; }
  const pk = d.pk || [0, 0];
  vu = vu.map((v, i) => Math.max(v, pk[i]));
  limNow = d.lim || 0;
  bands = d.bands ? d.bands.map((b) => b / 255) : null;
  limMark(d);
  for (const [cid, good, lines] of d.res || []) result(cid, good, lines);
  syncMix(d.s || {});
  fillFolders(d);
  fillListeners(d.snap);
  if (d.input) fillInput(d.input);
  if (d.set) fillSet(d.set);
  if (d.pl) fillPl(d.pl);
  if (d.master) fillMaster(d.master);
  if (d.chat) {
    if (typeof d.chat.seq === "number") WK.chat_seq = d.chat.seq;
    if ("hubs_key" in d.chat) WK.hubs_key = d.chat.hubs_key;
    fillChat(d.chat);
  }
  if (d.sch) { if ("entries" in d.sch) WK.sc_ver = d.sch.ver; fillSch(d.sch); }
  if (d.soc) { if ("cm" in d.soc) WK.cm_key = d.soc.ck; if ("lk" in d.soc) WK.so_key = d.soc.sk; fillSoc(d.soc); }
  if (d.plg) { if ("rows" in d.plg) WK.pg_key = d.plg.key; fillPlg(d.plg); }
  if (d.rep) { if ("texts" in d.rep) WK.rep_key = d.rep.key; fillRep(d.rep); }
  if (d.stats) { if ("top" in d.stats) WK.st_key = d.stats.key; fillStats(d.stats); }
  if (d.page) fillPage(d.page);
  monTake(d.mon);
  const u = d.use;
  $("use").textContent = Array.isArray(u) ? `CPU ${Math.round(u[0])}%   RAM ${u[1]} MB` : "";
  buttons(d);
  const name = d.info.name;
  $("conn").textContent = `Connected to ${name}, radio-lxst ${d.v}`;
  $("conn").className = "conn ok";
  $("forLbl").textContent = `Commands for ${name}:`;
}

function result(cid, good, lines) {
  const p = pending.get(cid);
  if (!p) return;
  pending.delete(cid);
  const w = p.line.split(/\s+/)[0].toLowerCase();
  if (good && w === "restart" && st) restarting = st.info.name;
  if (good && w === "shutdown") setTimeout(() => setStatus("The station was shut down", true), 2500);
  if (p.quiet) {
    if (good) {
      if (p.then) p.then(lines || []);
      else if (p.flash && lines && lines.length) doFlash(lines[0]);
      return;
    }
    if (p.fail) { p.fail(lines || []); return; }
    const short = p.line.length <= 60 ? p.line : p.line.slice(0, 57) + "...";
    doFlash(`${short}: ${(lines && lines[0]) || "error"}`, 8000);
    out("> " + p.line, "cmd");
  }
  for (const l of (lines && lines.length ? lines : [good ? "ok" : "error"])) out((good ? "  " : "  err ") + l, good ? "" : "bad");
}

function b64bytes(s) {
  const bin = atob(s || "");
  const a = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
  return a;
}

// ---------- text boxes
function addLine(box, text, cls) {
  const atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 4;
  const s = el("span", cls || null, text + "\n");
  box.append(s);
  while (box.childNodes.length > 2000) box.firstChild.remove();
  if (atEnd) box.scrollTop = box.scrollHeight;
}
function out(text, cls) { addLine($("out"), text, cls); }

function setStatus(text, warn) { statusText = [text, !!warn]; }
let statusText = ["", false];
function doFlash(text, ms = 4000) { flash = [text, performance.now() + ms]; }

function showStatus() {
  const s = $("status");
  if (performance.now() < flash[1]) { s.textContent = flash[0]; s.className = "status flash"; return; }
  let [text, warn] = statusText;
  if (st && !warn) {
    const sn = st.snap;
    text = `${st.info.name}   buffer ${(sn.buffer_ms / 1000).toFixed(1)} s   send late ${Math.round(sn.late_ms)} ms   ` +
      `missing frames ${st.info.late || 0}` + monText();
  }
  if (!st) { $("conn").textContent = "Not connected"; $("conn").className = "conn"; $("forLbl").textContent = ""; }
  s.textContent = text;
  s.className = warn ? "status warn" : "status";
}

// ---------- controls
function buttons(d) {
  const sn = d.snap, info = d.info, on = sn.on_air;
  $("bStop").disabled = !(on || sn.waiting);
  $("bNext").disabled = !(on && info.folder);
  const aw = sn.announce_wait || 0;
  $("bAnn").textContent = aw ? `Announce in ${Math.floor(aw / 60)}:${String(Math.floor(aw % 60)).padStart(2, "0")}` : "Announce now";
  $("bAnn").disabled = !!aw;
  const m = !!(d.s || {}).master_on;
  $("bMaster").textContent = m ? "Master DSP on" : "Master DSP off";
  $("bMaster").className = m ? "master-on" : "";
}

function ask(what) {
  if (!st) return;
  const on = st.snap.on_air, name = st.info.name;
  let text, go;
  if (what === "shutdown") {
    if (!(st.s || {}).remote_shutdown) {
      doFlash("Shut down is not allowed: on the station run --ctl remote shutdown on (GUI station: Settings)", 8000);
      return;
    }
    [text, go] = [`Shut down ${name}? It cannot be started again from this page.`, "Shut down station"];
  } else if (what === "stop") {
    if (!(on || st.snap.waiting)) return;
    [text, go] = [`Stop ${name}? Listeners will be cut off.`, "Stop station"];
  } else if (what === "next") {
    [text, go] = ["Skip to the next track on air?", "Next track"];
  } else if (what.startsWith("ban ")) {
    [text, go] = [`Ban listener ${what.slice(4)}? They are kept out (unban CALLID lets them back).`, "Ban"];
  } else if (what.startsWith("kick ")) {
    [text, go] = [`Cut listener ${what.slice(5)} off? They can call again.`, "Kick"];
  } else {
    [text, go] = [on ? `Restart ${name}? Listeners are cut off for a few seconds. This page stays open and reconnects.` :
      `Restart ${name}? This page stays open and reconnects.`, "Restart station"];
  }
  askCmd = what;
  $("askLbl").textContent = text;
  $("askGo").textContent = go;
  $("ask").hidden = false;
  clearTimeout(askJob);
  askJob = setTimeout(askHide, 15000);
}
function askHide() { clearTimeout(askJob); askCmd = null; $("ask").hidden = true; }
function askGo() {
  const c = askCmd;
  askHide();
  if (!c) return;
  if (c === "restart" && st) restarting = st.info.name;
  send(c);
}

function nextNow() {
  if (!st || !(st.snap.on_air && st.info.folder)) return;
  if ((st.s || {}).confirm_play !== false) return ask("next");
  send("next");
}

function folderGo() {
  const path = $("folder").value;
  if (!st || !path) return;
  if (path === st.air_folder) { doFlash("That folder is on air already"); return; }
  send(`source folder "${path}"`);
  send(st.snap.on_air ? "switch" : "onair");
}

let foldersShown = "";
function fillFolders(d) {
  const folders = d.folders || [], sel = $("folder"), key = JSON.stringify(folders);
  if (key !== foldersShown) {
    const keep = sel.value;
    foldersShown = key;
    sel.textContent = "";
    for (const f of folders) sel.append(new Option(f, f));
    if (folders.includes(keep)) sel.value = keep;
  }
  const s = d.s || {};
  if (!sel.value || !folders.includes(sel.value)) sel.value = d.air_folder || s.folder || folders[0] || "";
  const air = d.air_folder, on = d.snap.on_air;
  $("folderLbl").textContent = air && air === sel.value ? "on air" : on && !air && s.mode === "url" ? "stream on air" :
    on && !air ? "line input on air" : "";
}

function mixMoved(k) {
  edited[k] = performance.now();
  gainLabel();
  clearTimeout(mixJob);
  mixJob = setTimeout(mixSend, 400);
}
function gainLabel() {
  const g = Math.round(parseFloat($("gain").value) * 2) / 2;
  $("gainLbl").textContent = (g >= 0 ? "+" : "") + g.toFixed(1) + " dB";
}
function mixSend() {
  mixJob = null;
  if (!st) return;
  const s = st.s || {};
  const g = Math.round(parseFloat($("gain").value) * 2) / 2;
  if (Math.abs(g - (s.gain_db || 0)) >= 0.25) send(`volume ${g >= 0 ? "+" : ""}${g.toFixed(1)}`, {quiet: true});
  if ($("lim").checked !== !!s.limiter_on) send("limiter " + ($("lim").checked ? "on" : "off"), {quiet: true});
  const c = Math.max(-12, Math.min(0, parseFloat($("ceil").value)));
  if (!isNaN(c) && Math.abs(c - (s.limiter_ceiling_db || 0)) >= 0.05) send(`ceiling ${c}`, {quiet: true});
  const lufs = parseInt($("lufs").value, 10);
  if ($("norm").checked && (!s.norm_on || lufs !== s.norm_lufs)) send(`normalize ${lufs}`, {quiet: true});
  else if (!$("norm").checked && s.norm_on) send("normalize off", {quiet: true});
}
function syncMix(s) {
  const now = performance.now();
  const set = {gain_db: ["gain", "value"], limiter_on: ["lim", "checked"], limiter_ceiling_db: ["ceil", "value"],
    norm_on: ["norm", "checked"], norm_lufs: ["lufs", "value"]};
  for (const [k, [id, prop]] of Object.entries(set)) {
    if (s[k] == null || now - (edited[k] || 0) < EDIT_HOLD || mixJob) continue;
    const v = prop === "checked" ? !!s[k] : String(s[k]);
    if ($(id)[prop] !== v && document.activeElement !== $(id)) $(id)[prop] = v;
  }
  gainLabel();
}

// ---------- tab forms: fields with data-k follow the station, a change goes as --ctl lines
class Form {
  constructor(root, sendFn) {
    this.root = root; this.sendFn = sendFn; this.edited = {}; this.job = null; this.s = null;
    for (const e of root.querySelectorAll("[data-k]")) {
      const typed = e.hasAttribute("data-typed");
      e.addEventListener(typed ? "input" : "change", () => this.moved(e.dataset.k, typed));
    }
  }
  els(k) { return [...this.root.querySelectorAll(`[data-k="${k}"]`)]; }
  get(k) {
    const es = this.els(k);
    if (!es.length) return null;
    if (es[0].type === "radio") { const c = es.find((e) => e.checked); return c ? c.value : ""; }
    if (es[0].type === "checkbox") return es[0].checked;
    return es[0].value;
  }
  set(k, v) {
    const es = this.els(k);
    if (!es.length || es.includes(document.activeElement)) return;
    if (es[0].type === "radio") { for (const e of es) e.checked = e.value === String(v); return; }
    if (es[0].type === "checkbox") { es[0].checked = !!v; return; }
    const val = v == null ? "" : String(v);
    if (es[0].tagName === "SELECT" && val && ![...es[0].options].some((o) => o.value === val)) es[0].append(new Option(val, val));
    if (es[0].value !== val) es[0].value = val;
  }
  moved(k, typed) {
    this.edited[k] = performance.now();
    clearTimeout(this.job);
    this.job = setTimeout(() => { this.job = null; if (this.s && st) this.sendFn(this, this.s); }, typed ? TYPE_WAIT : 1);
  }
  held() { const now = performance.now(); return Object.values(this.edited).some((t) => now - t < EDIT_HOLD); }
  sync(s) {
    this.s = s;
    if (this.job || this.held()) return;
    for (const [k, v] of Object.entries(s)) this.set(k, v);
  }
}

function options(sel, values, keep = true) {
  const want = values.map((v) => Array.isArray(v) ? v : [String(v), String(v)]);
  const key = JSON.stringify(want);
  if (sel.dataset.opts === key) return;
  const cur = sel.value;
  sel.dataset.opts = key;
  sel.textContent = "";
  for (const [v, t] of want) sel.append(new Option(t, v));
  if (keep && cur && want.some(([v]) => v === cur)) sel.value = cur;
}

function fillChoices() {
  options($("inBeatN"), K.beat || []);
  options($("inLoopN"), K.loop_n || []);
  options($("inLoopTimes"), K.loop_times || []);
  options($("inJgFade"), K.jingle_fades || []);
  options($("set_logo_fx"), K.effects || []);
  options($("set_cover_fx"), K.effects || []);
  $("setAnnHelp").textContent = `minutes (0 = off, min ${K.ann_min}; at most one announce every ${Math.round(K.ann_gap / 60)} min)`;
  options($("pg_colors"), K.palettes || []);
  options($("monQ"), K.mon_q || [["HQ", "High"]]);
  const mq = localStorage.getItem("rlx_mon_q");
  $("monQ").value = mq && (K.mon_q || []).some(([v]) => v === mq) ? mq : K.mon_default || "HQ";
  $("pgAnnHelp").textContent = `min (min ${K.page_ann_min || 60}), on air or not`;
  $("ch_np_min").min = K.np_min || 5;
  $("sdDays").textContent = "";
  (K.days || []).forEach((d, i) => {
    const c = el("input");
    Object.assign(c, {type: "checkbox", id: "sdDay" + i});
    const l = el("label", null, d);
    l.htmlFor = c.id;
    $("sdDays").append(c, l);
  });
}

let inForm, setForm, inputsAsked = false, outputsAsked = false;

function inSend(f, s) {
  const out = [], v = (k) => f.get(k);
  const mode = v("mode");
  if (mode === "url") {
    const url = v("url").trim();
    if (url && (s.mode !== "url" || url !== s.url)) out.push(`source url ${url}`);
  } else if (mode === "folder") {
    const path = v("folder");
    if (path && (s.mode !== "folder" || path.toLowerCase() !== String(s.folder || "").toLowerCase())) out.push(`source folder "${path}"`);
  } else if (mode === "line") {
    const dev = v("input_device");
    if (dev && (s.mode !== "line" || dev !== s.input_device)) out.push(`source input "${dev}"`);
  }
  for (const [k, cmd] of [["shuffle", "shuffle"], ["trim_silence", "trim"], ["loop_out", "loop out"], ["loop_in", "loop in"]])
    if (v(k) !== !!s[k]) out.push(`${cmd} ${v(k) ? "on" : "off"}`);
  for (const [on, sec, cmd] of [["fade_on", "fade_s", "fade"], ["mix_on", "mix_s", "mix"]]) {
    const want = v(on), n = parseInt(v(sec), 10);
    if (want && n >= 1 && n <= 30 && (!s[on] || n !== s[sec])) out.push(`${cmd} ${n}`);
    else if (want && !s[on]) out.push(`${cmd} on`);
    else if (!want && s[on]) out.push(`${cmd} off`);
  }
  const bn = v("beat_n");
  if (v("beat_on") && (!s.beat_on || bn !== String(s.beat_n))) out.push(`beatmix ${bn}`);
  else if (!v("beat_on") && s.beat_on) out.push("beatmix off");
  for (const [k, word] of [["loop_n", "beats"], ["loop_times", "times"]])
    if (v(k) && v(k) !== String(s[k])) out.push(`loop ${word} ${v(k)}`);
  if ("jingle_on" in s) {
    const path = v("jingle_folder").trim();
    if (path && path !== (s.jingle_folder || "")) out.push(`jingles folder "${path}"`);
    const n = v("jingle_every").trim();
    if (/^\d+$/.test(n) && +n >= 1 && +n <= 99 && n !== String(s.jingle_every)) out.push(`jingles every ${n}`);
    const m = v("jingle_min").trim();
    if ("jingle_min" in s && /^\d+$/.test(m) && +m >= 1 && +m <= 240 && m !== String(s.jingle_min)) out.push(`jingles minutes ${m}`);
    if (["name", "random"].includes(v("jingle_order")) && v("jingle_order") !== s.jingle_order) out.push(`jingles order ${v("jingle_order")}`);
    if ("jingle_fade" in s && (K.jingle_fades || []).includes(v("jingle_fade")) && v("jingle_fade") !== s.jingle_fade) out.push(`jingles fade ${v("jingle_fade")}`);
    if (v("jingle_show") !== (s.jingle_show !== false)) out.push(`jingles show ${v("jingle_show") ? "on" : "off"}`);
    if (v("jingle_on") !== !!s.jingle_on) out.push(`jingles ${v("jingle_on") ? "on" : "off"}`);  // last: after a new folder
  }
  for (const line of out) send(line, {quiet: true});
}

function fillInput(c) {
  const s = c.s || {};
  if (!inputsAsked) {
    inputsAsked = true;
    askInputs();
  }
  options($("inFolder"), (st && st.folders) || []);
  inForm.sync(s);
  const setText = {url: `stream ${s.url || "(none)"}`, folder: `folder ${s.folder || "(none)"}`,
    line: `input ${s.input_device || "(none)"}`}[s.mode] || s.mode || "";
  const sn = st ? st.snap : {};
  $("inInfo").textContent = `Source: ${sn.source_state || ""}   ${sn.now_playing || ""}\n` +
    `Set on the station: ${setText}   (Switch now puts it on air, listeners stay connected)`;
  $("inNext").disabled = !(sn.on_air && st.info.folder);
  const n = c.jingles;
  $("inJgInfo").textContent = !("jingle_on" in s) || n == null ? "jingle folder on the station" :
    n < 0 ? "folder not found" : n === 0 ? "no audio files" : `${n} jingle${n === 1 ? "" : "s"}`;
}

function askInputs() {
  send("inputs", {quiet: true, then: (lines) => {
    const devs = lines.filter((l) => l && l !== "no input devices found");
    const cur = inForm.get("input_device");
    if (cur && !devs.includes(cur)) devs.push(cur);  // the one set, even if unplugged now
    options($("inDev"), devs);
  }});
}

function setSend(f, s) {
  const out = [], v = (k) => f.get(k);
  const name = v("name").trim();
  if (name && name !== s.name) out.push(`name ${name}`);
  const show = v("show_name").trim();
  if (show !== (s.show_name || "")) out.push(show ? `show ${show}` : "show off");
  for (const [k, cmd, lo] of [["slots", "slots", 0], ["announce_every_min", "announce every", 0], ["lxmf_every_h", "lxmf every", K.lxmf_min_h || 1]]) {
    const n = parseInt(v(k), 10);
    if (!isNaN(n) && n >= lo && n !== s[k]) out.push(`${cmd} ${n}`);
  }
  if (v("frame_ms") && v("frame_ms") !== String(s.frame_ms)) out.push("quality " + (v("frame_ms") === "120" ? "steady" : "high"));
  for (const [k, cmd] of [["hide_titles", "hide"], ["announce_on_start", "announce start"], ["auto_start", "autostart"],
    ["phone_60", "phone60"], ["lxmf_on", "lxmf"], ["lxmf_admin", "lxmf admin"], ["send_lyrics", "lyrics send"],
    ["allow_relay", "relays"], ["accept_votes", "votes"], ["send_covers", "cover send"]])
    if (v(k) !== !!s[k]) out.push(`${cmd} ${v(k) ? "on" : "off"}`);
  for (const [k, which] of [["logo_fx", "logo"], ["cover_fx", "track"]])
    if (v(k) && v(k) !== s[k]) out.push(`cover fx ${which} ${v(k)}`);
  const dev = v("monitor_device");
  if (dev && (dev === "Default" ? "" : dev) !== (s.monitor_device || "")) out.push("monitor device " + (dev === "Default" ? "default" : dev));
  for (const line of out) send(line, {quiet: true, flash: /^(name|show|hide) /.test(line)});
}

function fillSet(c) {
  const s = Object.assign({}, c.s || {});
  if (!outputsAsked) {
    outputsAsked = true;
    send("outputs", {quiet: true, then: (lines) => options($("set_mon"), ["Default", ...lines.filter((l) => l && l !== "no output devices found")])});
  }
  s.monitor_device = s.monitor_device || "Default";
  s.frame_ms = String(s.frame_ms);
  setForm.sync(s);
  for (const e of document.querySelectorAll("#tabSettings [data-id]")) {
    const val = (c.ids || {})[e.dataset.id] || "";
    if (e.value !== val) e.value = val;
  }
  const r = c.s || {};
  $("setLyr").textContent = r.send_lyrics && r.hide_titles ? "not sent now: Hide titles is on" : "";
  $("setHide").textContent = r.hide_titles && !(r.show_name || "").trim() ? "no transmission name: no title at all" : "";
  const na = st && st.snap.next_announce;
  $("setAnn").textContent = na != null ? `next announce in ${hms(Math.max(0, na))}` : "";
  $("setShut").textContent = "The remote control window can shut the station down: " + (r.remote_shutdown ? "yes" : "no") + " (changed on the station only)";
}

// ---------- playlist: the station's list, every action a --ctl line with track numbers of the order seen here
const PL = {key: null, jgKey: null, badKey: null, rows: null, meta: null, jg: [], bad: new Set(), words: [],
  sel: new Set(), jsel: new Set(), anchor: null, drawn: null, jgDrawn: null, marks: null, dragFrom: null, askJob: null};

function fillPl(c) {
  if (c.none) {
    PL.meta = null; PL.rows = null; PL.key = null;
    if (PL.drawn !== null) { $("plTable").tBodies[0].textContent = ""; PL.drawn = null; }
    $("plInfo").textContent = "No folder set on the station: choose one in Input";
    return;
  }
  if (Array.isArray(c.rows)) { PL.rows = c.rows; PL.key = c.key; }
  else if (c.patch && PL.rows) {
    for (const [i, row] of c.patch) {
      if (i >= 0 && i < PL.rows.length) {
        PL.rows[i] = row;
        const tr = document.getElementById("pl" + i);
        if (tr && PL.dragFrom === null) fillRow(tr, i, row, i === (PL.marks ? PL.marks[0] : -1));
      }
    }
    PL.key = c.key;
    PL.drawn = c.key;
  }
  if (Array.isArray(c.jingles)) { PL.jg = c.jingles; PL.jgKey = c.jk; }
  if (Array.isArray(c.bad)) { PL.bad = new Set(c.bad.filter((i) => Number.isInteger(i))); PL.badKey = c.bk; PL.marks = null; }
  PL.meta = c;
  if ("check" in c) $("plCheck").textContent = c.check ? "Stop check" : "Check files";
  if (!PL.rows) return;
  if ((PL.drawn !== c.key || PL.jgDrawn !== PL.jg) && PL.dragFrom === null) plDraw();
  plMarks();
  const nf = c.folders || 0, ck = c.check;
  $("plInfo").textContent = (c.scanned ? `${c.n != null ? c.n : PL.rows.length} tracks in ${nf} folder${nf === 1 ? "" : "s"}` : "scanning...") +
    `  (${c.on ? "on air" : "not on air"})` + (c.bpm_left ? `   BPM: ${c.bpm_left} to analyse` : "") +
    (Array.isArray(ck) && ck.length === 2 ? `   checking ${ck[0] + 1}/${ck[1]}` : "") +
    (PL.bad.size ? `   ${PL.bad.size} broken (red, not played)` : "");
  const s = (st && st.s) || {};
  if ("confirm_play" in s && performance.now() - (edited.confirm_play || 0) > EDIT_HOLD) $("plConfirm").checked = !!s.confirm_play;
}

function plFmt(i, row, air) {
  const [name, dur, bpm, gain, now, plays] = row;
  let last = row[6];
  if (last) {
    const d = new Date(last * 1000), today = new Date().toDateString() === d.toDateString();
    const p2 = (n) => String(n).padStart(2, "0");
    last = (today ? "" : `${p2(d.getDate())}/${p2(d.getMonth() + 1)}/${String(d.getFullYear()).slice(2)} `) + `${p2(d.getHours())}:${p2(d.getMinutes())}`;
  }
  const length = dur ? (dur < 3600 ? `${Math.floor(dur / 60)}:${String(dur % 60).padStart(2, "0")}` : hms(dur)) : "";
  return [air ? "▶" : String(i + 1), name, length, bpm, gain, now ? "✓" : "", plays || "", last || ""];
}
const PL_CLS = ["num", "track", "num", "num", "num", "c", "num", ""];

function fillRow(tr, i, row, air) {
  const vals = plFmt(i, row, air);
  if (!tr.cells.length) vals.forEach((_, k) => tr.append(el("td", PL_CLS[k] || null)));
  vals.forEach((v, k) => { if (tr.cells[k].textContent !== String(v)) tr.cells[k].textContent = v; });
  tr.cells[1].title = row[0];
}

function plDraw() {
  const tb = $("plTable").tBodies[0], wrap = $("plWrap"), top = wrap.scrollTop;
  const keep = new Set([...PL.sel].map((i) => PL.drawnRows && PL.drawnRows[i] ? PL.drawnRows[i][0] : null));
  PL.sel.clear(); PL.jsel.clear();
  const frag = document.createDocumentFragment(), words = PL.words;
  const jat = new Map();
  if (!words.length) PL.jg.forEach((slot, k) => { if (Array.isArray(slot) && slot.length === 3) { if (!jat.has(slot[0])) jat.set(slot[0], []); jat.get(slot[0]).push([k, slot]); } });
  const jrows = (after) => {
    for (const [k, [, name, on]] of jat.get(after) || []) {
      const tr = el("tr", on ? "air" : "jingle");
      tr.id = "pj" + k; tr.dataset.j = k;
      [on ? "▶" : "♪", `♪ ${name}`, "", "", "", "", "", ""].forEach((v, c) => tr.append(el("td", PL_CLS[c] || null, v)));
      frag.append(tr);
    }
  };
  jrows(-1);
  let shown = 0;
  PL.rows.forEach((row, i) => {
    if (words.length && !words.every((w) => row[0].toLowerCase().includes(w))) return;
    shown++;
    const tr = el("tr", PL.bad.has(i) ? "bad" : null);
    tr.id = "pl" + i; tr.dataset.i = i; tr.draggable = !words.length;
    fillRow(tr, i, row, false);
    if (keep.has(row[0])) { PL.sel.add(i); tr.classList.add("sel"); }
    frag.append(tr);
    jrows(i);
  });
  tb.textContent = "";
  tb.append(frag);
  wrap.scrollTop = top;
  PL.drawn = PL.meta ? PL.meta.key : null; PL.jgDrawn = PL.jg; PL.drawnRows = PL.rows; PL.marks = null;
  $("plFound").textContent = words.length ? `${shown} of ${PL.rows.length} tracks` : "";
}

function plMarks() {
  const m = PL.meta || {}, air = m.air != null ? m.air : -1, mixing = new Set(m.mixing || []);
  const state = air + "|" + [...mixing].join(",");
  if (PL.marks && PL.marks[1] === state) return;
  const old = PL.marks ? PL.marks[2] : new Set();
  const touch = new Set([air, ...mixing, ...old]);
  for (const i of touch) {
    const tr = document.getElementById("pl" + i);
    if (!tr || !PL.rows[i]) continue;
    fillRow(tr, i, PL.rows[i], i === air);
    tr.classList.toggle("air", i === air && !mixing.has(i));
    tr.classList.toggle("mix", mixing.has(i));
    tr.classList.toggle("bad", PL.bad.has(i) && i !== air && !mixing.has(i));
    if (i === air && !(PL.marks && PL.marks[0] === air) && !PL.words.length) {
      const w = $("plWrap");
      if (tr.offsetTop < w.scrollTop || tr.offsetTop > w.scrollTop + w.clientHeight - 30) w.scrollTop = tr.offsetTop - w.clientHeight / 3;
    }
  }
  PL.marks = [air, state, new Set([air, ...mixing])];
}

function plNums() { return [...PL.sel].sort((a, b) => a - b).map((i) => i + 1); }

function plSelect(tr, ev) {
  if (tr.dataset.j != null) {
    const k = +tr.dataset.j;
    if (!(ev.ctrlKey || ev.metaKey)) plClearSel();
    PL.jsel.has(k) ? PL.jsel.delete(k) : PL.jsel.add(k);
    tr.classList.toggle("sel", PL.jsel.has(k));
    return;
  }
  const i = +tr.dataset.i;
  if (ev.shiftKey && PL.anchor !== null) {
    const rows = [...$("plTable").tBodies[0].rows].filter((r) => r.dataset.i != null);
    const a = rows.findIndex((r) => +r.dataset.i === PL.anchor), b = rows.indexOf(tr);
    if (!(ev.ctrlKey || ev.metaKey)) plClearSel();
    for (const r of rows.slice(Math.min(a, b), Math.max(a, b) + 1)) { PL.sel.add(+r.dataset.i); r.classList.add("sel"); }
    return;
  }
  if (ev.ctrlKey || ev.metaKey) {
    PL.sel.has(i) ? PL.sel.delete(i) : PL.sel.add(i);
    tr.classList.toggle("sel", PL.sel.has(i));
  } else {
    plClearSel();
    PL.sel.add(i); tr.classList.add("sel");
  }
  PL.anchor = i;
}
function plClearSel() {
  for (const tr of $("plTable").querySelectorAll("tr.sel")) tr.classList.remove("sel");
  PL.sel.clear(); PL.jsel.clear();
}

function plSend(cmd, sel) {
  if (!PL.meta) return;
  if (sel) {
    const nums = plNums();
    if (!nums.length) { doFlash("Select tracks first", 3000); return; }
    send(`${cmd} ${nums.join(",")}`, {quiet: true, flash: true, order: PL.meta.order});
  } else send(cmd, {quiet: true, flash: true});
}

function plAsk(text, onYes, yes = "Play") {
  $("plAskText").textContent = text;
  $("plAskYes").hidden = !onYes;
  $("plAskYes").textContent = yes;
  $("plAskYes").onclick = () => { plAskHide(); onYes && onYes(); };
  $("plAskNo").textContent = onYes ? "Cancel" : "OK";
  $("plAsk").hidden = false;
  clearTimeout(PL.askJob);
  PL.askJob = setTimeout(plAskHide, 15000);
}
function plAskHide() { clearTimeout(PL.askJob); $("plAsk").hidden = true; }

function plPlayNow() {
  const nums = plNums();
  if (!nums.length || !st || !PL.rows) return;
  const n = nums[0], name = PL.rows[n - 1][0], on = st.snap.on_air;
  if (on && !st.info.folder) return plAsk("On air with a stream or line input: switch to the folder in Input first");
  const go = () => send(`play ${n}`, {quiet: true, flash: true, order: PL.meta.order});
  if (!on) plAsk(`The station is off air. Start streaming with ${name} ?`, go, "Go on air");
  else if ($("plConfirm").checked) plAsk(`Play now on air: ${name} ?`, go);
  else go();
}
function plSkip() {
  if (!(st && st.snap.on_air && st.info.folder)) return;
  const go = () => send("next", {quiet: true});
  if ($("plConfirm").checked) plAsk("Skip to the next track on air ?", go); else go();
}
function plMove(step) {
  if (PL.words.length) { $("plFound").textContent = "Clear the search to move tracks"; return; }
  const nums = plNums();
  if (nums.length && PL.meta) send(`move ${nums.join(",")} ${step}`, {quiet: true, order: PL.meta.order});
}
function plRemove() {
  if (!PL.meta) return;
  for (const k of PL.jsel) if (PL.jg[k]) send(`jingles remove ${PL.jg[k][0] + 1}`, {quiet: true, flash: true, order: PL.meta.order});
  if (PL.jsel.size && !PL.sel.size) return;
  plSend("remove", true);
}
function plCheck() {
  if (!PL.meta) return;
  if (PL.meta.check) send("check stop", {quiet: true, flash: true});
  else if (PL.sel.size) plSend("check", true);
  else send("check all", {quiet: true, flash: true});
}

function wirePl() {
  const tb = $("plTable").tBodies[0];
  tb.addEventListener("click", (ev) => { const tr = ev.target.closest("tr"); if (tr) plSelect(tr, ev); });
  tb.addEventListener("dblclick", (ev) => { const tr = ev.target.closest("tr"); if (tr && tr.dataset.i != null) { plClearSel(); PL.sel.add(+tr.dataset.i); tr.classList.add("sel"); plPlayNow(); } });
  tb.addEventListener("dragstart", (ev) => {
    const tr = ev.target.closest("tr");
    if (!tr || tr.dataset.i == null || PL.words.length) { ev.preventDefault(); return; }
    PL.dragFrom = +tr.dataset.i;
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", String(PL.dragFrom));
  });
  tb.addEventListener("dragover", (ev) => {
    if (PL.dragFrom === null) return;
    ev.preventDefault();
    const tr = ev.target.closest("tr");
    for (const r of tb.querySelectorAll("tr.drop")) if (r !== tr) r.classList.remove("drop");
    if (tr) tr.classList.add("drop");
  });
  tb.addEventListener("drop", (ev) => {
    ev.preventDefault();
    const tr = ev.target.closest("tr"), from = PL.dragFrom;
    PL.dragFrom = null;
    for (const r of tb.querySelectorAll("tr.drop")) r.classList.remove("drop");
    if (!tr || from === null || !PL.meta) return;
    const rows = [...tb.rows], at = rows.indexOf(tr);
    let pos = rows.slice(0, at).filter((r) => r.dataset.i != null).length + 1;  // tracks only, not jingle rows
    if (pos > from + 1) pos -= 1;  // dropped below itself: the rows above move up by one
    if (pos !== from + 1) send(`move ${from + 1} to ${pos}`, {quiet: true, order: PL.meta.order});
  });
  tb.addEventListener("dragend", () => { PL.dragFrom = null; for (const r of tb.querySelectorAll("tr.drop")) r.classList.remove("drop"); });
  $("plWrap").addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "a") {
      ev.preventDefault();
      for (const tr of tb.rows) if (tr.dataset.i != null) { PL.sel.add(+tr.dataset.i); tr.classList.add("sel"); }
    } else if (ev.key === "Enter") plPlayNow();
    else if (ev.key === "Delete") plRemove();
  });
  let findJob = null;
  $("plFind").addEventListener("input", () => {
    clearTimeout(findJob);
    findJob = setTimeout(() => {
      const w = $("plFind").value.toLowerCase().split(/\s+/).filter(Boolean);
      if (w.join(" ") === PL.words.join(" ")) return;
      PL.words = w;
      if (PL.rows) { plDraw(); plMarks(); }
    }, 250);
  });
  $("plFind").addEventListener("keydown", (ev) => { if (ev.key === "Escape") { $("plFind").value = ""; $("plFind").dispatchEvent(new Event("input")); } });
  $("plFindX").onclick = () => { $("plFind").value = ""; $("plFind").dispatchEvent(new Event("input")); };
  $("plConfirm").onchange = () => { edited.confirm_play = performance.now(); send("confirm " + ($("plConfirm").checked ? "on" : "off"), {quiet: true}); };
  $("plUp").onclick = () => plMove("up");
  $("plDown").onclick = () => plMove("down");
  $("plJingle").onclick = () => {
    const nums = plNums();
    if (!nums.length) return plAsk("Select a track, then press + Jingle again: the jingle goes after it.");
    if (PL.meta) send(`jingles add ${nums[nums.length - 1]}`, {quiet: true, flash: true, order: PL.meta.order});
  };
  $("plRemove").onclick = plRemove;
  $("plClear").onclick = () => PL.rows && PL.rows.length && plAsk("Clear the whole list? Files stay on disk, adding the folder on the station brings them back.", () => plSend("clear yes"), "Clear");
  $("plPlay").onclick = plPlayNow;
  $("plQueue").onclick = () => plSend("queue", true);
  $("plSkip").onclick = plSkip;
  $("plUnplayed").onclick = () => plSend("unplayed", true);
  $("plShuffle").onclick = () => plSend("reshuffle");
  $("plSort").onchange = () => { const v = $("plSort").value; $("plSort").value = ""; if (v) plSend(v); };
  $("plBpm").onclick = () => plSend("bpm", true);
  $("plCheck").onclick = plCheck;
  $("plRescan").onclick = () => plSend("rescan");
  $("plAskNo").onclick = plAskHide;
}

// ---------- the page on the station's computer: files and folders of that computer (terminal-only from afar)
let LOCAL = false;
function setLocal(on) {
  LOCAL = !!on;
  for (const e of document.querySelectorAll(".here")) e.hidden = !LOCAL;
}

const PK = {kind: "", multi: false, path: "", files: [], sel: new Set(), anchor: null, done: null};
const PK_TITLES = {audio: "Add tracks to the playlist", folder: "Choose a folder", playlist: "Add the tracks of a playlist file",
  image: "Choose a picture"};

function pick(kind, multi = false, title = "") {
  PK.kind = kind; PK.multi = multi;
  $("pkTitle").textContent = title || PK_TITLES[kind] || "";
  $("pkAll").hidden = !multi;
  $("pkOk").textContent = kind === "folder" ? "Choose this folder" : multi ? "Add" : "OK";
  $("picker").hidden = false;
  pkOpen(localStorage.getItem("rlx_pick_" + kind) || "");
  $("pkList").focus();
  return new Promise((res) => { PK.done = res; });
}

function pkOpen(path) {
  api("/api/browse", {path, kind: PK.kind}).then((r) => {
    if (r.status !== 200) { $("pkInfo").textContent = r.d.err || "error"; return; }
    const d = r.d, list = $("pkList");
    PK.path = d.path; PK.parent = d.parent; PK.sep = d.sep; PK.files = d.files; PK.sel.clear(); PK.anchor = null;
    $("pkPath").value = d.path;
    $("pkUp").disabled = !d.parent;
    const roots = $("pkRoots");
    roots.textContent = "";
    for (const rt of d.roots) { const b = el("button", null, rt); b.type = "button"; b.onclick = () => pkOpen(rt); roots.append(b); }
    list.textContent = "";
    for (const n of d.dirs) { const e = el("div", "dir", n); e.dataset.dir = n; list.append(e); }
    d.files.forEach((n, i) => { const e = el("div", "file", n); e.dataset.i = i; list.append(e); });
    list.scrollTop = 0;
    pkInfo(d.err);
  }).catch(() => {});
}

function pkJoin(name) { return PK.path.endsWith(PK.sep) ? PK.path + name : PK.path + PK.sep + name; }

function pkInfo(err) {
  const n = PK.sel.size;
  $("pkInfo").textContent = err ? `Cannot read this folder: ${err}` : PK.kind === "folder" ? PK.path :
    PK.files.length ? (n ? `${n} selected` : `${PK.files.length} file${PK.files.length === 1 ? "" : "s"} here`) : "no files of this kind here";
}

function pkClose(paths) {
  $("picker").hidden = true;
  if (paths && paths.length) localStorage.setItem("rlx_pick_" + PK.kind, PK.path);
  const done = PK.done;
  PK.done = null;
  if (done) done(paths && paths.length ? paths : null);
}

function pkOk() {
  if (PK.kind === "folder") return pkClose([PK.path]);
  const paths = [...PK.sel].sort((a, b) => a - b).map((i) => pkJoin(PK.files[i]));
  if (paths.length) pkClose(paths);
  else $("pkInfo").textContent = "Select a file first";
}

function wirePicker() {
  const list = $("pkList");
  list.addEventListener("click", (ev) => {
    const e = ev.target.closest("div[data-i]");
    if (!e) return;
    const i = +e.dataset.i;
    if (!PK.multi || !(ev.ctrlKey || ev.metaKey || ev.shiftKey)) PK.sel.clear();
    if (PK.multi && ev.shiftKey && PK.anchor !== null) {
      for (let k = Math.min(PK.anchor, i); k <= Math.max(PK.anchor, i); k++) PK.sel.add(k);
    } else if (PK.sel.has(i) && (ev.ctrlKey || ev.metaKey)) PK.sel.delete(i);
    else PK.sel.add(i);
    if (!ev.shiftKey) PK.anchor = i;
    for (const f of list.querySelectorAll("div[data-i]")) f.classList.toggle("sel", PK.sel.has(+f.dataset.i));
    pkInfo();
  });
  list.addEventListener("dblclick", (ev) => {
    const e = ev.target.closest("div");
    if (!e) return;
    if (e.dataset.dir != null) pkOpen(pkJoin(e.dataset.dir));
    else if (e.dataset.i != null) { PK.sel = new Set([+e.dataset.i]); pkOk(); }
  });
  list.addEventListener("keydown", (ev) => {
    if (ev.key === "Backspace" && PK.parent) pkOpen(PK.parent);
    else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "a" && PK.multi) { ev.preventDefault(); $("pkAll").click(); }
  });
  $("pkUp").onclick = () => PK.parent && pkOpen(PK.parent);
  $("pkGo").onclick = () => pkOpen($("pkPath").value.trim());
  $("pkPath").addEventListener("keydown", (ev) => { if (ev.key === "Enter") pkOpen($("pkPath").value.trim()); });
  $("pkAll").onclick = () => {
    PK.files.forEach((_, i) => PK.sel.add(i));
    for (const f of list.querySelectorAll("div[data-i]")) f.classList.add("sel");
    pkInfo();
  };
  $("pkOk").onclick = pkOk;
  $("pkNo").onclick = () => pkClose(null);
  $("picker").addEventListener("keydown", (ev) => { if (ev.key === "Escape") pkClose(null); });
}

function quoted(path) {
  if (path.includes('"')) { doFlash(`Cannot use a path with " in it: ${path}`, 8000); return null; }
  return `"${path}"`;
}

async function plAddPaths(kind) {
  if (!PL.meta) return plAsk("Choose the station's folder in Input first: tracks are added to its list.");
  const paths = await pick(kind, kind === "audio");
  for (const p of paths || []) {
    const q = quoted(p);
    if (q) send(`${kind === "playlist" ? "import" : "add"} ${q}`, {quiet: true, flash: true});
  }
}

function wireHere() {
  wirePicker();
  $("plFiles").onclick = () => plAddPaths("audio");
  $("plFolder").onclick = () => plAddPaths("folder");
  $("plPlaylist").onclick = () => plAddPaths("playlist");
  $("inBrowse").onclick = async () => {
    const p = await pick("folder", false, "Folder to play");
    if (!p || !quoted(p[0])) return;
    const sel = $("inFolder");
    if (![...sel.options].some((o) => o.value === p[0])) sel.append(new Option(p[0], p[0]));
    sel.value = p[0];
    inForm.els("mode").forEach((e) => { e.checked = e.value === "folder"; });
    inForm.moved("folder", false);
  };
  $("inJgBrowse").onclick = async () => {
    const p = await pick("folder", false, "Jingle folder");
    if (!p || !quoted(p[0])) return;
    $("inJgFolder").value = p[0];
    inForm.moved("jingle_folder", false);
  };
  $("setLogoFile").onclick = async () => {
    const p = await pick("image", false, "Logo picture");
    const q = p && quoted(p[0]);
    if (q) send(`cover logo ${q}`, {quiet: true, flash: true});
  };
  $("setCoverFile").onclick = async () => {
    const p = await pick("image", false, "Picture for tracks without a cover");
    const q = p && quoted(p[0]);
    if (q) send(`cover default ${q}`, {quiet: true, flash: true});
  };
  $("setCoverNone").onclick = () => send("cover default none", {quiet: true, flash: true});
}

// ---------- MASTER OUT: the station's master_* settings; a change goes as "master set KEY JSON" lines
const M_INTS = new Set(["master_agc_target", "master_agc_range", "master_mono_hz", "master_deess_thr", "master_sat_drive", "master_width"]);
const M_MB = [["master_mb_thr", 1], ["master_mb_ratio", 0.5], ["master_mb_gain", 0.5]];
const MS = {s: null, key: null, ukey: null, user: {}, fresh: false, job: null, edited: 0, built: false, curve: null,
  curveKey: "", curveJob: null, nameFor: null, shown: null};

function mBuild() {
  const M = K.master;
  if (MS.built || !M) return;
  MS.built = true;
  const box = $("mBands");
  ["60", "150", "400", "1k", "3k", "6k", "12k"].forEach((name, i) => {
    const b = el("div", "band"), r = el("input");
    Object.assign(r, {type: "range", min: -M.eq_range, max: M.eq_range, step: 0.5, value: 0, id: "mBand" + i});
    r.setAttribute("aria-label", name + " Hz");
    r.addEventListener("input", () => mBandMoved());
    r.addEventListener("dblclick", () => { r.value = 0; mBandMoved(); });
    b.append(el("span", null, "0"), r, el("span", "dim", name));
    box.append(b);
  });
  const tb = $("mMb"), cross = ["< 150 Hz", "150 Hz - 3 kHz", "> 3 kHz"];
  M.mb_names.forEach((name, b) => {
    const tr = el("tr");
    tr.append(el("td", null, `${name}  ${cross[b]}`));
    for (const [k, step] of M_MB) {
      const td = el("td"), n = el("input");
      const [lo, hi] = M.ranges[k];
      Object.assign(n, {type: "number", min: lo, max: hi, step, className: "n4", id: `${k}_${b}`});
      n.setAttribute("aria-label", `${name} ${k.split("_").pop()}`);
      n.addEventListener("input", () => mMbChanged());
      td.append(n);
      tr.append(td);
    }
    const td = el("td"), g = el("div", "grbar");
    g.append(el("div"));
    td.append(g);
    tr.append(td);
    tb.append(tr);
  });
  for (const e of document.querySelectorAll("#tabMaster [data-m]")) {
    const k = e.dataset.m, r = M.ranges[k];
    if (r && e.type === "number") { e.min = r[0]; e.max = r[1]; }
    e.addEventListener(e.type === "range" || e.type === "number" ? "input" : "change", () => mChanged(k));
  }
  options($("m_agcs"), M.agc_speeds);
  options($("mEqPreset"), [...Object.keys(M.eq_presets), "Custom"]);
  $("mLcLbl").textContent = `Low cut ${M.low_cut} Hz`;
  $("mHcLbl").textContent = `High cut ${M.high_cut / 1000} kHz`;
  $("mChain").onchange = () => {
    const name = $("mChain").value;
    if (name !== "Custom") { send(`master preset ${name}`, {quiet: true, flash: true}); }
    mOnState();
  };
  $("mEqPreset").onchange = mEqPreset;
  $("mBandsMode").onchange = () => { mShowBands(); if (!$("m_comp").checked) $("m_comp").checked = true; mLater(); };
  $("mCompPreset").onchange = mCompPreset;
  for (const [id, mid, k] of [["mLim", "lim", "limiter_on"], ["mCeil", "ceil", "limiter_ceiling_db"],
    ["mNorm", "norm", "norm_on"], ["mLufs", "lufs", "norm_lufs"]]) {
    $(id).onchange = () => { const p = $(id).type === "checkbox" ? "checked" : "value"; $(mid)[p] = $(id)[p]; mixMoved(k); };
  }
  options($("mLufs"), [...$("lufs").options].map((o) => [o.value, o.text]));
  $("mSave").onclick = () => mAskName("save");
  $("mCopy").onclick = () => mAskName("copy");
  $("mDownload").onclick = () => mAskName("export");
  $("mNameOk").onclick = mNameOk;
  $("mNameNo").onclick = () => { $("mNameRow").hidden = true; };
  $("mName").addEventListener("keydown", (ev) => { if (ev.key === "Enter") mNameOk(); if (ev.key === "Escape") $("mNameRow").hidden = true; });
  $("mImport").onclick = () => { $("mImportRow").hidden = false; $("mText").value = ""; $("mFile").value = ""; $("mText").focus(); };
  $("mImportNo").onclick = () => { $("mImportRow").hidden = true; };
  $("mFile").onchange = () => {
    const f = $("mFile").files[0];
    if (!f) return;
    if (f.size > 200000) { mSay("Not imported: too big for a master preset"); return; }
    f.text().then((t) => { $("mText").value = t; });
  };
  $("mImportOk").onclick = mImport;
  $("mDelete").onclick = () => {
    const name = $("mChain").value;
    if (!(name in MS.user)) return;
    send(`master delete ${name}`, {quiet: true, then: () => mSay(`${name} deleted, its settings stay on as Custom`)});
  };
}

function fillMaster(c) {
  if (!K.master) return;  // a station started before this page: no master data yet
  mBuild();
  if (c.user && typeof c.user === "object") { MS.user = c.user; MS.ukey = c.ukey; mChains(); }
  if (c.s && typeof c.s === "object") { MS.s = c.s; MS.key = c.key; MS.fresh = true; }
  if (MS.fresh && MS.s && !MS.job && performance.now() - MS.edited > EDIT_HOLD) { MS.fresh = false; mSync(); }
  mTick(c.now || {}, c.red || 0);
}

function mChains() {
  const M = K.master;
  if (!M) return;
  options($("mChain"), [...Object.keys(M.chains), ...Object.keys(MS.user), "Custom"]);
}

function mSet(e, v) {
  if (e === document.activeElement) return;
  if (e.type === "checkbox") e.checked = !!v;
  else if (e.value !== String(v)) e.value = String(v);
}

function mSync() {
  const s = MS.s;
  for (const e of document.querySelectorAll("#tabMaster [data-m]")) if (s[e.dataset.m] != null) mSet(e, s[e.dataset.m]);
  (s.master_eq_gains || []).forEach((g, i) => $("mBand" + i) && mSet($("mBand" + i), g));
  options($("mEqPreset"), [...Object.keys(K.master.eq_presets), "Custom"]);
  mSet($("mEqPreset"), s.master_eq in K.master.eq_presets ? s.master_eq : "Custom");
  for (const [k] of M_MB) (s[k] || []).forEach((v, b) => mSet($(`${k}_${b}`), v));
  mSet($("mBandsMode"), Number(s.master_comp_bands) === 3 ? "3" : "1");
  mChains();
  const ch = s.master_preset || "Custom";
  if (![...$("mChain").options].some((o) => o.value === ch)) $("mChain").append(new Option(ch, ch));
  mSet($("mChain"), ch);
  mShowBands();
  mBandLabels();
  mOnState();
  mCurve();
  MS.shown = mRead();  // what the fields show now: only what changes from here goes to the station
}

function mThree() { return $("mBandsMode").value === "3"; }

function mShowBands() {
  const three = mThree(), M = K.master;
  $("mOne").hidden = three;
  $("mThree").hidden = !three;
  options($("mCompPreset"), [...Object.keys(three ? M.mb_presets : M.comp_presets), "Custom"], false);
  const s = MS.s || {};
  $("mCompPreset").value = (three ? s.master_mb : s.master_comp) || "Custom";
  if (!$("mCompPreset").value) $("mCompPreset").value = "Custom";
  $("mTimesNote").textContent = three ? "low x2, high x0.5" : "";
}

function mGains() { return [...Array(7).keys()].map((i) => Math.round(parseFloat($("mBand" + i).value) * 2) / 2); }

function mBandLabels() {
  mGains().forEach((g, i) => { $("mBand" + i).previousSibling.textContent = g ? (g > 0 ? "+" : "") + g : "0"; });
}

function mBandMoved() {
  mBandLabels();
  const p = K.master.eq_presets[$("mEqPreset").value];
  if (!p || p.join() !== mGains().join()) $("mEqPreset").value = "Custom";
  mLater();
}

function mEqPreset() {
  const g = K.master.eq_presets[$("mEqPreset").value];
  if (!g) return;
  g.forEach((x, i) => { $("mBand" + i).value = x; });
  $("m_eq").checked = true;
  mBandLabels();
  mLater();
}

function mCompPreset() {
  const name = $("mCompPreset").value, M = K.master;
  if (mThree()) {
    const p = M.mb_presets[name];
    if (!p) return;
    p.forEach((band, b) => M_MB.forEach(([k], c) => { $(`${k}_${b}`).value = band[c]; }));
  } else {
    const p = M.comp_presets[name];
    if (!p) return;
    [["m_cthr", 0], ["m_crat", 1], ["m_catt", 2], ["m_crel", 3], ["m_cmk", 4]].forEach(([id, i]) => { $(id).value = p[i]; });
  }
  $("m_comp").checked = true;
  mLater();
}

function mChanged(k) {
  if (k === "master_on") { mOnState(); mLater(0); return; }
  if (["master_comp_thr", "master_comp_ratio", "master_comp_makeup"].includes(k) && !mThree()) $("mCompPreset").value = "Custom";
  if (k === "master_width") $("mWidthLbl").textContent = $("m_width").value + "%";
  if (k === "master_sat_drive") $("mSatLbl").textContent = $("m_satd").value;
  mLater();
}
function mMbChanged() { if (mThree()) $("mCompPreset").value = "Custom"; mLater(); }

function mLater(ms = 400) {
  MS.edited = performance.now();
  if ($("mChain").value !== "Custom" && ms) { $("mChain").value = "Custom"; mOnState(); }
  clearTimeout(MS.job);
  MS.job = setTimeout(mApply, ms);
  mCurve();
}

function mRead() {
  const v = {...MS.s}, M = K.master;
  for (const e of document.querySelectorAll("#tabMaster [data-m]")) {
    const k = e.dataset.m;
    if (e.type === "checkbox") { v[k] = e.checked; continue; }
    if (e.tagName === "SELECT") { v[k] = e.value; continue; }
    let x = parseFloat(e.value);
    if (isNaN(x)) continue;
    const r = M.ranges[k];
    if (r) x = Math.max(r[0], Math.min(r[1], x));
    v[k] = M_INTS.has(k) ? Math.round(x) : x;
  }
  v.master_preset = $("mChain").value;
  v.master_eq = $("mEqPreset").value;
  v.master_eq_gains = mGains();
  v.master_comp_bands = mThree() ? 3 : 1;
  v[mThree() ? "master_mb" : "master_comp"] = $("mCompPreset").value;
  for (const [k] of M_MB) {
    const [lo, hi] = M.ranges[k];
    v[k] = [0, 1, 2].map((b) => { const x = parseFloat($(`${k}_${b}`).value); return isNaN(x) ? MS.s[k][b] : Math.max(lo, Math.min(hi, x)); });
  }
  return v;
}

function mApply() {
  MS.job = null;
  if (!MS.s || !st) return;
  const v = mRead(), was = MS.shown || MS.s;
  MS.edited = performance.now();
  MS.shown = v;
  for (const k of K.master.keys) {
    const a = v[k], b = was[k];
    if (JSON.stringify(a) === JSON.stringify(b)) continue;
    if (typeof a === "number" && typeof b === "number" && Math.abs(a - b) < 1e-9) continue;
    if (Array.isArray(a) && Array.isArray(b) && a.map(Number).join() === b.map(Number).join()) continue;
    send(`master set ${k} ${JSON.stringify(a)}`, {quiet: true});
  }
}

function mOnState() {
  const on = $("m_on").checked, lim = $("mLimSec");
  for (const e of document.querySelectorAll("#mLeft input, #mLeft select, #mRight input, #mRight select")) {
    if (!lim.contains(e)) e.disabled = !on;
  }
  for (const id of ["mLeft", "mRight"]) for (const c of $(id).children) if (c !== lim) c.classList.toggle("off-dim", !on);
  const name = $("mChain").value, d = K.master.chains[name] || (MS.user[name] || [])[0];
  $("mChainDesc").textContent = on ? (name !== "Custom" && d != null ? d : "your own settings") :
    "off: nothing here touches the sound, limiter and normalize still work";
  $("mDelete").disabled = !(name in MS.user);
}

function mCurve() {
  const lc = $("m_lc").checked, hc = $("m_hc").checked, eq = $("m_eq").checked;
  const key = JSON.stringify([lc, hc, eq ? mGains() : null]);
  if (key === MS.curveKey) return;
  MS.curveKey = key;
  clearTimeout(MS.curveJob);
  MS.curveJob = setTimeout(() => {
    api("/api/master_curve", {low_cut: lc, high_cut: hc, gains: eq ? mGains() : null}).then((r) => {
      if (MS.curveKey === key && r.d.db) { MS.curve = {db: r.d.db, active: lc || hc || eq}; mDrawCurve(); }
    }).catch(() => {});
  }, 120);
}

function mDrawCurve() {
  const cv = $("mCurve"), c = cv.getContext("2d"), w = cv.width, h = cv.height, top = 5;
  const y = (d) => top + (h - top - 13) * (0.5 - d / 30);
  c.fillStyle = C.LCD_BG;
  c.fillRect(0, 0, w, h);
  c.font = "10px RadioLcd, Consolas, monospace";
  for (const d of [12, 0, -12]) {
    line(c, 26, y(d), w - 4, y(d), d ? mix(C.LCD_DIM, C.LCD_BG, 0.5) : C.LCD_DIM);
    txt(c, 22, y(d) + 3, d ? (d > 0 ? "+" : "") + d : "0", C.LCD_DIM, c.font, "right");
  }
  for (const [f, t] of [[100, "100"], [1000, "1k"], [10000, "10k"]]) {
    txt(c, 28 + (w - 32) * Math.log(f / 20) / Math.log(22000 / 20), h - 2, t, C.LCD_DIM, c.font, "center");
  }
  if (!MS.curve) return;
  const db = MS.curve.db, n = db.length;
  c.strokeStyle = MS.curve.active ? C.LCD : C.LCD_DIM;
  c.lineWidth = 2;
  c.beginPath();
  db.forEach((d, i) => { const x = 28 + (w - 32) * i / (n - 1); i ? c.lineTo(x, y(d)) : c.moveTo(x, y(d)); });
  c.stroke();
}

function mBar(e, db) { e.style.width = db != null ? Math.min(100, db / 12 * 100) + "%" : "0"; }

function mTick(m, red) {
  if (m.off) m = {};
  const agc = m.agc_db, comp = m.comp_db, de = m.deess_db, mb = m.mb_db;
  $("mAgcNow").textContent = agc != null ? `now ${agc >= 0 ? "+" : ""}${agc.toFixed(1)} dB` +
    (m.agc_in != null ? `  (in ${m.agc_in.toFixed(1)} LUFS)` : "") : ($("m_agc").checked ? "off air" : "off");
  $("mCompNow").textContent = comp != null ? `GR ${comp.toFixed(1)} dB` : mb ? "GR " + mb.map((v) => v.toFixed(1)).join(" / ") + " dB" : "";
  mBar($("mGr"), comp);
  [0, 1, 2].forEach((b) => { const r = $(`master_mb_thr_${b}`); if (r) mBar(r.closest("tr").querySelector(".grbar > div"), mb ? mb[b] : null); });
  $("mDeNow").textContent = de && de >= 0.05 ? `now -${de.toFixed(1)} dB` : "";
  const s = (st && st.s) || {}, lim = s.limiter_on && st.snap.on_air ? red : 0;
  $("mLimNow").textContent = lim ? `now -${lim.toFixed(1)} dB` : "";
  $("mSatLbl").textContent = $("m_satd").value;
  $("mWidthLbl").textContent = $("m_width").value + "%";
  $("mCost").textContent = m.ms != null ? `${m.ms.toFixed(1)} ms a frame` : "";
  for (const [id, mid] of [["mLim", "lim"], ["mCeil", "ceil"], ["mNorm", "norm"], ["mLufs", "lufs"]]) {
    const p = $(id).type === "checkbox" ? "checked" : "value";
    if (document.activeElement !== $(id) && $(id)[p] !== $(mid)[p]) $(id)[p] = $(mid)[p];
  }
  if (MS.curve === null && MS.s) mCurve();
}

function mSay(text) { $("mMsg").textContent = text; }

function mAskName(what) {
  if (!MS.s) return;
  if (MS.job) { clearTimeout(MS.job); mApply(); }
  const cur = $("mChain").value, p = K.master.chains[cur] != null ? K.master.chains[cur] : (MS.user[cur] || [])[0];
  MS.nameFor = what;
  $("mName").value = cur !== "Custom" ? cur : "";
  $("mDesc").value = p || "";
  $("mName").maxLength = K.master.name_max;
  $("mDesc").maxLength = K.master.desc_max;
  $("mNameOk").textContent = what === "save" ? "Save" : what === "copy" ? "Copy" : "Export";
  $("mNameRow").hidden = false;
  $("mName").focus();
}

function mPresetText(name, desc) {
  const v = mRead(), chain = {};
  for (const k of K.master.keys) if (k !== "master_on" && k !== "master_preset") chain[k] = v[k];
  return JSON.stringify({radio_lxst_master: 1, name, desc, master: chain}, null, 1);
}

function mNameOk() {
  const name = $("mName").value.split(/\s+/).filter(Boolean).join(" ").slice(0, K.master.name_max);
  if (!name) { $("mName").focus(); return; }
  const desc = $("mDesc").value.split(/\s+/).filter(Boolean).join(" ").slice(0, K.master.desc_max);
  $("mNameRow").hidden = true;
  const what = MS.nameFor, text = mPresetText(name, desc);
  const builtin = name in K.master.chains && name === $("mChain").value;
  if (!builtin) send(`master save ${name} | ${desc}`, {quiet: true, then: (l) => what === "save" && mSay(l[0] || `${name} saved`)});
  if (what === "copy") { copy("preset", text); mSay(`${name} copied: paste it in a chat or in Import / Paste of another station`); }
  if (what === "export") {
    const a = el("a");
    a.href = URL.createObjectURL(new Blob([text], {type: "application/json"}));
    a.download = name.replace(/[^\w\- ]/g, "_") + ".json";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    mSay(`${name} exported to ${a.download}`);
  }
}

function mImport() {
  const text = $("mText").value.trim();
  let d;
  try { d = JSON.parse(text); } catch (e) { mSay("Not imported: not a master preset (not JSON)"); return; }
  if (!d || typeof d !== "object" || !("radio_lxst_master" in d) || typeof d.master !== "object") {
    mSay("Not imported: not a radio-lxst master preset");
    return;
  }
  $("mImportRow").hidden = true;
  send("master import " + JSON.stringify(d), {quiet: true, then: (l) => mSay(l.join("  "))});
}

// ---------- MON: what goes on air, played by this browser (Ogg Opus from the station)
const MON = {on: false, audio: null, page: Math.random().toString(36).slice(2, 14), delay: null, info: null};

function monStart() {
  monStop(true);
  const a = new Audio();
  a.volume = parseInt($("monVol").value, 10) / 100;
  a.src = `/api/monitor?q=${encodeURIComponent($("monQ").value || "HQ")}&page=${MON.page}&n=${Date.now()}`;
  a.onerror = () => {
    if (MON.audio !== a) return;
    doFlash("MON: the station did not send the audio (too many browsers, or the page logged out)", 8000);
    monStop();
  };
  MON.audio = a; MON.on = true; MON.delay = null; MON.info = null;
  a.play().catch((e) => {
    if (MON.audio !== a) return;
    doFlash(`MON: the browser did not start the audio (${e.message})`, 8000);
    monStop();
  });
}

function monStop(again) {
  const a = MON.audio;
  if (a) { a.onerror = null; a.pause(); a.removeAttribute("src"); a.load(); }
  MON.audio = null; MON.delay = null; MON.info = null;
  if (!again) MON.on = false;
}

function monTake(info) {
  const a = MON.audio;
  if (!MON.on || !a || !info) return;
  MON.info = info;
  if (a.paused || a.currentTime <= 0) return;
  const d = (info.t - info.base) / 48000 - a.currentTime;  // what the station has sent minus what plays now
  if (d > -1 && d < 60) MON.delay = MON.delay == null ? d : MON.delay * 0.9 + d * 0.1;
}

function monText() {
  if (!MON.on) return "";
  const i = MON.info, a = MON.audio;
  const q = i ? `   ${i.q} ${i.kbps.toFixed(0)} kbit/s` : "";
  if (a && !a.paused && MON.delay != null) return `   MON on: audio ${MON.delay.toFixed(1)} s after the station${q}`;
  return `   MON on: ${st && !st.snap.on_air ? "waiting for the station to go on air" : "starting"}${q}`;
}

// ---------- the other tabs: their data comes only while they are on screen, lists only when they changed
const WK = {chat_seq: -1, hubs_key: null, sc_ver: null, cm_key: null, so_key: null, pg_key: null, rep_key: null, st_key: null};

function p2(n) { return String(n).padStart(2, "0"); }
function dayTime(t) { const d = new Date((t || 0) * 1000); return `${p2(d.getDate())}/${p2(d.getMonth() + 1)} ${p2(d.getHours())}:${p2(d.getMinutes())}`; }
function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }

function fillTable(tb, rows, cls = []) {
  const key = JSON.stringify(rows);
  if (tb.dataset.key === key) return false;
  tb.dataset.key = key;
  tb.textContent = "";
  for (const r of rows) {
    const tr = el("tr");
    r.forEach((v, i) => tr.append(el("td", cls[i] || null, v == null ? "" : String(v))));
    tb.append(tr);
  }
  return true;
}

const twiceJobs = {};
function twice(btn, label, line, note) {
  if (!twiceJobs[btn.id]) {
    btn.textContent = "Click again to clear";
    if (note) doFlash(note, 15000);
    twiceJobs[btn.id] = setTimeout(() => { delete twiceJobs[btn.id]; btn.textContent = label; }, 15000);
    return;
  }
  clearTimeout(twiceJobs[btn.id]);
  delete twiceJobs[btn.id];
  btn.textContent = label;
  send(line, {quiet: true, flash: true});
}

// RRC Chat
const CH = {s: null, follow: true, members: ""};
let chForm;
function hubHash(text) { const m = String(text || "").match(/\b[0-9a-fA-F]{32}\b/); return m ? m[0].toLowerCase() : ""; }
function normRoom(r) { return String(r || "").trim().toLowerCase().replace(/^#+/, "").replace(/\s/g, "").slice(0, 32); }

function chatSend(f, s) {
  const out = [], v = (k) => f.get(k);
  if (v("chat_on") !== !!s.chat_on) out.push("chat " + (v("chat_on") ? "on" : "off"));
  const h = hubHash(v("chat_hub"));
  if (h && h !== hubHash(s.chat_hub)) out.unshift(`chat hub ${h}`);  // before "chat on": joins the hub just set
  const room = normRoom(v("chat_room"));
  if (room !== (s.chat_room || "")) out.push(room ? `chat room ${room}` : "chat room default");
  const topic = v("chat_topic").trim().slice(0, 200);
  if (topic !== (s.chat_topic || "")) out.push(topic ? `chat topic ${topic}` : "chat topic default");
  for (const [k, w] of [["chat_topic_lock", "lock"], ["chat_greet", "greet"], ["chat_cmds", "cmds"]])
    if (v(k) !== !!s[k]) out.push(`chat ${w} ${v(k) ? "on" : "off"}`);
  const mode = v("chat_np") || "off";
  if (mode === "every") {
    const m = parseInt(v("chat_np_min"), 10);
    if (m >= (K.np_min || 5) && (s.chat_np !== "every" || m !== s.chat_np_min)) out.push(`chat np ${m}`);
  } else if (mode !== s.chat_np) out.push(`chat np ${mode}`);
  for (const line of out) send(line, {quiet: true});
}

function fillChat(c) {
  CH.s = c.s || {};
  if (Array.isArray(c.hubs)) {
    const dl = $("chHubs");
    dl.textContent = "";
    for (const h of c.hubs) dl.append(new Option(h, h));
  }
  chatLines(c.lines || []);
  $("chState").textContent = c.status || "";
  const mem = c.members || [], key = JSON.stringify([mem, !!c.joined]);
  if (key !== CH.members) {
    CH.members = key;
    const box = $("chMembers");
    box.textContent = "";
    for (const n of mem) box.append(el("div", null, n));
    box.classList.toggle("off", !c.joined);
    $("chCount").textContent = c.joined ? plural(mem.length, "user") + " in the room" : "not in the room";
  }
  $("chRoomHint").textContent = chForm.get("chat_room").trim() ? "" : `empty = #${c.room_default || ""}`;
  chForm.sync(CH.s);
}

function chatLines(lines) {
  if (!lines.length) return;
  const box = $("chView"), frag = document.createDocumentFragment();
  for (const l of lines) {
    if (!Array.isArray(l) || l.length < 5) continue;
    const [, ts, kind, nick, text] = l, d = new Date((ts || 0) * 1000), row = el("div");
    row.append(el("span", "t", `${p2(d.getHours())}:${p2(d.getMinutes())} `));
    if (["msg", "me", "auto"].includes(kind)) {
      row.append(el("span", kind === "msg" ? "nick" : "me", `<${nick}> `), el("span", kind === "auto" ? "auto" : null, text));
    } else if (kind === "action") row.append(el("span", "nick", `* ${nick} ${text}`));
    else if (kind === "join" || kind === "part") row.append(el("span", "dimc", `${nick} ${text}`));
    else if (kind === "error") row.append(el("span", "errc", text));
    else row.append(el("span", "dimc", (nick ? `-${nick}- ` : "-- ") + text));
    frag.append(row);
  }
  box.append(frag);
  while (box.childNodes.length > 1000) box.firstChild.remove();
  if (CH.follow) box.scrollTop = box.scrollHeight;
}

function chatSay(ev) {
  ev.preventDefault();
  const text = $("chSay").value.trim();
  if (!text) return;
  if (!(st && st.info.rrc === "on")) { doFlash("The station is not in the chat room now"); return; }
  $("chSay").value = "";
  CH.follow = true;
  send(`chat say ${text}`, {quiet: true});
}

function chatSize() {
  const n = parseInt($("chSize").value, 10) || 11;
  localStorage.setItem("rlx_chat_size", n);
  $("chView").style.fontSize = n + "pt";
  $("chMembers").style.fontSize = n + "pt";
}

// Schedule
const SC = {rows: [], sel: null, edit: null};
function daysText(days) {
  days = [...new Set(days)].sort();
  const D = K.days || [];
  if (days.length === 7) return "daily";
  if (days.join() === "0,1,2,3,4") return "Mon-Fri";
  if (days.join() === "5,6") return "Sat-Sun";
  return days.map((d) => D[d] || "?").join(" ") || "never";
}

function fillSch(c) {
  const t = String(c.status || "");
  $("schStatus").textContent = t.slice(0, 1).toUpperCase() + t.slice(1);
  if (!Array.isArray(c.entries)) return;
  SC.rows = c.entries.filter((e) => e && typeof e.id === "string");
  const tb = $("schTable").tBodies[0];
  tb.textContent = "";
  for (const e of SC.rows) {
    const tr = el("tr", e.id === SC.sel ? "sel" : null);
    tr.dataset.id = e.id;
    [[e.on ? "✓" : "", "c"], [daysText(e.days || []), null], [e.start || "", "c"], [e.end || "its end", "c"],
      [e.show || "", null], [e.path || "", "wrapcell"]].forEach(([v, cls]) => tr.append(el("td", cls, v)));
    tr.cells[5].title = e.path || "";
    tb.append(tr);
  }
}

function schSel() { return SC.rows.find((e) => e.id === SC.sel) || null; }
function schCmd(what) {
  const e = schSel();
  if (!e) { doFlash("Select a show first", 3000); return; }
  if (what === "toggle") what = e.on ? "off" : "on";
  send(`schedule ${what} ${e.id}`, {quiet: true, flash: true});
}

function hhmm(t) {
  const m = String(t || "").trim().match(/^(\d{1,2}):(\d{2})$/);
  return m && +m[1] < 24 && +m[2] < 60 ? `${p2(+m[1])}:${m[2]}` : null;
}

function schEdit(e) {
  if (!st) return;
  SC.edit = e = e || {days: [0, 1, 2, 3, 4, 5, 6], start: "21:00", end: "22:00", path: "", show: "", shuffle: false, on: true};
  $("sdTitle").textContent = e.id ? "Edit show" : "New show";
  (K.days || []).forEach((_, i) => { $("sdDay" + i).checked = (e.days || []).includes(i); });
  $("sdStart").value = e.start || "";
  $("sdEnd").value = e.end || "22:00";
  $(e.end ? "sdEndAt" : "sdEndFin").checked = true;
  $("sdPath").value = e.path || "";
  const dl = $("sdFolders");
  dl.textContent = "";
  for (const f of st.folders || []) dl.append(new Option(f, f));
  $("sdShow").value = e.show || "";
  $("sdShuffle").checked = !!e.shuffle;
  $("sdOn").checked = e.on !== false;
  $("sdErr").textContent = "";
  $("schDlg").hidden = false;
  $("sdStart").focus();
}

function schSave() {
  const err = (t) => { $("sdErr").textContent = t; };
  const days = (K.days || []).map((_, i) => i).filter((i) => $("sdDay" + i).checked);
  if (!days.length) return err("Choose at least one day");
  const path = $("sdPath").value.trim();
  if (!path) return err("Choose a folder or a file");
  const atEnd = $("sdEndAt").checked, start = hhmm($("sdStart").value), end = atEnd ? hhmm($("sdEnd").value) : "";
  if (!start) return err(`${$("sdStart").value || "empty"}: times as HH:MM`);
  if (end === null) return err(`${$("sdEnd").value || "empty"}: times as HH:MM`);
  const e = {days, start, path, end, show: $("sdShow").value.trim(), shuffle: $("sdShuffle").checked, on: $("sdOn").checked};
  if (SC.edit && SC.edit.id) e.id = SC.edit.id;
  err("Saving...");
  send("schedule put " + JSON.stringify(e), {quiet: true,
    then: (l) => { $("schDlg").hidden = true; doFlash(l[0] || "saved"); },
    fail: (l) => err(l[0] || "not saved")});
}

// Replies
const RP = {saved: null, text: {}, custom: new Set(), cur: null, built: false};
function repLabels() {
  const r = K.replies || {};
  return new Map([...(r.lxmf || []), ...(r.rrc || [])]);
}

function fillRep(c) {
  if (!c.texts || typeof c.texts !== "object") return;
  const old = RP.saved || {}, first = RP.saved === null;
  for (const [k, v] of Object.entries(c.texts))  // texts not edited here follow the station
    if (!(k in RP.text) || RP.text[k] === old[k]) RP.text[k] = v;
  RP.saved = {...c.texts};
  RP.custom = new Set(c.custom || []);
  repBuild();
  if (first) { $("repList").value = ((K.replies || {}).lxmf || [[""]])[0][0]; repPick(); }
  else if (RP.cur && $("repEdit").value !== RP.text[RP.cur] && document.activeElement !== $("repEdit")) repPick();
  repMarks();
}

function repBuild() {
  if (RP.built) return;
  RP.built = true;
  const sel = $("repList"), r = K.replies || {};
  sel.textContent = "";
  for (const [title, rows] of [["── LXMF messages ──", r.lxmf || []], ["── RRC chat room ──", r.rrc || []]]) {
    const t = new Option(title, "");
    t.disabled = true;
    t.className = "title";
    sel.append(t);
    for (const [k] of rows) sel.append(new Option(k, k));
  }
}

function repMarks() {
  if (!RP.saved) return;
  const labels = repLabels();
  for (const o of $("repList").options) {
    if (!o.value) continue;
    const k = o.value, mark = RP.text[k] !== RP.saved[k] ? "*" : RP.custom.has(k) ? "+" : " ";
    const t = `${mark} ${labels.get(k) || k}`;
    if (o.textContent !== t) o.textContent = t;
  }
  const unsaved = Object.keys(RP.saved).filter((k) => RP.text[k] !== RP.saved[k]).length;
  $("repState").textContent = (unsaved ? `${unsaved} not saved   ` : "") + `${RP.custom.size} custom   (+ custom, * changed; link and !link are fixed)`;
  $("repState").className = unsaved ? "amber" : "dim";
}

function repPick() {
  const k = $("repList").value;
  if (!k || !RP.saved) return;
  RP.cur = k;
  const r = K.replies || {}, rrc = k.startsWith("rrc_");
  const ph = rrc ? [...(r.rrc_ph || []), ...((r.rrc_extra || {})[k] || [])] : (r.ph || []);
  $("repPh").textContent = "Placeholders: " + ph.map((p) => `{${p}}`).join(" ") + (rrc ? "   One line in the room." : "");
  $("repEdit").value = RP.text[k] || "";
  repMarks();
}

function repSave() {
  if (!RP.saved) return;
  for (const [k, saved] of Object.entries(RP.saved)) {
    const text = RP.text[k] != null ? RP.text[k] : saved;
    if (text === saved) continue;
    const t = text.trim();
    send(`reply ${k} ` + (t ? t.replace(/\n/g, "\\n") : "default"), {quiet: true});
  }
}

// NomadNet
const PG = {c: null, ifNames: null, ifEls: {}};
let pgForm;
function pgSend(f, s) {
  const out = [], v = (k) => f.get(k);
  if (v("page_node") !== !!s.page_node) out.push("page " + (v("page_node") ? "on" : "off"));
  const name = v("page_name").trim();
  if (name !== (s.page_name || "")) out.push(name ? `page name ${name}` : "page name default");
  const m = parseInt(v("page_announce_min"), 10);
  if (!isNaN(m) && m !== s.page_announce_min) out.push(`page announce ${m}`);
  if (v("page_file_on") !== !!s.page_file_on) out.push("page file " + (v("page_file_on") ? "on" : "off"));
  if (v("page_colors") && v("page_colors") !== s.page_colors) out.push(`page colors ${v("page_colors")}`);
  for (const [k, w] of [["page_stats", "stats"], ["page_top", "top"], ["page_chat", "chat"]])
    if (v(k) !== !!s[k]) out.push(`page ${w} ${v(k) ? "on" : "off"}`);
  if (v("page_center_all") !== !!s.page_center_all) out.push("page center " + (v("page_center_all") ? "all" : "header"));
  const about = v("page_about").trim().slice(0, 2000);
  if (about !== (s.page_about || "")) out.push("page text " + (about ? about.replace(/\n/g, "\\n") : "clear"));
  const want = s.page_ifaces || {};
  for (const [n, [show, host]] of Object.entries(PG.ifEls)) {
    const cur = want[n] || {}, h = host.value.trim();
    if (show.checked !== !!cur.show || (h && h !== (cur.host || ""))) out.push(`page iface "${n}" ${show.checked ? "on" : "off"}` + (h ? ` ${h}` : ""));
  }
  for (const line of out) send(line, {quiet: true});
}

function pgIfaces(ifaces, want) {
  const names = JSON.stringify(ifaces.map((i) => i.name));
  if (names === PG.ifNames) return;
  PG.ifNames = names;
  const box = $("pgIfaces");
  box.textContent = "";
  PG.ifEls = {};
  if (!ifaces.length) { box.append(el("div", "dim", "No TCP or RNode interface in the station's RNS config.")); return; }
  ifaces.forEach((i, n) => {
    const w = want[i.name] || {}, row = el("div", "row"), c = el("input"), host = el("input");
    Object.assign(c, {type: "checkbox", id: "pgIf" + n, checked: !!w.show});
    const l = el("label", "ifname", i.name);
    l.htmlFor = c.id;
    Object.assign(host, {type: "text", value: w.host || ""});
    host.className = "w16";
    const hint = {TCP: "public address", Client: "other address"}[i.kind] || "note";
    host.setAttribute("aria-label", `${i.name} ${hint}`);
    c.addEventListener("change", () => pgForm.moved("if_" + i.name, false));
    host.addEventListener("input", () => pgForm.moved("if_" + i.name, true));
    row.append(c, l, el("span", "dim ifdet", i.detail), el("span", "dim", hint), host);
    box.append(row);
    PG.ifEls[i.name] = [c, host];
  });
}

function fillPage(c) {
  PG.c = c;
  const s = c.s || {};
  pgForm.sync(s);
  pgIfaces(c.ifaces || [], s.page_ifaces || {});
  if (!pgForm.job && !pgForm.held()) {
    const want = s.page_ifaces || {};
    for (const [n, [show, host]] of Object.entries(PG.ifEls)) {
      const cur = want[n] || {};
      if (document.activeElement !== show) show.checked = !!cur.show;
      if (document.activeElement !== host && host.value !== (cur.host || "")) host.value = cur.host || "";
    }
  }
  if ($("pgNode").value !== (c.node || "")) $("pgNode").value = c.node || "";
  const vis = c.visits || [0, 0];
  $("pgServed").textContent = `visits today ${vis[0]}, total ${vis[1]}` + (c.stamp ? `   ${c.stamp}` : "");
  $("pgFile").textContent = (s.page_file || "(no path set on the station)") + (c.file_error ? `  (error: ${c.file_error})` : "");
  const custom = !!(s.page_custom && c.has_custom);
  $("pgMode").textContent = custom ? "Page: edited by hand" : "Page: automatic";
  $("pgAuto").disabled = !custom;
}

function micron(box, page, width = 88) {
  // a preview, not NomadNet: colours, bold, underline, alignment, dividers; the text only, never as HTML
  box.textContent = "";
  const col = (h) => /^[0-9a-fA-F]{3}$/.test(h) ? "#" + [...h].map((x) => x + x).join("") : null;
  const S = {fg: null, bg: null, bold: false, under: false, align: "left"};
  let literal = false;
  const span = (text, s, link) => {
    const e = el(link ? "a" : "span", null, text);
    if (s.fg) e.style.color = s.fg;
    if (s.bg) e.style.background = s.bg;
    if (s.bold) e.style.fontWeight = "bold";
    if (s.under) e.style.textDecoration = "underline";
    return e;
  };
  for (let line of page.replace(/\r/g, "").split("\n")) {
    const row = el("div");
    row.style.textAlign = S.align;
    if (line.trim() === "`=") { literal = !literal; continue; }
    if (literal) { row.append(span(line, {...S, bold: false, under: false})); box.append(row); continue; }
    if (line.startsWith("#")) continue;
    if (line === "-" || (line.length === 2 && line[0] === "-")) {
      row.append(el("span", null, (line.length === 2 ? line[1] : "─").repeat(width)));
      row.style.color = "#666";
      box.append(row);
      continue;
    }
    let head = 0;
    while (line.startsWith(">")) { head++; line = line.slice(1); }
    const parts = [];
    let i = 0, run = "";
    const flush = () => { if (run) { parts.push(span(run, S)); run = ""; } };
    while (i < line.length) {
      const c = line[i];
      if (c === "\\" && i + 1 < line.length) { run += line[i + 1]; i += 2; continue; }
      if (c === "`" && i + 1 < line.length) {
        const n = line[i + 1];
        flush();
        if (n === "F") { S.fg = col(line.slice(i + 2, i + 5)); i += 5; }
        else if (n === "f") { S.fg = null; i += 2; }
        else if (n === "B") { S.bg = col(line.slice(i + 2, i + 5)); i += 5; }
        else if (n === "b") { S.bg = null; i += 2; }
        else if (n === "!") { S.bold = !S.bold; i += 2; }
        else if (n === "_") { S.under = !S.under; i += 2; }
        else if (n === "`") { Object.assign(S, {fg: null, bg: null, bold: false, under: false, align: "left"}); i += 2; }
        else if ("clr".includes(n)) { S.align = {c: "center", l: "left", r: "right"}[n]; i += 2; }
        else if (n === "a") { S.align = "left"; i += 2; }
        else if (n === "[") {
          let end = line.indexOf("]", i);
          if (end < 0) end = line.length;
          const p = line.slice(i + 2, end).split("`"), url = p.length > 1 ? p[1] : p[0];
          parts.push(span(p[0] || url, S, true));
          i = end + 1;
        } else if (n === "<") { const end = line.indexOf(">", i); i = end < 0 ? line.length : end + 1; }
        else i += 2;
        continue;
      }
      run += c;
      i++;
    }
    flush();
    row.style.textAlign = S.align;
    if (head) { const h = el("span", "mhead", " " + parts.map((p) => p.textContent).join("") + " "); row.append(h); }
    else row.append(...parts);
    if (!row.textContent) row.textContent = " ";
    box.append(row);
  }
}

// Stats
function fillStats(c) {
  fillTable($("stTable").tBodies[0], c.rows || [], [null, "num", "num"]);
  if ("top" in c) {
    fillTable($("stTop").tBodies[0], (c.top || []).map(([n, name]) => [n, name]), ["num", null]);
    fillTable($("stLiked").tBodies[0], c.liked || [], ["num", "num", null]);
    fillTable($("stFans").tBodies[0], (c.fans || []).map(([t, name]) => [t, name]), ["num", null]);
  }
}

// Social
const SO = {rows: {}, sel: new Set(), lk: [], hc: [], edited: 0};
function fillSoc(c) {
  if (performance.now() - SO.edited > EDIT_HOLD) $("soOn").checked = !!c.on;
  if (Array.isArray(c.cm)) {
    const rows = c.cm.filter((x) => x && Number.isInteger(x.i));
    SO.rows = {};
    const tb = $("soCm").tBodies[0];
    tb.textContent = "";
    for (const x of rows) {
      SO.rows[x.i] = x;
      const tr = el("tr", SO.sel.has(x.i) ? "sel" : null);
      tr.dataset.i = x.i;
      [[x.i, "num"], [dayTime(x.at), null], [x.w || "(no name)", null], [x.k ? `track ${x.tn || "?"}` : "station", null],
        [String(x.tx || "").split(/\s+/).join(" "), "wrapcell"]].forEach(([v, cls]) => tr.append(el("td", cls, String(v))));
      tb.append(tr);
    }
    for (const i of [...SO.sel]) if (!(i in SO.rows)) SO.sel.delete(i);
    soPick();
  }
  if (Array.isArray(c.lk) && Array.isArray(c.hc)) {
    SO.lk = c.lk; SO.hc = c.hc;
    fillTable($("soLk").tBodies[0], c.lk, ["num", "num", null]);
    fillTable($("soHc").tBodies[0], c.hc.filter((r) => Array.isArray(r) && r.length === 2).map(([n, t]) => [dayTime(t), n || "(no name)"]));
  }
  const n = Object.keys(SO.rows).length;
  $("soInfo").textContent = `${plural(SO.hc.length, "heart")}, ${plural(n, "comment")}, ${plural(SO.lk.length, "liked track")}`;
}

function soPick() {
  const x = SO.sel.size === 1 ? SO.rows[[...SO.sel][0]] : null;
  $("soFull").textContent = x ? `#${x.i} ${x.w || "(no name)"}: ${x.tx || ""}` : "";
}

function soClick(ev) {
  const tr = ev.target.closest("tr");
  if (!tr) return;
  const i = +tr.dataset.i;
  if (!(ev.ctrlKey || ev.metaKey)) { SO.sel.clear(); for (const r of $("soCm").querySelectorAll("tr.sel")) r.classList.remove("sel"); }
  SO.sel.has(i) ? SO.sel.delete(i) : SO.sel.add(i);
  tr.classList.toggle("sel", SO.sel.has(i));
  soPick();
}

function soDel() {
  if (!SO.sel.size) { doFlash("Select comments first", 3000); return; }
  for (const i of SO.sel) send(`comments del ${i}`, {quiet: true, flash: true});
}

// Plugins
const KIND_TEXT = {dsp: "Audio", vis: "Visualizer", general: "Events", art: "Cover art"};
const PLG = {rows: [], ms: {}, folder: "", sel: null, spec: null, none: false};

function fillPlg(c) {
  PLG.none = !!c.none;
  $("plgNote").textContent = c.none ? "The station is not ready yet" : "";
  if (c.none) return;
  if (Array.isArray(c.rows)) PLG.rows = c.rows.filter((r) => r && typeof r.file === "string");
  PLG.ms = c.ms && typeof c.ms === "object" ? c.ms : {};
  PLG.folder = String(c.folder || "");
  $("plgFolder").textContent = PLG.folder;
  const tb = $("plgTable").tBodies[0];
  const rows = PLG.rows.map((r) => [r.file, r.name, r.gpu ? "Visualizer GPU" : KIND_TEXT[r.kind] || "-", r.on ? "on" : "",
    r.on && r.kind === "dsp" ? Number(PLG.ms[r.file] || 0).toFixed(1) : "", r.error || (r.on ? "running" : r.file),
    r.error ? "err" : r.on ? "on" : ""]);
  const key = JSON.stringify(rows);
  if (tb.dataset.key !== key) {
    tb.dataset.key = key;
    tb.textContent = "";
    for (const [file, ...vals] of rows) {
      const cls = vals.pop(), tr = el("tr", [cls, file === PLG.sel ? "sel" : ""].join(" ").trim() || null);
      tr.dataset.file = file;
      vals.forEach((v, i) => tr.append(el("td", i === 3 ? "num" : i === 4 ? "wrapcell" : null, v)));
      tb.append(tr);
    }
  }
  plgAbout();
}

function plgRow() { return PLG.rows.find((r) => r.file === PLG.sel) || null; }

function plgAbout() {
  const r = plgRow();
  $("plgAbout").textContent = r ? (r.about || r.file) + (r.error ? `\n${r.error}` : "") : "Pick a plugin.";
  $("plgAbout").className = r && r.error ? "err pre" : r ? "pre" : "dim";
  const key = r ? JSON.stringify([r.file, r.spec]) : null;
  if (key !== PLG.spec) { PLG.spec = key; plgParams(r); return; }
  if (!r) return;
  if (r.kind === "art") { artSync(); return; }
  for (const [k, sp] of Object.entries(r.spec || {})) {  // values from the station, not over a control in use
    const e = $("plgP_" + k), v = (r.params || {})[k] != null ? r.params[k] : sp.default;
    if (!e || e === document.activeElement) continue;
    if (sp.type === "bool") e.checked = !!v;
    else if (String(e.value) !== String(v)) { e.value = v; if (e.oninput) e.oninput(); }
  }
}

function plgStep(lo, hi) { const s = hi - lo; return s >= 50 ? 1 : s >= 5 ? 0.1 : 0.01; }
function plgFmt(v, step) { return Number(v).toFixed(step >= 1 ? 0 : step >= 0.1 ? 1 : 2); }

function plgSet(file, name, value) {
  if (ART.file === file) { artChange({[name]: value}); return; }  // only the draft: Apply puts it on air
  const v = value === true ? "on" : value === false ? "off" : typeof value === "number" ? String(+value.toFixed(4)) : (String(value) || '""');
  send(`plugins set ${file} ${name} ${v}`, {quiet: true});
}

function plgParams(r, box = $("plgParams")) {
  box.textContent = "";
  if (!r || !r.spec || !Object.keys(r.spec).length) return;
  if (r.kind === "art" && box.id === "plgParams") {  // its settings live in the cover studio, with the preview
    const b = el("button", null, "Cover studio...");
    b.type = "button";
    b.onclick = () => artOpen(r.file);
    box.append(b, el("span", "dim", "settings, preview with the display effects, keep the good ones"));
    if (ART.file === r.file) { artSync(); plgParams(r, $("artParams")); }
    return;
  }
  const vals = box.id === "artParams" && ART.draft ? ART.draft : r.params || {};
  for (const [k, sp] of Object.entries(r.spec)) {
    const v = vals[k] != null ? vals[k] : sp.default, id = "plgP_" + k;
    const l = el("label", null, k.replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase()));
    l.htmlFor = id;
    let ctl, shown = el("span", "dim"), reset = el("span");
    if (sp.type === "bool") {
      ctl = el("input");
      Object.assign(ctl, {type: "checkbox", id, checked: !!v});
      ctl.onchange = () => plgSet(r.file, k, ctl.checked);
    } else if (sp.type === "choice") {
      ctl = el("select");
      ctl.id = id;
      for (const ch of sp.choices) ctl.append(new Option(ch, ch));
      ctl.value = v;
      ctl.onchange = () => plgSet(r.file, k, ctl.value);
    } else if (sp.type === "text") {
      ctl = el("input");
      Object.assign(ctl, {type: "text", id, value: v, maxLength: 400});
      ctl.onchange = () => plgSet(r.file, k, ctl.value);
      reset = el("button", null, "Reset");
      reset.type = "button";
      reset.onclick = () => { ctl.value = sp.default; plgSet(r.file, k, sp.default); };
    } else {
      const step = plgStep(sp.min, sp.max);
      ctl = el("input");
      Object.assign(ctl, {type: "range", id, min: sp.min, max: sp.max, step, value: v});
      ctl.oninput = () => { shown.textContent = `${plgFmt(ctl.value, step)} ${sp.unit || ""}`.trim(); };
      ctl.onchange = () => plgSet(r.file, k, parseFloat(ctl.value));
      ctl.oninput();
      reset = el("button", null, "Reset");
      reset.type = "button";
      reset.onclick = () => { ctl.value = sp.default; ctl.oninput(); plgSet(r.file, k, Number(sp.default)); };
    }
    box.append(l, ctl, shown, reset);
  }
}

function plgToggle() {
  const r = plgRow();
  if (!r) return;
  if (!["dsp", "vis", "general", "art"].includes(r.kind)) { doFlash(`Plugin ${r.file}: ${r.error || "not loaded"}`, 6000); return; }
  send(`plugins ${r.on ? "off" : "on"} ${r.file}`, {quiet: true, flash: true});
}

// Cover studio (art plugins): a draft of the settings, seen in the preview only until Apply; keep / kept / backups
const ART = {file: null, fx: "original", timer: 0, seq: 0, draft: null, base: null, undo: [], wait: 0};

function artSame(a, b) { return Object.keys({...a, ...b}).every((k) => String((a || {})[k]) === String((b || {})[k])); }

function artControls() {
  for (const [k, v] of Object.entries(ART.draft || {})) {
    const e = $("plgP_" + k);
    if (!e) continue;
    if (e.type === "checkbox") e.checked = !!v;
    else if (String(e.value) !== String(v)) { e.value = v; if (e.oninput) e.oninput(); }
  }
}

function artButtons() {
  const dirty = !artSame(ART.draft, ART.base);
  $("artDirty").textContent = dirty ? "Preview only - not on air" : "";
  $("artBack").disabled = !ART.undo.length;
  $("artApply").disabled = $("artDiscard").disabled = !dirty;
}

function artChange(values, undo = true) {
  const d = {...ART.draft, ...values};
  if (artSame(d, ART.draft)) return;
  if (undo) ART.undo = [...ART.undo, ART.draft].slice(-50);
  ART.draft = d;
  artControls();
  artButtons();
  clearTimeout(ART.timer);
  ART.timer = setTimeout(artPreview, 80);
}

function artBack() {
  if (ART.undo.length) artChange(ART.undo.pop(), false);
  artButtons();
}

function artApply() {
  ART.base = {...ART.draft};
  ART.wait = Date.now() + 5000;  // the station still tells the old settings for a moment
  send(`plugins apply ${ART.file} ${JSON.stringify(ART.draft)}`, {quiet: true, flash: true});
  artButtons();
}

function artSync() {  // changed elsewhere: followed, a draft in progress stays
  const r = ART.file && PLG.rows.find((x) => x.file === ART.file);
  if (!r) return;
  if (artSame(r.params, ART.base)) { ART.wait = 0; return; }
  if (Date.now() < ART.wait) return;
  const mine = Object.fromEntries(Object.entries(ART.draft).filter(([k, v]) => v !== ART.base[k]));
  ART.base = {...r.params};
  ART.draft = {...r.params, ...mine};
  artControls();
  artPreview();
  artButtons();
}

function pjCanvas(d) {
  const rgb = b64bytes(d.f[0]), cv = document.createElement("canvas");
  cv.width = d.w; cv.height = d.h;
  const ctx = cv.getContext("2d"), img = ctx.createImageData(d.w, d.h);
  for (let i = 0, j = 0; i < rgb.length; i += 3, j += 4) {
    img.data[j] = rgb[i]; img.data[j + 1] = rgb[i + 1]; img.data[j + 2] = rgb[i + 2]; img.data[j + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return cv;
}

function artPaint(c, d) {
  const ctx = c.getContext("2d");
  ctx.clearRect(0, 0, c.width, c.height);
  if (!d) return;
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(pjCanvas(d), 0, 0, c.width, c.height);
}

function artBuild() {
  if ($("art")) return;
  const ov = el("div", "artov"), box = el("div", "artbox");
  ov.id = "art";
  ov.hidden = true;
  const head = el("div", "row"), title = el("span", "title"), close = el("button", null, "Close");
  title.id = "artTitle";
  close.type = "button";
  close.onclick = artClose;
  head.append(title, el("span", "grow"), close);
  const cols = el("div", "artcols"), params = el("div", "plgparams"), right = el("div", "artright");
  params.id = "artParams";
  const fxRow = el("div", "row"), fx = el("select");
  fx.id = "artFx";
  options(fx, K.effects || []);
  fx.value = ART.fx;
  fx.onchange = () => { ART.fx = fx.value; artPreview(); };
  fxRow.append(el("span", null, "Effect"), fx, el("span", "dim", "how each display effect shows them"));
  const pics = el("div", "artpics");
  for (const [id, t] of [["artLogo", "Logo"], ["artCover", "Cover"]]) {
    const f = el("figure"), c = el("canvas");
    c.id = id; c.width = 160; c.height = 160;
    f.append(c, el("figcaption", "dim", t));
    pics.append(f);
  }
  const err = el("div", "err");
  err.id = "artErr";
  const btns = el("div", "row");
  const b = (t, fn, tip) => { const x = el("button", null, t); x.type = "button"; x.onclick = fn; if (tip) x.title = tip; btns.append(x); return x; };
  const dirty = el("div", "artdirty");
  dirty.id = "artDirty";
  b("Randomize", artRandom, "Another look, only in the preview");
  b("Back", artBack, "The look before this one").id = "artBack";
  const ap = b("Apply", artApply, "Put this look on air");
  ap.id = "artApply"; ap.className = "air";
  b("Discard", () => artChange(ART.base), "Back to the look on air").id = "artDiscard";
  const keep = (what) => () => artCmd(`art keep ${what} ${ART.file} ${JSON.stringify(ART.draft)}`, 2500);
  b("Keep logo", keep("logo"), "Save the logo of the preview (big) in storage/covers/kept");
  b("Keep cover", keep("cover"), "Save the cover of the preview (big) in storage/covers/kept");
  const set = (what) => () => artCmd(`art set ${what} ${ART.file} ${JSON.stringify(ART.draft)}`, 2500);
  b("Set logo", set("logo"), "The logo of the preview becomes the station logo now (also saved in Kept)");
  b("Set cover", set("cover"), "The cover of the preview becomes the cover of the folder on air now, for its tracks without their own (also saved in Kept)");
  right.append(fxRow, pics, err, dirty, btns);
  cols.append(params, right);
  const kept = el("div", "artlist"), bk = el("div", "artlist");
  kept.id = "artKept"; bk.id = "artBk";
  box.append(head, cols, el("div", "title", "Kept"), kept, el("div", "title", "Backups (pictures replaced from Kept, Restore puts them back)"), bk);
  ov.append(box);
  ov.onclick = (e) => { if (e.target === ov) artClose(); };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && ART.file) artClose(); });
  document.body.append(ov);
}

function artOpen(file) {
  artBuild();
  ART.file = file;
  const r = PLG.rows.find((x) => x.file === file);
  Object.assign(ART, {draft: {...(r && r.params)}, base: {...(r && r.params)}, undo: [], wait: 0});
  artButtons();
  $("artTitle").textContent = `${r ? r.name : file} - cover studio`;
  plgParams(r, $("artParams"));
  $("art").hidden = false;
  artPreview();
  artLists();
}

function artClose() {
  ART.file = null;
  if ($("art")) { $("art").hidden = true; $("artParams").textContent = ""; }
}

function artPreview() {
  if (!ART.file) return;
  const seq = ++ART.seq;
  api(`/api/art_preview?file=${encodeURIComponent(ART.file)}&fx=${encodeURIComponent(ART.fx)}&px=160&v=${encodeURIComponent(JSON.stringify(ART.draft))}`).then((r) => {
    if (seq !== ART.seq || !ART.file) return;
    $("artErr").textContent = r.status === 200 ? r.d.err || "" : r.d.err || "no answer";
    artPaint($("artLogo"), r.d.logo);
    artPaint($("artCover"), r.d.cover);
  }).catch(() => {});
}

function artRandom() {
  const r = PLG.rows.find((x) => x.file === ART.file), sp = r && r.spec && r.spec.seed;
  if (!sp) { doFlash("This plugin has no seed setting", 3000); return; }
  artChange({seed: Math.floor(sp.min + Math.random() * (sp.max - sp.min + 1))});
}

function artCmd(line, wait = 1500) {
  send(line, {quiet: true, flash: true});
  setTimeout(artLists, wait);
}

function artLists() {
  if (!ART.file) return;
  for (const [kind, id] of [["kept", "artKept"], ["backup", "artBk"]]) {
    api(`/api/art_list?kind=${kind}`).then((r) => {
      const box = $(id);
      box.textContent = "";
      const items = r.d.items || [];
      if (!items.length) box.append(el("span", "dim", kind === "kept" ? "Nothing kept yet: Keep logo / Keep cover." : "No backups."));
      for (const it of items) {
        const card = el("div", "artitem"), c = el("canvas");
        c.width = 96; c.height = 96;
        api(`/api/art_img?kind=${kind}&name=${encodeURIComponent(it.name)}`).then((p) => { if (p.status === 200) artPaint(c, p.d); }).catch(() => {});
        card.append(c, el("div", "nm", kind === "kept" ? it.name : `${it.label}\n${it.name}`));
        const row = el("div", "row");
        const acts = kind === "kept"
          ? [["Set logo", `art use ${it.name} logo`], ["Set cover", `art use ${it.name} folder`],
             ["Set default cover", `art use ${it.name} default`], ["Delete", `art delete ${it.name}`]]
          : [["Restore", `art restore ${it.name}`]];
        for (const [t, line] of acts) {
          const x = el("button", null, t);
          x.type = "button";
          if (t === "Set cover") x.title = "Cover of the folder on air, for its tracks without their own";
          if (t === "Set default cover") x.title = "For the tracks without a cover, when no art plugin draws them";
          x.onclick = () => artCmd(line);
          row.append(x);
        }
        card.append(row);
        box.append(card);
      }
    }).catch(() => {});
  }
}

function wireMon() {
  $("monQ").onchange = () => { localStorage.setItem("rlx_mon_q", $("monQ").value); if (MON.on) monStart(); };
  $("monVol").value = localStorage.getItem("rlx_mon_vol") || "80";
  $("monVol").oninput = () => {
    localStorage.setItem("rlx_mon_vol", $("monVol").value);
    if (MON.audio) MON.audio.volume = parseInt($("monVol").value, 10) / 100;
  };
}

function wireTabs3() {
  wireMon();
  chForm = new Form($("tabChat"), chatSend);
  pgForm = new Form($("tabPage"), pgSend);
  const size = $("chSize");
  for (let n = 8; n <= 20; n++) size.append(new Option(String(n), String(n)));
  size.value = localStorage.getItem("rlx_chat_size") || "11";
  size.onchange = chatSize;
  chatSize();
  $("ch_hub").addEventListener("change", () => { const h = hubHash($("ch_hub").value); if (h) $("ch_hub").value = h; });
  const hubCmd = (what) => {
    const h = hubHash($("ch_hub").value);
    if (!h) { doFlash("Type or pick a hub address first (32 hex)"); return; }
    send(`chat hub ${what} ${h}`, {quiet: true, flash: true});
  };
  $("chSave").onclick = () => hubCmd("save");
  $("chForget").onclick = () => hubCmd("forget");
  $("chForm").addEventListener("submit", chatSay);
  $("chClear").onclick = () => { $("chView").textContent = ""; };
  $("chView").addEventListener("scroll", () => { const b = $("chView"); CH.follow = b.scrollTop + b.clientHeight >= b.scrollHeight - 4; });

  const stb = $("schTable").tBodies[0];
  stb.addEventListener("click", (ev) => {
    const tr = ev.target.closest("tr");
    if (!tr) return;
    SC.sel = tr.dataset.id;
    for (const r of stb.rows) r.classList.toggle("sel", r === tr);
  });
  stb.addEventListener("dblclick", (ev) => { const tr = ev.target.closest("tr"); if (tr) { SC.sel = tr.dataset.id; schEdit(schSel()); } });
  $("schAdd").onclick = () => schEdit(null);
  $("schEdit").onclick = () => { const e = schSel(); e ? schEdit(e) : doFlash("Select a show first", 3000); };
  $("schRemove").onclick = () => schCmd("remove");
  $("schToggle").onclick = () => schCmd("toggle");
  $("schNow").onclick = () => schCmd("now");
  $("schStop").onclick = () => send("schedule stop", {quiet: true, flash: true});
  $("sdSave").onclick = schSave;
  $("sdNo").onclick = () => { $("schDlg").hidden = true; };
  $("schDlg").addEventListener("keydown", (ev) => { if (ev.key === "Escape") $("schDlg").hidden = true; });
  for (const b of document.querySelectorAll("#schDlg [data-days]"))
    b.onclick = () => (K.days || []).forEach((_, i) => { $("sdDay" + i).checked = b.dataset.days.includes(String(i)); });

  $("repList").onchange = repPick;
  $("repEdit").addEventListener("input", () => { if (RP.cur) { RP.text[RP.cur] = $("repEdit").value; repMarks(); } });
  $("repSave").onclick = repSave;
  $("repDefault").onclick = () => {
    if (!RP.cur) return;
    $("repEdit").value = ((K.replies || {}).defaults || {})[RP.cur] || "";
    $("repEdit").dispatchEvent(new Event("input"));
  };

  $("pgNode").addEventListener("click", () => $("pgNode").value && copy("node address", $("pgNode").value));
  $("pgPreview").onclick = () => send("page show", {quiet: true, then: (lines) => { micron($("pgView"), lines.join("\n")); $("pgDlg").hidden = false; }});
  $("pgAuto").onclick = () => send("page auto", {quiet: true, flash: true});
  $("pgDlgNo").onclick = () => { $("pgDlg").hidden = true; };
  $("pgDlg").addEventListener("keydown", (ev) => { if (ev.key === "Escape") $("pgDlg").hidden = true; });

  $("stClearTop").onclick = () => twice($("stClearTop"), "Clear most played", "stats clear top",
    "Click again within 15 s: most played starts from zero, on the station and its page");
  $("stClearLk").onclick = () => twice($("stClearLk"), "Clear likes", "votes clear all",
    "Click again within 15 s: every like and dislike on the station is forgotten");

  $("soOn").onchange = () => { SO.edited = performance.now(); send("comments " + ($("soOn").checked ? "on" : "off"), {quiet: true, flash: true}); };
  $("soCm").tBodies[0].addEventListener("click", soClick);
  $("soCm").tBodies[0].addEventListener("keydown", (ev) => { if (ev.key === "Delete") soDel(); });
  $("soDel").onclick = soDel;
  $("soClearCm").onclick = () => twice($("soClearCm"), "Clear all comments", "comments clear all");
  $("soClearLk").onclick = () => twice($("soClearLk"), "Clear likes", "votes clear all");
  $("soClearHc").onclick = () => twice($("soClearHc"), "Clear hearts", "hearts clear all");

  const ptb = $("plgTable").tBodies[0];
  ptb.addEventListener("click", (ev) => {
    const tr = ev.target.closest("tr");
    if (!tr) return;
    PLG.sel = tr.dataset.file;
    for (const r of ptb.rows) r.classList.toggle("sel", r === tr);
    plgAbout();
  });
  ptb.addEventListener("dblclick", (ev) => { if (ev.target.closest("tr")) plgToggle(); });
  $("plgOn").onclick = plgToggle;
  $("plgUp").onclick = () => PLG.sel && send(`plugins up ${PLG.sel}`, {quiet: true});
  $("plgDown").onclick = () => PLG.sel && send(`plugins down ${PLG.sel}`, {quiet: true});
  $("plgReload").onclick = () => send("plugins reload", {quiet: true, flash: true});
}

// ---------- listeners
function fillListeners(sn) {
  const tb = $("lstTable").tBodies[0];
  const rows = sn.rows || [];
  const key = JSON.stringify(rows.map((r) => [r.id, r.user, r.app, r.sub, r.state, r.profile, Math.floor(r.time), r.kbps.toFixed(1), r.lost]));
  if (tb.dataset.key !== key) {
    tb.dataset.key = key;
    tb.textContent = "";
    for (const r of rows) {
      const tr = el("tr");
      const on = r.state === "listening";
      const cells = on ? [r.id, r.user, r.app, r.sub ? "✓" : "", r.profile, hms(r.time), r.kbps.toFixed(1), r.lost] :
        [r.id, r.user, r.app, r.sub ? "✓" : "", r.state, "", "", ""];
      cells.forEach((v, i) => tr.append(el("td", i === 0 ? "mono" : i >= 5 ? "num" : null, String(v))));
      const td = el("td");
      if (String(r.id).length === 32) {
        const k = el("button", null, "Kick"), b = el("button", null, "Ban"), c = el("button", null, "Copy ID");
        k.onclick = () => ask("kick " + r.id);
        b.onclick = () => ask("ban " + r.id);
        c.onclick = () => copy("listener ID", r.id);
        td.append(k, " ", b, " ", c);
      }
      tr.append(td);
      tb.append(tr);
    }
  }
  $("lstInfo").textContent = `Peak ${sn.peak}   Calls ${sn.calls}   Sent ${prettySize(sn.bytes)}`;
}

function hms(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
function mss(s) {
  s = Math.floor(s);
  return s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`
    : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
function prettySize(n) {
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  n = n || 0;
  while (n >= 1000 && i < u.length - 1) { n /= 1000; i++; }
  return i ? `${n.toFixed(2)} ${u[i]}` : `${n} B`;
}

async function copy(what, text) {
  try { await navigator.clipboard.writeText(text); }
  catch (e) {  // plain http from another computer: no clipboard API
    const t = el("textarea");
    t.value = text;
    document.body.append(t);
    t.select();
    document.execCommand("copy");
    t.remove();
  }
  doFlash(`Copied ${what}: ${text}`);
}

// ---------- pictures (logo, cover): frames of raw RGB from the station
const pics = new Map();  // hash -> {frames:[canvas], ms:[]} | "busy" | {failed: time}
function pic(h) {
  if (!h) return null;
  const p = pics.get(h);
  if (p && p.frames) return p;
  if (p === "busy" || (p && performance.now() - p.failed < 10000)) return null;
  pics.set(h, "busy");
  api("/api/pic/" + h).then((r) => {
    if (r.status !== 200 || !r.d.f) { pics.set(h, {failed: performance.now()}); return; }
    const frames = r.d.f.map((b) => {
      const rgb = b64bytes(b), cv = document.createElement("canvas");
      cv.width = r.d.w; cv.height = r.d.h;
      const ctx = cv.getContext("2d"), img = ctx.createImageData(r.d.w, r.d.h);
      for (let i = 0, j = 0; i < rgb.length; i += 3, j += 4) {
        img.data[j] = rgb[i]; img.data[j + 1] = rgb[i + 1]; img.data[j + 2] = rgb[i + 2]; img.data[j + 3] = 255;
      }
      ctx.putImageData(img, 0, 0);
      return cv;
    });
    pics.set(h, {frames, ms: r.d.ms, total: r.d.ms.reduce((a, b) => a + Math.max(20, b), 0)});
    while (pics.size > 40) pics.delete(pics.keys().next().value);
  }).catch(() => pics.set(h, {failed: performance.now()}));
  return null;
}
function drawPic(c, p, x, y, box) {
  let f = p.frames[0];
  if (p.frames.length > 1) {
    let t = performance.now() % p.total;
    for (let i = 0; i < p.frames.length; i++) { t -= Math.max(20, p.ms[i]); if (t < 0) { f = p.frames[i]; break; } }
  }
  const s = Math.min(box / f.width, box / f.height), w = f.width * s, h = f.height * s;
  c.imageSmoothingEnabled = false;
  c.drawImage(f, x + (box - w) / 2, y + (box - h) / 2, w, h);
}

// ---------- the display (same layout as the station and the remote window)
const lcd = {w: 0, h: 0, specX0: [0, 0], vuPeak: [0, 0], vuAt: [0, 0], vuT: 0, spec: {vals: [], peaks: [], at: [], t: 0}, gr: 0,
  bar: null, cid: null, limMarks: [null, new Set()]};

function mix(a, b, f) {
  const p = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const x = p(a), y = p(b);
  return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * f).toString(16).padStart(2, "0")).join("");
}
function tw(c, font, text) { c.font = font; return c.measureText(text).width; }
function txt(c, x, y, text, col, font, align = "left") {
  c.font = font; c.fillStyle = col; c.textAlign = align; c.textBaseline = "middle"; c.fillText(text, x, y);
}
function line(c, x0, y0, x1, y1, col) {
  c.strokeStyle = col; c.lineWidth = 1; c.beginPath(); c.moveTo(x0 + 0.5, y0 + 0.5); c.lineTo(x1 + 0.5, y1 + 0.5); c.stroke();
}
function rect(c, x0, y0, x1, y1, fill, outline) {
  if (fill) { c.fillStyle = fill; c.fillRect(x0, y0, x1 - x0, y1 - y0); }
  if (outline) { c.strokeStyle = outline; c.lineWidth = 1; c.strokeRect(x0 + 0.5, y0 + 0.5, x1 - x0 - 1, y1 - y0 - 1); }
}
function segColor(db) { return db >= -3 ? C.RED : db >= -9 ? C.AMBER : C.LCD; }
function valuesX(c, w) { return w - 106 - (tw(c, F_LCD, "OUT -00.0") + 3 + tw(c, F_SMALL, "dBFS pk")); }
function lcdValue(c, x, y, text, unit, col) {
  txt(c, x, y, text, col, F_LCD);
  if (unit) txt(c, x + tw(c, F_LCD, text) + 3, y + 1, unit, col, F_SMALL);
}

function waveRow() { return view.wave || view.cover; }

function drawLcd() {
  const cv = $("lcd");
  const w = cv.clientWidth, h = LCD_H + (waveRow() ? WAVE_EXTRA : 0);
  const dpr = window.devicePixelRatio || 1;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); cv.style.height = h + "px";
  }
  const c = cv.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  rect(c, 0, 0, w, h, C.LCD_BG);
  drawEffect(c, w, h, !!(st && st.snap.on_air), [valuesX(c, w) - 5 + 6, w - 102 - 6]);
  lcd.w = w; lcd.h = h; lcd.bar = null; lcd.cid = null;
  if (!st) {
    txt(c, 12, 18, "WEB CONTROL", C.LCD_DIM, F_BIG);
    badge(c, w, "OFFLINE", false, false);
    txt(c, 12, 50, (statusText[0] || "Connecting...").slice(0, 110), statusText[1] ? C.AMBER : C.LCD_DIM, F_LCD);
    drawVu(c, w, [0, 0], false);
    return;
  }
  const sn = st.snap, info = st.info, on = sn.on_air;
  const name = (info.name || "radio-lxst").slice(0, 34);
  let tx = 12;
  const lg = view.cover ? pic(info.lg) : null;
  if (lg) { drawPic(c, lg, 10, 10, LOGO_BOX); tx = 10 + LOGO_BOX + 12; }
  txt(c, tx, 18, name, on ? C.LCD : C.LCD_DIM, F_BIG);
  const blink = Math.floor(tick / 5) % 2 === 0;
  if (sn.waiting) badge(c, w, "STAMPS", true, blink, C.AMBER);
  else badge(c, w, on ? "ON AIR" : "OFF AIR", on, blink);
  const col = on ? C.LCD : C.LCD_DIM;
  const vx = valuesX(c, w);
  lcdValue(c, vx, 40, `VOL ${fmt(sn.gain_db, 5, 1, true)}`, "dB", col);
  if (sn.limiter_on) {
    const gr = on ? limNow : 0;
    lcdValue(c, vx, 55, gr >= 0.05 ? `LIM ${fmt(-gr, 5, 1)}` : "LIM    ok", gr >= 0.05 ? "dB" : "", gr >= 0.5 ? C.AMBER : col);
  } else lcdValue(c, vx, 55, "LIM   off", "", C.LCD_DIM);
  lcdValue(c, vx, 70, sn.out_db != null ? `OUT ${fmt(sn.out_db, 5, 1)}` : "OUT    --", "LUFS", col);
  lcdValue(c, vx, 85, sn.out_rms != null ? `OUT ${fmt(sn.out_rms, 5, 1)}` : "OUT    --", "dB RMS", col);
  const pk = Math.max(...vu);
  lcdValue(c, vx, 100, on && pk > 1e-6 ? `OUT ${fmt(20 * Math.log10(pk), 5, 1)}` : "OUT    --", "dBFS pk", col);
  const slots = info.slots;
  const lst = String(sn.listeners) + (slots ? `/${slots}` : "");
  const lines = [
    `CALL ID   ${info.cid}`,
    `LISTENERS ${lst.padEnd(5)} PEAK ${String(sn.peak).padEnd(3)} SENT ${prettySize(sn.bytes)}`,
    `UPTIME    ${hms(sn.uptime)}   SRC ${String(sn.source_state).toUpperCase()}`,
    `LXMF: ${info.lxmf ? "on" : "off"}   NOMADNET: ${(st.s || {}).page_node ? "on" : "off"}   RRC: ${info.rrc}`,
  ];
  lines.forEach((t, i) => txt(c, tx, 44 + i * 18, t, col, F_LCD));
  lcd.cid = [tx, tx + tw(c, F_LCD, lines[0]), 35, 53];
  let spec = null;
  if (view.spec) {
    let x0 = tx + Math.max(...lines.map((t) => tw(c, F_LCD, t))) + 24;
    if (lcd.specX0[0] === w) x0 = Math.max(x0, lcd.specX0[1]);
    lcd.specX0 = [w, x0];
    const top = 12 + tw(c, F_BIG, name) + 12 < x0 - tx + 12 ? 12 : 34;
    drawSpectrum(c, x0, top, vx - 10, BAND_Y - 4, on, sn.limiter_on ? limNow : null);
    spec = [x0, top];
  }
  const sep = mix(C.LCD_DIM, C.LCD_BG, 0.35);
  if (spec) line(c, spec[0] - 12, spec[1], spec[0] - 12, BAND_Y, sep);
  line(c, vx - 5, 8, vx - 5, BAND_Y, sep);
  line(c, w - 102, 8, w - 102, BAND_Y, sep);
  line(c, 8, BAND_Y, w - 8, BAND_Y, sep);
  line(c, 8, BAND_SEP_Y, w - 8, BAND_SEP_Y, sep);
  line(c, w - 102, BAND_Y, w - 102, BAND_SEP_Y, sep);
  if (sn.stamps_ready) drawTrack(c, BAND_TEXT_Y, w - 110, info.np, info.show, on, Math.floor(tick / 2));
  else txt(c, (12 + w - 110) / 2, BAND_TEXT_Y, `STAMPS  preparing ${sn.stamps_done}/${sn.stamps_total}` +
    (sn.waiting ? ", on air when ready" : ", first start only"), C.AMBER, F_BOLD, "center");
  const mon = MON.on;  // centred in its cell, as on the station's display
  rect(c, w - 88, BAND_TEXT_Y - 7, w - 22, BAND_TEXT_Y + 7, mon ? C.LCD : null, mon ? C.LCD : C.LCD_DIM);
  txt(c, w - 55, BAND_TEXT_Y, "MON", mon ? C.LCD_BG : C.LCD_DIM, F_BOLD, "center");
  lcd.mon = [w - 88, w - 22, BAND_TEXT_Y - 7, BAND_TEXT_Y + 7];
  let progress = sn.progress ? [sn.progress[0], sn.progress[1]] : null;
  if (progress && on && progress[1] > 0) progress[0] = Math.min(progress[1], progress[0] + (performance.now() - rx) / 1000);
  const cvp = view.cover ? pic(info.cv) : null;
  let bx = 12;
  if (cvp) { drawPic(c, cvp, 12, BAND_SEP_Y + 4, COVER_BOX); bx = 12 + COVER_BOX + 12; }
  const by = waveRow() ? BAND_BAR_Y + WAVE_EXTRA : BAND_BAR_Y;
  const mixing = sn.mixing && blink;
  const bar = drawProgress(c, bx, w - 12, by, progress, on, sn.live_text, Math.floor(tick / 2), mixing);
  if (waveRow()) line(c, cvp ? bx - 4 : 8, BAND_SEP_Y + WAVE_EXTRA, w - 8, BAND_SEP_Y + WAVE_EXTRA, sep);
  if (bar && view.wave) {
    const key = on && progress ? info.track : null;
    const gain = Math.pow(10, (sn.gain_db + (info.norm_gain || 0)) / 20);
    drawWave(c, bar[0], bar[1], key, progress && progress[1] ? progress[0] / progress[1] : 0, on, mixing, gain,
      sn.limiter_on ? Math.pow(10, sn.ceiling_db / 20) : null, lcd.limMarks[0] === key ? lcd.limMarks[1] : new Set());
  }
  lcd.bar = bar && on && progress && info.folder ? [bar, progress[1], by] : null;
  drawVu(c, w, vu, on, sn.limiter_on ? sn.ceiling_db : null);
}

function fmt(v, width, dec, sign) {
  const s = (sign && v >= 0 ? "+" : "") + Number(v).toFixed(dec);
  return s.padStart(width);
}

function badge(c, w, text, on, blink, color) {
  color = color || C.RED;
  const x0 = valuesX(c, w) - 5 + 6, x1 = w - 102 - 6;
  if (on) {
    rect(c, x0, 8, x1, 28, blink ? color : C.LCD_BG, color);
    txt(c, (x0 + x1) / 2, 18, text, blink ? C.LCD_BG : color, F_BOLD, "center");
  } else {
    rect(c, x0, 8, x1, 28, null, C.LCD_DIM);
    txt(c, (x0 + x1) / 2, 18, text, C.LCD_DIM, F_BOLD, "center");
  }
}

function marquee(text, n, step) {
  if (text.length <= n) return text;
  const loop = text + "   ·   ";
  const off = step % loop.length;
  return (loop + loop).slice(off, off + n);
}

function drawTrack(c, y, x1, track, show, active, step) {
  const amber = active ? C.AMBER : C.LCD_DIM, tag = active ? mix(C.LCD_DIM, C.LCD, 0.55) : C.LCD_DIM;
  track = track || ""; show = show || "";
  const head = [["TRACK ON AIR: ", active ? C.LCD : C.LCD_DIM]];
  if (show && track.startsWith(show + " | ")) {
    track = track.slice(show.length + 3);
    head.push(["SHOW NAME: ", tag], [`» ${show} «`, amber], ["  |  ", C.LCD_DIM]);
  }
  head.push([show && track === show ? "SHOW NAME: " : "ARTIST/TITLE: ", tag], ["» ", amber]);
  track = track || "-";
  const headW = head.reduce((a, [t]) => a + tw(c, F_BOLD, t), 0), endW = tw(c, F_BOLD, " «"), room = x1 - 12;
  let trackW = tw(c, F_BOLD, track), x;
  if (headW + trackW + endW <= room) x = 12 + (room - headW - trackW - endW) / 2;
  else {
    x = 12;
    const cw = Math.max(1, tw(c, F_BOLD, "0")), n = Math.max(1, Math.floor((room - headW - endW) / cw));
    track = marquee(track, n, step); trackW = n * cw;
  }
  for (const [t, col] of [...head, [track, active ? C.LCD : C.LCD_DIM], [" «", amber]]) {
    txt(c, x, y, t, col, F_BOLD);
    x += t === track ? trackW : tw(c, F_BOLD, t);
  }
}

function drawProgress(c, x0, x1, y, progress, on, live, step, mixing) {
  if (!progress && live && on) {
    rect(c, x0, y - 7, x1, y + 7, null, C.LCD_DIM);
    const cw = Math.max(1, tw(c, F_SMALL, "0")), n = Math.max(1, Math.floor((x1 - x0 - 8) / cw));
    const unit = live + "   ·   ";
    const loop = unit.repeat(Math.floor(n / unit.length) + 2), off = step % unit.length;
    txt(c, x0 + 4, y, loop.slice(off, off + n), C.LCD, F_SMALL);
    return null;
  }
  const col = mixing && on ? C.AMBER : (on && progress ? C.LCD : C.LCD_DIM);
  const [pos, dur] = progress || [0, 0];
  const ty = y + BAR_HALF + TIMES_DY;
  txt(c, x0, ty, progress ? mss(pos) : "-:--", col, F_SMALL);
  txt(c, x1, ty, progress ? `-${mss(Math.max(0, dur - pos))} / ${mss(dur)}` : "-:--", col, F_SMALL, "right");
  const f = progress && dur > 0 ? Math.min(1, pos / dur) : 0;
  drawBar(c, x0, x1, y, f, col, mixing && on ? C.AMBER : C.LCD_DIM, !!(progress && dur > 0), FX.on ? FX.bar : "classic");
  return [x0, x1];
}

function drawWave(c, x0, x1, key, frac, on, mixing, gain, ceiling, marks) {
  if (!wave || wave.key !== key || x1 - x0 < 20) { line(c, x0, WAVE_Y, x1, WAVE_Y, C.LCD_DIM); return false; }
  const n = Math.max(2, Math.floor((x1 - x0) / 2)), m = wave.pk.length, half = WAVE_HALF;
  frac = Math.max(0, Math.min(1, frac));
  const base = mixing && on ? C.AMBER : (on ? C.LCD : C.LCD_DIM), rest = mix(base, C.LCD_BG, 0.55);
  const yc = ceiling != null && on ? Math.min(half, ceiling * half) : null;
  const dx = (x1 - x0) / (n - 1), cut = frac * (n - 1);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * m / n), b = Math.max(a + 1, Math.floor((i + 1) * m / n));
    let p = 0, q = 0;
    for (let j = a; j < b && j < m; j++) { p = Math.max(p, wave.pk[j]); q = Math.max(q, wave.mn[j]); }
    const ph = Math.min(half, Math.max(0.5, p / 255 * gain * half)), mh = Math.min(ph, q / 255 * gain * half);
    const x = x0 + i * dx, played = i <= cut;
    c.fillStyle = played ? mix(base, C.LCD_BG, 0.35) : mix(rest, C.LCD_BG, 0.35);
    c.fillRect(x, WAVE_Y - ph, Math.max(1, dx - 0.5), ph * 2);
    c.fillStyle = played ? base : rest;
    c.fillRect(x, WAVE_Y - mh, Math.max(1, dx - 0.5), mh * 2);
    if (yc != null && ph > yc) {
      c.fillStyle = C.AMBER;
      c.fillRect(x, WAVE_Y - ph, Math.max(1, dx - 0.5), ph - yc);
      c.fillRect(x, WAVE_Y + yc, Math.max(1, dx - 0.5), ph - yc);
    }
  }
  if (yc != null) {
    c.setLineDash([2, 3]);
    line(c, x0, WAVE_Y - yc, x1, WAVE_Y - yc, mix(C.AMBER, C.LCD_BG, 0.4));
    line(c, x0, WAVE_Y + yc, x1, WAVE_Y + yc, mix(C.AMBER, C.LCD_BG, 0.4));
    c.setLineDash([]);
  }
  c.fillStyle = C.RED;
  for (const k of marks) c.fillRect(x0 + (x1 - x0) * k / 1000, WAVE_Y - half - 3, 1, 3);
  const hx = x0 + (x1 - x0) * frac;
  line(c, hx, WAVE_Y - half, hx, WAVE_Y + half, on ? C.TEXT : C.LCD_DIM);
  return true;
}

function limMark(d) {
  const sn = d.snap, key = sn.on_air && sn.progress ? d.info.track : null;
  if (lcd.limMarks[0] !== key) lcd.limMarks = [key, new Set()];
  const [pos, dur] = sn.progress || [0, 0];
  if (key && dur > 0 && limNow >= 0.05) lcd.limMarks[1].add(Math.min(999, Math.floor(pos / dur * 1000)));
}

function drawSpectrum(c, x0, y0, x1, y1, on, gr) {
  if (x1 - x0 < 110 || y1 - y0 < 18) return;
  y1 -= 8;
  if (gr != null) {
    const sx = x1 - 6;
    x1 -= 12;
    lcd.gr = on ? Math.max(gr, lcd.gr * 0.8) : 0;
    rect(c, sx, y0, sx + 6, y1, C.VU_OFF);
    if (lcd.gr >= 0.05) rect(c, sx, y0, sx + 6, y0 + Math.max(2, Math.min(1, lcd.gr / 12) * (y1 - y0)), C.AMBER);
  }
  const n = Math.max(8, Math.floor((x1 - x0) / 9)), bw = (x1 - x0) / n;
  const sp = lcd.spec, now = performance.now() / 1000;
  const dt = sp.t ? Math.min(0.5, now - sp.t) : 0.12;
  sp.t = now;
  if (sp.vals.length !== n) { sp.vals = Array(n).fill(0); sp.peaks = Array(n).fill(0); sp.at = Array(n).fill(0); }
  const m = bands ? bands.length : 0;
  for (let i = 0; i < n; i++) {
    let target = 0;
    if (on && m) { const a = Math.floor(i * m / n), b = Math.max(a + 1, Math.floor((i + 1) * m / n)); target = Math.max(...bands.slice(a, b)); }
    sp.vals[i] = Math.max(target, sp.vals[i] - 1.6 * dt);
    if (sp.vals[i] >= sp.peaks[i]) { sp.peaks[i] = sp.vals[i]; sp.at[i] = now; }
    else if (now - sp.at[i] > 1.5) sp.peaks[i] = Math.max(sp.vals[i], sp.peaks[i] - 0.7 * dt);
  }
  const hgt = y1 - y0;
  for (let i = 0; i < n; i++) {
    const x = x0 + i * bw + 1, ww = Math.max(2, bw - 2);
    rect(c, x, y0, x + ww, y1, C.VU_OFF);
    const v = Math.min(1, sp.vals[i]);
    if (v > 0.01) {
      const top = y1 - v * hgt;
      const g = c.createLinearGradient(0, y1, 0, y0);
      g.addColorStop(0, C.LCD); g.addColorStop(0.7, C.LCD); g.addColorStop(0.85, C.AMBER); g.addColorStop(1, C.RED);
      c.fillStyle = g;
      c.fillRect(x, top, ww, y1 - top);
    }
    const p = Math.min(1, sp.peaks[i]);
    if (on && p > 0.02) rect(c, x, y1 - p * hgt - 2, x + ww, y1 - p * hgt, C.TEXT);
  }
  c.fillStyle = C.LCD_BG;  // segment gaps, LCD style
  for (let y = y1 - 3; y > y0; y -= 3) c.fillRect(x0, y, x1 - x0, 1);
}

function drawVu(c, w, levels, on, ceiling) {
  const x0 = w - 102 + 6, mw = Math.floor((w - 6 - x0 - 28) / 2);
  const bottom = VU_BOTTOM, segs = Math.max(16, Math.floor((bottom - VU_TOP) / 3)), step = -VU_MIN_DB / segs;
  const now = performance.now() / 1000, dt = lcd.vuT ? now - lcd.vuT : 0;
  lcd.vuT = now;
  const top = bottom - (segs - 1) * 3 - 2;
  const yOf = (db) => bottom - (Math.max(VU_MIN_DB, Math.min(0, db)) - VU_MIN_DB) / step * 3 + 1;
  ["L", "R"].forEach((lbl, ch) => {
    const x = x0 + ch * (mw + 28);
    txt(c, x + mw / 2, bottom + 10, lbl, C.LCD_DIM, F_SMALL, "center");
    const db = on && levels[ch] > 1e-6 ? 20 * Math.log10(levels[ch]) : VU_MIN_DB - 1;
    const lit = Math.max(0, Math.min(segs, Math.ceil((db - VU_MIN_DB) / step)));
    rect(c, x, top, x + mw, bottom, C.VU_OFF);
    for (let i = 0; i < lit; i++) rect(c, x, bottom - i * 3 - 2, x + mw, bottom - i * 3, segColor(VU_MIN_DB + i * step));
    if (lit >= lcd.vuPeak[ch]) { lcd.vuPeak[ch] = lit; lcd.vuAt[ch] = now; }
    else if (now - lcd.vuAt[ch] > 1.5) lcd.vuPeak[ch] = Math.max(lit, lcd.vuPeak[ch] - 12 * step / 1.5 * dt);
    if (on && lcd.vuPeak[ch] >= 1) {
      const sgi = Math.min(segs - 1, Math.round(lcd.vuPeak[ch]) - 1), y = bottom - sgi * 3;
      rect(c, x - 1, y - 3, x + mw + 1, y, segColor(VU_MIN_DB + sgi * step));
    }
  });
  const nowDb = on && Math.max(...levels) > 1e-6 ? 20 * Math.log10(Math.max(...levels)) : VU_MIN_DB - 1;
  const off = mix(C.LCD_BG, C.LCD, 0.45);
  for (const db of [0, -6, -12, -18, -24, -36, -48]) txt(c, x0 + mw + 14, yOf(db) - 1, String(db), nowDb >= db ? segColor(db) : off, F_SMALL, "center");
  txt(c, x0 + mw + 14, bottom + 10, "dB", C.LCD_DIM, F_SMALL, "center");
  if (ceiling != null) line(c, x0 - 3, yOf(ceiling) - 1, x0 + 2 * mw + 31, yOf(ceiling) - 1, C.AMBER);
}

function lcdClick(ev) {
  const r = $("lcd").getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  if (lcd.cid && st && x >= lcd.cid[0] && x <= lcd.cid[1] && y >= lcd.cid[2] && y <= lcd.cid[3]) return copy("call ID", st.info.cid);
  const m = lcd.mon;
  if (m && st && x >= m[0] && x <= m[1] && y >= m[2] && y <= m[3]) return MON.on ? monStop() : monStart();
  const b = lcd.bar;
  if (b && x >= b[0][0] && x <= b[0][1] && Math.abs(y - b[2]) <= 8)
    send(`seek ${mss((x - b[0][0]) / Math.max(1, b[0][1] - b[0][0]) * b[1])}`);
}
function lcdMove(ev) {
  const r = $("lcd").getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top, b = lcd.bar;
  const onBar = b && x >= b[0][0] && x <= b[0][1] && Math.abs(y - b[2]) <= 8;
  const onCid = lcd.cid && x >= lcd.cid[0] && x <= lcd.cid[1] && y >= lcd.cid[2] && y <= lcd.cid[3];
  const m = lcd.mon, onMon = m && x >= m[0] && x <= m[1] && y >= m[2] && y <= m[3];
  $("lcd").style.cursor = onBar || onCid || onMon ? "pointer" : "default";
}

// ---------- tabs
function buildTabs() {
  const bar = $("tabs");
  for (const t of TABS) {
    const b = el("button", null, t);
    b.type = "button";
    b.onclick = () => pickTab(t);
    bar.append(b);
  }
  pickTab(TABS.includes(tab) ? tab : "Listeners");
}
function pickTab(t) {
  tab = t;
  localStorage.setItem("rlx_tab", t);
  for (const b of $("tabs").children) b.classList.toggle("on", b.textContent === t);
  for (const p of $("panel").children) p.classList.toggle("on", p.dataset.tab === t);
  if (t === "RRC Chat" && CH.follow) $("chView").scrollTop = $("chView").scrollHeight;
  if (t === "Log") $("log").scrollTop = $("log").scrollHeight;
  if (t === "Console") $("cmd").focus();
}

// ---------- wiring
function wire() {
  wireThemeEditor();
  $("loginForm").addEventListener("submit", login);
  $("logout").onclick = async () => { try { await api("/api/logout", {}); } catch (e) { /* already out */ } showLogin(); };
  $("theme").onchange = () => { localStorage.setItem("rlx_theme", $("theme").value); applyTheme($("theme").value); };
  $("viewBtn").onclick = (ev) => {
    ev.stopPropagation();
    $("viewPop").hidden = !$("viewPop").hidden;
    $("viewBtn").setAttribute("aria-expanded", String(!$("viewPop").hidden));
  };
  $("viewPop").addEventListener("click", (ev) => ev.stopPropagation());
  document.addEventListener("click", () => { $("viewPop").hidden = true; $("viewBtn").setAttribute("aria-expanded", "false"); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") $("viewPop").hidden = true; });
  wirePl();
  wireHere();
  wireTabs3();
  inForm = new Form($("tabInput"), inSend);
  setForm = new Form($("tabSettings"), setSend);
  $("inFolder").addEventListener("change", () => { inForm.els("mode").forEach((e) => { e.checked = e.value === "folder"; }); inForm.moved("mode", false); });
  $("inDev").addEventListener("change", () => { inForm.els("mode").forEach((e) => { e.checked = e.value === "line"; }); inForm.moved("mode", false); });
  $("inNext").onclick = () => send("next", {quiet: true});
  $("inRefresh").onclick = askInputs;
  $("inSwitch").onclick = () => st && send(st.snap.on_air ? "switch" : "onair", {quiet: true, flash: true});
  $("setShowOff").onclick = () => { setForm.els("show_name")[0].value = ""; setForm.moved("show_name", false); };
  $("setLogoName").onclick = () => send("cover logo name", {quiet: true, flash: true});
  for (const e of document.querySelectorAll("#tabSettings [data-id]")) e.addEventListener("click", () => e.value && copy(e.getAttribute("aria-label"), e.value));
  for (const [id, k] of [["vCover", "cover"], ["vWave", "wave"], ["vSpec", "spec"], ["vFx", "fx"]]) {
    $(id).checked = view[k] !== false;
    $(id).onchange = () => { view[k] = $(id).checked; FX.on = view.fx !== false; localStorage.setItem("rlx_view", JSON.stringify(view)); };
  }
  $("bAir").onclick = () => send("onair");
  $("bStop").onclick = () => ask("stop");
  $("bNext").onclick = nextNow;
  $("bAnn").onclick = () => send("announce");
  $("bCopy").onclick = () => st && copy("call ID", st.info.cid);
  $("bRestart").onclick = () => ask("restart");
  $("bMaster").onclick = () => st && send("master " + ((st.s || {}).master_on ? "off" : "on"));
  $("bOff").onclick = () => ask("shutdown");
  $("askGo").onclick = askGo;
  $("askNo").onclick = askHide;
  const lufs = $("lufs");
  for (let v = -18; v <= -8; v++) lufs.append(new Option(String(v), String(v)));
  lufs.value = "-14";
  $("gain").oninput = () => mixMoved("gain_db");
  $("gainLbl").ondblclick = () => { $("gain").value = 0; mixMoved("gain_db"); };
  $("lim").onchange = () => mixMoved("limiter_on");
  $("ceil").onchange = () => mixMoved("limiter_ceiling_db");
  $("norm").onchange = () => mixMoved("norm_on");
  lufs.onchange = () => mixMoved("norm_lufs");
  $("bFolder").onclick = folderGo;
  $("cmdForm").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const line = $("cmd").value.trim();
    if (!line) return;
    if (hist[hist.length - 1] !== line) hist.push(line);
    histI = hist.length;
    $("cmd").value = "";
    send(line);
  });
  $("cmd").addEventListener("keydown", (ev) => {
    if ((ev.key !== "ArrowUp" && ev.key !== "ArrowDown") || !hist.length) return;
    ev.preventDefault();
    histI = Math.max(0, Math.min(hist.length, histI + (ev.key === "ArrowUp" ? -1 : 1)));
    $("cmd").value = histI < hist.length ? hist[histI] : "";
  });
  $("cHelp").onclick = () => send("help");
  $("cStatus").onclick = () => send("status");
  $("cClear").onclick = () => { $("out").textContent = ""; };
  $("lcd").addEventListener("click", lcdClick);
  $("lcd").addEventListener("mousemove", lcdMove);
  buildTabs();
  setInterval(() => {
    tick += 1;
    vu = vu.map((v) => v * 0.85);
    if ($("app").hidden) return;
    try { drawLcd(); } catch (e) { if (tick % 50 === 1) console.error(e); }
    if (tick % 4 === 0) showStatus();
  }, TICK);
}

document.addEventListener("DOMContentLoaded", () => { wire(); boot(); });
