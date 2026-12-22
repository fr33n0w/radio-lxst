// Theme editor: the station window's (ui_common.theme_editor) in the page. Themes go to the station's
// custom_themes.json, so the windows and every web page get them too.
"use strict";

const TH_NAMES = {};    // colour key -> its name in the editor, from the station
let thInfo = {custom: [], bars: ["classic"], fx: ["none"], tag: "radio-lxst-theme"};
const TE = {p: null, orig: "Classic", previewed: false, job: null, anim: null};

function thClone(o) { return JSON.parse(JSON.stringify(o)); }
function thColors(p) { const o = {}; for (const k of COLOR_KEYS) o[k] = p[k]; return o; }
function thIsColor(v) { return typeof v === "string" && /^#[0-9a-fA-F]{6}$/.test(v); }

// ---- colours made up, readable (random_palette, random_ui, random_texts of the station window)
function hsv(h, s, v) {
  h = ((h % 1) + 1) % 1;
  const i = Math.floor(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
  const [r, g, b] = [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][i % 6];
  return "#" + [r, g, b].map((x) => Math.round(x * 255).toString(16).padStart(2, "0")).join("");
}
function lum(c) {
  const v = [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4)));
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}
function contrast(a, b) { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }
function readable(fg, bg, ratio) {
  if (contrast(fg, bg) >= ratio) return fg;
  const end = contrast("#ffffff", bg) >= contrast("#000000", bg) ? "#ffffff" : "#000000";
  for (let i = 1; i <= 20; i++) { const c = mix(fg, end, i / 20); if (contrast(c, bg) >= ratio) return c; }
  return end;
}
function randomPalette(family) {
  const R = Math.random, h = R(), a = R(), acc = (dh, s, v) => hsv(a + dh, s, v);
  const kind = family == null ? R() : {black: 0, dark: 0.5, light: 1}[family];
  if (kind < 0.25) return {BG: "#000000", PANEL: hsv(h, 0.35, 0.07), EDGE: hsv(h, 0.35, 0.24), TEXT: hsv(h, 0.06, 0.95),
    DIM: hsv(h, 0.15, 0.62), LCD_BG: "#000000", LCD: acc(0, 0.80, 1.0), LCD_DIM: acc(0, 0.80, 0.45), RED: hsv(0.98, 0.70, 1.0),
    AMBER: hsv(0.11, 0.62, 1.0), CYAN: acc(0.5, 0.45, 1.0), VIOLET: acc(0.25, 0.40, 1.0), ACTIVE: hsv(h, 0.35, 0.30), VU_OFF: hsv(h, 0.40, 0.10)};
  if (kind < 0.75) return {BG: hsv(h, 0.45, 0.11), PANEL: hsv(h, 0.42, 0.15), EDGE: hsv(h, 0.40, 0.32), TEXT: hsv(h, 0.08, 0.95),
    DIM: hsv(h, 0.22, 0.66), LCD_BG: hsv(h, 0.55, 0.05), LCD: acc(0, 0.70, 1.0), LCD_DIM: acc(0, 0.70, 0.48), RED: hsv(0.98, 0.70, 1.0),
    AMBER: hsv(0.11, 0.62, 1.0), CYAN: acc(0.5, 0.40, 1.0), VIOLET: acc(0.25, 0.38, 1.0), ACTIVE: hsv(h, 0.40, 0.42), VU_OFF: hsv(h, 0.50, 0.09)};
  return {BG: hsv(h, 0.10, 0.87), PANEL: hsv(h, 0.05, 0.96), EDGE: hsv(h, 0.15, 0.74), TEXT: hsv(h, 0.30, 0.13),
    DIM: hsv(h, 0.20, 0.45), LCD_BG: hsv(h, 0.12, 0.85), LCD: acc(0, 0.85, 0.32), LCD_DIM: acc(0, 0.30, 0.58), RED: hsv(0.0, 0.80, 0.76),
    AMBER: hsv(0.09, 1.0, 0.62), CYAN: acc(0.5, 1.0, 0.52), VIOLET: acc(0.25, 0.60, 0.65), ACTIVE: hsv(h, 0.08, 0.83), VU_OFF: hsv(h, 0.15, 0.76)};
}
const UI_KEYS = ["BG", "PANEL", "EDGE", "LCD_BG", "ACTIVE", "VU_OFF"];
const TEXT_ON = {TEXT: [["BG", "PANEL"], 4.5], DIM: [["BG", "PANEL"], 3.0], LCD: [["LCD_BG"], 3.0], LCD_DIM: [["LCD_BG"], 1.35],
  RED: [["LCD_BG", "BG"], 2.0], AMBER: [["LCD_BG", "BG"], 2.0], CYAN: [["LCD_BG", "BG"], 2.0], VIOLET: [["LCD_BG", "BG"], 2.0]};
