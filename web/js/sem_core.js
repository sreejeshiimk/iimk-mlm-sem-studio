/* IIMK MLM & SEM — browser core: data parsing, lavaan syntax builder and validator, descriptive tools.
   Pure functions (no DOM), shared by sem.html and the Node tests (tests/web/test_sem_core.js).
   The syntax builder mirrors iimk_platform/lavaan_syntax.py exactly (tested for identical output). */
(function (root) {
  "use strict";
  const IDENT = "[A-Za-z][A-Za-z0-9_.]*";
  const identRe = new RegExp("^" + IDENT + "$");
  const isName = (s) => identRe.test(s || "");
  const OPS = ["=~", "~~", ":=", "==", "~", "<", ">"];
  const FORBIDDEN = /["'`$@;{}\[\]\\!&|?]|<-|->|\b(?:system|eval|parse|library|require|source|file|Sys\.|shell|quit|q)\s*\(/;
  const FUNC_CALL = new RegExp(IDENT + "\\s*\\(");
  const MODIFIER = new RegExp("^(?:(?:-?\\d+(?:\\.\\d+)?|NA|" + IDENT + ")\\s*\\*\\s*)?" + IDENT + "$");

  /* ------------------------------------------------------------------ validator (port of validate_syntax) */
  function validateSyntax(model, observed, twoLevel) {
    const probs = [];
    if (!model || !model.trim()) return ["The model is empty."];
    if (model.length > 20000) return ["The model syntax is too long."];
    const obs = new Set(observed);
    const latent = new Set(), labels = new Set();
    const lines = model.split(/\r?\n/).map(l => l.split("#")[0].trim()).filter(Boolean);
    const levelsSeen = [];
    for (const ln of lines) {
      if (ln.toLowerCase().startsWith("level:")) continue;
      if (ln.includes("=~")) { const lhs = ln.split("=~")[0].trim(); if (isName(lhs)) latent.add(lhs); }
      const rhs = ln.includes("~") ? ln.slice(ln.indexOf("~") + 1) : "";
      for (const term of rhs.split("+")) {
        const m = term.match(new RegExp("^\\s*(" + IDENT + ")\\s*\\*\\s*" + IDENT + "\\s*$"));
        if (m && m[1] !== "NA") labels.add(m[1]);
      }
    }
    lines.forEach((ln, k) => {
      const i = k + 1;
      if (FORBIDDEN.test(ln)) { probs.push(`Line ${i}: characters or calls that are not lavaan model syntax are not allowed: '${ln}'.`); return; }
      if (ln.toLowerCase().startsWith("level:")) {
        const lv = ln.split(":")[1].trim();
        if (!["1", "2", "within", "between"].includes(lv)) probs.push(`Line ${i}: use 'level: 1' and 'level: 2'.`);
        levelsSeen.push(lv); return;
      }
      const op = OPS.find(o => ln.includes(o));
      if (!op) { probs.push(`Line ${i}: no lavaan operator (=~, ~, ~~, :=, ==, <, >) found: '${ln}'.`); return; }
      const at = ln.indexOf(op);
      const lhs = ln.slice(0, at).trim(), rhs = ln.slice(at + op.length).trim();
      if ([":=", "==", "<", ">"].includes(op)) {
        if (op === ":=" && !isName(lhs)) probs.push(`Line ${i}: the name before ':=' must be a simple name.`);
        const expr = op === ":=" ? rhs : lhs + " " + rhs;
        if (FUNC_CALL.test(expr)) probs.push(`Line ${i}: functions are not allowed in defined parameters or constraints; use + - * / ^ and parameter labels only.`);
        for (const tok of expr.match(new RegExp(IDENT, "g")) || []) if (!labels.has(tok) && tok !== lhs) probs.push(`Line ${i}: '${tok}' is not a parameter label defined in the model.`);
        if (/[^A-Za-z0-9_.\s+\-*/^()]/.test(expr)) probs.push(`Line ${i}: only arithmetic (+ - * / ^ and brackets) is allowed in '${ln}'.`);
        return;
      }
      if (!isName(lhs)) probs.push(`Line ${i}: '${lhs}' is not a valid variable or factor name.`);
      for (const t0 of rhs.split("+")) {
        const term = t0.trim();
        if (!term) { probs.push(`Line ${i}: empty term.`); continue; }
        if (term === "1" && op === "~") continue;
        if (!MODIFIER.test(term)) { probs.push(`Line ${i}: '${term}' is not supported (use name, label*name, number*name or NA*name).`); continue; }
        const v = term.split("*").pop().trim();
        if (!obs.has(v) && !latent.has(v)) probs.push(`Line ${i}: '${v}' is neither a column of the data nor a factor defined with =~.`);
      }
      if (!obs.has(lhs) && !latent.has(lhs)) probs.push(`Line ${i}: '${lhs}' is neither a column of the data nor a factor defined with =~.`);
    });
    if (twoLevel) {
      const s = [...new Set(levelsSeen)].sort().join(",");
      if (s !== "1,2" && s !== "between,within") probs.push("A two-level model needs both a 'level: 1' (within) and a 'level: 2' (between) block.");
    } else if (levelsSeen.length) probs.push("'level:' blocks are only allowed in the multilevel SEM module.");
    return probs;
  }

  /* ------------------------------------------------------------------ builders (port of build_cfa / build_msem) */
  function buildCFA(spec) {
    const lines = [];
    for (const f of spec.factors) lines.push(`${f.name} =~ ` + f.items.join(" + "));
    for (const [a, b] of spec.residual_covs || []) lines.push(`${a} ~~ ${b}`);
    return lines.join("\n");
  }
  function levelLines(L, suffix, labels, loadLabels) {
    const out = [];
    for (const f of L.factors || []) {
      const ll = loadLabels[f.name];
      if (ll) out.push(`${f.name} =~ ` + [f.items[0]].concat(f.items.slice(1).map((it, j) => `${ll[j + 1]}*${it}`)).join(" + "));
      else out.push(`${f.name} =~ ` + f.items.join(" + "));
    }
    for (const [y, xs] of L.regressions || []) {
      out.push(`${y} ~ ` + xs.map(x => { const lab = labels.get(`${suffix}|${y}|${x}`); return lab ? `${lab}*${x}` : x; }).join(" + "));
    }
    for (const [a, b] of L.covariances || []) out.push(`${a} ~~ ${b}`);
    const used = new Set();
    for (const f of L.factors || []) f.items.forEach(x => used.add(x));
    for (const [y, xs] of L.regressions || []) { used.add(y); xs.forEach(x => used.add(x)); }
    for (const v of L.observed || []) if (!used.has(v)) out.push(`${v} ~~ ${v}`);
    for (const v of L.zero_residuals || []) out.push(`${v} ~~ 0*${v}`);
    return out;
  }
  function buildMSEM(spec) {
    const labels = new Map(), defined = [], loadLabels = {};
    const fw = Object.fromEntries((spec.within.factors || []).map(f => [f.name, f]));
    const fb = Object.fromEntries((spec.between.factors || []).map(f => [f.name, f]));
    (spec.equal_loadings || []).forEach(([a, b], k) => {
      const n = k + 1;
      if (!fw[a] || !fb[b] || fw[a].items.join("\u0001") !== fb[b].items.join("\u0001"))
        throw new Error(`Equal loadings need the same indicators, in the same order, for '${a}' (within) and '${b}' (between).`);
      const lab = fw[a].items.map((_, i) => `L${n}_${i}`);
      loadLabels[a] = lab; loadLabels[b] = lab;
    });
    let k = 0;
    for (const [yw, xw, yb, xb] of spec.contextual || []) {
      k += 1;
      labels.set(`w|${yw}|${xw}`, `bw${k}`);
      labels.set(`b|${yb}|${xb}`, `bb${k}`);
      defined.push(`contextual_${k} := bb${k} - bw${k}`);
    }
    const setd = (k, v) => { if (!labels.has(k)) labels.set(k, v); return labels.get(k); };
    const groups = new Map();
    (spec.indirect || []).forEach(([lvl, x, m, y], j0) => {
      const j = j0 + 1, s = lvl === "1" ? "w" : "b";
      const a = setd(`${s}|${m}|${x}`, `a${j}${s}`), b = setd(`${s}|${y}|${m}`, `b${j}${s}`);
      defined.push(`indirect_${s}${j} := ${a}*${b}`);
      const gk = `${s}\u0001${x}\u0001${y}`;
      if (!groups.has(gk)) groups.set(gk, []);
      groups.get(gk).push([j, `${a}*${b}`]);
    });
    let g = 0;
    for (const [gk, lst] of groups) {          // parallel mediators: total indirect effect and pairwise contrasts
      if (lst.length < 2) continue;
      g += 1; const s = gk.split("\u0001")[0];
      defined.push(`total_indirect_${s}${g} := ` + lst.map(e => e[1]).join(" + "));
      for (let i1 = 0; i1 < lst.length; i1++) for (let i2 = i1 + 1; i2 < lst.length; i2++)
        defined.push(`contrast_${s}${lst[i1][0]}_${lst[i2][0]} := ${lst[i1][1]} - ${lst[i2][1]}`);
    }
    (spec.moderated || []).forEach(([lvl, x, xw, m, y, values], i0) => {
      const i = i0 + 1, s = lvl === "1" ? "w" : "b";
      const a = setd(`${s}|${m}|${x}`, `ma${i}${s}`), w = setd(`${s}|${m}|${xw}`, `mw${i}${s}`), b = setd(`${s}|${y}|${m}`, `mb${i}${s}`);
      defined.push(`index_modmed_${s}${i} := ${w}*${b}`);
      (values || []).forEach((v, k) => defined.push(`cond_indirect_${s}${i}_${k + 1} := (${a} + ${w}*(${fmtNum(v)}))*${b}`));
    });
    let lines = ["level: 1"].concat(levelLines(spec.within, "w", labels, loadLabels).map(l => "    " + l));
    lines = lines.concat(["level: 2"], levelLines(spec.between, "b", labels, loadLabels).map(l => "    " + l));
    return lines.concat(defined).join("\n");
  }
  /* number formatting shared with lavaan_syntax.fmt_num: 4 decimals, trailing zeros removed */
  function fmtNum(v) { let t = Number(v).toFixed(4).replace(/0+$/, "").replace(/\.$/, ""); return (t === "" || t === "-" || t === "-0") ? "0" : t; }
  /* ---------- data screening and assumption checks (mirrors sem_text.screening_checks / apa) */
  function apaNum(x, d = 2) {
    if (x === null || x === undefined || typeof x !== "number" || !Number.isFinite(x)) return "—";
    let t = x.toFixed(d);
    if (t.startsWith("-") && Number(t) === 0) t = t.slice(1);    // a value that rounds to zero carries no sign
    if (t.startsWith("0.") || t.startsWith("-0.")) t = t.replace("0.", ".");
    return t.replace("-", "−");
  }
  const thou = (n) => Number(n).toLocaleString("en-US");
  function fitLine(f) {
    const rob = f["chisq.scaled"] !== undefined && f["chisq.scaled"] !== null;
    const chi = rob ? f["chisq.scaled"] : f.chisq, df = rob ? (f["df.scaled"] ?? f.df) : f.df, p = rob ? f["pvalue.scaled"] : f.pvalue;
    const cfi = f["cfi.robust"] ?? f.cfi, tli = f["tli.robust"] ?? f.tli, rmsea = f["rmsea.robust"] ?? f.rmsea, sw = f.srmr_within, sb = f.srmr_between;
    const ok = [cfi, rmsea, sw].every(v => v !== null && v !== undefined) && cfi >= .95 && (tli || 0) >= .95 && rmsea <= .06 && sw <= .08 && (sb === null || sb === undefined || sb <= .08);
    const pt = p !== null && p !== undefined && p < .001 ? "< .001" : "= " + apaNum(p, 3);
    return [`χ²(${apaNum(df, 0)}) = ${apaNum(chi, 2)}, p ${pt}; CFI = ${apaNum(cfi, 3)}, TLI = ${apaNum(tli, 3)}, RMSEA = ${apaNum(rmsea, 3)}, SRMR within = ${apaNum(sw, 3)}, SRMR between = ${apaNum(sb, 3)}`, ok];
  }
  function screeningChecks(r) {
    const S = r.screening, M = r.measurement, out = [];
    const add = (check, result, criterion, status) => out.push({ check, result, criterion, status });
    if (S) {
      const cs = S.cluster_size;
      add("Data structure", `${thou(S.n_rows)} individuals in ${S.n_clusters} clusters; cluster size ${cs.min}–${cs.max} (median ${apaNum(cs.median, 0)}); ${S.small_clusters} clusters with fewer than 5 members`,
        "At least 50 clusters is a common recommendation for two-level SEM", S.n_clusters >= 50 ? "ok" : "warn");
      const mx = Math.max(0, ...S.missing.map(m => m.pct));
      add("Missing data", `${thou(S.complete_cases)} of ${thou(S.n_rows)} complete cases (${apaNum(100 * S.complete_cases / S.n_rows, 1)}%); at most ${apaNum(mx, 1)}% missing on any variable`,
        "Under 5% per variable: listwise deletion and FIML give similar results; otherwise prefer FIML", mx < 5 ? "ok" : "warn");
      if (S.level2_constant && S.level2_constant.length) {
        const bad = S.level2_constant.filter(c => c.clusters_varying > 0).map(c => c.variable);
        add("Level-2 variables", !bad.length ? "constant within every cluster" : "vary within clusters: " + bad.join(", "), "A Level-2 variable must take one value per cluster", !bad.length ? "ok" : "fail");
      }
      const sk = S.items.map(i => i.skew).filter(v => v !== null), ku = S.items.map(i => i.kurtosis).filter(v => v !== null);
      if (sk.length) add("Item distributions", `skewness ${apaNum(Math.min(...sk))} to ${apaNum(Math.max(...sk))}; excess kurtosis ${apaNum(Math.min(...ku))} to ${apaNum(Math.max(...ku))}`,
        "|skewness| < 2 and |kurtosis| < 7 (Curran et al., 1996); MLR standard errors are robust to moderate non-normality",
        Math.max(...sk.map(Math.abs)) < 2 && Math.max(...ku.map(Math.abs)) < 7 ? "ok" : "warn");
      const mh = S.mahalanobis;
      add("Multivariate outliers", `${mh.n_flagged} of ${thou(mh.n)} cases beyond χ²(${mh.df}) at p < .001 (Mahalanobis distance)`, "Flagged cases are inspected, never deleted automatically", mh.n_flagged <= .01 * mh.n ? "ok" : "warn");
      const ic = S.items.map(i => i.icc1), de = S.items.map(i => i.design_effect);
      add("Between-cluster variance", `ICC(1) ${apaNum(Math.min(...ic))} to ${apaNum(Math.max(...ic))}; design effects ${apaNum(Math.min(...de), 1)} to ${apaNum(Math.max(...de), 1)}`,
        "Design effect above 2: the nesting must be modelled (Muthén & Satorra, 1995)", Math.max(...de) > 2 ? "ok" : "warn");
      const al = S.scales;
      add("Internal consistency", al.map(s => `${s.scale} α = ${apaNum(s.alpha)}`).join("; "), "α ≥ .70", al.every(s => s.alpha >= .7) ? "ok" : "warn");
      const itc = al.flatMap(s => Object.entries(s.item_total).map(([k, v]) => [s.scale, k, v]));
      if (itc.length) {
        let lo = itc[0]; for (const x of itc) if (x[2] < lo[2]) lo = x;
        const neg = itc.filter(x => x[2] < 0).map(x => x[1]);
        add("Item–total correlations", neg.length ? "negative for " + neg.join(", ") : `all positive; lowest ${apaNum(lo[2])} (${lo[1]})`,
          "≥ .30; a negative value usually means a negatively worded item was not reverse-coded", neg.length ? "fail" : (lo[2] >= .3 ? "ok" : "warn"));
      }
      if (S.level2 && S.level2.length) {
        const vif = Math.max(...S.level2.map(l => l.vif)), no = S.level2.reduce((a, l) => a + l.n_outliers, 0);
        add("Level-2 predictors", `largest VIF ${apaNum(vif)}; ${no} cluster values with |z| > 3.29`, "VIF < 5 (no harmful collinearity); outlying clusters are inspected, not removed", vif < 5 ? "ok" : "warn");
      }
    }
    if (M) {
      const [line, ok] = fitLine(M.fit);
      add("Measurement model (step 1)", (M.converged && M.admissible ? "converged, admissible; " : "NOT admissible; ") + line,
        "CFI and TLI ≥ .95, RMSEA ≤ .06, SRMR ≤ .08 (Hu & Bentler, 1999)", ok && M.admissible ? "ok" : "warn");
      const w = M.ave.filter(a => a.level === 1);
      if (w.length) {
        add("Convergent validity (within)", w.map(a => `${a.factor} AVE = ${apaNum(a.ave)}, CR = ${apaNum(a.cr)}`).join("; "), "AVE ≥ .50 and CR ≥ .70 (Fornell & Larcker, 1981)",
          w.every(a => a.ave >= .5 && a.cr >= .7) ? "ok" : "warn");
        const cw = M.factor_cor.filter(c => c.level === 1).map(c => Math.abs(c["std.all"]));
        if (cw.length) {
          const r = w.map(a => Math.sqrt(a.ave));
          add("Discriminant validity (within)", `√AVE ${apaNum(Math.min(...r))} to ${apaNum(Math.max(...r))}; largest within-level factor correlation ${apaNum(Math.max(...cw))}`,
            "√AVE of each factor exceeds its correlations with the other factors (Fornell & Larcker, 1981)", Math.min(...r) > Math.max(...cw) ? "ok" : "warn");
        }
      }
      const cb = M.factor_cor.filter(c => c.level === 2);
      if (cb.length) {
        let top = cb[0]; for (const c of cb) if (Math.abs(c["std.all"]) > Math.abs(top["std.all"])) top = c;
        add("Between-level factor correlations", `largest ${apaNum(top["std.all"])} (${top.lhs}–${top.rhs})`, "Below .85: the cluster-level constructs are empirically distinct (Kline, 2016)",
          Math.abs(top["std.all"]) < .85 ? "ok" : "warn");
      }
    }
    add("Structural model", (r.converged && r.admissible ? "converged, admissible" : "not admissible") + "; " + fitLine(r.fit)[0],
      "Converged with an admissible solution; fit as for the measurement model", r.admissible ? "ok" : "fail");
    return out;
  }
  /* measurement model of a two-level SEM (mirrors lavaan_syntax.measurement_spec) */
  function measurementSpec(spec) {
    const lv = (L) => { const f = (L.factors || []); const names = f.map(x => x.name); const cov = [];
      names.forEach((a, i) => names.slice(i + 1).forEach(b => cov.push([a, b])));
      return { factors: f, regressions: [], covariances: cov, zero_residuals: (L.zero_residuals || []).slice() }; };
    if (!(spec.within.factors || []).length || !(spec.between.factors || []).length) return null;
    return { within: lv(spec.within), between: lv(spec.between), equal_loadings: (spec.equal_loadings || []).slice(), contextual: [], indirect: [], moderated: [] };
  }
  /* what the R script screens (mirrors lavaan_syntax.screen_spec) */
  function screenSpec(spec, columns) {
    const items = new Set((spec.within.factors || []).flatMap(f => f.items)), l2 = [], cols = new Set(columns);
    for (const [y, xs] of (spec.between.regressions || [])) for (const x of [y, ...xs]) if (cols.has(x) && !items.has(x) && !l2.includes(x)) l2.push(x);
    const scales = {}; (spec.within.factors || []).forEach(f => (scales[f.name.endsWith("w") ? f.name.slice(0, -1) : f.name] = f.items.slice()));
    return { scales, level2: l2 };
  }
  /* plain-language descriptions of the defined parameters (mirrors lavaan_syntax.defined_descriptions) */
  function definedDescriptions(spec, valueLabels) {
    const out = {}, lv = { w: "within", b: "between" };
    (spec.contextual || []).forEach(([yw, xw, yb, xb], k) => (out[`contextual_${k + 1}`] = `Contextual effect of ${xb} on ${yb} (between − within)`));
    const groups = new Map();
    (spec.indirect || []).forEach(([lvl, x, m, y], j0) => {
      const j = j0 + 1, s = lvl === "1" ? "w" : "b";
      out[`indirect_${s}${j}`] = `Indirect effect ${x} → ${m} → ${y} (${lv[s]})`;
      const gk = `${s}\u0001${x}\u0001${y}`; if (!groups.has(gk)) groups.set(gk, []); groups.get(gk).push([j, m]);
    });
    let g = 0;
    for (const [gk, lst] of groups) {
      if (lst.length < 2) continue;
      g += 1; const [s, x, y] = gk.split("\u0001");
      out[`total_indirect_${s}${g}`] = `Total indirect effect ${x} → ${y} via ` + lst.map(e => e[1]).join(" and ") + ` (${lv[s]})`;
      for (let i1 = 0; i1 < lst.length; i1++) for (let i2 = i1 + 1; i2 < lst.length; i2++)
        out[`contrast_${s}${lst[i1][0]}_${lst[i2][0]}`] = `Contrast: indirect via ${lst[i1][1]} minus indirect via ${lst[i2][1]}`;
    }
    (spec.moderated || []).forEach(([lvl, x, xw, m, y, values], i0) => {
      const i = i0 + 1, s = lvl === "1" ? "w" : "b";
      out[`index_modmed_${s}${i}`] = `Index of moderated mediation (${xw}) for ${x} → ${m} → ${y}`;
      const labs = (valueLabels && valueLabels[i]) || (values || []).map(v => `moderator = ${fmtNum(v)}`);
      (values || []).forEach((v, k) => (out[`cond_indirect_${s}${i}_${k + 1}`] = `Conditional indirect effect ${x} → ${m} → ${y} at ${labs[k]}`));
    });
    return out;
  }
  /* identification checks shown before running (counts only; lavaan does the formal check) */
  function checkSpec(spec, twoLevel) {
    const msgs = [];
    const levels = twoLevel ? [["Within", spec.within], ["Between", spec.between]] : [["", spec]];
    for (const [nm, L] of levels) {
      for (const f of (L.factors || [])) {
        if (!isName(f.name)) msgs.push(`${nm} factor name '${f.name}' must start with a letter and contain only letters, digits, _ or .`);
        if (f.items.length < 2) msgs.push(`${nm} factor ${f.name} needs at least two indicators (three or more recommended).`);
        else if (f.items.length === 2 && (L.factors || []).length === 1) msgs.push(`${nm} factor ${f.name} has two indicators and no other factor: it is not identified.`);
      }
    }
    return msgs;
  }

  /* ------------------------------------------------------------------ data */
  function detectDelimiter(text) {
    const first = text.split(/\r?\n/).find(l => l.trim()) || "";
    const counts = { ",": 0, ";": 0, "\t": 0 };
    let q = false;
    for (const ch of first) { if (ch === '"') q = !q; else if (!q && ch in counts) counts[ch]++; }
    return Object.entries(counts).sort((a, b) => b[1] - a[1])[0][1] > 0 ? Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0] : ",";
  }
  function parseDelimited(text, delim) {
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    delim = delim || detectDelimiter(text);
    const rows = []; let row = [], cell = "", q = false;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (q) {
        if (ch === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; }
        else cell += ch;
      } else if (ch === '"') q = true;
      else if (ch === delim) { row.push(cell); cell = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[i + 1] === "\n") i++;
        row.push(cell); cell = ""; if (row.some(c => c !== "")) rows.push(row); row = [];
      } else cell += ch;
    }
    row.push(cell); if (row.some(c => c !== "")) rows.push(row);
    if (!rows.length) throw new Error("The file is empty.");
    const header = rows[0].map(s => s.trim());
    return { header, rows: rows.slice(1), delim };
  }
  const MISSING = new Set(["", "NA", "N/A", "na", "n/a", ".", "NaN", "nan", "NULL", "null", "-999"]);
  /* Build a column table {names, cols:{name: values[]}, types:{name:'num'|'text'}} from string rows. */
  function tableFromRows(header, rows, decimalComma) {
    const seen = new Set(), names = [];
    header.forEach((h, j) => {
      let n = (h || `V${j + 1}`).trim() || `V${j + 1}`;
      while (seen.has(n)) n = n + "_" + (j + 1);
      seen.add(n); names.push(n);
    });
    const cols = {}, types = {};
    names.forEach((n, j) => {
      const raw = rows.map(r => (r[j] === undefined ? "" : String(r[j]).trim()));
      let num = true; const vals = [];
      for (const s of raw) {
        if (MISSING.has(s)) { vals.push(null); continue; }
        const t = decimalComma ? s.replace(/\./g, "").replace(",", ".") : s;
        const v = Number(t);
        if (t === "" || !isFinite(v)) { num = false; break; }
        vals.push(v);
      }
      if (num && vals.some(v => v !== null)) { cols[n] = vals; types[n] = "num"; }
      else { cols[n] = raw.map(s => (MISSING.has(s) ? null : s)); types[n] = "text"; }
    });
    return { names, cols, types, n: rows.length };
  }
  function tableFromObjects(objs) {
    const names = Object.keys(objs[0] || {});
    return tableFromRows(names, objs.map(o => names.map(k => (o[k] === null || o[k] === undefined ? "" : String(o[k])))));
  }
  function toCSV(tab, names) {
    names = names || tab.names;
    const esc = (v) => {
      if (v === null || v === undefined || (typeof v === "number" && !isFinite(v))) return "NA";
      const s = String(v);
      return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    const out = [names.map(esc).join(",")];
    for (let i = 0; i < tab.n; i++) out.push(names.map(nm => esc(tab.cols[nm][i])).join(","));
    return out.join("\n") + "\n";
  }
  /* many-to-one merge of a level-2 table into the level-1 table */
  function mergeLevel2(t1, t2, key) {
    if (!(key in t1.cols) || !(key in t2.cols)) throw new Error(`The key '${key}' must be a column of both files.`);
    const idx = new Map(), dup = new Set();
    t2.cols[key].forEach((k, i) => { const s = k === null ? null : String(k); if (s === null) return; if (idx.has(s)) dup.add(s); idx.set(s, i); });
    if (dup.size) throw new Error(`The key '${key}' is not unique in the Level-2 file (${[...dup].slice(0, 5).join(", ")}${dup.size > 5 ? ", …" : ""}).`);
    const add = t2.names.filter(n => n !== key && !(n in t1.cols));
    const clash = t2.names.filter(n => n !== key && (n in t1.cols));
    const out = { names: t1.names.concat(add), cols: Object.assign({}, t1.cols), types: Object.assign({}, t1.types), n: t1.n };
    let unmatched = 0; const miss = new Set();
    const pos = t1.cols[key].map(k => { const i = k === null ? undefined : idx.get(String(k)); if (i === undefined) { unmatched++; miss.add(String(k)); } return i; });
    for (const n of add) { out.cols[n] = pos.map(i => (i === undefined ? null : t2.cols[n][i])); out.types[n] = t2.types[n]; }
    return { table: out, added: add, clashes: clash, unmatched, unmatchedKeys: [...miss].slice(0, 5) };
  }
  function describe(vals) {
    const v = vals.filter(x => x !== null && typeof x === "number");
    const n = v.length;
    if (!n) return { n: 0, missing: vals.length };
    const mean = v.reduce((a, b) => a + b, 0) / n;
    const sd = n > 1 ? Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / (n - 1)) : NaN;
    let mn = Infinity, mx = -Infinity; for (const x of v) { if (x < mn) mn = x; if (x > mx) mx = x; }
    return { n, missing: vals.length - n, mean, sd, min: mn, max: mx, distinct: new Set(v).size };
  }
  /* ICC(1) from one-way ANOVA (unbalanced n0 correction) */
  function icc1(y, g) {
    const groups = new Map();
    y.forEach((v, i) => { if (v === null || g[i] === null) return; const k = String(g[i]); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(v); });
    const J = groups.size; let N = 0, sum = 0, sumsq = 0;
    for (const a of groups.values()) { N += a.length; for (const v of a) sum += v; sumsq += a.length ** 2; }
    if (J < 2 || N <= J) return null;
    const gm = sum / N; let ssb = 0, ssw = 0;
    for (const a of groups.values()) { const m = a.reduce((s, v) => s + v, 0) / a.length; ssb += a.length * (m - gm) ** 2; for (const v of a) ssw += (v - m) ** 2; }
    const msb = ssb / (J - 1), msw = ssw / (N - J), n0 = (N - sumsq / N) / (J - 1);
    const den = msb + (n0 - 1) * msw;
    return den > 0 ? (msb - msw) / den : null;
  }
  function clusterSummary(g) {
    const c = new Map(); let miss = 0;
    g.forEach(v => { if (v === null) { miss++; return; } const k = String(v); c.set(k, (c.get(k) || 0) + 1); });
    const s = [...c.values()];
    return { J: c.size, min: Math.min(...s), max: Math.max(...s), mean: s.reduce((a, b) => a + b, 0) / (s.length || 1), singletons: s.filter(x => x === 1).length, missing: miss };
  }
  /* one value per cluster (the first non-missing one), for Level-2 variables */
  function clusterValues(y, g) {
    const first = new Map();
    for (let i = 0; i < y.length; i++) { if (y[i] === null || g[i] === null) continue; const k = String(g[i]); if (!first.has(k)) first.set(k, y[i]); }
    return [...first.values()];
  }
  /* mean over clusters, each cluster counted once (centring a Level-2 variable) */
  function clusterLevelMean(y, g) { const v = clusterValues(y, g); return { mean: v.reduce((a, b) => a + b, 0) / (v.length || 1), J: v.length }; }
  /* does a variable vary within clusters? (false = Level-2 variable) */
  function variesWithin(y, g) {
    const first = new Map();
    for (let i = 0; i < y.length; i++) {
      if (y[i] === null || g[i] === null) continue;
      const k = String(g[i]);
      if (!first.has(k)) first.set(k, y[i]); else if (first.get(k) !== y[i]) return true;
    }
    return false;
  }

  /* ------------------------------------------------------------------ formatting and fit judgements */
  function fmt(x, d = 3) { if (x === null || x === undefined || Number.isNaN(x)) return "—"; if (!isFinite(x)) return String(x); return (Math.abs(x) < 0.5 * 10 ** -d && x !== 0 ? (0).toFixed(d) : x.toFixed(d)).replace(/^-0\.0+$/, (0).toFixed(d)); }
  function fmtP(p) { if (p === null || p === undefined || Number.isNaN(p)) return "—"; if (p < 0.001) return "< .001"; return p.toFixed(3).replace(/^0/, ""); }
  function fmtR(x, d = 3) { if (x === null || x === undefined || Number.isNaN(x)) return "—"; return fmt(x, d).replace(/^(-?)0\./, "$1."); }
  function stars(p) { return p === null || p === undefined ? "" : p < 0.001 ? "***" : p < 0.01 ? "**" : p < 0.05 ? "*" : ""; }
  /* Conventional cut-offs (Hu & Bentler, 1999). They are guides, not tests. */
  function judge(index, v) {
    if (v === null || v === undefined || Number.isNaN(v)) return null;
    if (/^(cfi|tli)/.test(index)) return v >= 0.95 ? "good" : v >= 0.90 ? "acceptable" : "poor";
    if (/^rmsea/.test(index) && !/ci|pvalue/.test(index)) return v <= 0.06 ? "good" : v <= 0.08 ? "acceptable" : "poor";
    if (/^srmr/.test(index)) return v <= 0.08 ? "good" : v <= 0.10 ? "acceptable" : "poor";
    return null;
  }

  const api = { IDENT, isName, validateSyntax, buildCFA, buildMSEM, checkSpec, fmtNum, definedDescriptions, measurementSpec, screenSpec, screeningChecks, apaNum, detectDelimiter, parseDelimited, tableFromRows, tableFromObjects,
    toCSV, mergeLevel2, describe, icc1, clusterSummary, variesWithin, clusterValues, clusterLevelMean, fmt, fmtP, fmtR, stars, judge };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.SEMCORE = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
