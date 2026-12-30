const SAMPLE = null;
const PYODIDE_DEFAULT = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/";
// ============================================================================
// IIM Kozhikode MLM Engine — browser interface
// Developed by Prof. Sreejesh S.
// ============================================================================
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
// mini markdown: **bold**, *italic*, _{sub}, ^{sup}
function md(s) {
  let t = esc(s);
  t = t.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  t = t.replace(/(^|[^*\w])\*([^*\n]+?)\*(?!\w)/g, "$1<em>$2</em>");
  t = t.replace(/_\{([^}]*)\}/g, "<sub>$1</sub>").replace(/\^\{([^}]*)\}/g, "<sup>$1</sup>");
  return t;
}
function toast(text, kind = "err", ms = 7000) {
  const a = h("div", { class: "alert " + kind }, text);
  $("#toast").append(a);
  setTimeout(() => a.remove(), ms);
}

// ---------------------------------------------------------------------------- worker
const params = new URLSearchParams(location.search);
// Runtime location: ?pyodide=<url> override > a "pyodide/" folder next to this page (self-hosted) > public CDN
let PYODIDE_BASE = params.get("pyodide") || PYODIDE_DEFAULT;
const worker = new Worker(URL.createObjectURL(new Blob([$("#workerSrc").textContent], { type: "text/javascript" })));
let msgId = 0; const pending = new Map(); let progressHandler = null;
const ENGINE = { ready: false, failed: false };
worker.onmessage = (ev) => {
  const m = ev.data;
  if (m.type === "status") { setEngine("loading", m.text); return; }
  if (m.type === "ready") { ENGINE.ready = true; setEngine("ready", "Engine ready · runs on this computer"); render(); return; }
  if (m.type === "fatal") { ENGINE.failed = true; setEngine("error", "Engine failed to load"); ENGINE.error = m.text; render(); return; }
  if (m.type === "progress") { progressHandler && progressHandler(m.f, m.msg); return; }
  if (m.type === "log") { console.log(m.text); return; }
  const p = pending.get(m.id); if (!p) return; pending.delete(m.id);
  m.ok ? p.resolve(m.result) : p.reject(Object.assign(new Error(m.error), { detail: m.detail }));
};
worker.onerror = (e) => { ENGINE.failed = true; ENGINE.error = e.message; setEngine("error", "Engine failed to load"); render(); };
function call(fn, ...args) { return send({ fn, args }); }
function send(obj, transfer) { const id = ++msgId; return new Promise((resolve, reject) => { pending.set(id, { resolve, reject }); worker.postMessage({ ...obj, id }, transfer || []); }); }
(async () => {
  // self-hosted runtime: only probed when the page declares it (<meta name="mlm-runtime" content="self-hosted">), so a CDN deployment makes no failing requests
  if (!params.get("pyodide") && /^https?:$/.test(location.protocol) && document.querySelector('meta[name="mlm-runtime"][content="self-hosted"]')) {
    try {
      const local = new URL("pyodide/", location.href).href;
      const r = await fetch(local + "pyodide-lock.json", { method: "GET", cache: "no-store" });
      // some hosts (e.g. Cloudflare Pages without a 404 page) answer a missing file with index.html and status 200:
      // accept the self-hosted runtime only if the lock file is real JSON
      if (r.ok && /json/i.test(r.headers.get("content-type") || "")) { const j = await r.json().catch(() => null); if (j && j.packages) PYODIDE_BASE = local; }
    } catch (e) { /* no self-hosted runtime: use the CDN */ }
  }
  // public CDN: if the main jsDelivr address is blocked (some campus networks), try jsDelivr's official mirrors
  if (!params.get("pyodide") && PYODIDE_BASE === PYODIDE_DEFAULT) {
    for (const host of ["cdn.jsdelivr.net", "fastly.jsdelivr.net", "gcore.jsdelivr.net"]) {
      const cand = PYODIDE_DEFAULT.replace("cdn.jsdelivr.net", host);
      try {
        const r = await fetch(cand + "pyodide-lock.json", { cache: "force-cache" });
        const j = r.ok ? await r.json().catch(() => null) : null;
        if (j && j.packages) { PYODIDE_BASE = cand; break; }
      } catch (e) { /* try the next mirror */ }
    }
  }
  worker.postMessage({ type: "init", base: PYODIDE_BASE, files: ENGINE_FILES, wheels: WHEELS });
})();
function setEngine(kind, text) {
  const p = $("#enginePill"); p.className = "pill " + (kind === "ready" ? "ready" : kind === "error" ? "error" : "");
  $("#engineText").textContent = text;
}

// ---------------------------------------------------------------------------- state
const S = { page: "home", st: null, spec: null, groupInfo: null, results: null, resTab: "overview", prepTab: "scale", outputs: null, busy: false, sheets: null, upName: null, upBytes: null };
const PAGES = [
  { id: "home", n: "★", t: "Home & guide" },
  { id: "data", n: "1", t: "Data" },
  { id: "prep", n: "2", t: "Prepare variables" },
  { id: "model", n: "3", t: "Define the model" },
  { id: "results", n: "4", t: "Results" },
  { id: "report", n: "5", t: "Report" },
];
function go(p) { S.page = p; render(); window.scrollTo(0, 0); }
async function refresh(stJson) { S.st = JSON.parse(stJson); if (S.st.spec && !S.spec) S.spec = S.st.spec; }
function busy(on) { S.busy = on; document.body.style.cursor = on ? "progress" : ""; }
async function guard(fn) { try { busy(true); await fn(); } catch (e) { toast(e.message || String(e)); console.error(e.detail || e); } finally { busy(false); render(); } }

// ---------------------------------------------------------------------------- shell
function renderNav() {
  const nav = $("#nav"); nav.innerHTML = "";
  const has = S.st && S.st.has_data;
  const done = { data: has, prep: has && Object.keys(S.st.scales || {}).length > 0, model: !!S.results, results: !!S.results, report: !!S.outputs };
  for (const p of PAGES) {
    const dis = (p.id === "prep" || p.id === "model") ? !has : (p.id === "results" || p.id === "report") ? !S.results : false;
    nav.append(h("li", {}, h("button", { class: (S.page === p.id ? "active " : "") + (done[p.id] ? "done" : ""), disabled: dis, onclick: () => go(p.id) },
      h("span", { class: "num" }, done[p.id] && S.page !== p.id ? "✓" : p.n), p.t)));
  }
  const rs = $("#railStatus"); rs.innerHTML = "";
  if (has) {
    rs.append(h("div", {}, h("b", {}, "Data: "), S.st.name), h("div", {}, `${S.st.profile.n.toLocaleString()} rows × ${S.st.profile.k} columns`));
    if (S.st.l2name) rs.append(h("div", {}, h("b", {}, "Level-2 file: "), S.st.l2name));
  } else rs.append(h("div", { class: "muted" }, "No data loaded yet."));
  if (S.results) rs.append(h("div", {}, h("b", {}, "Analysis: "), `N = ${S.results.N.toLocaleString()}, J = ${S.results.J}; models ${S.results.models.join(", ")}`));
}
function head(kicker, title, sub, right) {
  return h("div", { class: "page-head" }, h("div", { style: "flex:1;min-width:260px" }, h("div", { class: "kicker" }, kicker), h("h2", {}, title), sub ? h("p", {}, sub) : null), right || null);
}
function engineGate() {
  if (ENGINE.failed) return h("div", { class: "alert err" }, h("b", {}, "The statistics engine could not be loaded. "),
    "It is downloaded from the internet the first time the app is opened (cdn.jsdelivr.net). Check the internet connection, then reload the page. ", h("br"), h("small", {}, ENGINE.error || ""));
  if (!ENGINE.ready) return h("div", { class: "alert info" }, h("span", { class: "spinner", style: "border-color:rgba(29,79,134,.25);border-top-color:#1d4f86;vertical-align:-3px;margin-right:8px" }),
    "The statistics engine is starting (Python, statsmodels, SciPy). On the first visit this takes about 20–60 seconds; later visits are faster. You can read the guide meanwhile.");
  return null;
}
function render() {
  renderNav();
  const page = $("#page"); page.innerHTML = "";
  const f = { home: pHome, data: pData, prep: pPrep, model: pModel, results: pResults, report: pReport }[S.page];
  page.append(f());
  page.append(h("div", { class: "footer" }, "IIM Kozhikode MLM Engine v", ENGINE_VERSION, " · Developed by Prof. Sreejesh S. · Estimation: Python statsmodels (MixedLM) running in the browser via Pyodide. Your data never leave this computer."));
  if (window.katex) document.querySelectorAll("[data-tex]").forEach(el => { try { katex.render(el.dataset.tex, el, { displayMode: true, throwOnError: false }); } catch (e) { el.textContent = el.dataset.tex; } });
}
const ENGINE_VERSION = "1.3.0";

