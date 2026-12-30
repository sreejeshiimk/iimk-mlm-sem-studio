/* IIMK MLM & SEM Studio — Multilevel SEM & CFA page.
   Statistics: lavaan (and semTools) in R, compiled to WebAssembly by webR, running in this browser tab.
   The R code is the same, unchanged, as the server edition (r/cfa.R, r/msem.R); r/common_web.R replaces only the file/exit plumbing.
   Nothing is uploaded: data stay in this tab. Every number shown comes from the R output object. */
const C = window.SEMCORE;
const APP_VERSION = "2.3.0";
const WEBR_URLS = ["https://webr.r-wasm.org/v0.6.1/webr.mjs", "https://webr.r-wasm.org/v0.6.0/webr.mjs"];   // pinned stable releases

/* ============================================================== small DOM helpers */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k === "value" && (tag === "input" || tag === "textarea" || tag === "select")) el.value = v;
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  const add = (c) => { if (c === null || c === undefined || c === false) return; if (Array.isArray(c)) c.forEach(add); else el.append(c instanceof Node ? c : document.createTextNode(String(c))); };
  kids.forEach(add);
  return el;
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function toast(msg, kind = "", ms = 3500) {
  const t = h("div", { class: "toast " + kind }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), ms);
}
async function guard(fn) {
  try { await fn(); } catch (e) { console.error(e); toast(e.message || String(e), "bad", 7000); }
  render();
}
function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: type || "text/plain;charset=utf-8" });
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
}
const enc = (s) => new TextEncoder().encode(s);
const dec = (b) => new TextDecoder().decode(b);
async function sha256(text) {
  try { const d = await crypto.subtle.digest("SHA-256", enc(text)); return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join(""); }
  catch { return "unavailable"; }
}
const uid = () => Math.random().toString(36).slice(2, 9);

/* ============================================================== state */
const S = {
  page: "data",
  tab: null, dataName: "", dataNote: "", sheets: null, rawFile: null, log: [],
  l2: null, l2name: "",
  cluster: "",
  mode: "msem",
  msem: blankMSEM(),
  cfa: blankCFA(),
  syn: { msem: { edited: false, text: "" }, cfa: { edited: false, text: "" } },
  result: null, resTab: "summary",
  busy: null,
  check: null,
  hyp: [],
};
function blankLevel() { return { factors: [], regs: [], covs: [] }; }
function blankMSEM() { return { within: blankLevel(), between: Object.assign(blankLevel(), { zero: [], zeroReason: "" }), equal: [], ctx: [], ind: [], mod: [], mcReps: 20000, estimator: "MLR", missing: "listwise" }; }
function blankCFA() { return { factors: [], rescov: [], estimator: "MLR", missing: "fiml", ordered: false, stdlv: false, group: "", invariance: false }; }

/* ============================================================== R engine (webR) */
const RT = { state: "loading", msg: "Starting R…", w: null, url: "", versions: {}, queue: Promise.resolve(), jobs: 0 };
function setR(state, msg) {
  RT.state = state; RT.msg = msg;
  const p = document.getElementById("rPill"); const t = document.getElementById("rText");
  if (p) { p.className = "pill " + (state === "ready" ? "ready" : state === "error" ? "error" : ""); t.textContent = msg; }
}
async function startR() {
  try {
    setR("loading", "Downloading R (first visit ≈ 30 MB)…");
    let mod = null, err = null;
    for (const u of WEBR_URLS) { try { mod = await import(u); RT.url = u; break; } catch (e) { err = e; } }
    if (!mod) throw new Error("Could not download R for the browser (webr.r-wasm.org). Check the internet connection or a firewall. " + (err ? err.message : ""));
    const w = new mod.WebR({});
    await w.init();
    setR("loading", "Installing lavaan and semTools…");
    await w.installPackages(["jsonlite", "lavaan", "semTools"], { quiet: true });
    await w.FS.mkdir("/iimk");
    for (const f of ["common_web.R", "cfa.R", "msem.R"]) {
      const r = await fetch("r/" + f, { cache: "no-cache" });
      if (!r.ok) throw new Error("Missing R script r/" + f);
      let t = await r.text();
      if (f !== "common_web.R" && t.startsWith("source(")) t = t.split("\n").slice(1).join("\n");
      await w.FS.writeFile("/iimk/" + f, enc(t));
    }
    await w.evalRVoid("suppressPackageStartupMessages({library(jsonlite); library(lavaan); library(semTools)})");
    const v = await (await w.evalR('c(R = R.version.string, lavaan = as.character(packageVersion("lavaan")), semTools = as.character(packageVersion("semTools")), jsonlite = as.character(packageVersion("jsonlite")))')).toJs();
    v.names.forEach((n, i) => (RT.versions[n] = v.values[i]));
    RT.w = w;
    setR("ready", `R ready · lavaan ${RT.versions.lavaan}`);
  } catch (e) {
    console.error(e);
    setR("error", "R could not start");
    RT.error = e.message || String(e);
  }
  render();
}
async function rReady() {
  while (RT.state === "loading") await new Promise(r => setTimeout(r, 300));
  if (RT.state !== "ready") throw new Error("R is not available: " + (RT.error || "unknown error"));
  return RT.w;
}
/* Run one of the allowed scripts on a job folder; serialised (one job at a time). */
function rRun(script, input, table, cols) {
  if (!["cfa.R", "msem.R"].includes(script)) return Promise.reject(new Error("Unknown script"));
  const job = RT.queue.then(async () => {
    const w = await rReady();
    const dir = `/job${++RT.jobs}`;
    await w.FS.mkdir(dir);
    await w.FS.writeFile(dir + "/input.json", enc(JSON.stringify(input)));
    if (table) await w.FS.writeFile(dir + "/data.csv", enc(C.toCSV(table, cols)));
    await w.evalRVoid(`local({ JOB_DIR <- "${dir}"; source("/iimk/common_web.R", local = TRUE); source("/iimk/${script}", local = TRUE) })`);
    const out = JSON.parse(dec(await w.FS.readFile(dir + "/output.json")));
    if (out.warnings == null) out.warnings = []; else if (!Array.isArray(out.warnings)) out.warnings = [String(out.warnings)];  // a single message may arrive as a string
    try { await w.evalRVoid(`unlink("${dir}", recursive = TRUE)`); } catch { /* ignore */ }
    return out;
  });
  RT.queue = job.catch(() => null);
  return job;
}
async function rDataset(name) {
  const w = await rReady();
  if (!["HolzingerSwineford1939", "Demo.twolevel"].includes(name)) throw new Error("Unknown dataset");
  await w.evalRVoid(`write.csv(lavaan::${name}, "/tmp/${name}.csv", row.names = FALSE, na = "")`);
  const p = C.parseDelimited(dec(await w.FS.readFile(`/tmp/${name}.csv`)));
  return C.tableFromRows(p.header, p.rows);
}

/* ============================================================== data */
function setData(tab, name, note, cluster) {
  S.tab = tab; S.dataName = name; S.dataNote = note || ""; S.log = []; S.result = null; S.hyp = [];
  S.cluster = cluster && tab.names.includes(cluster) ? cluster : "";
  S.msem = blankMSEM(); S.cfa = blankCFA(); S.syn.msem = { edited: false, text: "" }; S.syn.cfa = { edited: false, text: "" };
}
async function readFileTable(file, sheet) {
  const name = file.name.toLowerCase();
  if (/\.(xlsx|xlsm|xls)$/.test(name)) {
    if (!window.XLSX) throw new Error("The Excel reader did not load (cdnjs.cloudflare.com). Save the sheet as CSV and upload that instead.");
    const wb = window.XLSX.read(await file.arrayBuffer(), { type: "array" });
    const sh = sheet && wb.SheetNames.includes(sheet) ? sheet : wb.SheetNames[0];
    const rows = window.XLSX.utils.sheet_to_json(wb.Sheets[sh], { header: 1, raw: true, defval: "" });
    const body = rows.slice(1).filter(r => r.some(c => c !== "" && c !== null));
    return { tab: C.tableFromRows(rows[0].map(String), body.map(r => r.map(c => (c === null ? "" : String(c))))), sheets: wb.SheetNames, sheet: sh };
  }
  const text = await file.text();
  const p = C.parseDelimited(text);
  const decimalComma = p.delim === ";" && /\d,\d/.test(text.slice(0, 20000));
  return { tab: C.tableFromRows(p.header, p.rows, decimalComma), sheets: null };
}
/* Konkan Fresh case: associate survey + supervisor ratings merged with store records. ready = also the case's preparation steps. */
async function loadKonkan(ready) {
  const get = async (u) => { const r = await fetch(u); if (!r.ok) throw new Error("Could not load " + u); return r.text(); };
  const [a, b] = await Promise.all([get("data/konkan_associates.csv"), get("data/konkan_stores.csv")]);
  const p1 = C.parseDelimited(a), p2 = C.parseDelimited(b);
  const m = C.mergeLevel2(C.tableFromRows(p1.header, p1.rows), C.tableFromRows(p2.header, p2.rows), "Store_ID");
  const t = m.table, log = ["Level-2 file konkan_stores.csv merged on Store_ID (many-to-one)"];
  if (ready) {
    const add = (name, vals) => { t.cols[name] = vals; t.types[name] = "num"; t.names.push(name); };
    add("PS3r", t.cols.PS3.map(v => v === null ? null : 8 - v)); log.push("PS3r = 8 − PS3");
    for (const [v, nm] of [["Service_Leadership", "SL_c"], ["Workload_Pressure", "WL_c"]]) {
      const cm = C.clusterLevelMean(t.cols[v], t.cols.Store_ID);
      add(nm, t.cols[v].map(x => x === null ? null : x - cm.mean)); log.push(`${nm} = ${v} − ${Number(cm.mean.toPrecision(4))} (mean over ${cm.J} stores)`);
    }
    add("SLxWL", t.cols.SL_c.map((x, i) => x === null || t.cols.WL_c[i] === null ? null : x * t.cols.WL_c[i])); log.push("SLxWL = SL_c × WL_c");
  }
  return { t, log };
}
function numericVars() { return S.tab ? S.tab.names.filter(n => S.tab.types[n] === "num" && n !== S.cluster) : []; }
let L2CACHE = { key: "", set: new Set() };
function level2Vars() {
  if (!S.tab || !S.cluster) return new Set();
  const key = S.cluster + "|" + S.tab.names.join(",") + "|" + S.log.length;
  if (L2CACHE.key !== key) L2CACHE = { key, set: new Set(numericVars().filter(v => !C.variesWithin(S.tab.cols[v], S.tab.cols[S.cluster]))) };
  return L2CACHE.set;
}
function suggestCluster(tab) {
  const cands = tab.names.filter(n => /(^|_)(id|cluster|group|team|branch|school|class|firm)(_?id)?$/i.test(n) || /_ID$/.test(n));
  for (const n of cands) {
    const k = new Set(tab.cols[n].filter(v => v !== null).map(String)).size;
    if (k >= 2 && k <= tab.n / 2) return n;
  }
  return "";
}

