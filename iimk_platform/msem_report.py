"""Publication-style (APA 7) Word report for a two-level SEM result.

Every number comes from the lavaan output (rec.output) or from the data summary computed from the exact data that were
analysed (rec.spec["data_summary"]). Nothing is estimated, rounded away or edited here; this module only formats.
Mirrors pubReportMSEM in web/js/sem_app.js.
"""
from __future__ import annotations

import io
import math

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from iimk_platform import sem_text

REFERENCES = [
    "Brosseau-Liard, P. E., & Savalei, V. (2014). Adjusting incremental fit indices for nonnormality. Multivariate Behavioral Research, 49(5), 460–470.",
    "Hayes, A. F. (2015). An index and test of linear moderated mediation. Multivariate Behavioral Research, 50(1), 1–22.",
    "Hu, L., & Bentler, P. M. (1999). Cutoff criteria for fit indexes in covariance structure analysis. Structural Equation Modeling, 6(1), 1–55.",
    "Jorgensen, T. D., Pornprasertmanit, S., Schoemann, A. M., & Rosseel, Y. (2022). semTools: Useful tools for structural equation modeling [R package].",
    "Preacher, K. J., & Selig, J. P. (2012). Advantages of Monte Carlo confidence intervals for indirect effects. Communication Methods and Measures, 6(2), 77–98.",
    "Preacher, K. J., Zyphur, M. J., & Zhang, Z. (2010). A general multilevel SEM framework for assessing multilevel mediation. Psychological Methods, 15(3), 209–233.",
    "Rosseel, Y. (2012). lavaan: An R package for structural equation modeling. Journal of Statistical Software, 48(2), 1–36.",
]