// ---------------------------------------------------------------------------- HOME
function pHome() {
  const wrap = h("div");
  const art = `<svg class="art" width="360" height="360" viewBox="0 0 40 40"><circle cx="20" cy="20" r="18" fill="none" stroke="#fff" stroke-width=".6"/><circle cx="13.5" cy="22" r="7.5" fill="none" stroke="#fff" stroke-width=".6"/><circle cx="26.5" cy="22" r="7.5" fill="none" stroke="#fff" stroke-width=".6"/></svg>`;
  const hero = h("div", { class: "hero", html: art });
  hero.append(h("div", { class: "kicker", style: "color:#e7c26f" }, "Two-level hierarchical linear models"),
    h("h1", {}, "From nested data to a publication-ready report"),
    h("p", {}, "Upload individual-level data with a group identifier, specify any number of Level-1 and Level-2 predictors, random slopes and cross-level interactions, and receive every model, test, figure and an APA 7 Word report, with each coefficient explained in plain language."),
    h("div", { class: "row" },
      h("button", { class: "btn gold big", onclick: () => go("data") }, "Start with your data →"),
      h("span", { style: "color:#c9d4e2;font-size:.9rem;align-self:center" }, "CSV or Excel · categorical variables at either level · centring, aggregation and interaction terms are created automatically")));
  wrap.append(hero);
  const g = engineGate(); if (g) wrap.append(g);
  const steps = [
    ["Define", "Variables and levels", "Outcome, Level-1 and Level-2 predictors, centering, aggregation, random slopes, cross-level interactions."],
    ["Step 1", "Null model", "τ₀₀, σ², ICC with REML cluster-bootstrap CI, boundary-corrected LR test, design effect, empirical-Bayes means."],
    ["Step 2", "Level-1 predictors", "Within-group (fixed) slopes; σ² explained; deviance test."],
    ["Step 3", "Aggregation → Level-2", "r_wg(J), AD, ICC(1), ICC(2) and a decision; group-level and contextual effects; residual ICC; τ₀₀ explained."],
    ["Step 4", "Random slopes", "τ₁₁, slope–intercept correlation, plausible-value range, mixture χ² test."],
    ["Step 5", "Cross-level interactions", "γ₁₁, slope variance explained, simple slopes, Johnson–Neyman region."],
    ["Compare", "Model comparison", "Deviance, AIC, BIC, LR tests, marginal and conditional R², all models side by side."],
    ["Check", "Assumptions", "Residual and random-effect normality, outliers, heteroscedasticity, linearity, VIF, leave-one-group-out influence."],
  ];
  wrap.append(h("div", { class: "card" }, h("h3", {}, "The model-building sequence"), h("p", { class: "sub" }, "Each step shows the Level-1 and Level-2 equations, the estimated equation, coefficient tables, a plain-language interpretation of every coefficient and a decision."),
    h("div", { class: "steps" }, steps.map(([k, t, d]) => h("div", { class: "step" }, h("div", { class: "k" }, k), h("div", { class: "h" }, t), h("div", { class: "d" }, d))))));
  wrap.append(h("div", { class: "grid g2" },
    h("div", { class: "card" }, h("h3", {}, "Your data"), h("ul", { class: "clean" },
      h("li", {}, "One row per Level-1 unit (employee, student, patient…), CSV or Excel."),
      h("li", {}, "A column identifying the group (team, school, firm…)."),
      h("li", {}, "A continuous outcome; predictors may be continuous or categorical."),
      h("li", {}, "Optional second file with one row per group (group-level variables)."),
      h("li", {}, "Survey items can be combined into scale scores on page 2."))),
    h("div", { class: "card" }, h("h3", {}, "Methodological safeguards"), h("ul", { class: "clean" },
      h("li", {}, "One analysis sample for every model, so comparisons are valid."),
      h("li", {}, "REML estimates; ML for fixed-effect deviance tests; several optimisers, best converged solution kept."),
      h("li", {}, "Boundary-corrected tests for variance components (Stram & Lee, 1994)."),
      h("li", {}, "Aggregation justified before group-level variables are interpreted."),
      h("li", {}, "Report references limited to verified sources actually cited.")))));
  return wrap;
}

// ---------------------------------------------------------------------------- DATA
function dropzone(text, accept, onFile) {
  const inp = h("input", { type: "file", accept, style: "display:none", onchange: (e) => e.target.files[0] && onFile(e.target.files[0]) });
  const z = h("div", { class: "drop", onclick: () => inp.click() }, h("div", { class: "big" }, text), h("small", {}, "Click to choose a file, or drag it here · CSV, TSV, TXT or Excel (.xlsx)"), inp);
  z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("over"); });
  z.addEventListener("dragleave", () => z.classList.remove("over"));
  z.addEventListener("drop", (e) => { e.preventDefault(); z.classList.remove("over"); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); });
  return z;
}
async function loadFile(file, level, sheet, key) {
  const bytes = await file.arrayBuffer();
  const res = JSON.parse(await send({ fn: "load", name: file.name, bytes, sheet, level, key }, []));
  return res;
}
function pData() {
  const w = h("div");
  w.append(head("Step A", "Load your data", "Everything is processed locally in this browser tab; nothing is uploaded to a server."));
  const g = engineGate(); if (g) w.append(g);
  const dis = !ENGINE.ready;
  const c1 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "1"), "Level-1 file (required)"),
    h("p", { class: "sub" }, "One row per individual, including a group ID column. Missing values may be blank cells or NA."));
  if (!dis) c1.append(dropzone("Upload the Level-1 data file", ".csv,.tsv,.txt,.xlsx,.xlsm", (f) => guard(async () => {
    S.upFile = f;
    const r = await loadFile(f, 1, null, null);
    S.sheets = r.sheets; S.st = r.state; S.results = null; S.outputs = null; S.groupInfo = null; S.spec = null;
    toast(`Loaded ${f.name}: ${S.st.profile.n.toLocaleString()} rows, ${S.st.profile.k} columns.`, "ok", 4000);
  })));
  if (S.sheets && S.sheets.length > 1 && S.upFile) {
    const sel = h("select", {}, S.sheets.map(s => h("option", { value: s, selected: S.st.name.endsWith(`[${s}]`) || null }, s)));
    c1.append(h("div", { class: "row", style: "margin-top:12px" }, h("label", { class: "f", style: "max-width:300px" }, "Excel sheet", sel),
      h("button", { class: "btn", style: "align-self:flex-end", onclick: () => guard(async () => { const r = await loadFile(S.upFile, 1, sel.value); S.st = r.state; S.sheets = r.sheets; S.results = null; S.spec = null; S.groupInfo = null; }) }, "Use this sheet")));
  }
  c1.append(h("div", { class: "muted", style: "margin-top:12px;font-size:.88rem" }, "Text columns (e.g. Lecture / Discussion) and numeric codes (e.g. 0 / 1) are both accepted for categorical variables. Group-level variables may sit in this file, constant within each group, or in a separate Level-2 file below."));
  w.append(c1);
  const has = S.st && S.st.has_data;
  const c2 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "2"), "Level-2 file (optional)"),
    h("p", { class: "sub" }, "One row per group with group-level variables (e.g., team size, sector). It is merged on the group ID."));
  if (has && !dis) {
    if (!S.st.l2name) c2.append(dropzone("Upload a group-level file", ".csv,.tsv,.txt,.xlsx,.xlsm", (f) => guard(async () => { const r = await loadFile(f, 2, null, null); S.st = r.state; S.upFile2 = f; S.sheets2 = r.sheets; S.groupInfo = null; S.results = null; })));
    else {
      const keySel = h("select", { onchange: (e) => guard(async () => { await refresh(await call("set_l2_key", e.target.value)); S.groupInfo = null; }) },
        S.st.l2profile.columns.map(c => h("option", { value: c.name, selected: c.name === S.st.l2key || null }, c.name)));
      c2.append(h("div", { class: "grid g3" }, h("div", { class: "kv" }, h("b", {}, "File"), h("span", {}, S.st.l2name), h("b", {}, "Groups"), h("span", {}, S.st.l2profile.n.toLocaleString()), h("b", {}, "Columns"), h("span", {}, S.st.l2profile.k)),
        h("label", { class: "f" }, "Group ID column in this file", keySel),
        h("div", { style: "align-self:end" }, h("button", { class: "btn", onclick: () => guard(async () => { await refresh(await call("remove_l2")); S.groupInfo = null; S.upFile2 = null; S.sheets2 = null; S.results = null; }) }, "Remove this file"))));
      if (S.sheets2 && S.sheets2.length > 1 && S.upFile2) {
        const sel2 = h("select", {}, S.sheets2.map(s => h("option", { value: s, selected: S.st.l2name.endsWith(`[${s}]`) || null }, s)));
        c2.append(h("div", { class: "row", style: "margin-top:12px" }, h("label", { class: "f", style: "max-width:300px" }, "Excel sheet with the group-level data", sel2),
          h("button", { class: "btn", style: "align-self:flex-end", onclick: () => guard(async () => { const r = await loadFile(S.upFile2, 2, sel2.value, null); S.st = r.state; S.sheets2 = r.sheets; S.groupInfo = null; S.results = null; }) }, "Use this sheet")));
      }
      c2.append(tableEl({ columns: S.st.l2profile.preview.columns, rows: S.st.l2profile.preview.rows.slice(0, 8) }, { max: 260 }));
    }
  } else c2.append(h("div", { class: "muted" }, "Load the Level-1 file first."));
  w.append(c2);
  if (has) {
    const P = S.st.profile;
    const c3 = h("div", { class: "card" }, h("h3", {}, "Preview"));
    c3.append(h("div", { class: "metrics" }, metric("Rows", P.n.toLocaleString()), metric("Columns", P.k), metric("Numeric columns", P.columns.filter(c => c.numeric).length), metric("Cells missing", P.missing_pct.toFixed(1) + "%")));
    c3.append(tableEl(P.preview, { max: 300 }));
    c3.append(h("div", { class: "tbl-title" }, "Variable profile"));
    c3.append(tableEl({ columns: ["Column", "Type", "Distinct values", "Missing", "Min", "Mean", "Max"], rows: P.columns.map(c => [c.name, c.numeric ? "numeric" : "text / categorical", c.distinct, c.missing, c.min ?? "", c.mean ?? "", c.max ?? ""]) }, { max: 360, digits: 2 }));
    c3.append(h("div", { class: "row", style: "margin-top:14px;justify-content:flex-end" }, h("button", { class: "btn", onclick: () => go("prep") }, "Prepare variables"), h("button", { class: "btn primary", onclick: () => go("model") }, "Define the model →")));
    w.append(c3);
  }
  return w;
}
function metric(l, v, help) { return h("div", { class: "metric" }, h("div", { class: "l" }, l), h("div", { class: "v" }, v), help ? h("div", { class: "h" }, help) : null); }
function fmtCell(v, digits) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "number") { if (Number.isInteger(v) && Math.abs(v) < 1e15) return v.toLocaleString("en-US").replace(/-/g, "−"); return (digits != null ? v.toFixed(digits) : (Math.abs(v) >= 1000 ? v.toFixed(1) : Math.abs(v) >= 1 ? v.toFixed(3) : v.toPrecision(3))).replace(/-/g, "−"); }
  return String(v);
}
function tableEl(t, opt = {}) {
  const tb = h("table", { class: "t" });
  tb.append(h("thead", {}, h("tr", {}, t.columns.map(c => h("th", {}, c)))));
  const body = h("tbody");
  const sects = new Set(t.sections || []);
  t.rows.forEach((r, ri) => {
    const isSect = sects.has(ri) || (r.length > 1 && r.slice(1).every(x => x === "" || x === null) && /^(Random part)$/.test(String(r[0])));
    const tr = h("tr", { class: isSect ? "sect" : null });
    r.forEach((v, i) => { const s = fmtCell(v, opt.digits); const numeric = typeof v === "number" || /^[−\-–]?[\d,.]+%?$|^[<>]\s?\.\d+$|^\[.*\]$|^[−\-]?\d[\d,.]*\**(\s\([\d.,−\-]+\))?$/.test(s); tr.append(h("td", { class: (i === 0 ? "first " : "") + (i > 0 && numeric ? "num" : "") }, s)); });
    body.append(tr);
  });
  tb.append(body);
  return h("div", { class: "tablewrap", style: opt.max ? `max-height:${opt.max}px` : null }, tb);
}