/* ============================================================== model building */
function specCFA() {
  const f = S.cfa.factors.filter(x => x.name && x.items.length);
  return { factors: f.map(x => ({ name: x.name.trim(), items: x.items.slice() })), residual_covs: S.cfa.rescov.filter(r => r.a && r.b && r.a !== r.b).map(r => [r.a, r.b]) };
}
function levelSpec(L) {
  return {
    factors: L.factors.filter(x => x.name && x.items.length).map(x => ({ name: x.name.trim(), items: x.items.slice() })),
    regressions: L.regs.filter(r => r.y && r.xs.length).map(r => [r.y, r.xs.filter(x => x !== r.y)]).filter(r => r[1].length),
    covariances: L.covs.filter(c => c.a && c.b && c.a !== c.b).map(c => [c.a, c.b]),
  };
}
function eqPairs() {   // (within factor, between factor) pairs with identical indicator lists
  const W = levelSpec(S.msem.within).factors, B = levelSpec(S.msem.between).factors;
  const out = [];
  for (const a of W) for (const b of B) if (a.items.join("|") === b.items.join("|")) out.push([a.name, b.name]);
  return out;
}
function specMSEM() {
  const M = S.msem;
  const within = levelSpec(M.within), between = levelSpec(M.between);
  between.zero_residuals = M.between.zero.filter(v => between.factors.some(f => f.items.includes(v)));
  const equal_loadings = eqPairs().filter(([a, b]) => M.equal.includes(a + "|" + b));
  const contextual = M.ctx.filter(c => c.w && c.b).map(c => { const [yw, xw] = c.w.split("|"); const [yb, xb] = c.b.split("|"); return [yw, xw, yb, xb]; });
  const indirect = M.ind.filter(r => r.x && r.m && r.y).map(r => [r.level, r.x, r.m, r.y]);
  const moderated = (M.mod || []).filter(r => r.x && r.xw && r.m && r.y && r.values.length).map(r => [r.level, r.x, r.xw, r.m, r.y, r.values.slice()]);
  return { within, between, contextual, indirect, equal_loadings, moderated };
}
function modValueLabels() {
  const out = {}; let i = 0;
  for (const r of (S.msem.mod || [])) { if (!(r.x && r.xw && r.m && r.y && r.values.length)) continue; i++; if (r.labels && r.labels.length === r.values.length && r.labels.every(Boolean)) out[i] = r.labels.slice(); }
  return out;
}
function hasPath(level, y, x) { return level.regressions.some(([yy, xs]) => yy === y && xs.includes(x)); }
/* Checks before running: problems block the run; notes are advice. */
function preChecks() {
  const probs = [], notes = [];
  if (!S.tab) { probs.push("Load data first (step 1)."); return { probs, notes }; }
  if (S.mode === "msem") {
    if (!S.cluster) probs.push("Choose the cluster (group) identifier on the Data page.");
    const sp = specMSEM();
    probs.push(...C.checkSpec(sp, true));
    if (!sp.within.factors.length && !sp.within.regressions.length && !sp.within.covariances.length) probs.push("The within level (level 1) is empty: add at least one factor or regression.");
    if (!sp.between.factors.length && !sp.between.regressions.length && !sp.between.covariances.length) probs.push("The between level (level 2) is empty: add at least one factor or regression.");
    const l2 = level2Vars();
    const used1 = new Set();
    sp.within.factors.forEach(f => f.items.forEach(v => used1.add(v)));
    sp.within.regressions.forEach(([y, xs]) => [y, ...xs].forEach(v => used1.add(v)));
    sp.within.covariances.forEach(([a, b]) => { used1.add(a); used1.add(b); });
    for (const v of used1) if (l2.has(v)) probs.push(`'${v}' does not vary within clusters (a Level-2 variable): use it only at the between level.`);
    for (const [yw, xw, yb, xb] of sp.contextual) {
      if (!hasPath(sp.within, yw, xw) || !hasPath(sp.between, yb, xb)) probs.push("Each contextual effect needs its within and between regression paths in the model.");
    }
    for (const [lvl, x, m, y] of sp.indirect) {
      const L = lvl === "1" ? sp.within : sp.between;
      if (!hasPath(L, m, x) || !hasPath(L, y, m)) probs.push(`Indirect effect ${x} → ${m} → ${y}: add the regressions ${m} ~ ${x} and ${y} ~ ${m} at the ${lvl === "1" ? "within" : "between"} level first.`);
    }
    for (const [lvl, x, xw, m, y] of sp.moderated) {
      const L = lvl === "1" ? sp.within : sp.between;
      if (!hasPath(L, m, x) || !hasPath(L, m, xw) || !hasPath(L, y, m)) probs.push(`Moderated mediation ${x} → ${m} → ${y}: add the regressions ${m} ~ ${x} + ${xw} and ${y} ~ ${m} at the ${lvl === "1" ? "within" : "between"} level first.`);
    }
    (S.msem.mod || []).forEach(r => { if (r.x && !r.values.length) probs.push(`Give at least one moderator value for ${r.x} → ${r.m} → ${r.y}.`); });
    if (sp.between.zero_residuals.length && !S.msem.between.zeroReason.trim()) probs.push("Give a reason for fixing between-level residual variances at zero (it is reported with the results).");
    const pairs = eqPairs();
    for (const [a, b] of pairs) if (!S.msem.equal.includes(a + "|" + b)) notes.push(`${a} and ${b} have the same indicators. Constraining their loadings to be equal (cross-level invariance) is usually needed before within and between effects are compared.`);
    if (S.cluster) { const cs = C.clusterSummary(S.tab.cols[S.cluster]); if (cs.J < 50) notes.push(`${cs.J} clusters: between-level estimates and SRMR (between) may be unstable; 50 or more clusters are often recommended.`); }
  } else {
    const sp = specCFA();
    if (!sp.factors.length) probs.push("Define at least one factor with its indicators.");
    probs.push(...C.checkSpec(sp, false));
    S.cfa.rescov.forEach(r => { if (r.a && r.b && !r.reason.trim()) probs.push(`Give a reason for the residual covariance ${r.a} ~~ ${r.b} (it is reported with the results).`); });
    if (S.cfa.invariance && !S.cfa.group) probs.push("Choose a grouping variable for the invariance test.");
    if (S.cfa.ordered && S.cfa.estimator !== "WLSMV") probs.push("Ordinal items need the WLSMV estimator.");
    const all = sp.factors.flatMap(f => f.items);
    const dup = all.filter((v, i) => all.indexOf(v) !== i);
    if (dup.length) notes.push(`Cross-loading: ${[...new Set(dup)].join(", ")} load(s) on more than one factor.`);
  }
  return { probs, notes };
}
function currentSyntax() {
  const s = S.syn[S.mode];
  if (s.edited) return s.text;
  try { return S.mode === "msem" ? C.buildMSEM(specMSEM()) : C.buildCFA(specCFA()); }
  catch (e) { return "# " + e.message; }
}
function usedColumns(syntax) {
  const toks = new Set((syntax.replace(/#[^\n]*/g, "").match(new RegExp(C.IDENT, "g")) || []));
  const cols = S.tab.names.filter(n => toks.has(n));
  if (S.mode === "msem" && S.cluster && !cols.includes(S.cluster)) cols.push(S.cluster);
  if (S.mode === "cfa" && S.cfa.group && !cols.includes(S.cfa.group)) cols.push(S.cfa.group);
  return cols;
}
async function runModel() {
  const syntax = currentSyntax();
  const pre = preChecks();
  const extra = S.syn[S.mode].edited ? [] : pre.probs;
  const val = C.validateSyntax(syntax, S.tab.names, S.mode === "msem");
  if (extra.length || val.length) throw new Error("Fix the problems listed under the model first.");
  const cols = usedColumns(syntax);
  const nonNum = cols.filter(c => S.tab.types[c] !== "num" && c !== S.cluster && c !== S.cfa.group);
  if (nonNum.length) throw new Error(`These variables are text, not numbers: ${nonNum.join(", ")}. Recode them on the Data page.`);
  let input, script;
  if (S.mode === "msem") {
    script = "msem.R";
    input = { model: syntax, cluster: S.cluster, estimator: S.msem.estimator, missing: S.msem.missing, mc_reps: S.syn.msem.edited || /:=/.test(syntax) ? Number(S.msem.mcReps) || 0 : 0, mc_seed: 20261230 };
    const sp = specMSEM(), ms = C.measurementSpec(sp);
    if (ms && !S.syn.msem.edited) input.measurement_model = C.buildMSEM(ms);     // hand-edited syntax: no automatic measurement model
    input.screen = C.screenSpec(sp, S.tab.names);
  } else {
    script = "cfa.R";
    const sp = specCFA();
    const factors = {}; sp.factors.forEach(f => (factors[f.name] = f.items));
    input = { model: syntax, estimator: S.cfa.estimator, missing: S.cfa.missing, std_lv: S.cfa.stdlv, factors,
      ordered: S.cfa.ordered ? [...new Set(sp.factors.flatMap(f => f.items))] : [], group: S.cfa.group || "", invariance: !!(S.cfa.group && S.cfa.invariance) };
  }
  S.busy = { msg: S.mode === "msem" ? "Estimating the two-level model with lavaan…" : "Estimating the factor model with lavaan…", t0: Date.now() };
  render();
  const t0 = performance.now();
  let out;
  try { out = await rRun(script, input, S.tab, cols); } finally { S.busy = null; }
  const csv = C.toCSV(S.tab, cols);
  S.result = {
    mode: S.mode, out, syntax, input, cols, dataName: S.dataName, n_rows: S.tab.n, seconds: (performance.now() - t0) / 1000,
    when: new Date().toISOString(), data_sha256: await sha256(csv), syntax_sha256: await sha256(syntax), versions: Object.assign({}, RT.versions),
    reasons: S.mode === "msem" ? (S.msem.between.zero.length ? { zero_residuals: S.msem.between.zeroReason } : {}) : { residual_covariances: S.cfa.rescov.filter(r => r.a && r.b).map(r => `${r.a} ~~ ${r.b}: ${r.reason}`) },
    log: S.log.slice(), edited: S.syn[S.mode].edited,
    defined_labels: S.mode === "msem" && !S.syn.msem.edited ? C.definedDescriptions(specMSEM(), modValueLabels()) : {},
    desc: describeUsed(cols),
  };
  S.resTab = "summary";
  if (out.status === "ok") { S.page = "results"; toast(`Model estimated in ${S.result.seconds.toFixed(1)} s.`, "ok"); }
  else toast("lavaan reported a problem: see below.", "bad", 6000);
}

/* descriptives of the analysed columns; Level-2 variables are described over clusters (each cluster once) */
function describeUsed(cols) {
  const out = [], l2 = level2Vars(), syn = currentSyntax();
  const order = (c) => { const i = syn.search(new RegExp("\\b" + c.replace(".", "\\.") + "\\b")); return i < 0 ? 1e9 : i; };
  for (const c of cols.slice().sort((a, b) => order(a) - order(b))) {
    if (c === S.cluster || S.tab.types[c] !== "num") continue;
    const isL2 = S.mode === "msem" && l2.has(c);
    const d = C.describe(isL2 ? C.clusterValues(S.tab.cols[c], S.tab.cols[S.cluster]) : S.tab.cols[c]);
    out.push({ name: c, level: isL2 ? 2 : 1, n: d.n, mean: d.mean, sd: d.sd, min: d.min, max: d.max });
  }
  return out;
}

/* ============================================================== hypotheses (evaluated against the estimates; never edited by the software) */
function hypOptions(res) {
  const o = res.out, opts = [];
  o.params.filter(p => p.op === "~").forEach(p => opts.push([`~|${p.level ?? ""}|${p.lhs}|${p.rhs}`, `${p.level ? "Level " + p.level + ": " : ""}${p.rhs} → ${p.lhs}`]));
  definedRows(res).forEach(d => opts.push([`:=|${d.name}`, d.label]));
  return opts;
}
function hypEval(res, hy) {
  const o = res.out;
  if (!hy.param) return null;
  const [op, ...rest] = hy.param.split("|");
  let est, lo, hi, pv, how;
  if (op === ":=") {
    const d = definedRows(res).find(x => x.name === rest[0]); if (!d) return null;
    est = d.p.est; lo = d.lo; hi = d.hi; pv = d.p.pvalue; how = d.mc ? "Monte Carlo 95% CI" : "95% CI";
  } else {
    const [lvl, lhs, rhs] = rest;
    const p = o.params.find(x => x.op === "~" && x.lhs === lhs && x.rhs === rhs && String(x.level ?? "") === lvl); if (!p) return null;
    est = p.est; lo = p["ci.lower"]; hi = p["ci.upper"]; pv = p.pvalue; how = "95% CI";
  }
  const ok = hy.dir === "+" ? lo > 0 : hy.dir === "-" ? hi < 0 : (lo > 0 || hi < 0);
  return { est, lo, hi, pv, ok, evidence: `${apaN(est, 3)}, ${how} [${apaN(lo, 3)}, ${apaN(hi, 3)}]${pv !== null && pv !== undefined ? ", p " + (apaP(pv).startsWith("<") ? "" : "= ") + apaP(pv) : ""}` };
}
const KONKAN_HYP = () => [
  { id: uid(), code: "H1", text: "Store service leadership is positively related to store service climate.", param: "~|2|SCb|SL_c", dir: "+" },
  { id: uid(), code: "H2", text: "Store service leadership is positively related to store psychological safety.", param: "~|2|PSb|SL_c", dir: "+" },
  { id: uid(), code: "H3", text: "Service climate mediates the relationship between service leadership and store customer-oriented behaviour.", param: ":=|indirect_b1", dir: "+" },
  { id: uid(), code: "H4", text: "Psychological safety mediates the relationship between service leadership and store customer-oriented behaviour.", param: ":=|indirect_b2", dir: "+" },
  { id: uid(), code: "H5a", text: "Workload pressure weakens the relationship between service leadership and service climate.", param: "~|2|SCb|SLxWL", dir: "-" },
  { id: uid(), code: "H5b", text: "Workload pressure weakens the relationship between service leadership and psychological safety.", param: "~|2|PSb|SLxWL", dir: "-" },
  { id: uid(), code: "H6a", text: "The indirect effect through service climate is weaker in stores with higher workload pressure (moderated mediation).", param: ":=|index_modmed_b1", dir: "-" },
  { id: uid(), code: "H6b", text: "The indirect effect through psychological safety is weaker in stores with higher workload pressure (moderated mediation).", param: ":=|index_modmed_b2", dir: "-" },
];
function hypEditor(res) {
  const opts = hypOptions(res), box = h("div", { class: "card" }, h("h3", {}, "Hypotheses"),
    h("p", { class: "sub" }, "Link each hypothesis to the parameter that tests it and its expected sign. A hypothesis is marked supported when the 95% confidence interval (Monte Carlo for defined effects) excludes zero in the expected direction. The tests appear in the report."));
  S.hyp.forEach((hy, i) => {
    const ev = hypEval(res, hy);
    box.append(h("div", { class: "pair-row six", style: "grid-template-columns:70px 2.4fr 1.6fr 90px 1.4fr 110px auto" },
      h("label", { class: "f" }, "Label", h("input", { type: "text", value: hy.code, onchange: e => { hy.code = e.target.value; render(); } })),
      h("label", { class: "f" }, "Statement", h("input", { type: "text", value: hy.text, onchange: e => { hy.text = e.target.value; render(); } })),
      h("label", { class: "f" }, "Tested by", selectEl(opts, hy.param, v => { hy.param = v; render(); }, "— choose —")),
      h("label", { class: "f" }, "Sign", selectEl([["+", "positive"], ["-", "negative"], ["0", "non-zero"]], hy.dir, v => { hy.dir = v; render(); })),
      h("div", { class: "f" }, h("div", { class: "lab" }, "Estimate"), h("div", { style: "font-size:.86rem" }, ev ? ev.evidence : "—")),
      h("div", {}, ev ? h("span", { class: "tag " + (ev.ok ? "good" : "poor") }, ev.ok ? "Supported" : "Not supported") : ""),
      h("button", { class: "btn ghost small", onclick: () => { S.hyp.splice(i, 1); render(); } }, "Remove")));
  });
  box.append(h("button", { class: "btn small", onclick: () => { S.hyp.push({ id: uid(), code: "H" + (S.hyp.length + 1), text: "", param: "", dir: "+" }); render(); } }, "+ Add hypothesis"));
  return box;
}

/* ============================================================== presets */
const KONKAN_SPEC = (sd) => {
  const SC = ["SC1", "SC2", "SC3", "SC4"], PS = ["PS1", "PS2", "PS3r", "PS4"], COB = ["COB1", "COB2", "COB3", "COB4"];
  const m = blankMSEM();
  m.within.factors = [{ id: uid(), name: "SCw", items: SC.slice() }, { id: uid(), name: "PSw", items: PS.slice() }, { id: uid(), name: "COBw", items: COB.slice() }];
  m.within.regs = [{ id: uid(), y: "COBw", xs: ["SCw", "PSw"] }];
  m.within.covs = [{ id: uid(), a: "SCw", b: "PSw" }];
  m.between.factors = [{ id: uid(), name: "SCb", items: SC.slice() }, { id: uid(), name: "PSb", items: PS.slice() }, { id: uid(), name: "COBb", items: COB.slice() }];
  m.between.regs = [{ id: uid(), y: "SCb", xs: ["SL_c", "WL_c", "SLxWL"] }, { id: uid(), y: "PSb", xs: ["SL_c", "WL_c", "SLxWL"] }, { id: uid(), y: "COBb", xs: ["SCb", "PSb", "SL_c"] }];
  m.between.covs = [{ id: uid(), a: "SCb", b: "PSb" }];
  m.between.zero = SC.concat(PS, COB);
  m.between.zeroReason = "Store-level residual variances of the items were estimated at or slightly below zero; they are fixed at zero so that the store-level factors carry all shared store variance (a common, admissible specification with few items per factor).";
  m.equal = ["SCw|SCb", "PSw|PSb", "COBw|COBb"];
  m.ind = [{ id: uid(), level: "2", x: "SL_c", m: "SCb", y: "COBb" }, { id: uid(), level: "2", x: "SL_c", m: "PSb", y: "COBb" }];
  const labs = ["low workload pressure (−1 SD)", "high workload pressure (+1 SD)"];
  m.mod = [{ id: uid(), level: "2", x: "SL_c", xw: "SLxWL", m: "SCb", y: "COBb", values: [-sd, sd], labels: labs.slice() },
           { id: uid(), level: "2", x: "SL_c", xw: "SLxWL", m: "PSb", y: "COBb", values: [-sd, sd], labels: labs.slice() }];
  m.estimator = "MLR"; m.missing = "listwise"; m.mcReps = 20000;
  return m;
};
const KONKAN_CFA_SPEC = () => {
  const c = blankCFA();
  c.factors = [{ id: uid(), name: "SC", items: ["SC1", "SC2", "SC3", "SC4"] }, { id: uid(), name: "PS", items: ["PS1", "PS2", "PS3r", "PS4"] }, { id: uid(), name: "COB", items: ["COB1", "COB2", "COB3", "COB4"] }];
  c.estimator = "MLR"; c.missing = "fiml";
  return c;
};
async function preset(kind) {
  const { t, log } = await loadKonkan(kind !== "konkan_raw");
  setData(t, kind === "konkan_raw" ? "Konkan Fresh — associates merged with store records (raw)" : "Konkan Fresh — associates merged with store records (analysis-ready)",
    "2,870 store associates in 150 Konkan Fresh supermarkets (fictional, simulated). Associates rated service climate (SC) and psychological safety (PS); supervisors rated customer-oriented behaviour (COB). Store records add service leadership (SL), workload pressure (WL) and a mystery-shopper score.", "Store_ID");
  S.log = log;
  if (kind === "konkan") { const sd = C.describe(C.clusterValues(t.cols.Workload_Pressure, t.cols.Store_ID)).sd; S.mode = "msem"; S.msem = KONKAN_SPEC(sd); S.hyp = KONKAN_HYP(); }
  else if (kind === "konkan_cfa") { S.mode = "cfa"; S.cfa = KONKAN_CFA_SPEC(); }
  else S.mode = "msem";
}

/* ============================================================== rendering: shell */
const PAGES = [
  ["data", "1", "Data"], ["model", "2", "Model"], ["results", "3", "Results"], ["export", "4", "Report & export"],
  ["sep"], ["check", "✓", "Check calculations"], ["guide", "?", "Guide"],
];
function render() {
  const nav = document.getElementById("nav"); nav.innerHTML = "";
  for (const p of PAGES) {
    if (p[0] === "sep") { nav.append(h("li", { class: "sep" })); continue; }
    const [id, num, label] = p;
    const disabled = (id === "model" && !S.tab) || ((id === "results" || id === "export") && !(S.result && S.result.out.status === "ok"));
    const done = (id === "data" && S.tab) || (id === "model" && S.result) || (id === "results" && S.result && S.result.out.status === "ok");
    nav.append(h("li", {}, h("button", { class: (S.page === id ? "active " : "") + (done && S.page !== id ? "done" : ""), disabled: disabled || null, onclick: () => { S.page = id; render(); window.scrollTo(0, 0); } }, h("span", { class: "num" }, num), label)));
  }
  const st = document.getElementById("railStatus"); st.innerHTML = "";
  st.append(
    h("div", {}, h("b", {}, "Data: "), S.tab ? `${S.tab.n.toLocaleString()} rows × ${S.tab.names.length} columns` : "none"),
    h("div", {}, h("b", {}, "Cluster: "), S.cluster || "—"),
    h("div", {}, h("b", {}, "Model: "), S.mode === "msem" ? "two-level SEM" : "CFA"),
    h("div", {}, h("b", {}, "R: "), RT.state === "ready" ? `${RT.versions.R?.replace("R version ", "") || ""}, lavaan ${RT.versions.lavaan}` : RT.msg),
  );
  const page = document.getElementById("page"); page.innerHTML = "";
  const fn = { data: pData, model: pModel, results: pResults, export: pExport, check: pCheck, guide: pGuide }[S.page] || pData;
  try { page.append(fn()); }
  catch (e) { console.error(e); page.append(h("div", { class: "alert bad" }, h("b", {}, "This page could not be displayed. "), String(e && e.message || e), " Your data and model are kept; go back to the previous step and try again.")); }
  page.append(h("p", { class: "foot" }, `IIM Kozhikode MLM & SEM Studio ${APP_VERSION} · Prof. Sreejesh S. · Estimation by lavaan (Rosseel, 2012) in R via webR · data never leave this browser tab.`));
  const ov = document.getElementById("overlay"); if (ov) ov.remove();
  if (S.busy) {
    const secs = h("span", {}, "0");
    const box = h("div", { class: "overlay", id: "overlay" }, h("div", { class: "box" }, h("div", { style: "margin-bottom:12px" }, h("span", { class: "spin dark", style: "width:28px;height:28px" })),
      h("b", {}, S.busy.msg), h("p", { class: "muted" }, "Elapsed: ", secs, " s. Two-level models on large data can take a minute; please keep this tab open.")));
    document.body.append(box);
    const t0 = S.busy.t0; const iv = setInterval(() => { if (!document.body.contains(box)) return clearInterval(iv); secs.textContent = Math.round((Date.now() - t0) / 1000); }, 500);
  }
}
const head = (kicker, title, text) => h("div", { class: "page-head" }, h("div", { class: "kicker" }, kicker), h("h2", {}, title), text ? h("p", {}, text) : null);
function rGate() {
  if (RT.state === "ready") return null;
  if (RT.state === "error") return h("div", { class: "alert bad" }, h("b", {}, "R could not start in this browser. "), RT.error || "", " Reload the page to try again. A current Chrome, Edge, Firefox or Safari on a computer is recommended.");
  return h("div", { class: "alert info" }, h("span", { class: "spin dark" }), " ", RT.msg, " You can load data meanwhile; estimation becomes available when R is ready.");
}
function dropzone(label, accept, onFile) {
  const inp = h("input", { type: "file", accept, onchange: (e) => e.target.files[0] && onFile(e.target.files[0]) });
  const z = h("label", { class: "drop" }, inp, h("b", {}, label), h("div", { class: "muted", style: "font-size:.85rem;margin-top:4px" }, "CSV, TSV or Excel · click or drop a file here"));
  z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("over"); });
  z.addEventListener("dragleave", () => z.classList.remove("over"));
  z.addEventListener("drop", (e) => { e.preventDefault(); z.classList.remove("over"); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); });
  return z;
}
function table(headers, rows, opts = {}) {
  const num = opts.num || [];
  const t = h("table", { class: "t" }, opts.caption ? h("caption", {}, opts.caption) : null,
    h("thead", {}, h("tr", {}, headers.map((x, i) => h("th", { class: num.includes(i) ? "n" : null }, x)))),
    h("tbody", {}, rows.map(r => r.__sec ? h("tr", { class: "sec" }, h("td", { colspan: headers.length }, r.__sec))
      : h("tr", { class: r.__flag ? "flag" : null }, (r.cells || r).map((c, i) => h("td", { class: num.includes(i) ? "n" : null }, c))))));
  return h("div", { class: "tbl-wrap" }, t);
}
function selectEl(options, value, onchange, placeholder) {
  return h("select", { onchange: (e) => onchange(e.target.value) },
    placeholder !== undefined ? h("option", { value: "" }, placeholder) : null,
    options.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h("option", { value: v, selected: v === value || null }, l); }));
}
function chips(options, selected, onToggle, l2set) {
  return h("div", { class: "chips" }, options.map(v => h("button", { type: "button", class: "chip" + (selected.includes(v) ? " on" : "") + (l2set && l2set.has(v) ? " l2" : ""), title: l2set && l2set.has(v) ? "Constant within clusters (Level-2 variable)" : null, onclick: () => { onToggle(v); render(); } }, v)));
}
const toggle = (arr, v) => { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); };