def n(x, d=2):
    """APA number: no leading zero, fixed decimals."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(v):
        return "—"
    t = f"{v:.{d}f}"
    if t.startswith(("0.", "-0.")):
        t = t.replace("0.", ".", 1)
    return t.replace("-", "−")


def pv(p):
    return "—" if p is None or p != p else ("< .001" if p < .001 else n(p, 3))


def peq(p):
    s = pv(p)
    return s if s.startswith("<") else "= " + s


# ------------------------------------------------------------------ data summary and hypotheses
def data_summary(df, cluster: str, model: str = "") -> list[dict]:
    """Descriptives of the analysed columns, in the order they appear in the model; Level-2 variables (constant within
    clusters) are described over clusters, each cluster once."""
    out = []
    cols = sorted(df.columns, key=lambda c: (model.find(c) if c in model else 10 ** 9))
    for c in cols:
        if c == cluster or not str(df[c].dtype).startswith(("float", "int")):
            continue
        l2 = bool((df.groupby(cluster)[c].nunique(dropna=True) <= 1).all())
        v = df.groupby(cluster)[c].first() if l2 else df[c]
        v = v.dropna()
        out.append({"name": c, "level": 2 if l2 else 1, "n": int(len(v)), "mean": float(v.mean()), "sd": float(v.std()),
                    "min": float(v.min()), "max": float(v.max())})
    return out


def hyp_options(r: dict, labels: dict) -> dict[str, str]:
    opts = {}
    for p in r["params"]:
        if p["op"] == "~":
            opts[f"~|{p.get('level', '')}|{p['lhs']}|{p['rhs']}"] = f"Level {p.get('level')}: {p['rhs']} → {p['lhs']}"
    for d in sem_text.defined_table(r, labels):
        opts[f":=|{d['Parameter']}"] = d["Effect"]
    return opts


def hyp_eval(r: dict, hy: dict) -> dict | None:
    """Supported when the 95% interval (Monte Carlo for defined effects) excludes zero in the expected direction."""
    key = hy.get("param") or ""
    if not key:
        return None
    op, *rest = key.split("|")
    if op == ":=":
        p = next((x for x in r["params"] if x["op"] == ":=" and x["lhs"] == rest[0]), None)
        if p is None:
            return None
        m = next((x for x in (r.get("mc_ci") or {}).get("rows", []) if x["name"] == rest[0]), None)
        lo, hi = (m["ci.lower"], m["ci.upper"]) if m else (p.get("ci.lower"), p.get("ci.upper"))
        how = "Monte Carlo 95% CI" if m else "95% CI"
    else:
        lvl, lhs, rhs = rest
        p = next((x for x in r["params"] if x["op"] == "~" and x["lhs"] == lhs and x["rhs"] == rhs and str(x.get("level", "")) == lvl), None)
        if p is None:
            return None
        lo, hi, how = p.get("ci.lower"), p.get("ci.upper"), "95% CI"
    if lo is None or hi is None:
        return None
    d = hy.get("dir", "+")
    ok = lo > 0 if d == "+" else hi < 0 if d == "-" else (lo > 0 or hi < 0)
    return {"est": p["est"], "lo": lo, "hi": hi, "p": p.get("pvalue"), "ok": bool(ok),
            "evidence": f"{n(p['est'], 3)}, {how} [{n(lo, 3)}, {n(hi, 3)}], p {peq(p.get('pvalue'))}"}


def within_omega(r: dict) -> list[dict]:
    P = r["params"]
    out = []
    for f in dict.fromkeys(p["lhs"] for p in P if p["op"] == "=~" and p.get("level") == 1):
        ld = [p for p in P if p["op"] == "=~" and p.get("level") == 1 and p["lhs"] == f]
        psi = next((p for p in P if p["op"] == "~~" and p.get("level") == 1 and p["lhs"] == f and p["rhs"] == f), None)
        th = [next((p for p in P if p["op"] == "~~" and p.get("level") == 1 and p["lhs"] == l["rhs"] and p["rhs"] == l["rhs"]), None) for l in ld]
        if psi is None or any(t is None for t in th):
            continue
        num = sum(l["est"] for l in ld) ** 2 * psi["est"]
        out.append({"factor": f, "omega": num / (num + sum(t["est"] for t in th))})
    return out


# ------------------------------------------------------------------ Word helpers (APA three-line tables)
def _border(cell, edges: dict):
    tcPr = cell._tc.get_or_add_tcPr()
    b = tcPr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders"); tcPr.append(b)
    for edge, sz in edges.items():
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single" if sz else "nil"); e.set(qn("w:sz"), str(sz or 0)); e.set(qn("w:color"), "000000")
        b.append(e)


def _keep(par):
    pPr = par._p.get_or_add_pPr()
    for tag in ("w:keepNext", "w:keepLines"):
        e = OxmlElement(tag); pPr.append(e)


def apa_table(doc, number: int, title: str, header: list[str], rows: list, num_cols=(), note: str = "", widths=None):
    from docx.shared import Inches
    for txt, b in ((f"Table {number}", True), (title, False)):
        par = doc.add_paragraph(); run = par.add_run(txt); run.bold = b; run.italic = not b; _keep(par)
        par.paragraph_format.space_after = Pt(2)
    t = doc.add_table(rows=1, cols=len(header))
    t.autofit = widths is None
    for i, h in enumerate(header):
        t.rows[0].cells[i].text = h
    for r in rows:
        cells = t.add_row().cells
        if isinstance(r, dict):          # section row
            cells[0].merge(cells[-1]).text = r["sec"]
            cells[0].paragraphs[0].runs[0].italic = True
            continue
        for i, v in enumerate(r):
            cells[i].text = str(v)
    if widths:
        tblPr = t._tbl.tblPr
        lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed"); tblPr.append(lay)
        grid = t._tbl.tblGrid
        for i, gc in enumerate(grid.findall(qn("w:gridCol"))):
            gc.set(qn("w:w"), str(int(widths[i] * 1440)))
        for i, col in enumerate(t.columns):
            col.width = Inches(widths[i])
    last = len(t.rows) - 1
    small = len(rows) <= 30          # keep a table of up to 30 rows on one page; longer tables repeat their header row
    trPr = t.rows[0]._tr.get_or_add_trPr(); e = OxmlElement("w:tblHeader"); trPr.append(e)
    for ri, row in enumerate(t.rows):
        sec = ri > 0 and isinstance(rows[ri - 1], dict)
        rp = row._tr.get_or_add_trPr(); cs = OxmlElement("w:cantSplit"); rp.append(cs)
        for ci, c in enumerate(row.cells):
            if widths:
                c.width = Inches(widths[ci])
            _border(c, {"top": 8 if ri == 0 else 0, "bottom": 8 if ri in (0, last) else 0, "left": 0, "right": 0})
            for par in c.paragraphs:
                par.paragraph_format.space_after = Pt(0)
                par.alignment = WD_ALIGN_PARAGRAPH.RIGHT if (ci in num_cols and ri > 0 and not sec) else WD_ALIGN_PARAGRAPH.LEFT
                if small and ri < last:
                    _keep(par)
                for run in par.runs:
                    run.font.size = Pt(9.5)
    if note:
        p = doc.add_paragraph(); r1 = p.add_run("Note. "); r1.italic = True; p.add_run(note).font.size = Pt(9.5)
    doc.add_paragraph()


# ------------------------------------------------------------------ the report section
def write_section(doc, rec, log_lines: list[str] | None = None, start_table: int = 1, heading_level: int = 1) -> int:
    r, sp = rec.output, rec.spec
    f, cs = r.get("fit", {}), r.get("cluster_size") or {}
    labels = sp.get("defined_labels") or {}
    P = r["params"]
    loads = [p for p in P if p["op"] == "=~"]
    regs = [p for p in P if p["op"] == "~"]
    facW = list(dict.fromkeys(p["lhs"] for p in loads if p.get("level") == 1))
    facB = list(dict.fromkeys(p["lhs"] for p in loads if p.get("level") == 2))
    dt = sem_text.defined_table(r, labels)
    mc = {m["name"]: m for m in (r.get("mc_ci") or {}).get("rows", [])}
    om = within_omega(r)
    hyps = [dict(h, ev=hyp_eval(r, h)) for h in (getattr(rec, "hypotheses", None) or []) if h.get("param")]
    hyps = [h for h in hyps if h["ev"]]
    robust = f.get("chisq.scaled") is not None
    chi, df_, pch = (f.get("chisq.scaled"), f.get("df.scaled", f.get("df")), f.get("pvalue.scaled")) if robust else (f.get("chisq"), f.get("df"), f.get("pvalue"))
    cfi, tli, rmsea = (f.get("cfi.robust", f.get("cfi")), f.get("tli.robust", f.get("tli")), f.get("rmsea.robust", f.get("rmsea")))
    equal = "L1_1*" in sp["model"]
    tn = start_table
    H = lambda t, lvl=heading_level + 1: doc.add_heading(t, lvl)
    para = doc.add_paragraph

    H("Method", heading_level)
    H("Participants and data structure")
    para(f"The analysis used {r['nobs']:,} individuals nested in {r['nclusters']} clusters (cluster identifier: {sp['cluster']}; cluster size "
         f"{cs.get('min', '—')}–{cs.get('max', '—')}, M = {n(cs.get('mean'), 1)}). Cases with missing values on model variables were "
         + ("handled with full-information maximum likelihood." if r.get("missing") == "ml" else "excluded listwise."))
    H("Measures")
    meas = "; ".join(f"{fw[:-1] if fw.endswith('w') else fw} was measured with {len(its)} indicators ({', '.join(its)})"
                     for fw in facW for its in [[p['rhs'] for p in loads if p.get('level') == 1 and p['lhs'] == fw]])
    para(meas + f". Descriptive statistics and intraclass correlations (ICC) are in Table {tn}."
         + (f" Data preparation: {'; '.join(log_lines)}." if log_lines else ""))
    H("Analytic strategy")
    s = (f"A two-level structural equation model (latent decomposition; Preacher et al., 2010) was estimated in lavaan {r.get('lavaan_version')} "
         f"(Rosseel, 2012) with {'robust maximum likelihood (MLR), which gives Huber–White standard errors and a Yuan–Bentler scaled χ²' if r.get('estimator') == 'MLR' else 'maximum likelihood (ML)'}. "
         "Each indicator was decomposed into a within-cluster and a between-cluster component, with a measurement and structural model at each level.")
    if equal:
        s += " Factor loadings were constrained to equality across levels (cross-level invariance), which places the within and between factors on a common metric."
    zero = [p["lhs"] for p in P if p["op"] == "~~" and p.get("level") == 2 and p["lhs"] == p["rhs"] and p["est"] == 0 and (p.get("se") in (None, 0))]
    if zero:
        s += f" Between-level residual variances of {len(zero)} indicators were fixed at zero."
    if any(not d["Parameter"].startswith("contextual") for d in dt):
        s += " Indirect effects were defined as products of path coefficients"
        if any(d["Parameter"].startswith("index_modmed") for d in dt):
            s += ("; moderated mediation was tested with the index of moderated mediation (Hayes, 2015), the product of the interaction path and the "
                  "mediator–outcome path, and conditional indirect effects were computed at chosen values of the moderator")
        s += ". " + (f"Their confidence intervals are Monte Carlo intervals ({r['mc_ci']['reps']:,} draws, seed {r['mc_ci']['seed']}; semTools {r['mc_ci']['semtools_version']}; "
                     "Preacher & Selig, 2012), because products of coefficients are not normally distributed." if r.get("mc_ci") else "Their confidence intervals use the delta method.")
    s += " Model fit was judged with conventional guidelines (CFI and TLI ≥ .95, RMSEA ≤ .06, SRMR ≤ .08; Hu & Bentler, 1999)."
    para(s)

    H("Results", heading_level)
    H("Measurement model and fit")
    word = "fitted the data well" if (cfi or 0) >= .95 and (rmsea or 1) <= .06 and (f.get("srmr_within") or 1) <= .08 else "fitted the data acceptably" if (cfi or 0) >= .90 and (rmsea or 1) <= .08 else "fitted the data poorly"
    s = (f"The model {word}: {'scaled ' if robust else ''}χ²({n(df_, 0)}) = {n(chi, 2)}, p {peq(pch)}; CFI = {n(cfi, 3)}; TLI = {n(tli, 3)}; RMSEA = {n(rmsea, 3)}; "
         f"SRMR within = {n(f.get('srmr_within'), 3)}; SRMR between = {n(f.get('srmr_between'), 3)} (Table {tn + 1}).")
    sl = [p["std.all"] for p in loads if p.get("level") == 1 and p.get("std.all") is not None]
    if sl:
        s += f" Standardised within-level loadings ranged from {n(min(sl))} to {n(max(sl))} (Table {tn + 2})"
        s += (f"; within-level composite reliability (ω) was {', '.join(f'{o['factor']} {n(o['omega'])}' for o in om)}." if om else ".")
    icc = [v for v in (r.get("icc") or {}).values() if v is not None]
    if icc:
        s += f" Item ICCs ranged from {n(min(icc))} to {n(max(icc))}, so {min(icc) * 100:.0f}–{max(icc) * 100:.0f}% of item variance lay between clusters, supporting a two-level analysis."
    if not r.get("admissible", True):
        s += " The solution was not admissible; estimates should not be interpreted."
    para(s)
    H("Structural model")
    parts = []
    for L, lab in ((1, "Within clusters"), (2, "Between clusters")):
        rs = [p for p in regs if p.get("level") == L]
        if rs:
            parts.append(lab + ", " + "; ".join(f"{p['rhs']} → {p['lhs']} (b = {n(p['est'], 3)}, SE = {n(p['se'], 3)}, p {peq(p['pvalue'])}, β = {n(p.get('std.all'))})" for p in rs) + ".")
    para(" ".join(parts) + f" Table {tn + 3} lists all paths.")
    if dt:
        H("Indirect, conditional and moderated effects")
        para(" ".join(f"{d['Effect']}: {n(d['_est'], 3)}, {'Monte Carlo ' if d['Parameter'] in mc else ''}95% CI [{n(d['_lo'], 3)}, {n(d['_hi'], 3)}]"
                      + ("" if d["_excl_zero"] else " (interval includes zero)") + "." for d in dt) + f" See Table {tn + 4}.")
    if hyps:
        H("Hypothesis tests")
        para(f"{sum(h['ev']['ok'] for h in hyps)} of {len(hyps)} hypotheses were supported (Table {tn + 5}). "
             + " ".join(f"{h['code']} was {'supported' if h['ev']['ok'] else 'not supported'} ({h['ev']['evidence']})." for h in hyps))
    para("These are associations in observational data and do not by themselves establish causal effects.").runs[0].italic = True

    ds = sp.get("data_summary") or []
    apa_table(doc, tn, "Descriptive Statistics and Intraclass Correlations", ["Variable", "Level", "N", "M", "SD", "Min", "Max", "ICC"],
              [[d["name"], str(d["level"]), str(d["n"]), n(d["mean"]), n(d["sd"]), n(d["min"]), n(d["max"]),
                "—" if d["level"] == 2 else n((r.get("icc") or {}).get(d["name"]))] for d in ds], range(2, 8),
              "Level-2 variables are described over clusters (each cluster counted once). ICC = share of an indicator's variance between clusters, from the two-level model.",
              widths=[1.1, 0.55, 0.65, 0.7, 0.7, 0.75, 0.75, 0.6])
    tn += 1
    apa_table(doc, tn, "Model Fit", ["χ²", "df", "p", "CFI", "TLI", "RMSEA", "SRMR within", "SRMR between"],
              [[n(chi, 2), n(df_, 0), pv(pch), n(cfi, 3), n(tli, 3), n(rmsea, 3), n(f.get("srmr_within"), 3), n(f.get("srmr_between"), 3)]], range(8),
              "χ² is the Yuan–Bentler scaled statistic; CFI, TLI and RMSEA are the robust versions (Brosseau-Liard & Savalei, 2014)." if robust else "")
    tn += 1
    items = list(dict.fromkeys(p["rhs"] for p in loads if p.get("level") == 1))
    rows = []
    for it in items:
        w = next((p for p in loads if p.get("level") == 1 and p["rhs"] == it), None)
        b = next((p for p in loads if p.get("level") == 2 and p["rhs"] == it), None)
        rows.append([it, w["lhs"] if w else "", n(w["est"], 3) if w else "—", ("1 (fixed)" if not w.get("se") else n(w["se"], 3)) if w else "—",
                     n(w.get("std.all")) if w else "—", b["lhs"] if b else "", n(b.get("std.all")) if b else "—"])
    note = "λ = unstandardised loading" + (" (equal at both levels)" if equal else "") + "; std. = completely standardised."
    if om:
        note += " Within-level ω: " + ", ".join(f"{o['factor']} = {n(o['omega'])}" for o in om) + "."
    if zero:
        note += " Between-level standardised loadings equal 1 because the between-level item residual variances are fixed at zero."
    apa_table(doc, tn, "Measurement Model: Factor Loadings at Each Level", ["Indicator", "Within factor", "λ", "SE", "λ std.", "Between factor", "λ std."], rows, (2, 3, 4, 6), note,
              widths=[1.0, 1.1, 0.8, 0.8, 0.8, 1.1, 0.8])
    tn += 1
    rows = []
    for L, lab in ((1, "Within level (Level 1)"), (2, "Between level (Level 2)")):
        rs = [p for p in regs if p.get("level") == L]
        if rs:
            rows.append({"sec": lab})
            rows += [[f"{p['rhs']} → {p['lhs']}", n(p["est"], 3), n(p["se"], 3), n(p.get("z"), 2), pv(p["pvalue"]), f"[{n(p.get('ci.lower'), 3)}, {n(p.get('ci.upper'), 3)}]", n(p.get("std.all"))] for p in rs]
    covs = [p for p in P if p["op"] == "~~" and p["lhs"] != p["rhs"] and p["lhs"] in facW + facB and p["rhs"] in facW + facB]
    if covs:
        rows.append({"sec": "Factor (residual) covariances"})
        rows += [[f"{p['lhs']} ↔ {p['rhs']} (L{p.get('level')})", n(p["est"], 3), n(p["se"], 3), n(p.get("z"), 2), pv(p["pvalue"]), f"[{n(p.get('ci.lower'), 3)}, {n(p.get('ci.upper'), 3)}]", n(p.get("std.all"))] for p in covs]
    r2b = r.get("r2") or {}
    r2b = list(r2b.values()) if isinstance(r2b, dict) and all(isinstance(v, dict) for v in r2b.values()) else (r2b if isinstance(r2b, list) else [r2b])
    r2 = [f"{k} {n(v)}" for blk in r2b if isinstance(blk, dict) for k, v in blk.items() if k in facW + facB]
    apa_table(doc, tn, "Structural Paths", ["Path", "b", "SE", "z", "p", "95% CI", "β"], rows, range(1, 7), widths=[2.0, 0.65, 0.6, 0.65, 0.65, 1.3, 0.55], note=
              "b = unstandardised coefficient; β = completely standardised." + (f" R² of the endogenous factors: {', '.join(r2)}." if r2 else ""))
    tn += 1
    if dt:
        apa_table(doc, tn, "Indirect Effects, Conditional Indirect Effects and Index of Moderated Mediation", ["Effect", "Estimate", "SE", "p", "Delta 95% CI", "Monte Carlo 95% CI"],
                  [[d["Effect"], n(d["_est"], 3), n(d["_se"], 3), pv(d["_p"]), f"[{n(d['_dlo'], 3)}, {n(d['_dhi'], 3)}]",
                    f"[{n(mc[d['Parameter']]['ci.lower'], 3)}, {n(mc[d['Parameter']]['ci.upper'], 3)}]" if d["Parameter"] in mc else "—"] for d in dt], range(1, 6),
                  widths=[2.75, 0.7, 0.6, 0.6, 1.15, 1.15], note=
                  (f"Monte Carlo intervals: {r['mc_ci']['reps']:,} draws, seed {r['mc_ci']['seed']}. " if r.get("mc_ci") else "")
                  + "Conditional indirect effects are evaluated at the moderator values given (centred scale). An effect is supported when its interval excludes zero.")
        tn += 1
    if hyps:
        apa_table(doc, tn, "Summary of Hypothesis Tests", ["H", "Statement", "Expected", "Estimate and interval", "Result"],
                  [[h["code"], h["text"], {"+": "positive", "-": "negative"}.get(h["dir"], "non-zero"), h["ev"]["evidence"], "Supported" if h["ev"]["ok"] else "Not supported"] for h in hyps], (),
                  widths=[0.55, 2.75, 0.75, 1.9, 0.95], note=
                  "Supported = 95% interval excludes zero in the expected direction (Monte Carlo intervals for defined effects).")
        tn += 1
    return tn


def build_docx(rec, project, versions: dict) -> bytes:
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Times New Roman"; st.font.size = Pt(12)
    doc.add_heading(project.name + ": two-level structural equation model", 0)
    doc.add_paragraph(f"Result {rec.id} · {rec.created} · {rec.engine} · IIM Kozhikode MLM & SEM Studio").runs[0].italic = True
    log = [e.get("formula") or e["detail"] for e in project.log if e["action"] not in ("import", "original")]
    write_section(doc, rec, log)
    doc.add_heading("Appendix: model syntax", 1)
    pp = doc.add_paragraph(rec.spec["model"])
    for run in pp.runs:
        run.font.name = "Courier New"; run.font.size = Pt(8.5)
    doc.add_heading("References", 1)
    for ref in REFERENCES:
        doc.add_paragraph(ref)
    doc.add_paragraph(f"Provenance: data SHA-256 {rec.data_fingerprint}; specification SHA-256 {rec.spec_fingerprint}; software: "
                      + "; ".join(f"{k} {v}" for k, v in versions.items())).runs[0].font.size = Pt(9)
    b = io.BytesIO(); doc.save(b)
    return b.getvalue()