// ---------------------------------------------------------------------------- PREPARE
function pPrep() {
  const w = h("div"); w.append(head("Step B", "Prepare variables", "Build scale scores from survey items, create transformed variables and inspect missing data."));
  if (!S.st || !S.st.has_data) { w.append(h("div", { class: "alert warn" }, "Load data first.")); return w; }
  const tabs = [["scale", "Build scale scores"], ["transform", "Transform a variable"], ["missing", "Missing data"]];
  w.append(h("div", { class: "tabs" }, tabs.map(([id, t]) => h("button", { class: S.prepTab === id ? "active" : "", onclick: () => { S.prepTab = id; render(); } }, t))));
  const P = S.st.profile, nums = P.columns.filter(c => c.numeric).map(c => c.name);
  if (S.prepTab === "scale") {
    const c = h("div", { class: "card" }, h("h3", {}, "New scale score"), h("p", { class: "sub" }, "Negatively worded items are reverse-scored as (lowest + highest − x). A score is computed only for respondents who answered at least the minimum number of items. Cronbach’s α, item–total correlations and α-if-item-deleted are reported."));
    const st = S.scaleDraft || (S.scaleDraft = { name: "", items: [], reverse: [], lo: null, hi: null, min: null, method: "mean" });
    const name = h("input", { type: "text", value: st.name, placeholder: "e.g. motivation", oninput: e => st.name = e.target.value });
    c.append(h("div", { class: "grid g3" }, h("label", { class: "f" }, "Name of the new scale", name)));
    c.append(h("div", { class: "tbl-title" }, "Items"));
    c.append(picker(nums, st.items, (v) => { st.items = v; st.reverse = st.reverse.filter(x => v.includes(x)); const cols = P.columns.filter(c => v.includes(c.name)); if (cols.length) { st.lo = Math.min(...cols.map(c => c.min)); st.hi = Math.max(...cols.map(c => c.max)); st.min = Math.max(1, Math.ceil(0.8 * v.length)); } render(); }, { search: true }));
    if (st.items.length) {
      c.append(h("div", { class: "tbl-title" }, "Reverse-scored items (click to mark)"));
      c.append(picker(st.items, st.reverse, (v) => { st.reverse = v; render(); }));
      const lo = h("input", { type: "number", value: st.lo, step: "any", oninput: e => st.lo = +e.target.value });
      const hi = h("input", { type: "number", value: st.hi, step: "any", oninput: e => st.hi = +e.target.value });
      const mn = h("input", { type: "number", value: st.min, min: 1, max: st.items.length, oninput: e => st.min = +e.target.value });
      const me = h("select", { onchange: e => st.method = e.target.value }, h("option", { value: "mean", selected: st.method === "mean" || null }, "Mean of items"), h("option", { value: "sum", selected: st.method === "sum" || null }, "Sum of items"));
      c.append(h("div", { class: "grid g4", style: "margin-top:12px" }, h("label", { class: "f" }, "Lowest response option", lo), h("label", { class: "f" }, "Highest response option", hi), h("label", { class: "f" }, "Minimum items answered", mn), h("label", { class: "f" }, "Score", me)));
    }
    c.append(h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "btn primary", disabled: !(st.items.length >= 2) || S.busy, onclick: () => guard(async () => {
      await refresh(await call("make_scale", st.name, st.items, st.reverse, st.lo, st.hi, st.min, st.method)); S.results = null; toast(`Scale “${st.name}” created.`, "ok", 3500); S.scaleDraft = null;
    }) }, "Create scale")));
    w.append(c);
    for (const [nm, sc] of Object.entries(S.st.scales || {})) {
      const a = sc.alpha;
      const card = h("div", { class: "card" }, h("h3", {}, nm, h("span", { class: "tag" }, `α = ${a == null ? "—" : a.toFixed(3)}`), h("span", { class: "tag" }, `${sc.items.length} items`), h("span", { class: "tag" }, `scored for ${sc.n_scored.toLocaleString()} rows`)));
      card.append(tableEl({ columns: ["Item", "Reversed", "Item–total r", "α if deleted"], rows: sc.items.map(i => [i, sc.reverse.includes(i) ? "yes" : "", sc.item_total[i], sc.alpha_if_deleted[i] ?? ""]) }, { digits: 3 }));
      const bad = sc.items.filter(i => sc.item_total[i] < .30);
      if (bad.length) card.append(h("div", { class: "alert warn" }, `Item–total correlation below .30: ${bad.join(", ")}. A negative value usually means the item should be reverse-scored.`));
      if (a != null && a < .70) card.append(h("div", { class: "alert warn" }, "α is below .70; check the items before using this scale."));
      card.append(h("div", { class: "row", style: "justify-content:space-between;margin-top:8px" }, h("span", { class: "muted" }, `Range ${sc.min}–${sc.max}; at least ${sc.min_items} items; ${sc.method} score; missing scores: ${sc.n_missing.toLocaleString()}.`),
        h("button", { class: "btn sm", onclick: () => guard(async () => { await refresh(await call("remove_scale", nm)); S.results = null; }) }, "Remove")));
      w.append(card);
    }
  } else if (S.prepTab === "transform") {
    const t = S.trDraft || (S.trDraft = { src: nums[0], how: "divide", k: 10, name: "" });
    const src = h("select", { onchange: e => { t.src = e.target.value; render(); } }, nums.map(n => h("option", { value: n, selected: n === t.src || null }, n)));
    const how = h("select", { onchange: e => { t.how = e.target.value; render(); } }, [["divide", "Divide by a constant (rescale)"], ["log", "Natural log (x > 0)"], ["z", "Standardise (z-score)"], ["winsor", "Winsorise at ±3 SD"]].map(([v, l]) => h("option", { value: v, selected: v === t.how || null }, l)));
    const k = h("input", { type: "number", value: t.k, step: "any", oninput: e => t.k = +e.target.value, disabled: t.how !== "divide" });
    const nm = h("input", { type: "text", value: t.name || `${t.src}_${{ divide: "r", log: "log", z: "z", winsor: "w" }[t.how]}`, oninput: e => t.name = e.target.value });
    w.append(h("div", { class: "card" }, h("h3", {}, "Create a transformed copy"), h("p", { class: "sub" }, "The original variable is kept. Rescaling (e.g., hours ÷ 10) makes coefficients easier to read; z-scores standardise across the whole sample."),
      h("div", { class: "grid g4" }, h("label", { class: "f" }, "Variable", src), h("label", { class: "f" }, "Transformation", how), h("label", { class: "f" }, "Constant", k), h("label", { class: "f" }, "New name", nm)),
      h("div", { class: "row", style: "margin-top:14px" }, h("button", { class: "btn primary", onclick: () => guard(async () => { await refresh(await call("transform", t.src, t.how, t.k, nm.value)); S.results = null; toast(`Created ${nm.value}.`, "ok", 3000); S.trDraft = null; }) }, "Create variable"))));
  } else {
    const miss = P.columns.filter(c => c.missing > 0).sort((a, b) => b.missing - a.missing);
    const c = h("div", { class: "card" }, h("h3", {}, "Missing values"));
    if (!miss.length) c.append(h("div", { class: "alert ok" }, "No missing values in the file."));
    else c.append(tableEl({ columns: ["Column", "Missing", "% of rows"], rows: miss.map(m => [m.name, m.missing, +(100 * m.missing / P.n).toFixed(1)]) }, { digits: 1 }),
      h("p", { class: "sub", style: "margin-top:10px" }, "Cases with a missing value on any variable used in the model are excluded listwise, so that every model is estimated on the same sample (the report states how many). If missingness is substantial, consider multiple imputation before analysis."));
    w.append(c);
  }
  return w;
}
// chip picker for any number of variables
function picker(options, selected, onChange, opt = {}) {
  const box = h("div", { class: "picker" });
  const q = (opt.key && S["q_" + opt.key]) || "";
  if (opt.search || options.length > 18) {
    const s = h("input", { type: "text", class: "search", placeholder: "Filter variables…", value: q });
    s.addEventListener("input", () => { S["q_" + (opt.key || "x")] = s.value; draw(); });
    box.append(s);
  }
  const chips = h("div", { class: "chips" }); box.append(chips);
  function draw() {
    chips.innerHTML = "";
    const f = (box.querySelector(".search")?.value || "").toLowerCase();
    const list = options.filter(o => (opt.label ? opt.label(o) : o).toLowerCase().includes(f));
    if (!options.length) chips.append(h("span", { class: "empty" }, opt.empty || "No eligible variables."));
    for (const o of list) {
      const on = selected.includes(o);
      chips.append(h("span", { class: "chip" + (on ? " on" : ""), onclick: () => onChange(on ? selected.filter(x => x !== o) : [...selected, o]) }, opt.label ? opt.label(o) : o, opt.type ? h("span", { class: "ty" }, opt.type(o)) : null));
    }
  }
  draw();
  if (options.length > 1 && opt.all) box.append(h("div", { class: "row", style: "margin-top:6px" }, h("button", { class: "btn sm ghost", onclick: () => onChange([...options]) }, "Select all"), h("button", { class: "btn sm ghost", onclick: () => onChange([]) }, "Clear")));
  return box;
}