/* ============================================================== page: data */
function pData() {
  const w = h("div");
  w.append(head("Step 1", "Data", "Everything runs in this browser tab: the data are not uploaded anywhere."));
  const gate = rGate(); if (gate) w.append(gate);
  const c1 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "1"), "Choose the data"));
  c1.append(h("div", { class: "grid g2" },
    dropzone("Upload your data file", ".csv,.tsv,.txt,.xlsx,.xlsm,.xls", (f) => guard(async () => {
      const r = await readFileTable(f);
      setData(r.tab, f.name + (r.sheet ? ` [${r.sheet}]` : ""), "", suggestCluster(r.tab));
      S.rawFile = f; S.sheets = r.sheets;
      toast(`Loaded ${f.name}: ${r.tab.n.toLocaleString()} rows, ${r.tab.names.length} columns.`, "ok");
    })),
    h("div", {}, h("div", { style: "font-weight:700;margin-bottom:8px" }, "…or open the example case: Konkan Fresh"),
      h("div", { style: "display:flex;flex-direction:column;gap:8px" },
        h("button", { class: "btn", onclick: () => guard(() => preset("konkan_raw")) }, "Konkan Fresh — raw data (prepare it yourself)"),
        h("button", { class: "btn", onclick: () => guard(() => preset("konkan")) }, "Konkan Fresh — analysis-ready, with the case model and hypotheses"),
        h("button", { class: "btn", onclick: () => guard(() => preset("konkan_cfa")) }, "Konkan Fresh — measurement model (CFA, one level)")),
      h("p", { class: "muted", style: "font-size:.84rem;margin:.6rem 0 0" }, "2,870 associates in 150 stores (fictional, simulated). ", h("a", { href: "case-konkan.html" }, "Read the case"), "."))));
  if (S.sheets && S.sheets.length > 1 && S.rawFile) {
    let sel = S.dataName.match(/\[(.+)\]$/)?.[1] || S.sheets[0];
    c1.append(h("div", { class: "row", style: "margin-top:12px" }, h("label", { class: "f", style: "max-width:280px" }, "Excel sheet", selectEl(S.sheets, sel, v => (sel = v))),
      h("button", { class: "btn", onclick: () => guard(async () => { const r = await readFileTable(S.rawFile, sel); const sh = S.sheets; setData(r.tab, S.rawFile.name + ` [${r.sheet}]`, "", suggestCluster(r.tab)); S.sheets = sh; }) }, "Use this sheet")));
  }
  w.append(c1);
  if (!S.tab) return w;

  // Level-2 merge
  const c2 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "2"), "Add a Level-2 file (optional)"),
    h("p", { class: "sub" }, "One row per cluster (e.g. branch records). Matched to every individual through a key column; the key must be unique in this file."));
  c2.append(dropzone("Upload the Level-2 file", ".csv,.tsv,.txt,.xlsx,.xlsm,.xls", (f) => guard(async () => { const r = await readFileTable(f); S.l2 = r.tab; S.l2name = f.name; })));
  if (S.l2) {
    const common = S.l2.names.filter(n => S.tab.names.includes(n));
    let key = common.includes(S.cluster) ? S.cluster : common[0] || "";
    c2.append(h("div", { class: "row", style: "margin-top:12px" },
      h("label", { class: "f", style: "max-width:260px" }, `Key column (in both files) — ${S.l2name}`, selectEl(common, key, v => (key = v), common.length ? undefined : "no common column")),
      h("button", { class: "btn primary", disabled: !common.length || null, onclick: () => guard(async () => {
        const m = C.mergeLevel2(S.tab, S.l2, key);
        S.tab = m.table; S.log.push(`Merged ${S.l2name} by ${key}: added ${m.added.join(", ") || "no new columns"}.`);
        if (!S.cluster) S.cluster = key;
        toast(`Added ${m.added.length} column(s). ${m.unmatched ? m.unmatched + " rows had no match (left missing)." : "Every row matched."}`, m.unmatched ? "" : "ok", 6000);
        if (m.clashes.length) toast(`Skipped columns already in the Level-1 file: ${m.clashes.join(", ")}.`, "", 6000);
        S.l2 = null;
      }) }, "Merge")));
  }
  w.append(c2);

  // overview & cluster
  const tab = S.tab, nums = tab.names.filter(n => tab.types[n] === "num");
  let missingCells = 0; tab.names.forEach(n => tab.cols[n].forEach(v => { if (v === null) missingCells++; }));
  const c3 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "3"), "Overview and the cluster identifier"));
  if (S.dataNote) c3.append(h("div", { class: "alert info" }, h("b", {}, S.dataName + ". "), S.dataNote));
  c3.append(h("div", { class: "metrics" },
    h("div", { class: "metric" }, h("div", { class: "k" }, "Rows"), h("div", { class: "v" }, tab.n.toLocaleString())),
    h("div", { class: "metric" }, h("div", { class: "k" }, "Columns"), h("div", { class: "v" }, tab.names.length), h("div", { class: "s" }, `${nums.length} numeric`)),
    h("div", { class: "metric" }, h("div", { class: "k" }, "Missing cells"), h("div", { class: "v" }, missingCells.toLocaleString()), h("div", { class: "s" }, `${(100 * missingCells / Math.max(1, tab.n * tab.names.length)).toFixed(1)}%`)),
    S.cluster ? (() => { const cs = C.clusterSummary(tab.cols[S.cluster]); return h("div", { class: "metric" }, h("div", { class: "k" }, "Clusters"), h("div", { class: "v" }, cs.J), h("div", { class: "s" }, `size ${cs.min}–${cs.max} (mean ${cs.mean.toFixed(1)})`)); })() : null));
  c3.append(h("div", { class: "row" }, h("label", { class: "f", style: "max-width:320px" }, "Cluster (group) identifier — needed for multilevel SEM",
    selectEl(tab.names, S.cluster, v => { S.cluster = v; S.result = null; render(); }, "— none (single-level CFA only) —"))));
  if (S.cluster) {
    const cs = C.clusterSummary(tab.cols[S.cluster]);
    const msgs = [];
    if (cs.missing) msgs.push(`${cs.missing} rows have no cluster ID and will be dropped in two-level models.`);
    if (cs.singletons) msgs.push(`${cs.singletons} cluster(s) have a single member: they inform the between level only.`);
    if (cs.J < 30) msgs.push(`Only ${cs.J} clusters: too few for most two-level SEMs.`);
    if (msgs.length) c3.append(h("div", { class: "alert warn" }, h("ul", {}, msgs.map(m => h("li", {}, m)))));
  } else {
    const sug = suggestCluster(tab);
    if (sug) c3.append(h("p", { class: "muted" }, "Suggested: ", h("button", { class: "btn small", onclick: () => { S.cluster = sug; render(); } }, `Use ${sug}`)));
  }
  // variable profile
  const l2 = level2Vars();
  const rows = tab.names.map(n => {
    if (tab.types[n] !== "num") {
      const vals = tab.cols[n].filter(v => v !== null); const k = new Set(vals).size;
      return [h("b", {}, n), "text", vals.length, tab.n - vals.length, "—", "—", "—", "—", `${k} categories`, "—"];
    }
    const d = C.describe(tab.cols[n]);
    const icc = S.cluster && n !== S.cluster ? C.icc1(tab.cols[n], tab.cols[S.cluster]) : null;
    const lev = !S.cluster || n === S.cluster ? "—" : (l2.has(n) ? "Level 2" : "Level 1");
    return [h("b", {}, n), "number", d.n, d.missing, C.fmt(d.mean, 2), C.fmt(d.sd, 2), C.fmt(d.min, 2), C.fmt(d.max, 2), lev, icc === null ? "—" : C.fmt(icc, 3)];
  });
  c3.append(h("details", { class: "more", open: true }, h("summary", {}, "Variables"),
    table(["Variable", "Type", "n", "Missing", "Mean", "SD", "Min", "Max", "Level", "ICC(1)"], rows, { num: [2, 3, 4, 5, 6, 7, 9] }),
    h("p", { class: "muted", style: "font-size:.84rem" }, "ICC(1): share of a variable's variance that lies between clusters. Items with ICC(1) near 0 carry little between-cluster information; Level-2 variables (constant within clusters) can be used only at the between level.")));
  w.append(c3);

  // prepare
  const c4 = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "4"), "Prepare variables"),
    h("p", { class: "sub" }, "Each step adds a new column; the original columns are kept. Reverse-code negatively worded items before building factors."));
  let rv = nums[0] || "", rmin = "", rmax = "", rname = "";
  const autoMinMax = () => { const d = C.describe(tab.cols[rv] || []); rmin = d.n ? d.min : ""; rmax = d.n ? d.max : ""; rname = rv ? rv + "r" : ""; };
  autoMinMax();
  const minI = h("input", { type: "number", value: rmin, onchange: e => (rmin = e.target.value) });
  const maxI = h("input", { type: "number", value: rmax, onchange: e => (rmax = e.target.value) });
  const nameI = h("input", { type: "text", value: rname, onchange: e => (rname = e.target.value) });
  const rvSel = selectEl(nums, rv, v => { rv = v; autoMinMax(); minI.value = rmin; maxI.value = rmax; nameI.value = rname; });
  c4.append(h("h4", {}, "Reverse-code an item"),
    h("div", { class: "grid g4" }, h("label", { class: "f" }, "Item", rvSel), h("label", { class: "f" }, "Scale minimum", minI), h("label", { class: "f" }, "Scale maximum", maxI), h("label", { class: "f" }, "New column", nameI)),
    h("div", { style: "margin-top:8px" }, h("button", { class: "btn", onclick: () => guard(async () => {
      const lo = Number(minI.value), hi = Number(maxI.value), nm = nameI.value.trim();
      if (!C.isName(nm)) throw new Error("The new column name must start with a letter and use letters, digits, _ or . only.");
      if (tab.names.includes(nm)) throw new Error(`A column called ${nm} already exists.`);
      if (!(hi > lo)) throw new Error("The scale maximum must be larger than the minimum.");
      tab.cols[nm] = tab.cols[rv].map(v => v === null ? null : lo + hi - v); tab.types[nm] = "num"; tab.names.push(nm);
      S.log.push(`${nm} = ${lo + hi} − ${rv} (reverse-coded on a ${lo}–${hi} scale)`);
      toast(`Created ${nm}.`, "ok");
    }) }, "Create reversed item")));
  const texts = tab.names.filter(n => tab.types[n] === "text" || new Set(tab.cols[n].filter(v => v !== null)).size <= 12);
  let dv = texts[0] || "", dval = "", dname = "";
  const valsOf = (v) => [...new Set((tab.cols[v] || []).filter(x => x !== null).map(String))].sort();
  const dValSel = h("select", { onchange: e => (dval = e.target.value) });
  const dNameI = h("input", { type: "text", value: "", onchange: e => (dname = e.target.value) });
  const fillVals = () => { dValSel.innerHTML = ""; valsOf(dv).forEach(x => dValSel.append(h("option", { value: x }, x))); dval = valsOf(dv)[0] || ""; dname = (dv + "_" + dval).replace(/[^A-Za-z0-9_.]/g, "_"); dNameI.value = dname; };
  const dSel = selectEl(texts, dv, v => { dv = v; fillVals(); });
  fillVals();
  c4.append(h("h4", {}, "Dummy (0/1) indicator"),
    h("div", { class: "grid g3" }, h("label", { class: "f" }, "Variable", dSel), h("label", { class: "f" }, "Value coded 1 (all others 0)", dValSel), h("label", { class: "f" }, "New column", dNameI)),
    h("div", { style: "margin-top:8px" }, h("button", { class: "btn", disabled: !texts.length || null, onclick: () => guard(async () => {
      const nm = dNameI.value.trim();
      if (!C.isName(nm)) throw new Error("The new column name must start with a letter and use letters, digits, _ or . only.");
      if (tab.names.includes(nm)) throw new Error(`A column called ${nm} already exists.`);
      tab.cols[nm] = tab.cols[dv].map(v => v === null ? null : (String(v) === dval ? 1 : 0)); tab.types[nm] = "num"; tab.names.push(nm);
      S.log.push(`${nm} = 1 if ${dv} is "${dval}", else 0`);
      toast(`Created ${nm}.`, "ok");
    }) }, "Create indicator")));
  let sv = nums[0] || "", sdiv = 10, sname = sv ? sv + "_s" : "";
  const sNameI = h("input", { type: "text", value: sname, onchange: e => (sname = e.target.value) });
  c4.append(h("h4", {}, "Rescale (divide by a constant)"), h("p", { class: "muted", style: "margin:.1rem 0 .5rem;font-size:.86rem" }, "Variables with very different variances (e.g. a 0–100 score next to 1–7 items) can slow or prevent convergence; dividing by 10 helps and changes only the units."),
    h("div", { class: "grid g3" }, h("label", { class: "f" }, "Variable", selectEl(nums, sv, v => { sv = v; sNameI.value = v + "_s"; })), h("label", { class: "f" }, "Divide by", h("input", { type: "number", value: sdiv, onchange: e => (sdiv = Number(e.target.value)) })), h("label", { class: "f" }, "New column", sNameI)),
    h("div", { style: "margin-top:8px" }, h("button", { class: "btn", onclick: () => guard(async () => {
      const nm = sNameI.value.trim();
      if (!C.isName(nm)) throw new Error("The new column name must start with a letter and use letters, digits, _ or . only.");
      if (tab.names.includes(nm)) throw new Error(`A column called ${nm} already exists.`);
      if (!sdiv) throw new Error("Divide by a non-zero number.");
      tab.cols[nm] = tab.cols[sv].map(v => v === null ? null : v / sdiv); tab.types[nm] = "num"; tab.names.push(nm);
      S.log.push(`${nm} = ${sv} / ${sdiv}`); toast(`Created ${nm}.`, "ok");
    }) }, "Create rescaled column")));
  let cv = nums[0] || "", chow = "grand", cname = cv ? cv + "_c" : "";
  const cNameI = h("input", { type: "text", value: cname, onchange: e => (cname = e.target.value) });
  c4.append(h("h4", {}, "Centre a variable"), h("p", { class: "muted", style: "margin:.1rem 0 .5rem;font-size:.86rem" },
    "Centre a predictor and a moderator before forming their product. For a Level-2 variable use 'over clusters', which counts each cluster once (an individual-level grand mean would weight large clusters more)."),
    h("div", { class: "grid g3" }, h("label", { class: "f" }, "Variable", selectEl(nums, cv, v => { cv = v; cNameI.value = v + "_c"; })),
      h("label", { class: "f" }, "Centre at", selectEl([["grand", "Grand mean of all rows"], ["clusters", "Mean over clusters (Level-2 variable)"]], chow, v => (chow = v))),
      h("label", { class: "f" }, "New column", cNameI)),
    h("div", { style: "margin-top:8px" }, h("button", { class: "btn", onclick: () => guard(async () => {
      const nm = cNameI.value.trim();
      if (!C.isName(nm)) throw new Error("The new column name must start with a letter and use letters, digits, _ or . only.");
      if (tab.names.includes(nm)) throw new Error(`A column called ${nm} already exists.`);
      let mean, how;
      if (chow === "clusters") {
        if (!S.cluster) throw new Error("Choose the cluster identifier first (step 3).");
        if (C.variesWithin(tab.cols[cv], tab.cols[S.cluster])) throw new Error(`${cv} varies within clusters, so it is not a Level-2 variable; centre it at the grand mean instead.`);
        const r = C.clusterLevelMean(tab.cols[cv], tab.cols[S.cluster]); mean = r.mean; how = `mean over ${r.J} clusters`;
      } else { const d = C.describe(tab.cols[cv]); mean = d.mean; how = `grand mean of ${d.n} rows`; }
      tab.cols[nm] = tab.cols[cv].map(v => v === null ? null : v - mean); tab.types[nm] = "num"; tab.names.push(nm);
      S.log.push(`${nm} = ${cv} − ${C.fmt(mean, 4)} (${how})`); toast(`Created ${nm}.`, "ok");
    }) }, "Create centred column")));
  let pa = nums[0] || "", pb = nums[1] || "";
  const pNameI = h("input", { type: "text", value: pa && pb ? pa + "x" + pb : "" });
  c4.append(h("h4", {}, "Product (interaction) term"),
    h("div", { class: "grid g3" }, h("label", { class: "f" }, "First variable", selectEl(nums, pa, v => { pa = v; pNameI.value = pa + "x" + pb; })),
      h("label", { class: "f" }, "Second variable", selectEl(nums, pb, v => { pb = v; pNameI.value = pa + "x" + pb; })), h("label", { class: "f" }, "New column", pNameI)),
    h("div", { style: "margin-top:8px" }, h("button", { class: "btn", onclick: () => guard(async () => {
      const nm = pNameI.value.trim();
      if (!C.isName(nm)) throw new Error("The new column name must start with a letter and use letters, digits, _ or . only.");
      if (tab.names.includes(nm)) throw new Error(`A column called ${nm} already exists.`);
      if (pa === pb) throw new Error("Choose two different variables.");
      tab.cols[nm] = tab.cols[pa].map((v, i) => v === null || tab.cols[pb][i] === null ? null : v * tab.cols[pb][i]); tab.types[nm] = "num"; tab.names.push(nm);
      S.log.push(`${nm} = ${pa} × ${pb}`); toast(`Created ${nm}.`, "ok");
    }) }, "Create product term")));
  if (S.log.length) c4.append(h("div", { class: "alert info", style: "margin-top:14px" }, h("b", {}, "Preparation log"), h("ul", {}, S.log.map(l => h("li", {}, l)))));
  w.append(c4);

  const prev = Math.min(8, tab.n);
  w.append(h("details", { class: "more" }, h("summary", {}, `First ${prev} rows`),
    table(tab.names, Array.from({ length: prev }, (_, i) => tab.names.map(n => { const v = tab.cols[n][i]; return v === null ? "NA" : (typeof v === "number" ? +v.toFixed(4) : v); })))));
  w.append(h("div", { style: "text-align:right" }, h("button", { class: "btn primary", onclick: () => { S.page = "model"; render(); window.scrollTo(0, 0); } }, "Next: specify the model →")));
  return w;
}