function fixTexts(p) {
  for (const [k, [bgs, ratio]] of Object.entries(TEXT_ON)) for (const b of bgs) p[k] = readable(p[k], p[b], ratio);
  return p;
}
const family = (c) => (lum(c) > 0.3 ? "light" : "dark");
function randomUi(p) { const q = randomPalette(); const o = {...p}; for (const k of UI_KEYS) o[k] = q[k]; return fixTexts(o); }
function randomTexts(p) {
  const win = randomPalette(family(p.BG)), lc = randomPalette(family(p.LCD_BG)), o = {...p};
  for (const k of Object.keys(TEXT_ON)) o[k] = lc[k];
  o.TEXT = win.TEXT; o.DIM = win.DIM;
  return fixTexts(o);
}

// ---- the dialog
function thOptions(sel, names, value) {
  sel.textContent = "";
  for (const n of names) sel.append(new Option(n, n));
  if (value != null) thSetSel(sel, value);
}
function thSetSel(sel, value) {  // "(random)" and "(imported)" are shown as they are
  if (![...sel.options].some((o) => o.value === value)) sel.append(new Option(value, value));
  sel.value = value;
}
function thStatus(t) { $("thStatus").textContent = t || ""; }

function thBuildColors() {
  const box = $("thCols");
  box.textContent = "";
  for (let r = 0; r < 7; r++) {
    for (const k of [COLOR_KEYS[r], COLOR_KEYS[r + 7]]) {
      const lb = el("label", k === COLOR_KEYS[r + 7] ? "c2" : "", TH_NAMES[k] || k);
      lb.htmlFor = "thc_" + k;
      const pick = el("input");
      pick.type = "color"; pick.id = "thc_" + k; pick.dataset.k = k;
      const hex = el("input");
      hex.type = "text"; hex.id = "thh_" + k; hex.dataset.k = k; hex.maxLength = 7; hex.spellcheck = false;
      hex.setAttribute("aria-label", (TH_NAMES[k] || k) + " hex");
      pick.oninput = () => { TE.p[k] = pick.value.toLowerCase(); hex.value = TE.p[k]; thChanged(); };
      const setHex = () => {
        let v = hex.value.trim();
        if (!v.startsWith("#")) v = "#" + v;
        if (thIsColor(v) && v.toLowerCase() !== TE.p[k]) { TE.p[k] = v.toLowerCase(); pick.value = TE.p[k]; thChanged(); }
        hex.value = TE.p[k];
      };
      hex.onchange = setHex;
      hex.onkeydown = (ev) => { if (ev.key === "Enter") setHex(); };
      box.append(lb, pick, hex);
    }
  }
}
function thShowColors() {
  for (const k of COLOR_KEYS) { $("thc_" + k).value = TE.p[k]; $("thh_" + k).value = TE.p[k]; }
}
function thShowMisc() {
  thSetSel($("thBar"), TE.p.BAR); thSetSel($("thFx"), TE.p.FX);
  $("thSnow").checked = !!TE.p.SNOW; $("thBold").checked = !!TE.p.BOLD;
}
function thChanged() {  // every change shows on the page, a moment after the last one
  clearTimeout(TE.job);
  TE.job = setTimeout(() => { TE.previewed = true; applyTheme(null, TE.p); }, 500);
}
function thNextName() { let n = 1; while (themes["Custom" + n]) n++; return "Custom" + n; }