// ---------------------------------------------------------------------------- MODEL
function colInfo(name) { return S.st.profile.columns.find(c => c.name === name); }
function defaultSpec() {
  const cols = S.st.profile.columns;
  const n = S.st.profile.n;
  const gGuess = cols.find(c => /(team|group|class|school|firm|unit|cluster|org|store|dept|department|hospital|ward|company|branch|village|household|country|region)[a-z]*[_ ]?(id|code|no)?$/i.test(c.name) && c.distinct < n * 0.6 && c.distinct > 1)
    || cols.find(c => /id$/i.test(c.name) && c.distinct < n * 0.6 && c.distinct > 1) || cols.find(c => c.distinct > 1 && c.distinct < n * 0.6) || cols[0];
  const idLike = (c) => /(^|_)(id|no|num|nr|code|number|key)$/i.test(c.name) || (c.distinct === n && c.missing === 0);
  const contC = cols.filter(c => c.numeric && c.name !== gGuess.name && c.distinct > 10 && !idLike(c));
  const y = contC.find(c => /(perf|score|outcome|achiev|satisf|grade|result|dv$|^y$|_y$|productiv|engag|wellbeing|intention)/i.test(c.name)) || contC[contC.length - 1]
    || cols.find(c => c.numeric && c.name !== gGuess.name && c.distinct > 2);
  return { group: gGuess.name, group_label: "Group", outcome: y ? y.name : "", outcome_label: y ? y.name : "", l1: [], l2: [], random_slopes: [], cross_level: [], alpha: 0.05, bootstrap: 1000, re_cov: "unstructured", min_group_size: 1, influence: true, seed: 2026, hypotheses: [], hyp_tails: "two", hyp_model: "entry" };
}
async function ensureGroupInfo() {
  if (!S.groupInfo || S.groupInfo.group !== S.spec.group) {
    const gi = JSON.parse(await call("group_info", S.spec.group)); gi.group = S.spec.group; S.groupInfo = gi;
  }
}
function sanitizeSpec() {
  const sp = S.spec, names = new Set(S.st.profile.columns.map(c => c.name)), gi = S.groupInfo;
  const constant = new Set(gi ? gi.constant : []);
  sp.l1 = sp.l1.filter(v => names.has(v.name) && v.name !== sp.group && v.name !== sp.outcome && !constant.has(v.name));
  sp.l2 = sp.l2.filter(v => v.source === "aggregate" ? names.has(v.column) && v.column !== sp.outcome && v.column !== sp.group : constant.has(v.column));
  const contL1 = sp.l1.filter(v => v.kind === "continuous").map(v => v.name), contL2 = sp.l2.map(v => v.name);
  sp.random_slopes = sp.random_slopes.filter(x => contL1.includes(x));
  sp.cross_level = sp.cross_level.filter(([a, b]) => contL1.includes(a) && contL2.includes(b));
}
function pModel() {
  const w = h("div");
  w.append(head("Step C", "Define the multilevel model", "Add any number of predictors at each level. The engine estimates Models 0–4 in sequence on one common sample."));
  if (!S.st || !S.st.has_data) { w.append(h("div", { class: "alert warn" }, "Load data first.")); return w; }
  if (!S.spec) S.spec = defaultSpec();
  if (!S.groupInfo || S.groupInfo.group !== S.spec.group) { w.append(h("div", { class: "alert info" }, "Reading the group structure…")); ensureGroupInfo().then(() => { sanitizeSpec(); render(); }).catch(e => toast(e.message)); return w; }
  const sp = S.spec, gi = S.groupInfo, cols = S.st.profile.columns, P = S.st.profile;
  const constant = new Set(gi.constant);
  const upd = () => { sanitizeSpec(); S.results = null; S.outputs = null; render(); };
  // ---- structure
  const gSel = h("select", { onchange: e => { sp.group = e.target.value; S.groupInfo = null; render(); } }, cols.map(c => h("option", { value: c.name, selected: c.name === sp.group || null }, c.name)));
  const yOpts = cols.filter(c => c.numeric && c.name !== sp.group);
  if (!yOpts.find(c => c.name === sp.outcome) && yOpts.length) { sp.outcome = yOpts[0].name; sp.outcome_label = yOpts[0].name; }
  const ySel = h("select", { onchange: e => { const old = sp.outcome; sp.outcome = e.target.value; if (!sp.outcome_label || sp.outcome_label === old) sp.outcome_label = sp.outcome; upd(); } }, yOpts.map(c => h("option", { value: c.name, selected: c.name === sp.outcome || null }, c.name)));
  const c1 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "1"), "Structure"),
    h("div", { class: "grid g4" }, h("label", { class: "f" }, "Group ID (Level-2 unit)", gSel), h("label", { class: "f" }, "What is a group called?", h("input", { type: "text", value: sp.group_label, placeholder: "Team, School, Firm…", oninput: e => sp.group_label = e.target.value })),
      h("label", { class: "f" }, "Outcome (Level 1, continuous)", ySel), h("label", { class: "f" }, "Outcome label (used in text)", h("input", { type: "text", value: sp.outcome_label, oninput: e => sp.outcome_label = e.target.value }))));
  c1.append(h("div", { class: "metrics", style: "margin-bottom:0" }, metric("Rows", gi.n.toLocaleString()), metric("Groups (J)", gi.J.toLocaleString()), metric("Mean group size", gi.mean.toFixed(1)), metric("Group size range", `${gi.min}–${gi.max}`),
    gi.matched !== null ? metric("Rows matched to Level-2 file", `${gi.matched.toLocaleString()} / ${gi.n.toLocaleString()}`) : null));
  if (gi.J < 2) c1.append(h("div", { class: "alert err" }, "The chosen group ID has fewer than two groups. Choose the column that identifies the groups."));
  else if (gi.J === gi.n) c1.append(h("div", { class: "alert err" }, "Every row is its own group, so the data are not nested by this column. Choose the group ID column."));
  else if (gi.J < 30) c1.append(h("div", { class: "alert warn" }, `Only ${gi.J} groups. Level-2 estimates are imprecise with fewer than about 30 groups (Maas & Hox, 2005).`));
  if (gi.matched !== null && gi.matched < gi.n) c1.append(h("div", { class: "alert warn" }, `${(gi.n - gi.matched).toLocaleString()} rows have a group ID that is not in the Level-2 file; their Level-2 values will be missing.`));
  w.append(c1);
  // ---- level 1
  const isIdCol = (c) => !c.numeric && c.distinct >= 0.9 * P.n;   // unique identifiers (e.g. Student_ID) are not predictors
  const l1cands = cols.filter(c => c.name !== sp.group && c.name !== sp.outcome && !constant.has(c.name) && !isIdCol(c) && (c.numeric || c.distinct <= 50)).map(c => c.name);
  const isCont = (n) => { const c = colInfo(n); return c && c.numeric && c.distinct > 5; };
  const c2 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "2"), "Level-1 predictors", h("span", { class: "tag" }, `${sp.l1.length} selected`)),
    h("p", { class: "sub" }, "Individual-level predictors. Centering within groups (CWC) gives pure within-group effects; it is recommended for individual-level hypotheses and required for a clean cross-level interaction (Enders & Tofighi, 2007). Tick “add group mean” to also estimate the between-group (contextual) effect."));
  c2.append(picker(l1cands, sp.l1.map(v => v.name), (sel) => {
    const keep = sp.l1.filter(v => sel.includes(v.name));
    for (const n of sel) if (!keep.find(v => v.name === n)) keep.push(isCont(n) ? { name: n, kind: "continuous", center: "cwc", add_group_mean: false, label: n } : { name: n, kind: "categorical", reference: (colInfo(n).levels || [])[0] || null, label: n });
    sp.l1 = keep; upd();
  }, { key: "l1", type: (n) => isCont(n) ? "cont" : "cat", empty: "No individual-level columns available." }));
  for (const v of sp.l1) c2.append(varCfgL1(v, upd));
  w.append(c2);
  // ---- level 2
  const c3 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "3"), "Level-2 predictors", h("span", { class: "tag" }, `${sp.l2.length} selected`)),
    h("p", { class: "sub" }, "Group-level predictors: existing group variables (constant within groups, e.g., team size), or group means of an individual-level variable (e.g., members’ ratings of their leader). For aggregated consensus constructs, give the item columns and number of response options so that r_wg(J) and AD can be computed."));
  const grpC = gi.constant.filter(c => c !== sp.group && c !== sp.outcome);
  c3.append(h("div", { class: "tbl-title" }, "Existing group-level variables"));
  c3.append(picker(grpC, sp.l2.filter(v => v.source === "group").map(v => v.column), (sel) => {
    const others = sp.l2.filter(v => v.source !== "group");
    const keep = sp.l2.filter(v => v.source === "group" && sel.includes(v.column));
    for (const n of sel) if (!keep.find(v => v.column === n)) { const inf = gi.info[n] || {}; const cont = inf.numeric && (inf.levels || []).length !== 2 && ((inf.levels || []).length > 5 || !inf.levels || inf.levels.length >= 60); keep.push(cont ? { name: n, source: "group", column: n, kind: "continuous", center: "gmc", label: n } : { name: n, source: "group", column: n, kind: "categorical", reference: (inf.levels || [])[0] || null, label: n }); }
    sp.l2 = [...keep, ...others]; upd();
  }, { key: "l2g", type: (n) => (gi.info[n] || {}).from_l2 ? "L2 file" : "", empty: "No columns are constant within groups. Upload a Level-2 file or aggregate an individual-level variable below." }));
  const aggC = cols.filter(c => c.numeric && c.name !== sp.group && c.name !== sp.outcome && !constant.has(c.name)).map(c => c.name);
  c3.append(h("div", { class: "tbl-title" }, "Group means of individual-level variables (aggregation)"));
  c3.append(picker(aggC, sp.l2.filter(v => v.source === "aggregate").map(v => v.column), (sel) => {
    const others = sp.l2.filter(v => v.source !== "aggregate");
    const keep = sp.l2.filter(v => v.source === "aggregate" && sel.includes(v.column));
    for (const n of sel) if (!keep.find(v => v.column === n)) {
      const sc = (S.st.scales || {})[n];
      let nm = `${n}_grp`; while (cols.find(c => c.name === nm) || sp.l2.find(v => v.name === nm)) nm += "2";
      keep.push({ name: nm, source: "aggregate", column: n, kind: "continuous", center: "gmc", items: sc ? sc.items : [], scale_points: sc ? Math.round(sc.max - sc.min + 1) : null, null_variance: null, agg_basis: "all", label: `Group mean of ${n}` });
    }
    sp.l2 = [...others, ...keep]; upd();
  }, { key: "l2a", empty: "No numeric individual-level columns available." }));
  const selCols = sp.l2.filter(v => v.source === "group").map(v => v.column);
  for (const [a, b] of (gi.duplicates || [])) if (selCols.includes(a) && selCols.includes(b))
    c3.append(h("div", { class: "alert err" }, `“${a}” and “${b}” contain the same information for every group (for example a text label and its numeric code). Keep only one of them; entering both makes the model impossible to estimate.`));
  for (const v of sp.l2) c3.append(varCfgL2(v, upd));
  w.append(c3);
  // ---- slopes & cross-level
  const contL1 = sp.l1.filter(v => v.kind === "continuous"), contL2 = sp.l2;
  const lab1 = Object.fromEntries(sp.l1.map(v => [v.name, v.label || v.name])), lab2 = Object.fromEntries(sp.l2.map(v => [v.name, v.label || v.name]));
  const pairs = []; for (const a of contL1) for (const b of contL2) pairs.push(`${a.name}|||${b.name}`);
  const c4 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "4"), "Random slopes and cross-level interactions"),
    h("p", { class: "sub" }, "A random slope lets the effect of a Level-1 predictor differ across groups (Model 3). A cross-level interaction tests whether a Level-2 variable explains those differences (Model 4)."));
  c4.append(h("div", { class: "grid g2" },
    h("div", {}, h("div", { class: "tbl-title" }, "Level-1 predictors with a random slope"), picker(contL1.map(v => v.name), sp.random_slopes, (sel) => { sp.random_slopes = sel; upd(); }, { label: n => lab1[n], empty: "Add continuous Level-1 predictors first." })),
    h("div", {}, h("div", { class: "tbl-title" }, "Cross-level interactions (Level-1 × Level-2)"), picker(pairs, sp.cross_level.map(([a, b]) => `${a}|||${b}`), (sel) => { sp.cross_level = sel.map(s => s.split("|||")); upd(); }, { label: p => { const [a, b] = p.split("|||"); return `${lab1[a]} × ${lab2[b]}`; }, empty: "Needs a continuous Level-1 predictor and at least one Level-2 predictor (continuous or categorical)." }))));
  for (const [a, b] of sp.cross_level) { const w2 = sp.l2.find(v => v.name === b); if (w2 && w2.kind === "categorical") c4.append(h("div", { class: "alert info" }, `${lab1[a]} × ${lab2[b]}: the moderator is categorical, so one interaction term is created for each category other than the reference (“${w2.reference}”). Each term is the difference in the ${lab1[a]} slope between that category and the reference; the simple slope in every category is reported.`)); }
  const noSlope = sp.cross_level.filter(([a]) => !sp.random_slopes.includes(a)).map(([a]) => lab1[a]);
  if (noSlope.length) c4.append(h("div", { class: "alert info" }, `${[...new Set(noSlope)].join(", ")} ${noSlope.length > 1 ? "have" : "has"} no random slope. The cross-level interaction is still estimated (appropriate when theory specifies it; Aguinis et al., 2013), but there is no slope variance to explain.`));
  const noCwc = sp.l1.filter(v => v.kind === "continuous" && v.center !== "cwc" && sp.cross_level.some(([a]) => a === v.name)).map(v => v.label);
  if (noCwc.length) c4.append(h("div", { class: "alert warn" }, `${noCwc.join(", ")} is not centred within groups. A cross-level interaction is cleanly interpretable only with CWC (Enders & Tofighi, 2007).`));
  if (sp.random_slopes.length > 2) c4.append(h("div", { class: "alert warn" }, "More than two random slopes make the covariance matrix hard to estimate; consider the diagonal covariance option."));
  w.append(c4);
  // ---- hypotheses
  w.append(hypCard(sp, upd));
  // ---- options
  const sel = (val, opts, on) => h("select", { onchange: e => on(e.target.value) }, opts.map(([v, l]) => h("option", { value: v, selected: String(v) === String(val) || null }, l)));
  w.append(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "6"), "Options"),
    h("div", { class: "grid g6" },
      h("label", { class: "f" }, "Significance level α", sel(sp.alpha, [[0.05, ".05"], [0.01, ".01"], [0.10, ".10"]], v => sp.alpha = +v)),
      h("label", { class: "f" }, "Bootstrap resamples (ICC CI)", h("input", { type: "number", min: 0, max: 10000, step: 100, value: sp.bootstrap, oninput: e => sp.bootstrap = +e.target.value })),
      h("label", { class: "f" }, "Random-effects covariance", sel(sp.re_cov, [["unstructured", "Unstructured"], ["diagonal", "Diagonal"]], v => sp.re_cov = v)),
      h("label", { class: "f" }, "Minimum cases per group", h("input", { type: "number", min: 1, max: 50, value: sp.min_group_size, oninput: e => sp.min_group_size = +e.target.value })),
      h("label", { class: "f" }, "Random seed", h("input", { type: "number", value: sp.seed, oninput: e => sp.seed = +e.target.value })),
      h("label", { class: "check", style: "align-self:end;padding-bottom:9px" }, h("input", { type: "checkbox", checked: sp.influence, onchange: e => sp.influence = e.target.checked }), "Leave-one-group-out influence")),
    h("p", { class: "sub", style: "margin:10px 0 0" }, "The influence analysis re-estimates the final model once per group (rigorous but slower: allow 1–3 minutes for 100+ groups).")));
  // ---- run
  const errs = clientErrors();
  const runCard = h("div", { class: "card", style: "border-color:#c9d6e6" });
  for (const e of errs) runCard.append(h("div", { class: "alert err" }, e));
  const specFile = h("input", { type: "file", accept: ".json", style: "display:none", onchange: async (e) => { try { const sp2 = JSON.parse(await e.target.files[0].text()); S.spec = { ...defaultSpec(), ...sp2 }; S.groupInfo = null; S.results = null; render(); toast("Specification loaded.", "ok", 3000); } catch (er) { toast("That file is not a valid model specification."); } } });
  runCard.append(h("div", { class: "row", style: "justify-content:space-between" },
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => download(new Blob([JSON.stringify(sp, null, 2)], { type: "application/json" }), "mlm_model_spec.json") }, "Save specification"), h("button", { class: "btn", onclick: () => specFile.click() }, "Load specification"), specFile),
    h("button", { class: "btn primary big", disabled: errs.length > 0 || S.busy || !ENGINE.ready, onclick: runAnalysis }, "▶  Run the full analysis")));
  runCard.append(h("div", { class: "muted", style: "margin-top:8px;font-size:.86rem" }, `Models to be estimated: M0 null` + (sp.l1.length ? " · M1 Level-1" : "") + (sp.l2.length || sp.l1.some(v => v.add_group_mean) ? " · M2 Level-2" : "") + (sp.random_slopes.length ? " · M3 random slope" : "") + (sp.cross_level.length ? " · M4 cross-level" : "")));
  w.append(runCard);
  return w;
}
// ---- hypotheses: entered by the researcher, each tested in the model where its parameter is estimated
const HYP_TYPES = [["l1", "Level-1 effect (within groups)"], ["between", "Between-group (contextual) effect of a Level-1 variable"], ["l2", "Level-2 effect"],
  ["slope_var", "Slope varies across groups (random slope)"], ["cross", "Cross-level moderation (Level-1 × Level-2)"]];