/* ============================================================== page: model */
function factorEditor(list, vars, l2set, label) {
  const box = h("div");
  list.forEach((f, i) => {
    box.append(h("div", { class: "item-row" },
      h("div", {}, h("div", { class: "lab" }, `${label} ${i + 1}`), h("input", { type: "text", value: f.name, placeholder: "Factor name", onchange: e => { f.name = e.target.value.trim(); render(); } })),
      h("div", {}, h("div", { class: "lab" }, `Indicators (${f.items.length}) — click to add/remove; order = order of selection`), chips(vars, f.items, v => toggle(f.items, v), l2set)),
      h("button", { class: "btn ghost small", title: "Remove factor", onclick: () => { list.splice(i, 1); render(); } }, "Remove")));
  });
  box.append(h("button", { class: "btn small", onclick: () => { list.push({ id: uid(), name: "", items: [] }); render(); } }, "+ Add factor"));
  return box;
}
function regEditor(list, nodeOpts, l2set) {
  const box = h("div");
  list.forEach((r, i) => {
    box.append(h("div", { class: "item-row" },
      h("div", {}, h("div", { class: "lab" }, "Outcome"), selectEl(nodeOpts, r.y, v => { r.y = v; r.xs = r.xs.filter(x => x !== v); render(); }, "— choose —")),
      h("div", {}, h("div", { class: "lab" }, "Predictors"), chips(nodeOpts.filter(o => o !== r.y), r.xs, v => toggle(r.xs, v), l2set)),
      h("button", { class: "btn ghost small", onclick: () => { list.splice(i, 1); render(); } }, "Remove")));
  });
  box.append(h("button", { class: "btn small", onclick: () => { list.push({ id: uid(), y: "", xs: [] }); render(); } }, "+ Add regression"));
  return box;
}
function covEditor(list, nodeOpts, withReason) {
  const box = h("div");
  list.forEach((c, i) => {
    box.append(h("div", { class: "pair-row" + (withReason ? "" : "") },
      h("label", { class: "f" }, "Variable / factor", selectEl(nodeOpts, c.a, v => { c.a = v; render(); }, "—")),
      h("label", { class: "f" }, "with", selectEl(nodeOpts, c.b, v => { c.b = v; render(); }, "—")),
      withReason ? h("label", { class: "f" }, "Reason (required)", h("input", { type: "text", value: c.reason || "", placeholder: "e.g. same wording / method", onchange: e => { c.reason = e.target.value; render(); } })) : h("span"),
      h("button", { class: "btn ghost small", onclick: () => { list.splice(i, 1); render(); } }, "Remove")));
  });
  box.append(h("button", { class: "btn small", onclick: () => { list.push({ id: uid(), a: "", b: "", reason: "" }); render(); } }, withReason ? "+ Add residual covariance" : "+ Add covariance"));
  return box;
}
function pModel() {
  const w = h("div");
  w.append(head("Step 2", "Specify the model", "Build the model with the controls; the lavaan syntax is generated and checked as you go."));
  const gate = rGate(); if (gate) w.append(gate);
  const vars = numericVars(), l2 = level2Vars();
  w.append(h("div", { class: "card" },
    h("div", { class: "row", style: "justify-content:space-between" },
      h("div", { class: "seg" },
        h("button", { class: S.mode === "msem" ? "on" : "", onclick: () => { S.mode = "msem"; render(); } }, "Multilevel SEM (two levels)"),
        h("button", { class: S.mode === "cfa" ? "on" : "", onclick: () => { S.mode = "cfa"; render(); } }, "CFA (one level)")),
      h("div", { class: "row" }, h("span", { class: "muted", style: "font-size:.85rem" }, "Ready-made:"),
        h("button", { class: "btn small", onclick: () => guard(() => preset("konkan")) }, "Konkan Fresh case model"),
        h("button", { class: "btn small", onclick: () => guard(() => preset("konkan_cfa")) }, "Konkan Fresh CFA"))),
    h("p", { class: "muted", style: "margin:.7rem 0 0;font-size:.88rem" }, S.mode === "msem"
      ? "Two-level SEM splits every Level-1 variable into a within-cluster part (level 1) and a between-cluster part (level 2), each with its own model — the same approach as Mplus TYPE = TWOLEVEL with ML/MLR."
      : "CFA tests whether chosen items measure their intended factors; it reports fit, loadings, reliability (ω, α), convergent (AVE) and discriminant validity (HTMT), and optional measurement invariance across groups.")));
  if (S.mode === "msem") w.append(...msemBuilder(vars, l2)); else w.append(...cfaBuilder(vars));
  w.append(syntaxCard());
  if (S.result && S.result.out.status !== "ok") w.append(h("div", { class: "alert bad" }, h("b", {}, "The last run did not succeed. "), S.result.out.message || "",
    S.result.out.warnings && S.result.out.warnings.length ? h("ul", {}, S.result.out.warnings.map(x => h("li", {}, x))) : null));
  return w;
}
function msemBuilder(vars, l2) {
  const M = S.msem;
  const wf = M.within.factors.filter(f => f.name).map(f => f.name), bf = M.between.factors.filter(f => f.name).map(f => f.name);
  const wNodes = wf.concat(vars.filter(v => !l2.has(v))), bNodes = bf.concat(vars);
  const cards = [];
  if (!S.cluster) cards.push(h("div", { class: "alert warn" }, "Choose the cluster identifier on the Data page first."));
  cards.push(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "W"), "Within level (level 1): differences among individuals in the same cluster"),
    h("h4", {}, "Factors"), factorEditor(M.within.factors, vars.filter(v => !l2.has(v)), l2, "Within factor"),
    h("h4", {}, "Regressions"), regEditor(M.within.regs, wNodes, l2),
    h("h4", {}, "Covariances"), covEditor(M.within.covs, wNodes, false)));
  const zeroOpts = [...new Set(M.between.factors.flatMap(f => f.items))];
  cards.push(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "B"), "Between level (level 2): differences between cluster averages"),
    h("p", { class: "sub" }, "Dashed chips are Level-2 variables (constant within clusters); they can appear only here."),
    h("h4", {}, "Factors"), factorEditor(M.between.factors, vars.filter(v => !l2.has(v)), l2, "Between factor"),
    h("h4", {}, "Regressions"), regEditor(M.between.regs, bNodes, l2),
    h("h4", {}, "Covariances"), covEditor(M.between.covs, bNodes, false),
    zeroOpts.length ? h("div", {}, h("h4", {}, "Between-level residual variances fixed at zero (optional)"),
      h("p", { class: "muted", style: "font-size:.86rem;margin:.1rem 0 .5rem" }, "Common when between-level residual variances are tiny or estimated below zero. It is a modelling decision: state the reason."),
      chips(zeroOpts, M.between.zero, v => toggle(M.between.zero, v)),
      M.between.zero.length ? h("label", { class: "f", style: "margin-top:8px" }, "Reason (reported with the results)", h("input", { type: "text", value: M.between.zeroReason, onchange: e => { M.between.zeroReason = e.target.value; render(); } })) : null) : null));
  const pairs = eqPairs();
  const wPaths = levelSpec(M.within).regressions.flatMap(([y, xs]) => xs.map(x => [`${y}|${x}`, `${y} ← ${x}`]));
  const bPaths = levelSpec(M.between).regressions.flatMap(([y, xs]) => xs.map(x => [`${y}|${x}`, `${y} ← ${x}`]));
  const cl = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "×"), "Across levels: invariance, contextual and indirect effects"));
  cl.append(h("h4", {}, "Equal loadings across levels (cross-level invariance)"));
  if (!pairs.length) cl.append(h("p", { class: "muted", style: "font-size:.88rem" }, "Appears when a within factor and a between factor have the same indicators in the same order."));
  pairs.forEach(([a, b]) => cl.append(h("div", {}, h("label", { class: "check" }, h("input", { type: "checkbox", checked: M.equal.includes(a + "|" + b) || null, onchange: () => { toggle(M.equal, a + "|" + b); render(); } }), `Same loadings for ${a} (within) and ${b} (between)`))));
  cl.append(h("h4", {}, "Contextual effects (between − within)"), h("p", { class: "muted", style: "font-size:.86rem;margin:.1rem 0 .5rem" }, "Does the cluster average of a predictor matter beyond the individual's own score? Pair the within path with the matching between path; interpretable when loadings are equal across levels."));
  M.ctx.forEach((c, i) => cl.append(h("div", { class: "pair-row" },
    h("label", { class: "f" }, "Within path", selectEl(wPaths, c.w, v => { c.w = v; render(); }, "—")),
    h("label", { class: "f" }, "Between path", selectEl(bPaths, c.b, v => { c.b = v; render(); }, "—")), h("span"),
    h("button", { class: "btn ghost small", onclick: () => { M.ctx.splice(i, 1); render(); } }, "Remove"))));
  cl.append(h("button", { class: "btn small", onclick: () => { M.ctx.push({ id: uid(), w: "", b: "" }); render(); } }, "+ Add contextual effect"));
  cl.append(h("h4", {}, "Indirect (mediation) effects"), h("p", { class: "muted", style: "font-size:.86rem;margin:.1rem 0 .5rem" }, "x → m → y within one level (e.g. 2-1-1 mediation: a Level-2 cause acting through the between part of a Level-1 mediator). Add both regressions first."));
  M.ind.forEach((r, i) => {
    const nodes = r.level === "1" ? wNodes : bNodes;
    cl.append(h("div", { class: "pair-row four" },
      h("label", { class: "f" }, "Level", selectEl([["2", "Between"], ["1", "Within"]], r.level, v => { r.level = v; render(); })),
      h("label", { class: "f" }, "x (cause)", selectEl(nodes, r.x, v => { r.x = v; render(); }, "—")),
      h("label", { class: "f" }, "m (mediator)", selectEl(nodes, r.m, v => { r.m = v; render(); }, "—")),
      h("label", { class: "f" }, "y (outcome)", selectEl(nodes, r.y, v => { r.y = v; render(); }, "—")),
      h("button", { class: "btn ghost small", onclick: () => { M.ind.splice(i, 1); render(); } }, "Remove")));
  });
  cl.append(h("button", { class: "btn small", onclick: () => { M.ind.push({ id: uid(), level: "2", x: "", m: "", y: "" }); render(); } }, "+ Add indirect effect"));
  cl.append(h("p", { class: "muted", style: "font-size:.84rem;margin:.4rem 0 0" }, "Two or more indirect effects with the same x and y at one level (parallel mediators) also get their total indirect effect and pairwise contrasts."));
  M.mod = M.mod || [];
  cl.append(h("h4", {}, "Moderated mediation (first stage)"), h("p", { class: "muted", style: "font-size:.86rem;margin:.1rem 0 .5rem" },
    "A moderator w changes the x → m path. Create the product x × w on the Data page (centre x and w first; for Level-2 variables, centre over clusters) and add it as a predictor of m. ",
    "The platform reports the index of moderated mediation, (x × w → m) × (m → y), and the conditional indirect effect at each moderator value you give (on the centred scale, e.g. −1 SD and +1 SD)."));
  M.mod.forEach((r, i) => {
    const nodes = r.level === "1" ? wNodes : bNodes;
    const vi = h("input", { type: "text", value: r.values.map(v => C.fmtNum(v)).join(", "), onchange: e => {
      const vals = e.target.value.replace(/−/g, "-").split(",").map(t => t.trim()).filter(Boolean).map(Number);
      if (vals.some(v => !Number.isFinite(v))) { toast("Moderator values must be numbers separated by commas.", "bad"); return; }
      r.values = vals; render(); } });
    cl.append(h("div", { class: "pair-row six", style: "grid-template-columns:repeat(7,minmax(0,1fr)) auto" },
      h("label", { class: "f" }, "Level", selectEl([["2", "Between"], ["1", "Within"]], r.level, v => { r.level = v; render(); })),
      h("label", { class: "f" }, "x (cause)", selectEl(nodes, r.x, v => { r.x = v; render(); }, "—")),
      h("label", { class: "f" }, "x × w (product)", selectEl(nodes, r.xw, v => { r.xw = v; render(); }, "—")),
      h("label", { class: "f" }, "m (mediator)", selectEl(nodes, r.m, v => { r.m = v; render(); }, "—")),
      h("label", { class: "f" }, "y (outcome)", selectEl(nodes, r.y, v => { r.y = v; render(); }, "—")),
      h("label", { class: "f" }, "Moderator values", vi),
      h("label", { class: "f" }, "Value labels (optional)", h("input", { type: "text", value: (r.labels || []).join(", "), placeholder: "low (−1 SD), high (+1 SD)", onchange: e => { r.labels = e.target.value.split(",").map(x => x.trim()).filter(Boolean); render(); } })),
      h("button", { class: "btn ghost small", onclick: () => { M.mod.splice(i, 1); render(); } }, "Remove")));
  });
  cl.append(h("button", { class: "btn small", onclick: () => { M.mod.push({ id: uid(), level: "2", x: "", xw: "", m: "", y: "", values: [-1, 1], labels: [] }); render(); } }, "+ Add moderated mediation"));
  cl.append(h("h4", {}, "Confidence intervals for indirect and conditional effects"),
    h("label", { class: "f", style: "max-width:420px" }, "Monte Carlo draws (0 = delta method only; fixed seed 20261230)",
      h("input", { type: "number", min: 0, max: 100000, step: 5000, value: M.mcReps ?? 20000, onchange: e => { M.mcReps = Math.max(0, Math.min(100000, Number(e.target.value) || 0)); } })),
    h("p", { class: "muted", style: "font-size:.84rem;margin:.3rem 0 0" }, "Products of coefficients are not normally distributed; Monte Carlo intervals are recommended for indirect effects (Preacher & Selig, 2012). The platform draws them identically in the browser and on the server."));
  cards.push(cl);
  cards.push(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "⚙"), "Estimation"),
    h("div", { class: "grid g2" },
      h("label", { class: "f" }, "Estimator", selectEl([["MLR", "MLR — robust maximum likelihood (recommended)"], ["ML", "ML — maximum likelihood"]], M.estimator, v => { M.estimator = v; render(); })),
      h("label", { class: "f" }, "Missing data", selectEl([["listwise", "Listwise deletion (complete cases)"], ["fiml", "Full-information ML (FIML)"]], M.missing, v => { M.missing = v; render(); }))),
    h("p", { class: "muted", style: "font-size:.85rem;margin:.6rem 0 0" }, "MLR gives standard errors and a scaled χ² that are robust to non-normality (as Mplus ESTIMATOR = MLR). Two-level FIML can fail to converge on some data; lavaan's message is shown if it does.")));
  return cards;
}
function cfaBuilder(vars) {
  const F = S.cfa, cards = [];
  const items = [...new Set(F.factors.flatMap(f => f.items))];
  cards.push(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "F"), "Factors and their indicators"),
    h("p", { class: "sub" }, "Three or more indicators per factor are recommended."),
    factorEditor(F.factors, vars, null, "Factor"),
    h("h4", {}, "Residual covariances (use sparingly, with a substantive reason)"), covEditor(F.rescov, items, true)));
  const cats = S.tab ? S.tab.names.filter(n => n !== S.cluster && new Set(S.tab.cols[n].filter(v => v !== null).map(String)).size <= 10 && new Set(S.tab.cols[n].filter(v => v !== null).map(String)).size >= 2) : [];
  cards.push(h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "⚙"), "Estimation and invariance"),
    h("div", { class: "grid g3" },
      h("label", { class: "f" }, "Estimator", selectEl([["MLR", "MLR — robust ML (continuous items)"], ["ML", "ML — maximum likelihood"], ["WLSMV", "WLSMV — ordinal items"]], F.estimator, v => { F.estimator = v; if (v !== "WLSMV") F.ordered = false; render(); })),
      h("label", { class: "f" }, "Missing data", selectEl([["fiml", "FIML (all available data)"], ["listwise", "Listwise deletion"]], F.missing, v => { F.missing = v; render(); })),
      h("label", { class: "f" }, "Scaling", selectEl([["marker", "First loading fixed to 1"], ["stdlv", "Factor variances fixed to 1"]], F.stdlv ? "stdlv" : "marker", v => { F.stdlv = v === "stdlv"; render(); }))),
    h("div", { class: "row", style: "margin-top:10px;gap:22px" },
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: F.ordered || null, disabled: F.estimator !== "WLSMV" || null, onchange: e => { F.ordered = e.target.checked; render(); } }), "Treat the items as ordinal (Likert)")),
    h("div", { class: "grid g2", style: "margin-top:10px" },
      h("label", { class: "f" }, "Grouping variable for measurement invariance (optional)", selectEl(cats, F.group, v => { F.group = v; F.invariance = !!v; render(); }, "— none —")),
      F.group ? h("label", { class: "check", style: "align-self:end" }, h("input", { type: "checkbox", checked: F.invariance || null, onchange: e => { F.invariance = e.target.checked; render(); } }), "Test configural → metric → scalar → strict invariance") : h("span"))));
  return cards;
}
function syntaxCard() {
  const syn = S.syn[S.mode];
  const text = currentSyntax();
  const pre = preChecks();
  const val = S.tab ? C.validateSyntax(text, S.tab.names, S.mode === "msem") : [];
  const probs = (syn.edited ? [] : pre.probs).concat(val);
  const ta = h("textarea", { rows: Math.min(28, Math.max(8, text.split("\n").length + 1)), readonly: !syn.edited || null, spellcheck: "false", onchange: e => { syn.text = e.target.value; render(); } });
  ta.value = text;
  const card = h("div", { class: "card" }, h("h3", {}, h("span", { class: "n" }, "▶"), "lavaan syntax, checks and estimation"),
    h("div", { class: "row", style: "margin-bottom:8px" },
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: syn.edited || null, onchange: e => { syn.edited = e.target.checked; if (syn.edited) syn.text = text; render(); } }), "Edit the syntax myself (advanced)"),
      syn.edited ? h("button", { class: "btn small", onclick: () => { syn.edited = false; render(); } }, "Discard edits and use the builder") : null),
    ta);
  if (syn.edited) card.append(h("div", { class: "alert info" }, "You are editing the syntax directly: the builder above no longer changes it. The syntax is still checked: only variable names, numbers, labels, lavaan operators and arithmetic are allowed."));
  if (probs.length) card.append(h("div", { class: "alert bad" }, h("b", {}, "Fix before running:"), h("ul", {}, probs.map(p => h("li", {}, p)))));
  else if (S.tab) card.append(h("div", { class: "alert ok" }, "The model is complete and the syntax passed the checks."));
  if (pre.notes.length) card.append(h("div", { class: "alert warn" }, h("b", {}, "Advice:"), h("ul", {}, pre.notes.map(p => h("li", {}, p)))));
  card.append(h("div", { class: "row", style: "justify-content:flex-end;margin-top:10px" },
    h("button", { class: "btn primary", disabled: probs.length || RT.state !== "ready" || !S.tab || null, onclick: () => guard(runModel) }, RT.state === "ready" ? "Estimate the model" : "Waiting for R…")));
  return card;
}

/* ============================================================== results helpers */
const FITLAB = { chisq: "χ²", df: "df", pvalue: "p (χ²)", "chisq.scaled": "Scaled χ² (robust)", "df.scaled": "df (scaled)", "pvalue.scaled": "p (scaled χ²)", "chisq.scaling.factor": "Scaling correction factor",
  cfi: "CFI", tli: "TLI", rmsea: "RMSEA", "rmsea.ci.lower": "RMSEA 90% CI lower", "rmsea.ci.upper": "RMSEA 90% CI upper", "rmsea.pvalue": "p (RMSEA ≤ .05)",
  "cfi.robust": "CFI (robust)", "tli.robust": "TLI (robust)", "rmsea.robust": "RMSEA (robust)", "cfi.scaled": "CFI (scaled)", "tli.scaled": "TLI (scaled)", "rmsea.scaled": "RMSEA (scaled)",
  srmr: "SRMR", srmr_within: "SRMR within", srmr_between: "SRMR between", aic: "AIC", bic: "BIC", logl: "Log-likelihood", npar: "Free parameters" };
const FITGUIDE = { cfi: "≥ .95 good · ≥ .90 acceptable", tli: "≥ .95 good · ≥ .90 acceptable", rmsea: "≤ .06 good · ≤ .08 acceptable", srmr: "≤ .08 good", pvalue: "> .05: exact fit not rejected" };
function guideFor(k) { const b = k.replace(/[._](robust|scaled|within|between)$/, "").replace("_within", "").replace("_between", ""); return FITGUIDE[b] || ""; }
const FITORDER = ["chisq", "df", "pvalue", "chisq.scaled", "df.scaled", "pvalue.scaled", "chisq.scaling.factor", "cfi", "tli", "rmsea", "rmsea.ci.lower", "rmsea.ci.upper", "cfi.robust", "tli.robust", "rmsea.robust", "srmr", "srmr_within", "srmr_between", "aic", "bic", "logl", "npar"];
function fitRows(fit) {
  return FITORDER.filter(k => fit[k] !== undefined && fit[k] !== null).map(k => {
    const v = fit[k];
    const d = ["df", "df.scaled", "npar"].includes(k) ? 0 : ["aic", "bic", "logl", "chisq", "chisq.scaled"].includes(k) ? 3 : 3;
    const val = /pvalue/.test(k) ? C.fmtP(v) : (["cfi", "tli", "rmsea", "srmr"].some(s => k.startsWith(s)) ? C.fmtR(v) : C.fmt(v, d));
    const j = C.judge(k, v);
    return [FITLAB[k] || k, val, guideFor(k), j ? h("span", { class: "tag " + j }, j) : ""];
  });
}
function headlineFit(fit) {
  const pick = (a, b) => (fit[a] !== undefined && fit[a] !== null ? [a, fit[a]] : [b, fit[b]]);
  const cfi = pick("cfi.robust", "cfi"), rmsea = pick("rmsea.robust", "rmsea");
  const srmr = fit.srmr_within !== undefined ? ["srmr_within", fit.srmr_within] : ["srmr", fit.srmr];
  const js = [cfi, rmsea, srmr].map(([k, v]) => C.judge(k, v)).filter(Boolean);
  const overall = js.includes("poor") ? "poor" : js.includes("acceptable") ? "acceptable" : js.length ? "good" : null;
  return { cfi, rmsea, srmr, overall };
}
const LEVELNAME = { 1: "Within level (level 1)", 2: "Between level (level 2)" };
function paramName(p) {
  if (p.op === "=~") return `${p.lhs} → ${p.rhs}`;
  if (p.op === "~") return `${p.lhs} ← ${p.rhs}`;
  if (p.op === "~~") return p.lhs === p.rhs ? p.lhs : `${p.lhs} ↔ ${p.rhs}`;
  if (p.op === "~1") return p.lhs;
  if (p.op === ":=") return `${p.lhs} = ${p.rhs}`;
  return `${p.lhs} ${p.op} ${p.rhs}`;
}
function isFixed(p) { return p.op !== ":=" && (p.se === null || p.se === 0); }
function paramRow(p, latent) {
  const fixed = isFixed(p);
  const neg = p.op === "~~" && p.lhs === p.rhs && p.est < 0;
  const row = [paramName(p), C.fmt(p.est), fixed ? "fixed" : C.fmt(p.se), fixed ? "" : C.fmt(p.z, 2), fixed ? "" : h("span", { class: p.pvalue < 0.05 ? "sig" : null }, C.fmtP(p.pvalue) + " " + C.stars(p.pvalue)),
    fixed ? "" : `[${C.fmt(p["ci.lower"])}, ${C.fmt(p["ci.upper"])}]`, C.fmt(p["std.all"])];
  return neg ? { cells: row, __flag: true } : row;
}
const PHEAD = ["Parameter", "Estimate", "SE", "z", "p", "95% CI", "Std. (all)"];
function sectionRows(ps, sections) {
  const rows = [];
  for (const [title, f] of sections) {
    const sel = ps.filter(f);
    if (!sel.length) continue;
    rows.push({ __sec: title });
    sel.forEach(p => rows.push(paramRow(p)));
  }
  return rows;
}
const SECTIONS = (latent) => [
  ["Factor loadings (factor → indicator)", p => p.op === "=~"],
  ["Regressions (outcome ← predictor)", p => p.op === "~"],
  ["Covariances", p => p.op === "~~" && p.lhs !== p.rhs],
  ["Variances of factors", p => p.op === "~~" && p.lhs === p.rhs && latent.has(p.lhs)],
  ["Residual variances", p => p.op === "~~" && p.lhs === p.rhs && !latent.has(p.lhs)],
];
function latentSet(out) { return new Set(out.params.filter(p => p.op === "=~").map(p => p.lhs)); }
function negVariances(out) { return out.params.filter(p => p.op === "~~" && p.lhs === p.rhs && p.est < 0); }

/* ---------- defined (:=) parameters with descriptions and Monte Carlo intervals (mirrors sem_text.defined_table) */
function definedKind(n) {
  return /^contextual/.test(n) ? "contextual" : /^total_indirect/.test(n) ? "total" : /^contrast/.test(n) ? "contrast" : /^index_modmed/.test(n) ? "imm" : /^cond_indirect/.test(n) ? "cond" : /^indirect/.test(n) ? "indirect" : "other";
}
const KINDLAB = { contextual: "Contextual effect (between − within)", total: "Total indirect effect", contrast: "Contrast of indirect effects", imm: "Index of moderated mediation", cond: "Conditional indirect effect", indirect: "Indirect effect", other: "Defined parameter" };
function definedRows(res) {
  const o = res.out, labs = res.defined_labels || {};
  const mc = new Map(((o.mc_ci && o.mc_ci.rows) || []).map(r => [r.name, r]));
  return o.params.filter(p => p.op === ":=").map(p => {
    const m = mc.get(p.lhs), kind = definedKind(p.lhs);
    return { p, kind, name: p.lhs, label: labs[p.lhs] || KINDLAB[kind], mc: !!m, lo: m ? m["ci.lower"] : p["ci.lower"], hi: m ? m["ci.upper"] : p["ci.upper"] };
  });
}
const DHEAD = ["Effect", "Estimate", "SE", "p", "Delta-method 95% CI", "Monte Carlo 95% CI"];
function definedTableRows(res) {
  return definedRows(res).map(d => [d.label, C.fmt(d.p.est), C.fmt(d.p.se), C.fmtP(d.p.pvalue), `[${C.fmt(d.p["ci.lower"])}, ${C.fmt(d.p["ci.upper"])}]`, d.mc ? h("b", {}, `[${C.fmt(d.lo)}, ${C.fmt(d.hi)}]`) : "—"]);
}

/* ---------- deterministic interpretation (all numbers come from the output) */
function interpret(res) {
  const o = res.out, out = [];
  const twoLevel = res.mode === "msem";
  const f = o.fit || {};
  const hf = headlineFit(f);
  const robust = f["chisq.scaled"] !== undefined && f["chisq.scaled"] !== null;
  const chi = robust ? `scaled χ²(${C.fmt(f["df.scaled"] ?? f.df, 0)}) = ${C.fmt(f["chisq.scaled"], 2)}, p ${C.fmtP(f["pvalue.scaled"]).startsWith("<") ? "" : "= "}${C.fmtP(f["pvalue.scaled"])}` : `χ²(${C.fmt(f.df, 0)}) = ${C.fmt(f.chisq, 2)}, p ${C.fmtP(f.pvalue).startsWith("<") ? "" : "= "}${C.fmtP(f.pvalue)}`;
  const srmrTxt = twoLevel ? `SRMR within = ${C.fmtR(f.srmr_within)}, SRMR between = ${C.fmtR(f.srmr_between)}` : `SRMR = ${C.fmtR(f.srmr)}`;
  const word = { good: "fitted the data well", acceptable: "fitted the data acceptably", poor: "fitted the data poorly" }[hf.overall] || "was estimated";
  out.push(`The model ${word}: ${chi}; ${hf.cfi[0].includes("robust") ? "robust " : ""}CFI = ${C.fmtR(hf.cfi[1])}, ${hf.rmsea[0].includes("robust") ? "robust " : ""}RMSEA = ${C.fmtR(hf.rmsea[1])}, ${srmrTxt}. ` +
    `Judgements use conventional cut-offs (CFI ≥ .95, RMSEA ≤ .06, SRMR ≤ .08; Hu & Bentler, 1999), which are guides rather than tests.` +
    (twoLevel ? ` SRMR between describes the fit of the between-level model and rests on ${o.nclusters} clusters.` : "") +
    (f.df === 0 ? " With 0 degrees of freedom the model is saturated: fit indices carry no information." : ""));
  if (!o.admissible) out.push("Caution: lavaan's admissibility check failed (for example a negative variance or a non-positive-definite covariance matrix). Do not interpret the estimates until the model is re-specified.");
  const neg = negVariances(o);
  if (neg.length) out.push(`Negative variance estimate(s) (Heywood case): ${neg.map(p => p.lhs + (twoLevel ? ` (level ${p.level})` : "")).join(", ")}.`);
  const lvls = twoLevel ? [1, 2] : [null];
  for (const L of lvls) {
    const regs = o.params.filter(p => p.op === "~" && (L === null || p.level === L));
    if (!regs.length) continue;
    const where = L === 1 ? "Within clusters (differences among individuals in the same cluster)" : L === 2 ? "Between clusters (differences between cluster averages)" : "Structural paths";
    const s = regs.map(p => `${p.rhs} → ${p.lhs}: b = ${C.fmt(p.est)} (SE = ${C.fmt(p.se)}), p ${C.fmtP(p.pvalue).startsWith("<") ? "" : "= "}${C.fmtP(p.pvalue)}, β = ${C.fmtR(p["std.all"], 2)}${p.pvalue < 0.05 ? (p.est > 0 ? " — a significant positive effect" : " — a significant negative effect") : " — not statistically significant"}`);
    out.push(`${where}: ${s.join("; ")}.`);
  }
  for (const d of definedRows(res)) {
    const ci = `${d.mc ? "Monte Carlo" : "delta-method"} 95% CI [${C.fmt(d.lo)}, ${C.fmt(d.hi)}]`;
    const ex = d.lo > 0 || d.hi < 0;
    const p = d.p;
    const stat = `${C.fmt(p.est)} (SE = ${C.fmt(p.se)}), ${ci}`;
    if (d.kind === "contextual") out.push(`${d.label}: ${stat}. ${ex ? "The cluster average adds an effect beyond the individual's own standing." : "The cluster average adds no detectable effect beyond the individual's own standing."}`);
    else if (d.kind === "indirect") out.push(`${d.label}: ${stat}${ex ? " — the interval excludes zero, so the mediation path is supported" : " — the interval includes zero, so mediation is not supported"}.`);
    else if (d.kind === "total") out.push(`${d.label}: ${stat}${ex ? " — the mediators jointly carry a non-zero indirect effect" : " — no detectable joint indirect effect"}.`);
    else if (d.kind === "contrast") out.push(`${d.label}: ${stat}${ex ? " — the two indirect effects differ in size" : " — the two indirect effects cannot be distinguished in size"}.`);
    else if (d.kind === "imm") out.push(`${d.label}: ${stat}${ex ? ` — the indirect effect ${p.est < 0 ? "weakens" : "strengthens"} as the moderator increases (moderated mediation is supported)` : " — no evidence that the indirect effect depends on the moderator"}.`);
    else if (d.kind === "cond") out.push(`${d.label}: ${stat}${ex ? " — significant at this moderator value" : " — not significant at this moderator value"}.`);
    else out.push(`${d.label} (${p.rhs}): ${stat}.`);
  }
  if (definedRows(res).some(d => d.kind !== "contextual")) out.push(definedRows(res).some(d => d.mc)
    ? `Intervals for indirect and conditional effects are Monte Carlo intervals (${(o.mc_ci.reps || 0).toLocaleString("en")} draws, seed ${o.mc_ci.seed}; Preacher & Selig, 2012), which respect the skewed distribution of products of coefficients.`
    : "Intervals use the delta method (normal approximation); Monte Carlo intervals are more accurate for products of coefficients — set Monte Carlo draws above 0 on the Model page.");
  const loads = o.params.filter(p => p.op === "=~" && p["std.all"] !== null);
  if (loads.length) {
    for (const L of lvls) {
      const ls = loads.filter(p => L === null || p.level === L);
      if (!ls.length) continue;
      const v = ls.map(p => p["std.all"]); const lo = Math.min(...v), hi = Math.max(...v);
      const weak = ls.filter(p => Math.abs(p["std.all"]) < 0.5).map(p => `${p.rhs} (${C.fmtR(p["std.all"], 2)})`);
      out.push(`${L ? LEVELNAME[L] + ": s" : "S"}tandardised loadings range from ${C.fmtR(lo, 2)} to ${C.fmtR(hi, 2)}.${weak.length ? " Loadings below .50: " + weak.join(", ") + "." : ""}${L === 2 ? " Between-level standardised loadings are often close to 1 because between-cluster item residuals are small." : ""}`);
    }
  }
  if (res.mode === "cfa" && o.omega) {
    const r = Object.entries(o.omega).map(([k, v]) => `${k} ω = ${C.fmtR(v, 2)}${o.ave && o.ave[k] !== undefined ? `, AVE = ${C.fmtR(o.ave[k], 2)}` : ""}`);
    out.push(`Reliability and convergent validity: ${r.join("; ")} (ω ≥ .70 and AVE ≥ .50 are common benchmarks).`);
    if (o.htmt) {
      const bad = []; o.htmt.names.forEach((a, i) => o.htmt.names.forEach((b, j) => { if (j > i && o.htmt.matrix[i][j] >= 0.85) bad.push(`${a}–${b} (${C.fmtR(o.htmt.matrix[i][j], 2)})`); }));
      out.push(bad.length ? `Discriminant validity is questionable for ${bad.join(", ")}: HTMT ≥ .85 (Henseler et al., 2015).` : "Discriminant validity: every HTMT ratio is below .85 (Henseler et al., 2015).");
    }
  }
  if (res.mode === "cfa" && o.invariance) out.push("Measurement invariance: see the invariance table. A level is usually retained when the χ² difference test is not significant or CFI drops by no more than .010 (Cheung & Rensvold, 2002).");
  return out;
}