function thOpen() {
  TE.orig = $("theme").value || "Classic";
  TE.p = thClone(themes[TE.orig] || themes.Classic);
  TE.previewed = false;
  const names = Object.keys(themes);
  for (const id of ["thStart", "thColors", "thFonts"]) thOptions($(id), names, TE.orig);
  thOptions($("thBar"), thInfo.bars); thOptions($("thFx"), thInfo.fx);
  thBuildColors(); thShowColors(); thShowMisc();
  $("thName").value = thInfo.custom.includes(TE.orig) ? TE.orig : thNextName();
  thStatus(""); $("thPasteRow").hidden = true;
  $("thDlg").hidden = false;
  clearInterval(TE.anim);
  TE.anim = setInterval(thDraw, 120);
  thDraw();
}

function thClose(back = true) {
  clearInterval(TE.anim); clearTimeout(TE.job);
  $("thDlg").hidden = true;
  if (back && TE.previewed) applyTheme(TE.orig);
}

function thMisc() {
  Object.assign(TE.p, {BAR: $("thBar").value, FX: $("thFx").value, SNOW: $("thSnow").checked, BOLD: $("thBold").checked});
  thChanged();
}
function thStart() {
  const n = $("thStart").value;
  TE.p = thClone(themes[n]);
  thSetSel($("thColors"), n); thSetSel($("thFonts"), n);
  if (thInfo.custom.includes(n)) $("thName").value = n;
  thShowColors(); thShowMisc(); thChanged();
}
function thColorsFrom() {
  const q = themes[$("thColors").value];
  if (!q) return;
  for (const k of COLOR_KEYS) TE.p[k] = q[k];
  thShowColors(); thChanged();
}
function thFontsFrom() {
  const q = themes[$("thFonts").value];
  if (!q) return;
  Object.assign(TE.p, {UI: [...(q.UI || [])], MONO: [...(q.MONO || [])], BOLD: !!q.BOLD});
  $("thBold").checked = !!q.BOLD; thChanged();
}
function thRandomColors(how) {
  thSetSel($("thColors"), "(random)");
  Object.assign(TE.p, how(TE.p));
  thShowColors(); thChanged();
}
function thRandomize() {
  const names = Object.keys(themes), pick = (a) => a[Math.floor(Math.random() * a.length)];
  if (Math.random() < 0.5) { thSetSel($("thColors"), pick(names)); thColorsFrom(); }
  else { thSetSel($("thColors"), "(random)"); Object.assign(TE.p, randomPalette()); thShowColors(); }
  thSetSel($("thFonts"), pick(names)); thFontsFrom();
  thSetSel($("thBar"), pick(thInfo.bars)); thSetSel($("thFx"), pick(thInfo.fx));
  $("thSnow").checked = Math.random() < 0.15;
  thMisc();
}

function thFillMenu(d, use) {  // the station's answer: the theme list again, `use` picked
  themes = d.themes || themes;
  Object.assign(thInfo, {custom: d.custom || [], bars: d.bars || thInfo.bars, fx: d.fx || thInfo.fx, tag: d.tag || thInfo.tag});
  const sel = $("theme");
  sel.textContent = "";
  for (const n of Object.keys(themes)) sel.append(new Option(n, n));
  sel.value = themes[use] ? use : "Classic";
  localStorage.setItem("rlx_theme", sel.value);
  applyTheme(sel.value);
}

async function thPost(path, body) {
  try {
    const r = await api(path, body);
    if (r.status === 200) return r.d;
    thStatus(r.d.err || `The station answered ${r.status}`);
  } catch (e) { thStatus(e.message === "login" ? "Log in again" : "The station does not answer"); }
  return null;
}