function levelsOf(sp, name, lvl) {
  if (lvl === 1) { const v = sp.l1.find(x => x.name === name); if (!v || v.kind !== "categorical") return null; return ((colInfo(v.name) || {}).levels || []).filter(l => String(l) !== String(v.reference)); }
  const v = sp.l2.find(x => x.name === name); if (!v || v.kind !== "categorical") return null;
  return (((S.groupInfo.info[v.column] || {}).levels) || []).filter(l => String(l) !== String(v.reference));
}
function hypCandidates(sp, t) {
  if (t === "l2") return sp.l2.map(v => v.name);
  if (t === "between") return sp.l1.filter(v => v.kind === "continuous" && v.add_group_mean).map(v => v.name);
  if (t === "slope_var") return sp.random_slopes.slice();
  if (t === "cross") return [...new Set(sp.cross_level.map(p => p[0]))];
  return sp.l1.map(v => v.name);
}
function suggestHypotheses(sp) {
  const out = [], lab = n => (sp.l1.find(v => v.name === n) || sp.l2.find(v => v.name === n) || {}).label || n;
  for (const v of sp.l1) {
    if (v.kind === "categorical") for (const l of levelsOf(sp, v.name, 1) || []) out.push({ type: "l1", predictor: v.name, level: l, direction: "positive", text: "" });
    else out.push({ type: "l1", predictor: v.name, direction: "positive", text: "" });
    if (v.kind === "continuous" && v.add_group_mean) out.push({ type: "between", predictor: v.name, direction: "positive", text: "" });
  }
  for (const v of sp.l2) {
    if (v.kind === "categorical") for (const l of levelsOf(sp, v.name, 2) || []) out.push({ type: "l2", predictor: v.name, level: l, direction: "positive", text: "" });
    else out.push({ type: "l2", predictor: v.name, direction: "positive", text: "" });
  }
  for (const x of sp.random_slopes) out.push({ type: "slope_var", predictor: x, direction: "nonzero", text: "" });
  for (const [x, w] of sp.cross_level) {
    const lv = levelsOf(sp, w, 2);
    if (lv) for (const l of lv) out.push({ type: "cross", predictor: x, moderator: w, mod_level: l, direction: "positive", text: "" });
    else out.push({ type: "cross", predictor: x, moderator: w, direction: "positive", text: "" });
  }
  out.forEach((h, i) => h.id = "H" + (i + 1));
  return out;
}
function hypCard(sp, upd) {
  if (!sp.hypotheses) sp.hypotheses = [];
  const lab = n => (sp.l1.find(v => v.name === n) || sp.l2.find(v => v.name === n) || {}).label || n;
  const card = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "5"), "Hypotheses", h("span", { class: "tag" }, sp.hypotheses.length ? `${sp.hypotheses.length} entered` : "optional")),
    h("p", { class: "sub" }, "State your hypotheses as in your paper. Each one is linked to the parameter that tests it (for example γ₁₀ for a Level-1 effect, τ₁₁ for slope variation, γ₁₁ for a cross-level interaction), tested in the right model, and reported with a verdict in the app and in the report (Hypotheses section, one Results paragraph per hypothesis and a summary table). Leave the statement blank to have it worded for you."));
  const redraw = () => { S.results = null; S.outputs = null; render(); };
  const opt = (v, l, cur) => h("option", { value: v, selected: String(v) === String(cur) || null }, l);
  sp.hypotheses.forEach((hy, i) => {
    const cands = hypCandidates(sp, hy.type);
    if (!hy.predictor && cands.length) hy.predictor = cands[0];
    const staleP = !!hy.predictor && !cands.includes(hy.predictor);
    const g = h("div", { class: "grid g4" });
    g.append(cfgField("Label", h("input", { type: "text", value: hy.id || `H${i + 1}`, maxlength: 8, oninput: e => hy.id = e.target.value.trim() })));
    g.append(cfgField("What is predicted", h("select", { onchange: e => { hy.type = e.target.value; if (hy.type === "slope_var") hy.direction = "nonzero"; delete hy.predictor; delete hy.level; delete hy.moderator; delete hy.mod_level; redraw(); } }, HYP_TYPES.map(([v, l]) => opt(v, l, hy.type)))));
    g.append(cfgField(hy.type === "l2" ? "Level-2 predictor" : "Level-1 predictor", cands.length ? h("select", { onchange: e => { hy.predictor = e.target.value; delete hy.level; delete hy.moderator; delete hy.mod_level; redraw(); } }, staleP ? h("option", { value: "", selected: true }, `— choose (“${hy.predictor}” is no longer in the model) —`) : null, cands.map(n => opt(n, lab(n), hy.predictor)))
      : h("div", { class: "alert warn", style: "margin:0" }, { l1: "Add a Level-1 predictor first.", l2: "Add a Level-2 predictor first.", between: "Tick “Add group mean at Level 2” for a continuous Level-1 predictor.", slope_var: "Give a Level-1 predictor a random slope (card 4).", cross: "Add a cross-level interaction (card 4)." }[hy.type])));
    if (hy.type === "slope_var") g.append(cfgField("Direction", h("select", { disabled: true }, opt("nonzero", "Variance > 0", "nonzero"))));
    else g.append(cfgField("Predicted direction", h("select", { onchange: e => { hy.direction = e.target.value; redraw(); } }, [["positive", "Positive (+)"], ["negative", "Negative (−)"], ["nonzero", "Non-directional (≠ 0)"]].map(([v, l]) => opt(v, l, hy.direction)))));
    if ((hy.type === "l1" || hy.type === "l2") && hy.predictor && !staleP) {
      const lv = levelsOf(sp, hy.predictor, hy.type === "l1" ? 1 : 2);
      if (lv) { if (hy.level === undefined || hy.level === null || hy.level === "") hy.level = lv[0];
        const staleL = !lv.map(String).includes(String(hy.level));
        const ref = (sp.l1.find(v => v.name === hy.predictor) || sp.l2.find(v => v.name === hy.predictor)).reference;
        g.append(cfgField(`Category compared with “${ref}”`, h("select", { onchange: e => { hy.level = e.target.value; redraw(); } }, staleL ? h("option", { value: "", selected: true }, `— choose (“${hy.level}” is now the reference or no longer exists) —`) : null, lv.map(l => opt(l, l, hy.level))))); }
    }
    if (hy.type === "cross" && hy.predictor) {
      const mods = sp.cross_level.filter(p => p[0] === hy.predictor).map(p => p[1]);
      if (!hy.moderator && mods.length) hy.moderator = mods[0];
      const staleM = !!hy.moderator && !mods.includes(hy.moderator);
      g.append(cfgField("Level-2 moderator", h("select", { onchange: e => { hy.moderator = e.target.value; delete hy.mod_level; redraw(); } }, staleM ? h("option", { value: "", selected: true }, `— choose (“${hy.moderator}” is no longer in the model) —`) : null, mods.map(n => opt(n, lab(n), hy.moderator)))));
      const lv = staleM ? null : levelsOf(sp, hy.moderator, 2);
      if (lv) { if (hy.mod_level === undefined || hy.mod_level === null || hy.mod_level === "") hy.mod_level = lv[0];
        const staleML = !lv.map(String).includes(String(hy.mod_level));
        const ref = sp.l2.find(v => v.name === hy.moderator).reference;
        g.append(cfgField(`Moderator category compared with “${ref}”`, h("select", { onchange: e => { hy.mod_level = e.target.value; redraw(); } }, staleML ? h("option", { value: "", selected: true }, `— choose (“${hy.mod_level}” is now the reference or no longer exists) —`) : null, lv.map(l => opt(l, l, hy.mod_level))))); }
      else if (!staleM) delete hy.mod_level;
    }
    const box = h("div", { class: "vcfg" }, h("div", { class: "vh" }, `${hy.id || "H" + (i + 1)}`, h("span", { class: "tag" }, (HYP_TYPES.find(t => t[0] === hy.type) || ["", ""])[1]),
      h("button", { class: "btn small", style: "margin-left:auto", title: "Remove this hypothesis", onclick: () => { sp.hypotheses.splice(i, 1); redraw(); } }, "Remove")), g,
      h("label", { class: "f", style: "margin-top:10px" }, "Hypothesis statement (as it will appear in the paper; optional)", h("textarea", { rows: 2, placeholder: "e.g., Employees who are more engaged than their team-mates perform better.", oninput: e => hy.text = e.target.value }, hy.text || "")));
    card.append(box);
  });
  const sel = (val, opts, on) => h("select", { onchange: e => { on(e.target.value); redraw(); } }, opts.map(([v, l]) => opt(v, l, val)));
  card.append(h("div", { class: "row", style: "justify-content:space-between;margin-top:10px;flex-wrap:wrap;gap:10px" },
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => { sp.hypotheses.push({ id: "H" + (sp.hypotheses.length + 1), type: sp.l1.length ? "l1" : "l2", direction: "positive", text: "" }); redraw(); } }, "+ Add a hypothesis"),
      h("button", { class: "btn", title: "Create one hypothesis for every effect in the model; edit or delete afterwards", onclick: () => { if (sp.hypotheses.length && !confirmReplace()) return; sp.hypotheses = suggestHypotheses(sp); redraw(); } }, "Suggest from the model")),
    h("div", { class: "row" },
      cfgField("Directional hypotheses tested", sel(sp.hyp_tails || "two", [["two", "Two-tailed (conservative)"], ["one", "One-tailed"]], v => sp.hyp_tails = v)),
      cfgField("Test each hypothesis in", sel(sp.hyp_model || "entry", [["entry", "The model where the effect enters"], ["final", "The final model"]], v => sp.hyp_model = v)))));
  return card;
}
function confirmReplace() { return S.spec.hypotheses.every(h => !h.text) || window.confirm("Replace the hypotheses you have entered?"); }
function hypErrors(sp) {
  const e = [], ids = [];
  (sp.hypotheses || []).forEach((hy, i) => {
    const id = hy.id || `H${i + 1}`; ids.push(id);
    if (!hypCandidates(sp, hy.type).includes(hy.predictor)) { e.push(`${id}: the hypothesis refers to an effect that is not in the model${hy.predictor ? ` (“${hy.predictor}”)` : ""}. Choose a predictor in its box or remove it.`); return; }
    if ((hy.type === "l1" || hy.type === "l2")) { const lv = levelsOf(sp, hy.predictor, hy.type === "l1" ? 1 : 2); if (lv && !lv.map(String).includes(String(hy.level))) e.push(`${id}: choose the category of “${hy.predictor}” that is compared with the reference.`); }
    if (hy.type === "cross") {
      const mods = sp.cross_level.filter(p => p[0] === hy.predictor).map(p => p[1]);
      if (!mods.includes(hy.moderator)) e.push(`${id}: its moderator${hy.moderator ? ` “${hy.moderator}”` : ""} is not in a cross-level interaction with “${hy.predictor}”. Choose the moderator in its box.`);
      else { const lv = levelsOf(sp, hy.moderator, 2); if (lv && !lv.map(String).includes(String(hy.mod_level))) e.push(`${id}: choose the moderator category that is compared with the reference.`); }
    }
  });
  const dup = [...new Set(ids.filter((x, i) => ids.indexOf(x) !== i))];
  if (dup.length) e.push(`Hypothesis labels must be unique (${dup.join(", ")}).`);
  return e;
}
function clientErrors() {
  const sp = S.spec, e = [...hypErrors(S.spec)];
  if (!sp.outcome) e.push("Choose a numeric outcome.");
  if (S.groupInfo && (S.groupInfo.J < 2 || S.groupInfo.J === S.groupInfo.n)) e.push("The group ID does not define nested groups.");
  const names = [...sp.l1.map(v => v.name), ...sp.l2.map(v => v.name)];
  if (new Set(names).size !== names.length) e.push("Two predictors have the same name; rename the aggregated variable.");
  const sc_ = sp.l2.filter(v => v.source === "group").map(v => v.column);
  for (const [a, b] of ((S.groupInfo || {}).duplicates || [])) if (sc_.includes(a) && sc_.includes(b)) e.push(`Remove either “${a}” or “${b}”: they are the same variable in two codings.`);
  for (const v of sp.l2) if (v.source === "aggregate" && S.st.profile.columns.find(c => c.name === v.name)) e.push(`The name “${v.name}” already exists as a column; give the aggregated variable a new name.`);
  for (const v of sp.l2) if (v.source === "aggregate" && v.items && v.items.length && !(v.scale_points >= 2)) e.push(`Give the number of response options for “${v.label}”.`);
  return e;
}
function cfgField(label, el) { return h("label", { class: "f" }, label, el); }
function varCfgL1(v, upd) {
  const c = colInfo(v.name);
  const box = h("div", { class: "vcfg" }, h("div", { class: "vh" }, v.name, h("span", { class: "tag" }, v.kind === "continuous" ? "continuous" : "categorical")));
  const kind = h("select", { onchange: e => { v.kind = e.target.value; if (v.kind === "categorical") { delete v.center; delete v.add_group_mean; v.reference = (c.levels || [])[0] || null; } else { v.center = "cwc"; v.add_group_mean = false; delete v.reference; } upd(); } },
    h("option", { value: "continuous", selected: v.kind === "continuous" || null, disabled: !c.numeric || null }, "Continuous"), h("option", { value: "categorical", selected: v.kind === "categorical" || null }, "Categorical (dummy-coded)"));
  const lab = h("input", { type: "text", value: v.label, oninput: e => v.label = e.target.value });
  const g = h("div", { class: "grid g4" }, cfgField("Type", kind));
  if (v.kind === "continuous") {
    g.append(cfgField("Centering", h("select", { onchange: e => { v.center = e.target.value; upd(); } }, [["cwc", "Within group (CWC)"], ["gmc", "Grand mean (GMC)"], ["none", "None (raw)"]].map(([a, b]) => h("option", { value: a, selected: v.center === a || null }, b)))));
    g.append(h("label", { class: "check", style: "align-self:end;padding-bottom:9px" }, h("input", { type: "checkbox", checked: v.add_group_mean, onchange: e => { v.add_group_mean = e.target.checked; upd(); } }), "Add group mean at Level 2"));
  } else {
    const lv = c.levels || [];
    if (!lv.length) g.append(h("div", { class: "alert warn" }, "More than 60 categories; treat as continuous or recode."));
    g.append(cfgField("Reference category", h("select", { onchange: e => v.reference = e.target.value }, lv.map(l => h("option", { value: l, selected: l === v.reference || null }, l)))));
    g.append(h("div"));
  }
  g.append(cfgField("Label (used in tables and text)", lab));
  box.append(g);
  return box;
}
function varCfgL2(v, upd) {
  const box = h("div", { class: "vcfg" }, h("div", { class: "vh" }, v.source === "aggregate" ? `${v.column} → group mean` : v.column, h("span", { class: "tag" }, v.source === "aggregate" ? "aggregated" : v.kind)));
  const lab = h("input", { type: "text", value: v.label, oninput: e => v.label = e.target.value });
  if (v.source === "group") {
    const inf = S.groupInfo.info[v.column] || {};
    const g = h("div", { class: "grid g4" });
    g.append(cfgField("Type", h("select", { onchange: e => { v.kind = e.target.value; if (v.kind === "categorical") { v.reference = (inf.levels || [])[0] || null; delete v.center; } else { v.center = "gmc"; delete v.reference; } upd(); } },
      h("option", { value: "continuous", selected: v.kind === "continuous" || null, disabled: !inf.numeric || null }, "Continuous"), h("option", { value: "categorical", selected: v.kind === "categorical" || null }, "Categorical (dummy-coded)"))));
    if (v.kind === "continuous") g.append(cfgField("Centering", h("select", { onchange: e => v.center = e.target.value }, [["gmc", "Grand mean (across groups)"], ["none", "None (raw)"]].map(([a, b]) => h("option", { value: a, selected: v.center === a || null }, b)))));
    else g.append(cfgField("Reference category", h("select", { onchange: e => v.reference = e.target.value }, (inf.levels || []).map(l => h("option", { value: l, selected: l === v.reference || null }, l)))));
    g.append(h("div"), cfgField("Label", lab));
    box.append(g);
  } else {
    const nums = S.st.profile.columns.filter(c => c.numeric).map(c => c.name);
    const nm = h("input", { type: "text", value: v.name, oninput: e => v.name = e.target.value.trim(), onchange: () => upd() });
    box.append(h("div", { class: "grid g4" }, cfgField("Name of the group-level variable", nm), cfgField("Label", lab),
      cfgField("Respondents used for the mean", h("select", { onchange: e => v.agg_basis = e.target.value }, [["all", "All available respondents"], ["analysis", "Analysis sample only"]].map(([a, b]) => h("option", { value: a, selected: v.agg_basis === a || null }, b)))),
      cfgField("Centering", h("select", { onchange: e => v.center = e.target.value }, [["gmc", "Grand mean (across groups)"], ["none", "None (raw)"]].map(([a, b]) => h("option", { value: a, selected: v.center === a || null }, b))))));
    box.append(h("div", { class: "tbl-title", style: "font-size:.85rem" }, "Item columns for r_wg(J) and AD (optional but recommended for consensus constructs)"));
    box.append(picker(nums, v.items || [], (sel) => { v.items = sel; if (sel.length && !v.scale_points) { const cs = S.st.profile.columns.filter(c => sel.includes(c.name)); v.scale_points = Math.round(Math.max(...cs.map(c => c.max)) - Math.min(...cs.map(c => c.min)) + 1); } render(); }, { key: "it_" + v.column }));
    const A = v.scale_points || 5;
    box.append(h("div", { class: "grid g4", style: "margin-top:10px" },
      cfgField("Number of response options (A)", h("input", { type: "number", min: 2, max: 101, value: v.scale_points ?? "", oninput: e => v.scale_points = e.target.value ? +e.target.value : null })),
      cfgField("Null distribution for r_wg", h("select", { onchange: e => { v.null_variance = e.target.value === "custom" ? +(((A * A - 1) / 12) * 0.67).toFixed(3) : null; render(); } }, h("option", { value: "uniform", selected: !v.null_variance || null }, "Uniform (A² − 1)/12"), h("option", { value: "custom", selected: !!v.null_variance || null }, "Custom σ²EU"))),
      v.null_variance ? cfgField("Custom null variance σ²EU", h("input", { type: "number", step: "any", value: v.null_variance, oninput: e => v.null_variance = +e.target.value })) : h("div", { class: "muted", style: "align-self:end;font-size:.82rem" }, `Uniform null variance = ${((A * A - 1) / 12).toFixed(2)}`)));
  }
  return box;
}
async function runAnalysis() {
  const ov = $("#runOverlay"), bar = $("#runBar"), msg = $("#runMsg"), tm = $("#runTime");
  ov.classList.add("show"); bar.style.width = "2%"; msg.textContent = "Preparing data…";
  const t0 = Date.now(); const timer = setInterval(() => tm.textContent = Math.round((Date.now() - t0) / 1000) + " s", 500);
  progressHandler = (f, m) => { bar.style.width = Math.max(2, Math.min(100, f * 100)) + "%"; msg.textContent = m; };
  try {
    busy(true);
    const v = JSON.parse(await call("validate_json", JSON.stringify(S.spec)));
    if (v.length) throw new Error(v.join(" "));
    const r = JSON.parse(await send({ fn: "run", spec: JSON.stringify(S.spec) }));
    S.results = r; S.resTab = "overview"; S.outputs = null;
    clearInterval(timer); ov.classList.remove("show"); busy(false);
    toast(`Analysis complete in ${Math.round((Date.now() - t0) / 1000)} s.`, "ok", 4000);
    go("results");
  } catch (e) {
    clearInterval(timer); ov.classList.remove("show"); busy(false);
    toast("The analysis stopped: " + (e.message || e), "err", 12000); console.error(e.detail || e); render();
  } finally { progressHandler = null; }
}