/* ---------- path diagrams (SVG) */
function diagramLevel(params, title) {
  const loads = params.filter(p => p.op === "=~"), regs = params.filter(p => p.op === "~");
  const covs = params.filter(p => p.op === "~~" && p.lhs !== p.rhs);
  const latent = new Set(loads.map(p => p.lhs));
  const nodes = new Set(); regs.forEach(p => { nodes.add(p.lhs); nodes.add(p.rhs); });
  latent.forEach(l => nodes.add(l));
  covs.forEach(p => { if (nodes.has(p.lhs) && nodes.has(p.rhs)) { /* keep */ } });
  const indCount = {}; loads.forEach(p => (indCount[p.lhs] = (indCount[p.lhs] || 0) + 1));
  const rank = {}; const ns = [...nodes];
  ns.forEach(n => (rank[n] = 0));
  for (let it = 0; it < ns.length; it++) regs.forEach(p => { if (rank[p.lhs] < rank[p.rhs] + 1) rank[p.lhs] = rank[p.rhs] + 1; });
  const cols = {}; ns.forEach(n => (cols[rank[n]] = cols[rank[n]] || []).push(n));
  const nc = Math.max(1, Object.keys(cols).length), maxRows = Math.max(1, ...Object.values(cols).map(c => c.length));
  const W = Math.max(410, nc * 230 + 70), H = Math.max(150, maxRows * 92 + 70);
  const pos = {};
  Object.entries(cols).forEach(([r, list]) => list.forEach((n, i) => (pos[n] = { x: 70 + 75 + Number(r) * 230, y: 55 + (H - 70) * (i + 0.5) / list.length })));
  const lab = (p) => { const v = p["std.all"] !== null && p["std.all"] !== undefined ? p["std.all"] : p.est; return C.apaNum(v, 2) + C.stars(p.pvalue); };
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="Source Sans 3, Segoe UI, Arial, sans-serif" font-size="13">`;
  s += `<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#132a46"/></marker></defs>`;
  s += `<text x="12" y="22" font-weight="700" fill="#132a46" font-size="14">${esc(title)}</text>`;
  const edge = (a, b) => { const A = pos[a], B = pos[b]; const dx = B.x - A.x, dy = B.y - A.y, L = Math.hypot(dx, dy) || 1; const ra = 62, rb = 64; return [A.x + dx / L * ra, A.y + dy / L * 24, B.x - dx / L * rb, B.y - dy / L * 26]; };
  covs.forEach(p => {
    if (!pos[p.lhs] || !pos[p.rhs]) return;
    const A = pos[p.lhs], B = pos[p.rhs];
    const right = rank[p.lhs] > 0;            // covariances among mediators are drawn on the right, away from their incoming arrows
    const sx = right ? 62 : -62, mx = right ? Math.max(A.x, B.x) + 95 : Math.min(A.x, B.x) - 95, my = (A.y + B.y) / 2;
    s += `<path d="M${A.x + sx},${A.y} Q${mx},${my} ${B.x + sx},${B.y}" fill="none" stroke="#6b7686" stroke-dasharray="5,4" marker-start="url(#ah)" marker-end="url(#ah)"/>`;
    const lx = right ? mx - 18 : mx + 18;
    s += `<rect x="${lx - 18}" y="${my - 9}" width="36" height="15" rx="3" fill="#fff"/><text x="${lx}" y="${my + 4}" fill="#3d4a5a" text-anchor="middle" font-size="12">${esc(lab(p))}</text>`;
  });
  const outDeg = {}; regs.forEach(p => (outDeg[p.rhs] = (outDeg[p.rhs] || 0) + 1));
  regs.forEach(p => {
    if (!pos[p.lhs] || !pos[p.rhs]) return;
    const [x1, y1, x2, y2] = edge(p.rhs, p.lhs);
    const sig = p.pvalue < 0.05;
    s += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${sig ? "#132a46" : "#9aa6b5"}" stroke-width="${sig ? 2 : 1.4}" ${sig ? "" : 'stroke-dasharray="6,4"'} marker-end="url(#ah)"/>`;
    // an arrow that skips a column: label mid-way; several arrows leave this node: label near the start, where the arrows are apart
    const skip = rank[p.lhs] - rank[p.rhs] > 1;
    const t = skip ? 0.5 : (outDeg[p.rhs] > 1 ? 0.22 : 0.5);
    const mx = x1 + (x2 - x1) * t, my = y1 + (y2 - y1) * t + (skip ? 12 : -7);
    s += `<rect x="${mx - 26}" y="${my - 12}" width="52" height="17" rx="4" fill="#fff"/><text x="${mx}" y="${my + 1}" text-anchor="middle" fill="${sig ? "#132a46" : "#6b7686"}" font-weight="700">${esc(lab(p))}</text>`;
  });
  ns.forEach(n => {
    const P = pos[n];
    if (latent.has(n)) s += `<ellipse cx="${P.x}" cy="${P.y}" rx="62" ry="25" fill="#e7f0fa" stroke="#1d4f86" stroke-width="1.6"/><text x="${P.x}" y="${P.y + 1}" text-anchor="middle" font-weight="700" fill="#132a46">${esc(n)}</text><text x="${P.x}" y="${P.y + 15}" text-anchor="middle" font-size="10.5" fill="#6b7686">${indCount[n]} indicators</text>`;
    else s += `<rect x="${P.x - 58}" y="${P.y - 20}" width="116" height="40" rx="4" fill="#fff" stroke="#132a46" stroke-width="1.4"/><text x="${P.x}" y="${P.y + 5}" text-anchor="middle" font-weight="700" fill="#132a46">${esc(n)}</text>`;
  });
  if (!ns.length) s += `<text x="12" y="60" fill="#6b7686">No structural paths at this level (measurement model only).</text>`;
  s += "</svg>";
  return s;
}
function diagramCFA(params) {
  const loads = params.filter(p => p.op === "=~" && (p.group === undefined || p.group === 1));
  const covs = params.filter(p => p.op === "~~" && p.lhs !== p.rhs && (p.group === undefined || p.group === 1));
  const facs = [...new Set(loads.map(p => p.lhs))];
  const lat = new Set(facs);
  const per = facs.map(f => loads.filter(p => p.lhs === f));
  const nItems = per.reduce((a, b) => a + b.length, 0);
  const W = Math.max(420, nItems * 74 + 60), H = 300;
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="Source Sans 3, Segoe UI, Arial, sans-serif" font-size="12.5">`;
  let x = 30; const fpos = {};
  per.forEach((items, k) => {
    const x0 = x, x1 = x + items.length * 74;
    const fx = (x0 + x1) / 2 - 7; fpos[facs[k]] = fx;
    items.forEach((p, i) => {
      const ix = x0 + i * 74 + 30;
      s += `<line x1="${fx}" y1="100" x2="${ix}" y2="200" stroke="#132a46" stroke-width="1.4"/>`;
      s += `<rect x="${ix - 29}" y="200" width="58" height="34" rx="4" fill="#fff" stroke="#132a46"/><text x="${ix}" y="222" text-anchor="middle" font-weight="700" fill="#132a46">${esc(p.rhs)}</text>`;
      s += `<text x="${(fx + ix) / 2 + (ix > fx ? 8 : -8)}" y="${150 + (i % 2) * 14}" text-anchor="middle" fill="#3d4a5a" font-size="11.5">${esc(C.fmtR(p["std.all"], 2))}</text>`;
    });
    s += `<ellipse cx="${fx}" cy="78" rx="${Math.max(48, facs[k].length * 4.5)}" ry="24" fill="#e7f0fa" stroke="#1d4f86" stroke-width="1.6"/><text x="${fx}" y="83" text-anchor="middle" font-weight="700" fill="#132a46">${esc(facs[k])}</text>`;
    x = x1 + 12;
  });
  covs.filter(p => lat.has(p.lhs) && lat.has(p.rhs)).forEach((p, i) => {
    const a = fpos[p.lhs], b = fpos[p.rhs]; const top = 46 - 10 * (i % 3) - Math.abs(b - a) / 18;
    s += `<path d="M${a},54 Q${(a + b) / 2},${top - 18} ${b},54" fill="none" stroke="#6b7686" stroke-dasharray="5,4"/>`;
    s += `<text x="${(a + b) / 2}" y="${top - 4}" text-anchor="middle" fill="#3d4a5a" font-size="11.5">${esc(C.fmtR(p["std.all"], 2))}</text>`;
  });
  s += `<text x="12" y="${H - 12}" fill="#6b7686" font-size="11">Standardised estimates${loads.some(p => p.group !== undefined) ? " (group 1)" : ""}.</text></svg>`;
  return s;
}
function diagrams(res) {
  const o = res.out;
  if (res.mode === "msem") return [diagramLevel(o.params.filter(p => p.level === 1), "Within (level 1)"), diagramLevel(o.params.filter(p => p.level === 2), "Between (level 2)")];
  const hasReg = o.params.some(p => p.op === "~");
  return hasReg ? [diagramLevel(o.params, "Structural model")] : [diagramCFA(o.params)];
}

/* ============================================================== page: results */
function pResults() {
  const w = h("div");
  const res = S.result;
  if (!res || res.out.status !== "ok") { w.append(head("Step 3", "Results", "Estimate a model first.")); return w; }
  const o = res.out, twoLevel = res.mode === "msem";
  w.append(head("Step 3", twoLevel ? "Results: two-level SEM" : "Results: confirmatory factor analysis", `${res.dataName} · lavaan ${o.lavaan_version} · ${o.estimator}${o.test && o.test !== "standard" ? " (" + o.test + ")" : ""} · estimated ${new Date(res.when).toLocaleString()}`));
  const hf = headlineFit(o.fit || {});
  w.append(h("div", { class: "metrics" },
    h("div", { class: "metric" }, h("div", { class: "k" }, "Status"), h("div", { class: "v", style: `color:${o.admissible ? "var(--ok)" : "var(--bad)"}` }, o.admissible ? "Admissible" : "Not admissible"), h("div", { class: "s" }, o.converged ? "converged" : "not converged")),
    h("div", { class: "metric" }, h("div", { class: "k" }, "Observations used"), h("div", { class: "v" }, Number(o.nobs).toLocaleString()), h("div", { class: "s" }, `of ${res.n_rows.toLocaleString()} rows`)),
    twoLevel ? h("div", { class: "metric" }, h("div", { class: "k" }, "Clusters"), h("div", { class: "v" }, o.nclusters), h("div", { class: "s" }, o.cluster_size ? `size ${o.cluster_size.min}–${o.cluster_size.max}` : "")) : null,
    h("div", { class: "metric" }, h("div", { class: "k" }, "Overall fit"), h("div", { class: "v" }, hf.overall ? h("span", { class: "tag " + hf.overall, style: "font-size:1rem" }, hf.overall) : "—"), h("div", { class: "s" }, `CFI ${C.fmtR(hf.cfi[1])} · RMSEA ${C.fmtR(hf.rmsea[1])}`))));
  const warns = (o.warnings || []).filter(Boolean);
  const reasons = [];
  if (res.reasons.zero_residuals) reasons.push(`Between-level residual variances fixed at zero: ${res.reasons.zero_residuals}`);
  (res.reasons.residual_covariances || []).forEach(r => reasons.push(`Residual covariance — ${r}`));
  if (res.edited) reasons.push("The syntax was edited by hand.");
  if (warns.length) w.append(h("div", { class: "alert warn" }, h("b", {}, "Messages from lavaan (read before interpreting):"), h("ul", {}, warns.map(x => h("li", {}, x)))));
  if (reasons.length) w.append(h("div", { class: "alert info" }, h("b", {}, "Modelling decisions recorded with this result:"), h("ul", {}, reasons.map(x => h("li", {}, x)))));
  const tabs = [["summary", "Summary"], ["params", "Estimates"], twoLevel ? ["levels", "ICC & R²"] : ["validity", "Reliability & validity"], ["diag", "Diagnostics"], ["syntax", "Model syntax"]];
  w.append(h("div", { class: "tabs" }, tabs.map(([id, l]) => h("button", { class: S.resTab === id ? "on" : "", onclick: () => { S.resTab = id; render(); } }, l))));
  const card = h("div", { class: "card" }); w.append(card);
  const latent = latentSet(o);
  if (S.resTab === "summary") {
    const chk = res.mode === "msem" ? C.screeningChecks(res.out) : [];
    if (chk.length > 1) card.append(h("h3", {}, `Data screening and assumption checks (${chk.filter(c => c.status === "ok").length} of ${chk.length} met)`),
      table(["Check", "Result", "Criterion", "Status"], chk.map(c => [c.check, c.result, c.criterion, h("span", { class: "tag " + (c.status === "ok" ? "good" : c.status === "warn" ? "acceptable" : "poor") }, c.status === "ok" ? "met" : c.status === "warn" ? "check" : "not met")])));
    card.append(h("h3", {}, "Interpretation"), h("div", { class: "prose" }, interpret(res).map(t => h("p", {}, t))));
    card.append(h("h3", { style: "margin-top:16px" }, "Path diagram"), h("p", { class: "muted", style: "font-size:.85rem;margin-top:-.3rem" }, "Standardised estimates; solid arrows p < .05, dashed arrows not significant; * p < .05, ** p < .01, *** p < .001."));
    diagrams(res).forEach(svg => card.append(h("div", { class: "diagram", style: "margin-bottom:10px", html: svg })));
    card.append(h("h3", { style: "margin-top:16px" }, "Model fit"), table(["Index", "Value", "Guide", "Judgement"], fitRows(o.fit || {}), { num: [1] }));
    const defd = o.params.filter(p => p.op === ":=");
    if (defd.length) card.append(h("h3", {}, "Contextual, indirect and conditional effects"), table(DHEAD, definedTableRows(res), { num: [1, 2, 3] }),
      res.out.mc_ci ? h("p", { class: "muted", style: "font-size:.85rem" }, `Monte Carlo: ${res.out.mc_ci.reps.toLocaleString("en")} draws, seed ${res.out.mc_ci.seed}. Bold intervals are the recommended ones for products of coefficients.`) : null);
  } else if (S.resTab === "params") {
    const lv = twoLevel ? [1, 2] : [null];
    const groups = [...new Set(o.params.map(p => p.group).filter(g => g !== undefined && g !== null && g !== 0))];
    for (const L of lv) {
      for (const g of groups.length > 1 ? groups : [null]) {
        const ps = o.params.filter(p => (L === null || p.level === L) && (g === null || p.group === g));
        card.append(h("h3", { style: "margin-top:8px" }, (L ? LEVELNAME[L] : "Parameter estimates") + (g !== null ? ` — group ${g}` : "")), table(PHEAD, sectionRows(ps, SECTIONS(latent)), { num: [1, 2, 3, 4, 6] }));
        const ints = ps.filter(p => p.op === "~1");
        if (ints.length) card.append(h("details", { class: "more" }, h("summary", {}, "Intercepts and means"), table(PHEAD, ints.map(p => paramRow(p)), { num: [1, 2, 3, 4, 6] })));
      }
    }
    const defd = o.params.filter(p => p.op === ":=");
    if (defd.length) card.append(h("h3", {}, "Defined parameters"), table(PHEAD, defd.map(p => paramRow(p)), { num: [1, 2, 3, 4, 6] }));
    card.append(h("p", { class: "muted", style: "font-size:.85rem" }, "Std. (all): fully standardised estimate. Shaded rows: negative variance (inadmissible). CIs are Wald (estimate ± 1.96 SE); for defined parameters, the delta method."));
  } else if (S.resTab === "levels") {
    if (o.icc) card.append(h("h3", {}, "Intraclass correlations (ICC) of the observed variables"), table(["Variable", "ICC"], Object.entries(o.icc).map(([k, v]) => [k, C.fmtR(v, 3)]), { num: [1] }),
      h("p", { class: "muted", style: "font-size:.85rem" }, "Model-implied share of each variable's variance that lies between clusters."));
    if (o.r2) {
      const blocks = Object.entries(o.r2);
      card.append(h("h3", { style: "margin-top:12px" }, "Variance explained (R²)"));
      blocks.forEach(([k, v], i) => card.append(table(["Variable", "R²"], Object.entries(v).map(([a, b]) => [a, C.fmtR(b, 3)]), { num: [1], caption: i === 0 ? "Within level" : "Between level" })));
      card.append(h("p", { class: "muted", style: "font-size:.85rem" }, "Between-level R² of 1 for indicators whose between residual variance is fixed at zero is expected."));
    }
  } else if (S.resTab === "validity") {
    if (!o.omega) card.append(h("p", { class: "muted" }, "Reliability and validity statistics are computed for single-group models."));
    else {
      const fac = Object.keys(o.omega);
      const fc = o.factor_cor, ht = o.htmt;
      const maxCor = (f) => { if (!fc) return null; const i = fc.names.indexOf(f); if (i < 0) return null; return Math.max(...fc.matrix[i].filter((_, j) => j !== i).map(Math.abs), -Infinity); };
      const maxHt = (f) => { if (!ht) return null; const i = ht.names.indexOf(f); if (i < 0) return null; return Math.max(...ht.matrix[i].filter((_, j) => j !== i), -Infinity); };
      const ok = (b) => b === null ? "—" : h("span", { class: "tag " + (b ? "good" : "poor") }, b ? "yes" : "no");
      const rows = fac.map(f => {
        const om = o.omega[f], al = o.alpha ? o.alpha[f] : null, av = o.ave ? o.ave[f] : null, mc = maxCor(f), mh = maxHt(f);
        const sq = av !== null && av !== undefined ? Math.sqrt(av) : null;
        return [h("b", {}, f), C.fmtR(om), C.fmtR(al), C.fmtR(av), C.fmtR(sq), mc === null || !isFinite(mc) ? "—" : C.fmtR(mc), mh === null || !isFinite(mh) ? "—" : C.fmtR(mh),
          ok(om >= 0.7), ok(av === null ? null : av >= 0.5), ok(sq === null || mc === null || !isFinite(mc) ? null : sq > mc), ok(mh === null || !isFinite(mh) ? null : mh < 0.85)];
      });
      card.append(h("h3", {}, "Reliability, convergent and discriminant validity"),
        table(["Factor", "ω", "α", "AVE", "√AVE", "max |r|", "max HTMT", "ω ≥ .70", "AVE ≥ .50", "√AVE > max |r|", "HTMT < .85"], rows, { num: [1, 2, 3, 4, 5, 6] }),
        h("p", { class: "muted", style: "font-size:.85rem" }, "ω: composite reliability (semTools compRelSEM); α: coefficient alpha; AVE: average variance extracted; Fornell–Larcker: √AVE should exceed the factor's correlations; HTMT: heterotrait–monotrait ratio (Henseler et al., 2015)."));
      if (fc) card.append(h("h3", {}, "Factor correlations"), table([""].concat(fc.names), fc.names.map((a, i) => [h("b", {}, a)].concat(fc.matrix[i].map(v => C.fmtR(v, 2)))), { num: fc.names.map((_, i) => i + 1) }));
      if (ht) card.append(h("h3", {}, "HTMT ratios"), table([""].concat(ht.names), ht.names.map((a, i) => [h("b", {}, a)].concat(ht.matrix[i].map((v, j) => j === i ? "—" : C.fmtR(v, 2)))), { num: ht.names.map((_, i) => i + 1) }));
    }
    if (o.invariance) {
      const ms = o.invariance.models, tests = o.invariance.tests || {};
      const rows = ms.map((m, i) => {
        const t = tests[m.model];
        const prev = i > 0 ? ms[i - 1] : null;
        const dcfi = prev && m.cfi !== undefined && prev.cfi !== undefined ? m.cfi - prev.cfi : null;
        const keep = t ? (t.p >= 0.05 || (dcfi !== null && dcfi >= -0.01)) : null;
        return [h("b", {}, m.model), m.converged ? C.fmt(m.chisq, 3) : "did not converge", C.fmt(m.df, 0), C.fmtR(m.cfi), C.fmtR(m.rmsea), C.fmtR(m.srmr),
          t ? C.fmt(t.chisq_diff, 3) : "", t ? C.fmt(t.df_diff, 0) : "", t ? C.fmtP(t.p) : "", dcfi === null ? "" : C.fmt(dcfi, 3), keep === null ? "" : h("span", { class: "tag " + (keep ? "good" : "poor") }, keep ? "supported" : "not supported")];
      });
      card.append(h("h3", { style: "margin-top:14px" }, `Measurement invariance across ${res.input.group}`), table(["Model", "χ²", "df", "CFI", "RMSEA", "SRMR", "Δχ²", "Δdf", "p", "ΔCFI", "Invariance"], rows, { num: [1, 2, 3, 4, 5, 6, 7, 8, 9] }),
        h("p", { class: "muted", style: "font-size:.85rem" }, "Each model adds equality constraints to the previous one (metric: loadings; scalar: + intercepts or thresholds; strict: + residual variances). A level is supported when Δχ² is not significant (p ≥ .05) or ΔCFI ≥ −.010 (Cheung & Rensvold, 2002). With robust estimators lavaan uses a scaled difference test."));
    }
  } else if (S.resTab === "diag") {
    const neg = negVariances(o);
    card.append(h("h3", {}, "Admissibility"), h("div", { class: "alert " + (o.admissible && !neg.length ? "ok" : "bad") }, o.admissible && !neg.length ? "All variances are positive and the solution passed lavaan's post-estimation check." : `Problem: ${neg.length ? "negative variance(s): " + neg.map(p => p.lhs).join(", ") + "." : "lavaan's post-estimation check failed."}`));
    if (o.modindices && o.modindices.length) card.append(h("h3", {}, "Largest modification indices"), h("p", { class: "muted", style: "font-size:.85rem;margin-top:-.3rem" }, "Diagnostics only: add a parameter only if it is justified by theory, and report it. Data-driven re-specification capitalises on chance."),
      table(["Parameter", "MI", "Expected change", "Std. expected change"], o.modindices.map(m => [`${m.lhs} ${m.op} ${m.rhs}`, C.fmt(m.mi, 2), C.fmt(m.epc), C.fmt(m["sepc.all"])]), { num: [1, 2, 3] }));
    if (o.residuals) card.append(h("h3", {}, "Residual correlations above |.10|"), o.residuals.length ? table(["Variable", "Variable", "Residual correlation"], o.residuals.map(r => [r.var1, r.var2, C.fmtR(r.resid_cor, 3)]), { num: [2] }) : h("p", {}, "None: the model reproduces every observed correlation within .10."));
    if (twoLevel) card.append(h("p", { class: "muted" }, "Modification indices are not computed for two-level models in this release; use the ICCs, SRMR within/between and admissibility to judge the model."));
  } else if (S.resTab === "syntax") {
    card.append(h("h3", {}, "lavaan model syntax used"), h("pre", { class: "mono", style: "background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto" }, res.syntax),
      h("p", { class: "muted", style: "font-size:.86rem" }, `Data SHA-256: ${res.data_sha256.slice(0, 16)}… · syntax SHA-256: ${res.syntax_sha256.slice(0, 16)}… · ${res.versions.R} · lavaan ${res.versions.lavaan} · semTools ${res.versions.semTools} · ${res.seconds.toFixed(1)} s`));
  }
  w.append(h("div", { class: "row", style: "justify-content:space-between" }, h("button", { class: "btn", onclick: () => { S.page = "model"; render(); } }, "← Change the model"), h("button", { class: "btn primary", onclick: () => { S.page = "export"; render(); window.scrollTo(0, 0); } }, "Report & export →")));
  return w;
}

/* ============================================================== page: export */
function pRows(params) { return params.map(p => ({ level: p.level ?? "", group: p.group ?? "", parameter: paramName(p), lhs: p.lhs, op: p.op, rhs: p.rhs, label: p.label || "", estimate: p.est, se: p.se, z: p.z, p: p.pvalue, ci_lower: p["ci.lower"], ci_upper: p["ci.upper"], std_all: p["std.all"] })); }
const MC_R_BLOCK = "# Monte Carlo 95% CIs for the defined effects, exactly as the platform computes them (same seed, same draws)\nmc_defined <- function(fit, nrep, seed) {\n  pt <- parTable(fit)\n  defs <- pt[pt$op == \":=\", ]\n  est <- coef(fit)\n  vars <- unique(unlist(lapply(defs$rhs, function(x) all.vars(parse(text = x)[[1]]))))\n  vars <- intersect(vars, names(est))\n  est <- est[vars]                                  # a label repeated under an equality constraint appears once\n  V <- vcov(fit)[vars, vars, drop = FALSE]\n  e <- eigen((V + t(V)) / 2, symmetric = TRUE)\n  root <- e$vectors %*% diag(sqrt(pmax(e$values, 0)), length(vars)) %*% t(e$vectors)\n  set.seed(seed)\n  Z <- matrix(rnorm(nrep * length(vars)), nrep)\n  draws <- sweep(Z %*% root, 2, est, \"+\"); colnames(draws) <- vars\n  env <- as.data.frame(draws)\n  res <- lapply(seq_len(nrow(defs)), function(i) {\n    v <- eval(parse(text = defs$rhs[i]), env)\n    point <- eval(parse(text = defs$rhs[i]), as.list(est))\n    q <- quantile(v, c(.025, .975), names = FALSE, type = 7)\n    data.frame(name = defs$lhs[i], est = point, ci.lower = q[1], ci.upper = q[2])\n  })\n  do.call(rbind, res)\n}\nmc_defined(fit, 20000, 20261230)\n";
function rScript(res) {
  const i = res.input;
  const call = res.mode === "msem"
    ? `fit <- sem(model, data = d, cluster = "${i.cluster}", estimator = "${i.estimator}", missing = "${i.missing === "fiml" ? "ml" : "listwise"}",\n           optim.method = "nlminb", control = list(iter.max = 5000))`
    : `fit <- cfa(model, data = d, estimator = "${i.estimator}", missing = "${i.missing === "fiml" ? (i.ordered.length ? "pairwise" : "ml") : "listwise"}", std.lv = ${i.std_lv ? "TRUE" : "FALSE"}${i.ordered.length ? `,\n           ordered = c(${i.ordered.map(x => `"${x}"`).join(", ")})` : ""}${i.group ? `, group = "${i.group}"` : ""})`;
  return `# Reproduces the analysis run in the IIM Kozhikode MLM & SEM Studio ${APP_VERSION} (${res.when}).
# Original run: ${res.versions.R}, lavaan ${res.versions.lavaan}.
# Data: ${res.dataName}; columns used: ${res.cols.join(", ")}; data SHA-256 ${res.data_sha256}.
${res.log.length ? "# Preparation steps done in the Studio:\n" + res.log.map(l => "#   " + l).join("\n") + "\n" : ""}library(lavaan)
library(semTools)
d <- read.csv("analysis_data.csv")   # the "Data used (CSV)" file exported from the Studio
model <- '
${res.syntax}
'
${call}
summary(fit, fit.measures = TRUE, standardized = TRUE, rsquare = TRUE)
lavInspect(fit, "post.check")   # admissibility
${res.mode === "msem" ? 'lavInspect(fit, "icc")' + (/:=/.test(res.syntax) ? "\n" + MC_R_BLOCK : "") : "compRelSEM(fit); AVE(fit); htmt(model, data = d)"}
`;
}
/* ---------- publication-style (APA 7) report for two-level SEM: every number is read from the lavaan output */
function withinOmega(o) {
  const out = [];
  const facs = [...new Set(o.params.filter(p => p.op === "=~" && p.level === 1).map(p => p.lhs))];
  for (const f of facs) {
    const ld = o.params.filter(p => p.op === "=~" && p.level === 1 && p.lhs === f);
    const psi = o.params.find(p => p.op === "~~" && p.level === 1 && p.lhs === f && p.rhs === f);
    const th = ld.map(l => o.params.find(p => p.op === "~~" && p.level === 1 && p.lhs === l.rhs && p.rhs === l.rhs));
    if (!psi || th.some(t => !t)) continue;
    const sl = ld.reduce((a, l) => a + l.est, 0), num = sl * sl * psi.est, den = num + th.reduce((a, t) => a + t.est, 0);
    const corr = o.params.some(p => p.op === "~~" && p.level === 1 && p.lhs !== p.rhs && ld.some(l => l.rhs === p.lhs) && ld.some(l => l.rhs === p.rhs));
    out.push({ factor: f, omega: num / den, k: ld.length, corr });
  }
  return out;
}
function apaP(pv) { if (pv === null || pv === undefined) return "—"; return pv < .001 ? "< .001" : C.fmtP(pv); }
function apaN(v, d = 2) { return C.apaNum(v, d); }
function pubReportMSEM(res) {
  const o = res.out, f = o.fit || {}, cs = o.cluster_size || {}, Sc = o.screening, M = o.measurement;
  const T = (head, rows, num, cap, note) => `<table><caption><b>${esc(cap.split("|")[0])}</b><br><i>${esc(cap.split("|")[1] || "")}</i></caption><thead><tr>${head.map(x => `<th>${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => r.__sec ? `<tr class="sec"><td colspan="${head.length}">${esc(r.__sec)}</td></tr>` : `<tr>${r.map((c, i) => `<td${num.includes(i) ? ' class="n"' : ""}>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>${note ? `<p class="note"><i>Note.</i> ${esc(note)}</p>` : ""}`;
  const n = apaN, pv = apaP, peq = (p) => (pv(p).startsWith("<") ? "" : "= ") + pv(p);
  const robust = f["chisq.scaled"] !== undefined && f["chisq.scaled"] !== null;
  const chi = robust ? f["chisq.scaled"] : f.chisq, df = robust ? (f["df.scaled"] ?? f.df) : f.df, pchi = robust ? f["pvalue.scaled"] : f.pvalue;
  const cfi = f["cfi.robust"] ?? f.cfi, tli = f["tli.robust"] ?? f.tli, rmsea = f["rmsea.robust"] ?? f.rmsea;
  const loads = o.params.filter(p => p.op === "=~");
  const facW = [...new Set(loads.filter(p => p.level === 1).map(p => p.lhs))], facB = [...new Set(loads.filter(p => p.level === 2).map(p => p.lhs))];
  const om = withinOmega(o), regs = o.params.filter(p => p.op === "~"), dr = definedRows(res);
  const checks = C.screeningChecks(o);
  const hyps = (S.hyp || []).filter(hy => hy.param).map(hy => Object.assign({}, hy, { ev: hypEval(res, hy) })).filter(hy => hy.ev);
  const equal = res.syntax.includes("L1_1*");
  const zero = o.params.filter(p => p.op === "~~" && p.level === 2 && p.lhs === p.rhs && p.est === 0 && !p.se);
  const names = ["desc"].concat(Sc ? ["checks"] : [], ["fit", "loadings"], M ? ["cor"] : [], ["paths"], dr.length ? ["effects"] : [], hyps.length ? ["hyp"] : []);
  const TN = {}; names.forEach((k, i) => (TN[k] = i + 1));
  const fitOf = (ff) => { const rb = ff["chisq.scaled"] !== undefined && ff["chisq.scaled"] !== null;
    return { rb, chi: rb ? ff["chisq.scaled"] : ff.chisq, df: rb ? (ff["df.scaled"] ?? ff.df) : ff.df, p: rb ? ff["pvalue.scaled"] : ff.pvalue, cfi: ff["cfi.robust"] ?? ff.cfi, tli: ff["tli.robust"] ?? ff.tli, rmsea: ff["rmsea.robust"] ?? ff.rmsea, sw: ff.srmr_within, sb: ff.srmr_between }; };
  // ---------------- Method
  let b = `<h1>${esc(res.title || "Two-level structural equation model")}</h1>
<p class="meta">${esc(res.dataName)} · analysed ${new Date(res.when).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })} · IIM Kozhikode MLM &amp; SEM Studio ${APP_VERSION}</p>
<h2>Method</h2><h3>Participants and data structure</h3>
<p>The data comprised ${Number(Sc ? Sc.n_rows : o.nobs).toLocaleString("en")} individuals nested in ${o.nclusters} clusters (cluster identifier: ${esc(res.input.cluster)}; cluster size ${(Sc ? Sc.cluster_size : cs).min ?? "—"}–${(Sc ? Sc.cluster_size : cs).max ?? "—"}, <i>M</i> = ${n(cs.mean, 1)} in the analysis sample). The analysis sample comprised ${Number(o.nobs).toLocaleString("en")} individuals with complete data on the model variables; ${o.missing === "ml" ? "missing values were handled with full-information maximum likelihood." : "cases with missing values were excluded listwise."}</p>
<h3>Measures</h3><p>${facW.map(fw => { const it = loads.filter(p => p.level === 1 && p.lhs === fw).map(p => p.rhs); return `${esc(fw.replace(/w$/, ""))} was measured with ${it.length} indicators (${esc(it.join(", "))})`; }).join("; ")}. Descriptive statistics, distributions and intraclass correlations (ICC) are in Table ${TN.desc}.${res.log && res.log.length ? ` Data preparation: ${esc(res.log.map(l => l.replace(/\.$/, "")).join("; "))}.` : ""}</p>
<h3>Analytic strategy</h3><p>`;
  if (Sc) b += "The data were first screened for structure, missing values, distributions, outliers, between-cluster variance, reliability and, for the Level-2 predictors, collinearity. ";
  if (M) b += "Following a two-step approach, a two-level measurement model was estimated first to establish fit, reliability and convergent and discriminant validity, and the structural model second. ";
  b += `Both were estimated as two-level structural equation models (latent decomposition; Preacher et al., 2010) in lavaan ${esc(o.lavaan_version)} (Rosseel, 2012) with ${o.estimator === "MLR" ? "robust maximum likelihood (MLR), which gives Huber–White standard errors and a Yuan–Bentler scaled χ²" : "maximum likelihood (ML)"}. Each indicator was decomposed into a within-cluster and a between-cluster component, with a measurement and structural model at each level.`;
  if (equal) b += " Factor loadings were constrained to equality across levels (cross-level invariance), which places the within and between factors on a common metric.";
  if (zero.length) b += ` Between-level residual variances of the ${zero.length} indicators were fixed at zero.`;
  if (dr.some(d => d.kind !== "contextual")) b += ` Indirect effects were defined as products of path coefficients${dr.some(d => d.kind === "imm") ? "; moderated mediation was tested with the index of moderated mediation (Hayes, 2015), the product of the interaction path and the mediator–outcome path, and conditional indirect effects were computed at chosen values of the moderator" : ""}. ${o.mc_ci ? `Their confidence intervals are Monte Carlo intervals (${o.mc_ci.reps.toLocaleString("en")} draws, seed ${o.mc_ci.seed}; Preacher &amp; Selig, 2012), because products of coefficients are not normally distributed.` : "Their confidence intervals use the delta method."}`;
  b += " Model fit was judged with conventional guidelines (CFI and TLI ≥ .95, RMSEA ≤ .06, SRMR ≤ .08; Hu &amp; Bentler, 1999).</p>";
  // ---------------- Results
  b += "<h2>Results</h2>";
  if (Sc && checks.length) {
    const nOk = checks.filter(c => c.status === "ok").length, mx = Math.max(0, ...Sc.missing.map(m => m.pct));
    const sk = Sc.items.map(i => i.skew), ku = Sc.items.map(i => i.kurtosis), ic = Sc.items.map(i => i.icc1), de = Sc.items.map(i => i.design_effect);
    let s = `${nOk} of ${checks.length} screening and assumption checks were met (Table ${TN.checks}). Missing data were limited (at most ${n(mx, 1)}% on any variable; ${Sc.complete_cases.toLocaleString("en")} complete cases). Item distributions were close to normal (skewness ${n(Math.min(...sk))} to ${n(Math.max(...sk))}, excess kurtosis ${n(Math.min(...ku))} to ${n(Math.max(...ku))}), and ${Sc.mahalanobis.n_flagged} cases were multivariate outliers at p < .001. ICC(1) values of ${n(Math.min(...ic))} to ${n(Math.max(...ic))} and design effects of ${n(Math.min(...de), 1)} to ${n(Math.max(...de), 1)} show that the nesting had to be modelled. Internal consistency was ${Sc.scales.map(x => `α = ${n(x.alpha)} (${x.scale})`).join(", ")}.`;
    if (Sc.level2 && Sc.level2.length) s += ` The Level-2 predictors showed no harmful collinearity (largest VIF = ${n(Math.max(...Sc.level2.map(l => l.vif)))}).`;
    const bad = checks.filter(c => c.status !== "ok");
    if (bad.length) s += " Checks not met: " + bad.map(c => `${c.check} (${c.result})`).join("; ") + ".";
    b += `<h3>Preliminary analyses</h3><p>${esc(s)}</p>`;
  }
  b += "<h3>Measurement model</h3><p>";
  if (M) {
    const m = fitOf(M.fit), w = M.ave.filter(a => a.level === 1), cw = M.factor_cor.filter(c => c.level === 1).map(c => Math.abs(c["std.all"])), cb = M.factor_cor.filter(c => c.level === 2);
    let s = `The two-level measurement model ${M.converged && M.admissible ? "converged to an admissible solution and " : "was not admissible; it "}fitted the data ${(m.cfi || 0) >= .95 ? "well" : "less well"}: ${m.rb ? "scaled " : ""}χ²(${n(m.df, 0)}) = ${n(m.chi, 2)}, p ${peq(m.p)}; CFI = ${n(m.cfi, 3)}; TLI = ${n(m.tli, 3)}; RMSEA = ${n(m.rmsea, 3)}; SRMR within = ${n(m.sw, 3)}; SRMR between = ${n(m.sb, 3)} (Table ${TN.fit}). `;
    if (m.p !== null && m.p !== undefined && m.p < .05) s += "The χ² test rejected exact fit, as is common with large samples; the approximate fit indices were judged instead. ";
    const sl = loads.filter(p => p.level === 1 && p["std.all"] !== null).map(p => p["std.all"]);
    if (sl.length) s += `Standardised within-level loadings ranged from ${n(Math.min(...sl))} to ${n(Math.max(...sl))} (Table ${TN.loadings}). `;
    if (w.length) {
      s += "Convergent validity was supported (" + w.map(a => `${a.factor}: AVE = ${n(a.ave)}, CR = ${n(a.cr)}`).join("; ") + "). ";
      const r = w.map(a => Math.sqrt(a.ave));
      if (cw.length) s += Math.min(...r) > Math.max(...cw) ? `Discriminant validity was supported at the within level: the square root of each factor's AVE (${n(Math.min(...r))}–${n(Math.max(...r))}) exceeded every within-level factor correlation (largest ${n(Math.max(...cw))}; Fornell & Larcker, 1981). ` : "Discriminant validity at the within level was not fully supported. ";
    }
    if (cb.length) { let top = cb[0]; for (const c of cb) if (Math.abs(c["std.all"]) > Math.abs(top["std.all"])) top = c;
      s += Math.abs(top["std.all"]) < .85 ? `Between-level factor correlations were high but below .85 (largest ${n(top["std.all"])}, ${top.lhs}–${top.rhs}; Table ${TN.cor}), so the store-level constructs were treated as distinct.` : `The largest between-level factor correlation was ${n(top["std.all"])} (${top.lhs}–${top.rhs}), which questions the distinctness of these cluster-level constructs.`; }
    b += esc(s);
  } else {
    const sl = loads.filter(p => p.level === 1 && p["std.all"] !== null).map(p => p["std.all"]);
    b += esc(`Standardised within-level loadings ranged from ${n(Math.min(...sl))} to ${n(Math.max(...sl))} (Table ${TN.loadings})` + (om.length ? `; within-level composite reliability (ω) was ${om.map(x => x.factor + " " + n(x.omega)).join(", ")}.` : "."));
  }
  b += "</p><h3>Structural model</h3><p>";
  const word = (cfi || 0) >= .95 && (rmsea || 1) <= .06 && (f.srmr_within || 1) <= .08 ? "fitted the data well" : (cfi || 0) >= .90 && (rmsea || 1) <= .08 ? "fitted the data acceptably" : "fitted the data poorly";
  let s2 = `The structural model ${o.admissible ? "converged to an admissible solution and " : "was not admissible; it "}${word}: ${robust ? "scaled " : ""}χ²(${n(df, 0)}) = ${n(chi, 2)}, p ${peq(pchi)}; CFI = ${n(cfi, 3)}; TLI = ${n(tli, 3)}; RMSEA = ${n(rmsea, 3)}; SRMR within = ${n(f.srmr_within, 3)}; SRMR between = ${n(f.srmr_between, 3)}. `;
  for (const [L, lab] of [[1, "Within clusters"], [2, "Between clusters"]]) { const rs = regs.filter(p => p.level === L); if (rs.length) s2 += lab + ", " + rs.map(p => `${p.rhs} → ${p.lhs} (b = ${n(p.est, 3)}, SE = ${n(p.se, 3)}, p ${peq(p.pvalue)}, β = ${n(p["std.all"])})`).join("; ") + ". "; }
  b += esc(s2 + `Table ${TN.paths} lists all paths.`) + "</p>";
  if (dr.length) b += `<h3>Indirect, conditional and moderated effects</h3><p>${esc(dr.map(d => `${d.label}: ${n(d.p.est, 3)}, ${d.mc ? "Monte Carlo " : ""}95% CI [${n(d.lo, 3)}, ${n(d.hi, 3)}]${(d.lo > 0 || d.hi < 0) ? "" : " (interval includes zero)"}.`).join(" ") + ` See Table ${TN.effects}.`)}</p>`;
  if (hyps.length) b += `<h3>Hypothesis tests</h3><p>${esc(`${hyps.filter(x => x.ev.ok).length} of ${hyps.length} hypotheses were supported (Table ${TN.hyp}). ` + hyps.map(x => `${x.code} was ${x.ev.ok ? "supported" : "not supported"} (${x.ev.evidence}).`).join(" "))}</p>`;
  b += `<p class="note"><i>These are associations in observational data and do not by themselves establish causal effects.</i></p>`;
  if ((o.warnings || []).length) b += `<div class="warn"><b>Messages from lavaan:</b><ul>${o.warnings.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
  // ---------------- Tables
  b += `<h2 class="pb">Tables</h2>`;
  const scr = {}; (Sc ? Sc.items : []).forEach(i => (scr[i.item] = i)); (Sc && Sc.level2 ? Sc.level2 : []).forEach(l => (scr[l.variable] = l));
  b += T(["Variable", "Level", "N", "M", "SD", "Skew", "Kurt.", "ICC"], (res.desc || []).map(d => [d.name, String(d.level), String(d.n), n(d.mean), n(d.sd), scr[d.name] ? n(scr[d.name].skew) : "—", scr[d.name] ? n(scr[d.name].kurtosis) : "—", d.level === 2 ? "—" : n(o.icc ? o.icc[d.name] : null)]), [2, 3, 4, 5, 6, 7],
    `Table ${TN.desc}|Descriptive Statistics, Distributions and Intraclass Correlations`, "Level-2 variables are described over clusters (each cluster counted once). Skew = skewness; Kurt. = excess kurtosis. ICC = share of an indicator's variance between clusters, from the two-level model.");
  if (TN.checks) b += T(["Check", "Result", "Criterion", "Met"], checks.map(c => [c.check, c.result, c.criterion, { ok: "Yes", warn: "Check", fail: "No" }[c.status]]), [],
    `Table ${TN.checks}|Data Screening and Assumption Checks`, "All checks are computed by the platform from the data and the lavaan output; flagged cases are never removed automatically.");
  const frow = (lab, ff) => { const m = fitOf(ff); return [lab, n(m.chi, 2), n(m.df, 0), pv(m.p), n(m.cfi, 3), n(m.tli, 3), n(m.rmsea, 3), n(m.sw, 3), n(m.sb, 3)]; };
  b += T(["Model", "χ²", "df", "p", "CFI", "TLI", "RMSEA", "SRMR W", "SRMR B"], (M ? [frow("Measurement model", M.fit)] : []).concat([frow("Structural model", f)]), [1, 2, 3, 4, 5, 6, 7, 8],
    `Table ${TN.fit}|Model Fit`, (robust ? "χ² is the Yuan–Bentler scaled statistic; CFI, TLI and RMSEA are the robust versions (Brosseau-Liard & Savalei, 2014). " : "") + "SRMR W/B = SRMR within / between.");
  const items = [...new Set(loads.filter(p => p.level === 1).map(p => p.rhs))];
  const mrow = it => { const w = loads.find(p => p.level === 1 && p.rhs === it), bb = loads.find(p => p.level === 2 && p.rhs === it); return [it, w ? w.lhs : "", w ? n(w.est, 3) : "—", w ? (w.se ? n(w.se, 3) : "1 (fixed)") : "—", w ? n(w["std.all"]) : "—", bb ? bb.lhs : "", bb ? n(bb["std.all"]) : "—"]; };
  let note = "λ = unstandardised loading" + (equal ? " (equal at both levels)" : "") + "; std. = completely standardised (structural model).";
  if (M) note += " " + M.ave.filter(a => a.level === 1).map(a => `${a.factor}: AVE = ${n(a.ave)}, CR = ${n(a.cr)}`).join("; ") + " (measurement model).";
  else if (om.length) note += " Within-level ω: " + om.map(x => `${x.factor} = ${n(x.omega)}`).join(", ") + ".";
  if (zero.length) note += " Between-level standardised loadings equal 1 because the between-level item residual variances are fixed at zero; AVE and CR are therefore reported for the within level only.";
  b += T(["Indicator", "Within factor", "λ", "SE", "λ std.", "Between factor", "λ std."], items.map(mrow), [2, 3, 4, 6], `Table ${TN.loadings}|Measurement Model: Factor Loadings at Each Level`, note);
  if (M) {
    const k = Math.max(...[1, 2].map(L => M.ave.filter(a => a.level === L).length)), rows = [];
    for (const [L, lab] of [[1, "Within level"], [2, "Between level"]]) {
      const fs = M.ave.filter(a => a.level === L).map(a => a.factor); if (!fs.length) continue;
      rows.push({ __sec: lab });
      fs.forEach((a, i) => { const cells = [a];
        fs.forEach((bb, j) => { if (j < i) { const c = M.factor_cor.find(x => x.level === L && ((x.lhs === a && x.rhs === bb) || (x.lhs === bb && x.rhs === a))); cells.push(c ? n(c["std.all"]) : "—"); }
          else if (j === i) { const av = M.ave.find(x => x.factor === a); cells.push(L === 1 ? `(${n(Math.sqrt(av.ave))})` : "—"); } else cells.push(""); });
        while (cells.length < k + 1) cells.push(""); rows.push(cells.slice(0, k + 1)); });
    }
    b += T(["Factor"].concat(Array.from({ length: k }, (_, i) => String(i + 1))), rows, Array.from({ length: k }, (_, i) => i + 1), `Table ${TN.cor}|Factor Correlations at Each Level (Measurement Model)`,
      "Within level: square root of AVE on the diagonal in parentheses (Fornell–Larcker criterion). Columns follow the row order within each level.");
  }
  const prow = p => [`${p.rhs} → ${p.lhs}`, n(p.est, 3), n(p.se, 3), n(p.z, 2), pv(p.pvalue), `[${n(p["ci.lower"], 3)}, ${n(p["ci.upper"], 3)}]`, n(p["std.all"])];
  const srows = []; for (const L of [1, 2]) { const rs = regs.filter(p => p.level === L); if (rs.length) { srows.push({ __sec: L === 1 ? "Within level (Level 1)" : "Between level (Level 2)" }); rs.forEach(p => srows.push(prow(p))); } }
  const covs = o.params.filter(p => p.op === "~~" && p.lhs !== p.rhs && [...facW, ...facB].includes(p.lhs) && [...facW, ...facB].includes(p.rhs));
  if (covs.length) { srows.push({ __sec: "Factor (residual) covariances" }); covs.forEach(p => srows.push([`${p.lhs} ↔ ${p.rhs} (L${p.level})`, n(p.est, 3), n(p.se, 3), n(p.z, 2), pv(p.pvalue), `[${n(p["ci.lower"], 3)}, ${n(p["ci.upper"], 3)}]`, n(p["std.all"])])); }
  const r2 = []; if (o.r2) Object.values(o.r2).forEach(v => { if (v && typeof v === "object") Object.entries(v).forEach(([k2, x]) => { if ([...facW, ...facB].includes(k2)) r2.push(`${k2} ${n(x)}`); }); });
  b += T(["Path", "b", "SE", "z", "p", "95% CI", "β"], srows, [1, 2, 3, 4, 5, 6], `Table ${TN.paths}|Structural Paths`, "b = unstandardised coefficient; β = completely standardised." + (r2.length ? " R² of the endogenous factors: " + r2.join(", ") + "." : ""));
  if (dr.length) b += T(["Effect", "Estimate", "SE", "p", "Delta 95% CI", "Monte Carlo 95% CI"], dr.map(d => [d.label, n(d.p.est, 3), n(d.p.se, 3), pv(d.p.pvalue), `[${n(d.p["ci.lower"], 3)}, ${n(d.p["ci.upper"], 3)}]`, d.mc ? `[${n(d.lo, 3)}, ${n(d.hi, 3)}]` : "—"]), [1, 2, 3, 4, 5],
    `Table ${TN.effects}|Indirect Effects, Conditional Indirect Effects and Index of Moderated Mediation`, `${o.mc_ci ? `Monte Carlo intervals: ${o.mc_ci.reps.toLocaleString("en")} draws, seed ${o.mc_ci.seed}. ` : ""}Conditional indirect effects are evaluated at the moderator values given (centred scale). An effect is supported when its interval excludes zero.`);
  if (hyps.length) b += T(["H", "Statement", "Expected", "Estimate and interval", "Result"], hyps.map(x => [x.code, x.text, x.dir === "+" ? "positive" : x.dir === "-" ? "negative" : "non-zero", x.ev.evidence, x.ev.ok ? "Supported" : "Not supported"]), [],
    `Table ${TN.hyp}|Summary of Hypothesis Tests`, "Supported = 95% interval excludes zero in the expected direction (Monte Carlo intervals for defined effects).");
  b += `<h2>Figures</h2>${diagrams(res).map((sv, i) => `<p class="cap"><b>Figure ${i + 1}</b></p><div class="fig">${sv}</div>`).join("")}<p class="note"><i>Note.</i> Standardised estimates; * p &lt; .05, ** p &lt; .01, *** p &lt; .001; dashed arrows are not significant.</p>`;
  b += `<h2>Appendix: Model syntax</h2><pre>${esc(res.syntax)}</pre>` + (res.input.measurement_model ? `<h3>Measurement model (step 1)</h3><pre>${esc(res.input.measurement_model)}</pre>` : "") + `
<h2>References</h2>
<p>Brosseau-Liard, P. E., &amp; Savalei, V. (2014). Adjusting incremental fit indices for nonnormality. <i>Multivariate Behavioral Research, 49</i>(5), 460–470.</p>
<p>Curran, P. J., West, S. G., &amp; Finch, J. F. (1996). The robustness of test statistics to nonnormality and specification error in confirmatory factor analysis. <i>Psychological Methods, 1</i>(1), 16–29.</p>
<p>Fornell, C., &amp; Larcker, D. F. (1981). Evaluating structural equation models with unobservable variables and measurement error. <i>Journal of Marketing Research, 18</i>(1), 39–50.</p>
<p>Hayes, A. F. (2015). An index and test of linear moderated mediation. <i>Multivariate Behavioral Research, 50</i>(1), 1–22.</p>
<p>Hu, L., &amp; Bentler, P. M. (1999). Cutoff criteria for fit indexes in covariance structure analysis. <i>Structural Equation Modeling, 6</i>(1), 1–55.</p>
<p>Kline, R. B. (2016). <i>Principles and practice of structural equation modeling</i> (4th ed.). Guilford Press.</p>
<p>Muthén, B. O., &amp; Satorra, A. (1995). Complex sample data in structural equation modeling. <i>Sociological Methodology, 25</i>, 267–316.</p>
<p>Preacher, K. J., &amp; Selig, J. P. (2012). Advantages of Monte Carlo confidence intervals for indirect effects. <i>Communication Methods and Measures, 6</i>(2), 77–98.</p>
<p>Preacher, K. J., Zyphur, M. J., &amp; Zhang, Z. (2010). A general multilevel SEM framework for assessing multilevel mediation. <i>Psychological Methods, 15</i>(3), 209–233.</p>
<p>Rosseel, Y. (2012). lavaan: An R package for structural equation modeling. <i>Journal of Statistical Software, 48</i>(2), 1–36.</p>
<p class="meta">Provenance: data SHA-256 ${res.data_sha256}; syntax SHA-256 ${res.syntax_sha256}; ${esc(res.versions.R)}; lavaan ${esc(res.versions.lavaan)}; estimated in the browser (webR) in ${res.seconds.toFixed(1)} s; columns ${esc(res.cols.join(", "))}.</p>`;
  return b;
}
function reportHTML(res) {
  const o = res.out, twoLevel = res.mode === "msem";
  const tbl = (head, rows, cap) => `<table><caption>${esc(cap)}</caption><thead><tr>${head.map(x => `<th>${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => r.__sec ? `<tr class="sec"><td colspan="${head.length}">${esc(r.__sec)}</td></tr>` : `<tr>${(r.cells || r).map(c => `<td>${esc(c instanceof Node ? c.textContent : c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const latent = latentSet(o);
  let body = `<h1>${twoLevel ? "Two-level structural equation model" : "Confirmatory factor analysis"}</h1>
<p class="meta">${esc(res.dataName)} · ${new Date(res.when).toLocaleString()} · IIM Kozhikode MLM &amp; SEM Studio ${APP_VERSION}</p>
<h2>Method</h2><p>${twoLevel ? `A two-level structural equation model was estimated with ${Number(o.nobs).toLocaleString()} observations in ${o.nclusters} clusters (cluster variable: ${esc(res.input.cluster)}). Each Level-1 variable was decomposed into within- and between-cluster components with separate models at each level.` : `A confirmatory factor analysis was estimated on ${Number(o.nobs).toLocaleString()} observations.`} Estimation used ${esc(o.estimator)}${o.estimator === "MLR" ? " (maximum likelihood with robust, Huber–White standard errors and a scaled χ² test)" : o.estimator === "WLSMV" ? " (diagonally weighted least squares with robust standard errors and a mean- and variance-adjusted χ²)" : " (maximum likelihood)"} in lavaan ${esc(o.lavaan_version)} (Rosseel, 2012) in ${esc(res.versions.R)}, run in the browser through webR. Missing data: ${esc(o.missing === "ml" ? "full-information maximum likelihood" : o.missing)}.</p>
${res.reasons.zero_residuals ? `<p>Between-level residual variances of the indicators were fixed at zero: ${esc(res.reasons.zero_residuals)}</p>` : ""}
${(res.reasons.residual_covariances || []).length ? `<p>Residual covariances were added: ${esc(res.reasons.residual_covariances.join("; "))}.</p>` : ""}
<h2>Results</h2>${interpret(res).map(t => `<p>${esc(t)}</p>`).join("")}
${(o.warnings || []).length ? `<div class="warn"><b>Messages from lavaan:</b><ul>${o.warnings.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
${diagrams(res).map(s => `<div class="fig">${s}</div>`).join("")}
${tbl(["Index", "Value", "Guide", "Judgement"], fitRows(o.fit || {}), "Table 1. Model fit")}`;
  const lv = twoLevel ? [1, 2] : [null]; let tn = 2;
  for (const L of lv) body += tbl(PHEAD, sectionRows(o.params.filter(p => L === null || p.level === L), SECTIONS(latent)), `Table ${tn++}. ${L ? LEVELNAME[L] : "Parameter estimates"}`);
  const defd = o.params.filter(p => p.op === ":=");
  if (defd.length) body += tbl(PHEAD, defd.map(p => paramRow(p)), `Table ${tn++}. Contextual and indirect effects`);
  if (o.icc) body += tbl(["Variable", "ICC"], Object.entries(o.icc).map(([k, v]) => [k, C.fmtR(v, 3)]), `Table ${tn++}. Intraclass correlations`);
  if (o.omega) body += tbl(["Factor", "ω", "α", "AVE"], Object.keys(o.omega).map(f => [f, C.fmtR(o.omega[f]), C.fmtR(o.alpha ? o.alpha[f] : null), C.fmtR(o.ave ? o.ave[f] : null)]), `Table ${tn++}. Reliability and convergent validity`);
  if (o.htmt) body += tbl([""].concat(o.htmt.names), o.htmt.names.map((a, i) => [a].concat(o.htmt.matrix[i].map((v, j) => j === i ? "—" : C.fmtR(v, 2)))), `Table ${tn++}. HTMT ratios`);
  if (o.invariance) body += tbl(["Model", "χ²", "df", "CFI", "RMSEA", "SRMR"], o.invariance.models.map(m => [m.model, C.fmt(m.chisq, 3), C.fmt(m.df, 0), C.fmtR(m.cfi), C.fmtR(m.rmsea), C.fmtR(m.srmr)]), `Table ${tn++}. Measurement invariance`);
  body += `<h2>Model syntax</h2><pre>${esc(res.syntax)}</pre>
<h2>References</h2><p>Cheung, G. W., &amp; Rensvold, R. B. (2002). Evaluating goodness-of-fit indexes for testing measurement invariance. <i>Structural Equation Modeling, 9</i>(2), 233–255.</p>
<p>Henseler, J., Ringle, C. M., &amp; Sarstedt, M. (2015). A new criterion for assessing discriminant validity in variance-based structural equation modeling. <i>Journal of the Academy of Marketing Science, 43</i>(1), 115–135.</p>
<p>Hu, L., &amp; Bentler, P. M. (1999). Cutoff criteria for fit indexes in covariance structure analysis. <i>Structural Equation Modeling, 6</i>(1), 1–55.</p>
<p>Jorgensen, T. D., Pornprasertmanit, S., Schoemann, A. M., &amp; Rosseel, Y. (2022). <i>semTools: Useful tools for structural equation modeling</i> [R package].</p>
<p>Preacher, K. J., Zyphur, M. J., &amp; Zhang, Z. (2010). A general multilevel SEM framework for assessing multilevel mediation. <i>Psychological Methods, 15</i>(3), 209–233.</p>
<p>Rosseel, Y. (2012). lavaan: An R package for structural equation modeling. <i>Journal of Statistical Software, 48</i>(2), 1–36.</p>
<p class="meta">Provenance: data SHA-256 ${res.data_sha256}; syntax SHA-256 ${res.syntax_sha256}; ${esc(res.versions.R)}; lavaan ${esc(res.versions.lavaan)}; semTools ${esc(res.versions.semTools)}; columns ${esc(res.cols.join(", "))}.</p>`;
  if (twoLevel) body = pubReportMSEM(res);
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>SEM report — ${esc(res.dataName)}</title><style>
body{font:11.5pt/1.5 "Times New Roman",Georgia,serif;color:#111;max-width:860px;margin:30px auto;padding:0 24px}
h1{font-size:18pt;margin:0 0 4px}h2{font-size:13pt;margin:22px 0 6px}.meta{color:#555;font-size:9.5pt}
table{border-collapse:collapse;width:100%;margin:14px 0 6px;font-size:9.5pt}caption{text-align:left;font-style:italic;padding-bottom:5px}
th{border-top:1.5px solid #000;border-bottom:1px solid #000;text-align:left;padding:4px 6px}td{padding:3px 6px;border-bottom:1px solid #eee}
tr.sec td{font-weight:bold;border-bottom:1px solid #999;padding-top:8px}pre{background:#f6f6f6;padding:10px;font-size:9pt;white-space:pre-wrap}
.warn{border:1px solid #d9b35a;background:#fff8e6;padding:6px 12px;font-size:10pt}.fig{margin:12px 0;overflow-x:auto}.fig svg{max-width:100%;height:auto}
h3{font-size:11.5pt;font-style:italic;margin:14px 0 4px}td.n{text-align:right;font-variant-numeric:tabular-nums}th{white-space:nowrap}
table tbody tr:last-child td{border-bottom:1.5px solid #000}.note{font-size:9.5pt;margin:2px 0 14px}.cap{margin:14px 0 0}
@media print{body{margin:0}.pb{page-break-before:always}table{page-break-inside:avoid}}</style></head><body>${body}</body></html>`;
}
function pExport() {
  const w = h("div"); const res = S.result;
  if (!res || res.out.status !== "ok") { w.append(head("Step 4", "Report & export", "Estimate a model first.")); return w; }
  w.append(head("Step 4", "Report & export", "Everything is generated in this tab from the verified lavaan output."));
  const o = res.out;
  S.hyp = S.hyp || [];
  if (res.mode === "msem") w.append(hypEditor(res));
  const items = [
    ["Report (HTML, print to PDF)", res.mode === "msem" ? "Publication-style (APA 7) report: method, results write-up, hypothesis tests, descriptives and ICCs, measurement model by level, structural paths, indirect and conditional effects with Monte Carlo CIs, path diagrams, syntax, references and provenance. Print → Save as PDF; Word opens it too." : "Method, results in words, path diagram, all tables, syntax, references and provenance. Open it and use the browser's Print → Save as PDF; Word opens it too.", () => download(`SEM_report_${Date.now()}.html`, reportHTML(res), "text/html;charset=utf-8")],
    ["Open the report for printing", "Opens the report in a new tab, ready for Print → Save as PDF.", () => { const wdw = window.open("", "_blank"); if (!wdw) throw new Error("The browser blocked the new tab; allow pop-ups or use the download above."); wdw.document.write(reportHTML(res)); wdw.document.close(); }],
    ["Excel workbook of all tables", "Fit, every parameter (both levels), defined effects, ICC, R², reliability, HTMT, invariance, syntax and settings.", () => {
      if (!window.XLSX) throw new Error("The Excel writer did not load (cdnjs.cloudflare.com). Use the JSON or HTML export instead.");
      const X = window.XLSX, wb = X.utils.book_new();
      const add = (name, rows) => { if (rows && rows.length) X.utils.book_append_sheet(wb, X.utils.json_to_sheet(rows), name); };
      add("Fit", Object.entries(o.fit || {}).map(([k, v]) => ({ index: FITLAB[k] || k, key: k, value: v })));
      add("Parameters", pRows(o.params.filter(p => p.op !== ":=")));
      add("Defined effects", pRows(o.params.filter(p => p.op === ":=")));
      if (o.icc) add("ICC", Object.entries(o.icc).map(([k, v]) => ({ variable: k, icc: v })));
      if (o.r2) add("R2", Object.entries(o.r2).flatMap(([b, v]) => Object.entries(v).map(([k, x]) => ({ block: b, variable: k, r2: x }))));
      if (o.omega) add("Reliability", Object.keys(o.omega).map(f => ({ factor: f, omega: o.omega[f], alpha: o.alpha ? o.alpha[f] : null, ave: o.ave ? o.ave[f] : null })));
      if (o.htmt) add("HTMT", o.htmt.names.map((a, i) => Object.assign({ factor: a }, Object.fromEntries(o.htmt.names.map((b, j) => [b, o.htmt.matrix[i][j]])))));
      if (o.invariance) add("Invariance", o.invariance.models);
      if (o.modindices) add("Modification indices", o.modindices);
      add("Warnings", (o.warnings || []).map(x => ({ message: x })));
      add("Syntax", res.syntax.split("\n").map(l => ({ line: l })));
      add("Settings", [{ data: res.dataName, rows: res.n_rows, observations_used: o.nobs, clusters: o.nclusters ?? "", estimator: o.estimator, missing: o.missing, R: res.versions.R, lavaan: res.versions.lavaan, semTools: res.versions.semTools, data_sha256: res.data_sha256, syntax_sha256: res.syntax_sha256, when: res.when, studio: APP_VERSION }]);
      download(`SEM_tables_${Date.now()}.xlsx`, new Blob([X.write(wb, { type: "array", bookType: "xlsx" })], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
    }],
    ["R script (reproducible)", "lavaan code that reproduces this analysis in R or RStudio, with the exported data file.", () => download("sem_analysis.R", rScript(res))],
    ["Data used (CSV)", `The ${res.cols.length} columns used by the model, after preparation steps.`, () => download("analysis_data.csv", C.toCSV(S.tab, res.cols), "text/csv;charset=utf-8")],
    ["Model syntax (.lav text)", "The lavaan syntax exactly as estimated.", () => download("model_syntax.lav.txt", res.syntax)],
    ["Full results (JSON)", "The complete lavaan output object with provenance, for archiving or further processing.", () => download("sem_results.json", JSON.stringify({ studio: APP_VERSION, data: res.dataName, when: res.when, versions: res.versions, data_sha256: res.data_sha256, syntax_sha256: res.syntax_sha256, syntax: res.syntax, input: res.input, preparation: res.log, decisions: res.reasons, output: o }, null, 1), "application/json")],
  ];
  w.append(h("div", { class: "card" }, items.map(([t, d, fn]) => h("div", { class: "row", style: "justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--line-2)" },
    h("div", { style: "max-width:720px" }, h("b", {}, t), h("div", { class: "muted", style: "font-size:.88rem" }, d)),
    h("button", { class: "btn", onclick: () => guard(async () => fn()) }, "Download")))));
  return w;
}

/* ============================================================== page: check calculations */
function close(a, b, kind) {
  if (a === null || a === undefined || b === null || b === undefined) return a === b;
  const tol = kind === "se" ? 2e-3 + 2e-3 * Math.abs(b) : 1e-3 + 1e-3 * Math.abs(b);
  return Math.abs(a - b) <= tol;
}
async function runChecks() {
  const ref = await (await fetch("selftest_reference.json", { cache: "no-cache" })).json();
  const R = { started: new Date().toISOString(), rows: [], versions: Object.assign({}, RT.versions), ref: ref.generated_with };
  S.check = R; render();
  const add = (group, what, got, want, pass, note) => { R.rows.push({ group, what, got, want, pass, note }); };
  const compareParams = (group, got, want) => {
    let n = 0, bad = 0, maxd = 0, maxse = 0;
    for (const p of want) {
      const g = got.find(q => q.lhs === p.lhs && q.op === p.op && q.rhs === p.rhs && (p.level === null || p.level === undefined || q.level === p.level));
      if (!g) { bad++; continue; }
      n++;
      const d = Math.abs(g.est - p.est); if (d > maxd) maxd = d;
      if (p.se && g.se) { const ds = Math.abs(g.se - p.se); if (ds > maxse) maxse = ds; }
      if (!close(g.est, p.est) || (p.se && g.se && !close(g.se, p.se, "se"))) bad++;
    }
    add(group, `All ${want.length} parameter estimates and standard errors`, `max |Δ estimate| = ${maxd.toExponential(1)}, max |Δ SE| = ${maxse.toExponential(1)}`, `${want.length} parameters`, bad === 0, bad ? `${bad} outside tolerance` : "");
  };
  const fitRowsCheck = (group, got, want, twoLevel) => {
    for (const [k, v] of Object.entries(want)) {
      if (twoLevel && k === "chisq") {   // chi-square = 2 x (saturated - model log-likelihood); the saturated two-level model is iterative
        const ok = Math.abs(got[k] - v) <= 0.005 * Math.abs(v) + 1e-3;
        add(group, "χ² (tolerance 0.5%)", C.fmt(got[k], 4), C.fmt(v, 4), ok, "Newer lavaan versions estimate the saturated two-level model more precisely; the model log-likelihood row is the strict test.");
      } else add(group, FITLAB[k] || k, C.fmt(got[k], 4), C.fmt(v, 4), close(got[k], v));
    }
  };
  const loglCheck = (group, got, want) => add(group, "Model log-likelihood (strict)", C.fmt(got, 4), C.fmt(want, 4), Math.abs(got - want) <= 0.01);
  try {
    // 0. builder and validator
    const kd = await loadKonkan(true);
    const ksd = C.describe(C.clusterValues(kd.t.cols.Workload_Pressure, kd.t.cols.Store_ID)).sd;
    const kspec = specFromState(KONKAN_SPEC(ksd));
    const kSyntax = C.buildMSEM(kspec), kMeas = C.buildMSEM(C.measurementSpec(kspec)), kScreen = C.screenSpec(kspec, kd.t.names);
    add("Model builder", "Konkan Fresh structural model: syntax identical to the server edition's builder", kSyntax === ref.konkan.model ? "identical" : "different", "identical", kSyntax === ref.konkan.model);
    add("Model builder", "Konkan Fresh measurement model: syntax identical", kMeas === ref.konkan.measurement_model ? "identical" : "different", "identical", kMeas === ref.konkan.measurement_model);
    add("Model builder", "Data screening settings identical", JSON.stringify(kScreen) === JSON.stringify(ref.konkan.screen) ? "identical" : "different", "identical", JSON.stringify(kScreen) === JSON.stringify(ref.konkan.screen));
    const bad = C.validateSyntax("F =~ a + b + c\nx := system(1)", ["a", "b", "c"], false);
    add("Model builder", "Unsafe syntax is refused", bad.length ? "refused" : "accepted", "refused", bad.length > 0);
    render();
    // 1. CFA
    const hs = await rDataset("HolzingerSwineford1939");
    const cin = { model: ref.cfa.model, estimator: "ML", missing: "listwise", std_lv: false, factors: ref.cfa.factors, ordered: [], group: "", invariance: false };
    const c1 = await rRun("cfa.R", cin, hs, hs.names.filter(n => /^x\d$/.test(n)));
    if (c1.status !== "ok") throw new Error("CFA failed: " + c1.message);
    fitRowsCheck("CFA — Holzinger & Swineford (1939)", c1.fit, ref.cfa.fit);
    for (const f of Object.keys(ref.cfa.omega)) add("CFA — Holzinger & Swineford (1939)", `ω ${f}`, C.fmt(c1.omega?.[f], 4), C.fmt(ref.cfa.omega[f], 4), close(c1.omega?.[f], ref.cfa.omega[f]));
    for (const f of Object.keys(ref.cfa.ave)) add("CFA — Holzinger & Swineford (1939)", `AVE ${f}`, C.fmt(c1.ave?.[f], 4), C.fmt(ref.cfa.ave[f], 4), close(c1.ave?.[f], ref.cfa.ave[f]));
    compareParams("CFA — Holzinger & Swineford (1939)", c1.params, ref.cfa.params);
    render();
    // 2. invariance
    const c2 = await rRun("cfa.R", Object.assign({}, cin, { group: "school", invariance: true }), hs, hs.names.filter(n => /^x\d$/.test(n) || n === "school"));
    if (c2.status !== "ok") throw new Error("Invariance failed: " + c2.message);
    ["configural", "metric", "scalar", "strict"].forEach((m, i) => { const g = c2.invariance.models[i]; add("Measurement invariance — by school", `${m} χ² (df ${ref.invariance.df[i]})`, C.fmt(g?.chisq, 3), C.fmt(ref.invariance.chisq[i], 3), close(g?.chisq, ref.invariance.chisq[i]) && g.df === ref.invariance.df[i]); });
    render();
    // 3. two-level SEM (lavaan tutorial)
    const dt = await rDataset("Demo.twolevel");
    const t1 = await rRun("msem.R", { model: ref.twolevel.model, cluster: "cluster", estimator: "ML", missing: "listwise" }, dt, ["y1", "y2", "y3", "x1", "x2", "x3", "w1", "w2", "cluster"]);
    if (t1.status !== "ok") throw new Error("Two-level model failed: " + t1.message);
    fitRowsCheck("Two-level SEM — lavaan Demo.twolevel", t1.fit, ref.twolevel.fit, true);
    loglCheck("Two-level SEM — lavaan Demo.twolevel", t1.fit.logl, ref.twolevel.logl);
    compareParams("Two-level SEM — lavaan Demo.twolevel", t1.params, ref.twolevel.params);
    render();
    // 4. the example case: Konkan Fresh, the full job the software sends (measurement model, screening, structural model, Monte Carlo)
    const G = "Two-level SEM — Konkan Fresh case (MLR)";
    const kcols = kd.t.names.filter(n => new RegExp("\\b" + n.replace(".", "\\.") + "\\b").test(kSyntax)).concat(["Store_ID"]);
    const k = await rRun("msem.R", { model: kSyntax, cluster: "Store_ID", estimator: "MLR", missing: "listwise", mc_reps: ref.konkan.mc_reps, mc_seed: ref.konkan.mc_seed,
      measurement_model: kMeas, screen: kScreen }, kd.t, kcols);
    if (k.status !== "ok") throw new Error("Konkan Fresh model failed: " + k.message);
    add(G, "Admissible solution", k.admissible ? "yes" : "no", "yes", k.admissible === true);
    add(G, "Observations used", k.nobs, ref.konkan.nobs, k.nobs === ref.konkan.nobs);
    fitRowsCheck(G, k.fit, ref.konkan.fit, true);
    loglCheck(G, k.fit.logl, ref.konkan.logl);
    compareParams(G, k.params, ref.konkan.params);
    let mcBad = 0, mcMax = 0;
    for (const m of ref.konkan.mc) { const g = (k.mc_ci?.rows || []).find(x => x.name === m.name); if (!g) { mcBad++; continue; }
      for (const key of ["est", "ci.lower", "ci.upper"]) { const d = Math.abs(g[key] - m[key]); if (d > mcMax) mcMax = d; if (d > 1e-3) mcBad++; } }
    add(G, `Monte Carlo 95% CIs of all ${ref.konkan.mc.length} indirect, conditional and moderated effects (same seed, same draws)`, `max |Δ| = ${mcMax.toExponential(1)}`, "identical to 3 decimals", mcBad === 0 && (k.mc_ci?.rows || []).length === ref.konkan.mc.length);
    const mf = k.measurement?.fit || {};
    add(G, "Measurement model χ² (tolerance 0.5%)", C.fmt(mf.chisq, 4), C.fmt(ref.konkan.measurement_fit.chisq, 4), Math.abs(mf.chisq - ref.konkan.measurement_fit.chisq) <= 0.005 * ref.konkan.measurement_fit.chisq);
    add(G, "Measurement model SRMR within / between", `${C.fmt(mf.srmr_within, 4)} / ${C.fmt(mf.srmr_between, 4)}`, `${C.fmt(ref.konkan.measurement_fit.srmr_within, 4)} / ${C.fmt(ref.konkan.measurement_fit.srmr_between, 4)}`,
      close(mf.srmr_within, ref.konkan.measurement_fit.srmr_within) && close(mf.srmr_between, ref.konkan.measurement_fit.srmr_between));
    let aveBad = 0; for (const a of ref.konkan.ave) { const g = (k.measurement?.ave || []).find(x => x.factor === a.factor); if (!g || !close(g.ave, a.ave) || !close(g.cr, a.cr)) aveBad++; }
    add(G, "AVE and composite reliability of all factors", aveBad ? `${aveBad} differ` : "identical", "identical", aveBad === 0);
    let scBad = 0; for (const a of ref.konkan.alpha) { const g = (k.screening?.scales || []).find(x => x.scale === a.scale); if (!g || !close(g.alpha, a.alpha)) scBad++; }
    for (const a of ref.konkan.icc1) { const g = (k.screening?.items || []).find(x => x.item === a.item); if (!g || !close(g.icc1, a.icc1) || !close(g.skew, a.skew) || !close(g.kurtosis, a.kurtosis)) scBad++; }
    add(G, "Data screening: α, ICC(1), skewness and kurtosis of every item", scBad ? `${scBad} differ` : "identical", "identical", scBad === 0);
  } catch (e) {
    add("Error", e.message || String(e), "", "", false);
  }
  R.finished = new Date().toISOString();
  render();
}
function specFromState(m) { const keep = S.msem; S.msem = m; try { return specMSEM(); } finally { S.msem = keep; } }
function pCheck() {
  const w = h("div");
  w.append(head("Verification", "Check calculations", "Re-runs reference analyses in this browser through exactly the same code path as your own analyses and compares every number with results computed independently on a server with R and lavaan."));
  const gate = rGate(); if (gate) w.append(gate);
  const R = S.check;
  w.append(h("div", { class: "card" },
    h("p", {}, "Four reference analyses are run: three published lavaan benchmarks (the CFA of Holzinger & Swineford, 1939, its measurement-invariance sequence, and lavaan's two-level SEM example Demo.twolevel) and the complete Konkan Fresh case exactly as the software runs it: data screening, measurement model, structural model and 20,000 Monte Carlo draws, so you can see that this browser reproduces the server edition's results. The reference values were computed with ", h("b", {}, "R 4.3.3 and lavaan 0.6-17"), " on a server; this browser runs ", h("b", {}, RT.versions.lavaan ? `lavaan ${RT.versions.lavaan}` : "the current lavaan"), ". Tolerance: estimates and fit within 0.001 + 0.1%; standard errors within 0.002 + 0.2%; model log-likelihoods within 0.01. Two-level χ² is allowed 0.5%, because newer lavaan versions estimate the saturated two-level model more precisely (the model itself is tested strictly through its log-likelihood)."),
    h("button", { class: "btn primary", disabled: RT.state !== "ready" || (R && !R.finished) || null, onclick: () => guard(runChecks) }, R && !R.finished ? "Running…" : "Run the checks (about 3–5 minutes)")));
  if (R) {
    const pass = R.rows.filter(r => r.pass).length, all = R.rows.length;
    if (R.finished) w.append(h("div", { class: "alert " + (pass === all ? "ok" : "bad") }, h("b", {}, pass === all ? `All ${all} checks passed.` : `${all - pass} of ${all} checks failed.`), ` Browser: ${R.versions.R}, lavaan ${R.versions.lavaan}, semTools ${R.versions.semTools}. Reference: ${R.ref.R}, lavaan ${R.ref.lavaan}.`));
    else w.append(h("div", { class: "alert info" }, h("span", { class: "spin dark" }), ` Running… ${all} checks done.`));
    const rows = []; let g = "";
    R.rows.forEach(r => { if (r.group !== g) { rows.push({ __sec: r.group }); g = r.group; } rows.push({ cells: [r.what, String(r.got), String(r.want), h("span", { class: "tag " + (r.pass ? "good" : "poor") }, r.pass ? "pass" : "fail"), r.note || ""], __flag: !r.pass }); });
    w.append(h("div", { class: "card" }, table(["Check", "This browser", "Reference", "Result", "Note"], rows, { num: [1, 2] })));
  }
  w.append(h("div", { class: "card" }, h("h3", {}, "Multilevel regression (HLM) engine"),
    h("p", {}, "The multilevel regression page uses a separate Python engine. It was checked against R's lme4 on two datasets (Models 0–4: coefficients, standard errors, variance components, likelihoods and deviance tests): 146 of 146 quantities agree within tolerance. The benchmark scripts are in the GitHub repository (tests/benchmarks).")));
  return w;
}

/* ============================================================== page: guide */
function pGuide() {
  const w = h("div");
  w.append(head("Guide", "How to use this page", null));
  w.append(h("div", { class: "card prose" },
    h("h3", {}, "Workflow"),
    h("p", {}, "1. Data: upload a file (or open an example), choose the cluster identifier, reverse-code negatively worded items. 2. Model: build the factors and paths for each level; the syntax is generated and checked. 3. Results: interpretation, path diagram, fit, estimates, ICCs and diagnostics. 4. Report & export: HTML/PDF report, Excel tables, R script, data and JSON."),
    h("h3", {}, "What this page can and cannot do"),
    table(["Analysis", "Here", "Notes"], [
      ["CFA, reliability (ω, α), AVE, HTMT", "Yes", "ML, MLR, WLSMV (ordinal items)"],
      ["Measurement invariance across groups", "Yes", "configural, metric, scalar, strict"],
      ["Two-level CFA / SEM (within and between models)", "Yes", "ML or MLR; continuous indicators"],
      ["Multilevel mediation (2-1-1, 1-1-1, 2-2-1) and contextual effects", "Yes", "delta-method CIs, as Mplus by default"],
      ["Random intercepts and slopes, cross-level interactions (observed variables)", "Yes — Multilevel regression page", "verified against lme4"],
      ["Random slopes inside an SEM (cross-level moderation of latent paths)", "No", "needs Mplus (TYPE = TWOLEVEL RANDOM) or a Bayesian model"],
      ["Two-level SEM with categorical indicators; three-level SEM", "No", "needs Mplus"],
      ["Bootstrap / Monte Carlo CIs for indirect effects", "Not yet", "planned"],
    ]),
    h("h3", {}, "Reading the output"),
    h("p", {}, "Fit: CFI/TLI ≥ .95 and RMSEA ≤ .06 suggest good fit; SRMR ≤ .08. In two-level models SRMR is reported for each level; the between-level value rests on the number of clusters. Check admissibility first: negative variances or a failed post-estimation check mean the estimates should not be interpreted."),
    h("p", {}, "Within effects compare individuals in the same cluster; between effects compare cluster averages. A contextual effect (between − within) tells whether the cluster average matters beyond the individual's own score; it is meaningful when the factor loadings are equal across levels."),
    h("h3", {}, "Privacy and technology"),
    h("p", {}, "R 4.x and lavaan run inside this browser tab through webR (WebAssembly). On the first visit the browser downloads R (≈ 30 MB) and the lavaan packages from webr.r-wasm.org and repo.r-wasm.org; later visits use the browser cache. Your data never leave the tab."),
    h("h3", {}, "References"),
    h("p", {}, "Rosseel, Y. (2012). lavaan: An R package for structural equation modeling. Journal of Statistical Software, 48(2). · Preacher, K. J., Zyphur, M. J., & Zhang, Z. (2010). A general multilevel SEM framework for assessing multilevel mediation. Psychological Methods, 15(3). · Hu, L., & Bentler, P. M. (1999). Structural Equation Modeling, 6(1).")));
  return w;
}

/* ============================================================== start */
if (location.hash === "#check") S.page = "check";
if (location.hash === "#guide") S.page = "guide";
render();
startR();
window.__IIMK_SEM = { S, RT, runChecks, preset, rRun };   // for automated tests