async function thSave() {
  const name = $("thName").value.trim().slice(0, 24);
  if (!name) return thStatus("Give the theme a name");
  if (themes[name] && !thInfo.custom.includes(name)) return thStatus(`${name} is a built-in theme: choose another name`);
  for (const k of COLOR_KEYS) { const h = $("thh_" + k); if (h.value !== TE.p[k]) h.onchange(); }
  Object.assign(TE.p, {BAR: $("thBar").value, FX: $("thFx").value, SNOW: $("thSnow").checked, BOLD: $("thBold").checked});
  const d = await thPost("/api/theme_save", {name, parts: TE.p});
  if (!d) return;
  thClose(false);
  thFillMenu(d, d.names[0]);
  doFlash(`Theme ${d.names[0]} saved on the station and in use here`);
}

async function thDelete() {
  const name = $("thName").value.trim();
  if (!thInfo.custom.includes(name)) return thStatus(`${name || "That"} is not a custom theme`);
  const d = await thPost("/api/theme_delete", {name});
  if (!d) return;
  thClose(false);
  thFillMenu(d, name === TE.orig ? "Classic" : TE.orig);
  doFlash(`Theme ${name} deleted`);
}

function thText() {
  const name = $("thName").value.trim().slice(0, 24) || "Custom";
  Object.assign(TE.p, {BAR: $("thBar").value, FX: $("thFx").value, SNOW: $("thSnow").checked, BOLD: $("thBold").checked});
  return [name, JSON.stringify({[thInfo.tag]: 1, name, theme: TE.p}, null, 1)];
}

function thExport() {
  const [name, text] = thText();
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([text], {type: "application/json"}));
  a.download = name.replace(/[^\w\- ]/g, "_") + ".json";
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  thStatus(`Exported: ${a.download} in the browser's downloads`);
}

function thCopy() {
  const [name, text] = thText();
  copy("theme", text);
  thStatus(`${name} copied: paste it in a GitHub Discussion or in Paste of another radio-lxst`);
}

async function thRead(text, from) {
  const d = await thPost("/api/theme_read", {text});
  if (!d) return;
  const items = d.items, notes = items.flatMap((i) => i[2]).join("; ");
  if (items.length === 1) {
    let [name, parts] = items[0];
    if (themes[name] && !thInfo.custom.includes(name)) name = name.slice(0, 21) + " 2";
    TE.p = parts;
    for (const id of ["thStart", "thColors", "thFonts"]) thSetSel($(id), "(imported)");
    thShowColors(); thShowMisc();
    $("thName").value = name;
    const extra = thInfo.custom.includes(name) ? ` (${name} exists: Save replaces it)` : "";
    thStatus(`Loaded ${name}: Save and use to keep it${extra}` + (notes ? `. ${notes}` : ""));
    thChanged();
    return;
  }
  const s = await thPost("/api/theme_save", {items: items.map((i) => [i[0], i[1]])});
  if (!s) return;
  const keep = TE.orig;
  thFillMenu(s, $("theme").value);
  TE.orig = keep;
  const names = Object.keys(themes);
  for (const id of ["thStart", "thColors", "thFonts"]) thOptions($(id), names, "(imported)");
  TE.p = thClone(themes[s.names[0]]);
  $("thName").value = s.names[0];
  thShowColors(); thShowMisc();
  thStatus(`${items.length} themes imported from ${from}, in the Theme menu now` + (notes ? `. ${notes}` : ""));
  thChanged();
}

function thImport() { $("thFile").value = ""; $("thFile").click(); }
async function thFilePicked() {
  const f = $("thFile").files[0];
  if (!f) return;
  if (f.size > 500000) return thStatus("Not imported: file too big for a theme");
  thRead(await f.text(), f.name);
}
async function thPaste() {
  try {
    const t = await navigator.clipboard.readText();
    if (t) return thRead(t, "the clipboard");
  } catch (e) { /* plain http from another computer: no clipboard to read */ }
  $("thPasteRow").hidden = false;
  $("thPasteText").value = "";
  $("thPasteText").focus();
}