// ---------------------------------------------------------------------------- RESULTS
function blockEl(b) {
  switch (b.type) {
    case "chip": return h("div", { class: "chipline" }, b.text);
    case "md": { const d = h("div", { class: "md" }); if (b.title) d.append(h("div", { class: "mdtitle" }, b.title)); for (const t of b.items) d.append(h("p", { html: md(t) })); return d; }
    case "decision": return h("div", { class: "decision", html: md(b.text) });
    case "alert": return h("div", { class: "alert " + (b.kind === "warn" ? "warn" : "info") }, b.text);
    case "metrics": return h("div", { class: "metrics" }, b.items.map(m => metric(m.label, m.value, m.help)));
    case "eq": return h("div", { class: "eqbox" }, h("div", { class: "eh" }, "Model equations"), b.lines.map(l => h("div", { "data-tex": l })),
      h("div", { class: "eh", style: "margin-top:10px" }, "Estimated prediction equation (REML)"), h("div", { "data-tex": b.fitted }), h("div", { "data-tex": b.variance }));
    case "table": return h("div", {}, b.title ? h("div", { class: "tbl-title" }, b.title) : null, tableEl(b, { digits: b.digits, max: b.full ? 4000 : null }), b.note ? h("div", { class: "tbl-note" }, b.note) : null);
    case "figs": return h("div", { class: "figs" }, b.items.map(f => h("figure", { class: f.wide ? "wide" : null }, h("img", { src: f.src, alt: f.caption, loading: "lazy" }), h("figcaption", {}, f.caption))));
    case "row": return h("div", { class: "brow" }, b.blocks.map(blockEl));
    case "hyp": return h("div", { class: "hyps" }, b.items.map(x => h("div", { class: "hyp " + x.kind },
      h("div", { class: "hh" }, h("span", { class: "hid" }, x.id), h("span", { class: "hst", html: md(x.statement) }), h("span", { class: "verdict" }, x.verdict)),
      h("p", { html: md(x.paragraph) }))));
    case "details": return h("details", { class: "dt" }, h("summary", {}, b.title), h("div", { style: "padding-bottom:12px" }, b.blocks.map(blockEl)));
    default: return h("div");
  }
}
function pResults() {
  const w = h("div");
  if (!S.results) { w.append(h("div", { class: "alert warn" }, "Run the analysis first.")); return w; }
  const R = S.results;
  w.append(head("Step D", "Results, step by step", `N = ${R.N.toLocaleString()} cases in J = ${R.J} groups · models ${R.models.join(", ")}`,
    h("div", { class: "row no-print" }, h("button", { class: "btn", onclick: () => { document.querySelectorAll(".tabpanel").forEach(p => p.style.display = "block"); window.print(); render(); } }, "Print / save as PDF"), h("button", { class: "btn primary", onclick: () => go("report") }, "Build the journal report →"))));
  w.append(h("div", { class: "tabs" }, R.tabs.map(t => h("button", { class: S.resTab === t.id ? "active" : "", onclick: () => { S.resTab = t.id; render(); } }, t.title))));
  for (const t of R.tabs) {
    const panel = h("div", { class: "tabpanel card", style: S.resTab === t.id ? "" : "display:none" }, h("h3", { style: "margin-bottom:8px" }, t.title));
    for (const b of t.blocks) panel.append(blockEl(b));
    w.append(panel);
  }
  return w;
}

// ---------------------------------------------------------------------------- REPORT
function download(blob, name) { const a = h("a", { href: URL.createObjectURL(blob), download: name }); document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500); }
function pReport() {
  const w = h("div"); w.append(head("Step E", "Publication-ready report", "Journal-style report in Word and PDF, all tables in Excel, figures at 300 dpi and the model specification."));
  if (!S.results) { w.append(h("div", { class: "alert warn" }, "Run the analysis first.")); return w; }
  const d = S.reportDraft || (S.reportDraft = { title: `Multilevel Analysis of ${S.spec.outcome_label || S.spec.outcome}`, author: "", affiliation: "" });
  const c = h("div", { class: "card" }, h("h3", {}, "Title page"),
    h("div", { class: "grid g3" }, cfgField("Report title", h("input", { type: "text", value: d.title, oninput: e => d.title = e.target.value })),
      cfgField("Author(s)", h("input", { type: "text", value: d.author, oninput: e => d.author = e.target.value })), cfgField("Affiliation", h("input", { type: "text", value: d.affiliation, oninput: e => d.affiliation = e.target.value }))),
    h("p", { class: "sub", style: "margin-top:12px" }, "The report follows the order of a journal article (APA 7): Hypotheses; Method (sample, measures, analytic strategy); Results (preliminary analyses with descriptives, correlations and aggregation statistics; one consolidated table of all models; one paragraph per hypothesis with its verdict, simple slopes and figures; a hypothesis summary table; variance explained; robustness and assumption checks); summary of findings; references (only works cited). Appendix A gives the full step-by-step results with equations and plain-language interpretation of every coefficient, for online supplementary material; Appendix B lists the settings. The Word file is for editing; the PDF is a ready-to-share copy of the same content."),
    h("button", { class: "btn primary big", disabled: S.busy, onclick: () => guard(async () => {
      const t0 = Date.now(); toast("Building the report…", "info", 2500);
      S.outputs = await send({ fn: "outputs", title: d.title, author: d.author, affiliation: d.affiliation });
      toast(`Report ready (${Math.round((Date.now() - t0) / 1000)} s).`, "ok", 3500);
    }) }, S.outputs ? "Rebuild the report" : "Build the report"));
  w.append(c);
  if (S.outputs) {
    const o = S.outputs;
    const kb = (b) => (b.byteLength / 1024 > 1024 ? (b.byteLength / 1048576).toFixed(1) + " MB" : Math.round(b.byteLength / 1024) + " KB");
    const item = (title, sub, fn, file, type) => h("div", { class: "step", style: "display:flex;flex-direction:column;gap:8px" }, h("div", { class: "h" }, title), h("div", { class: "d" }, sub),
      h("button", { class: "btn primary", onclick: () => download(new Blob([o[fn]], { type }), file) }, `⬇ Download (${kb(o[fn])})`));
    w.append(h("div", { class: "card" }, h("h3", {}, "Downloads"), h("div", { class: "steps" },
      item("Journal report (.docx)", "Editable Word document: Times New Roman 12, double-spaced, APA 7 tables and figures.", "docx", "MLM_Report_APA.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
      item("Journal report (.pdf)", "The same report as a typeset PDF, ready to share with co-authors or supervisors.", "pdf", "MLM_Report_APA.pdf", "application/pdf"),
      item("All tables (.xlsx)", "Hypothesis tests, descriptives, correlations, every model, comparison, R², aggregation, EB means, simple slopes, DFBETAS.", "xlsx", "MLM_Tables.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
      item("Figures (.zip)", "Every figure as a 300-dpi PNG, greyscale and journal-ready.", "figs", "MLM_Figures.zip", "application/zip"),
      item("Model specification (.json)", "Reload it on page 3 to repeat the analysis on new data.", "spec", "mlm_model_spec.json", "application/json"))));
  }
  return w;
}

render();

</script>
</body>
</html>