// ---- the preview: a panel and a small display, as in the station window
function thDraw() {
  if ($("thDlg").hidden) { clearInterval(TE.anim); return; }
  const keep = C;
  C = thColors(TE.p);
  try { thPanel(); thLcd(); } finally { C = keep; }
}
function thPanel() {
  const c = $("thPanel").getContext("2d"), W = 170, H = 150;
  const ui = `${TE.p.BOLD ? "bold " : ""}12px ${famList([...(TE.p.UI || []), ...UI_FAMILIES])}, sans-serif`;
  fRect(c, 0, 0, W, H, C.BG);
  fRect(c, 8, 8, W - 8, H - 8, C.PANEL); oRect(c, 8, 8, W - 9, H - 9, C.EDGE);
  fxText(c, 18, 24, "Text", C.TEXT, ui);
  fxText(c, 18, 42, "Dim text", C.DIM, ui);
  for (const [x, col, t] of [[18, C.EDGE, "Button"], [88, C.ACTIVE, "Hover"]]) {
    fRect(c, x, 56, x + 62, 78, col); oRect(c, x, 56, x + 61, 77, C.EDGE);
    fxText(c, x + 31, 67, t, C.TEXT, ui, "c");
  }
  [[C.RED, "Red"], [C.AMBER, "Amber"], [C.CYAN, "Cyan"], [C.VIOLET, "Violet"]].forEach(([col, t], i) =>
    fxText(c, 18 + (i % 2) * 66, 98 + Math.floor(i / 2) * 18, t, col, ui));
}
function thLcd() {
  const c = $("thLcd").getContext("2d"), W = 330, H = 150;
  fRect(c, 0, 0, W, H, C.LCD_BG);
  drawEffect(c, W, H, true, [W - 180, W - 108], {fx: TE.p.FX, snow: TE.p.SNOW});
  fxText(c, 12, 26, "radio-lxst", C.LCD, F_BIG);
  fxText(c, 12, 56, "Artist - Track title", C.LCD, F_SMALL);
  fxText(c, 12, 74, "next: something else", C.LCD_DIM, F_SMALL);
  const t = performance.now() / 1000;
  for (let ch = 0; ch < 2; ch++) {
    const lvl = 10 + Math.floor(8 * (1 + Math.sin(t * 3 + ch)));
    for (let s = 0; s < 26; s++) {
      const x = W - 60 + s * 2;
      fRect(c, x, 14 + ch * 14, x + 1, 24 + ch * 14, s < lvl ? (s >= 23 ? C.RED : s >= 18 ? C.AMBER : C.LCD) : C.VU_OFF);
    }
  }
  pline(c, [0, 92.5, W, 92.5], C.LCD_DIM);
  const frac = (t % 20) / 20;
  drawBar(c, 12, W - 12, 112, frac, C.LCD, C.LCD_DIM, true, TE.p.BAR);
  fxText(c, 12, 112 + BAR_HALF + TIMES_DY, mss(frac * 200), C.LCD, F_SMALL);
  fxText(c, W - 12, 112 + BAR_HALF + TIMES_DY, "-" + mss(200 - frac * 200) + " / 3:20", C.LCD, F_SMALL, "e");
}

function wireThemeEditor() {
  $("thEdit").onclick = thOpen;
  $("thStart").onchange = thStart;
  $("thColors").onchange = thColorsFrom;
  $("thFonts").onchange = thFontsFrom;
  for (const id of ["thBar", "thFx", "thSnow", "thBold"]) $(id).onchange = thMisc;
  $("thRndUi").onclick = () => thRandomColors(randomUi);
  $("thRndTx").onclick = () => thRandomColors(randomTexts);
  $("thRnd").onclick = thRandomize;
  $("thSave").onclick = thSave;
  $("thDel").onclick = thDelete;
  $("thClose").onclick = () => thClose();
  $("thImport").onclick = thImport;
  $("thFile").onchange = thFilePicked;
  $("thExport").onclick = thExport;
  $("thCopy").onclick = thCopy;
  $("thPaste").onclick = thPaste;
  $("thPasteOk").onclick = () => { $("thPasteRow").hidden = true; thRead($("thPasteText").value, "the text"); };
  $("thDlg").addEventListener("keydown", (ev) => { if (ev.key === "Escape") thClose(); });
}
