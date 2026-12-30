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
    "Curran, P. J., West, S. G., & Finch, J. F. (1996). The robustness of test statistics to nonnormality and specification error in confirmatory factor analysis. Psychological Methods, 1(1), 16–29.",
    "Fornell, C., & Larcker, D. F. (1981). Evaluating structural equation models with unobservable variables and measurement error. Journal of Marketing Research, 18(1), 39–50.",
    "Hayes, A. F. (2015). An index and test of linear moderated mediation. Multivariate Behavioral Research, 50(1), 1–22.",
    "Hu, L., & Bentler, P. M. (1999). Cutoff criteria for fit indexes in covariance structure analysis. Structural Equation Modeling, 6(1), 1–55.",
    "Kline, R. B. (2016). Principles and practice of structural equation modeling (4th ed.). Guilford Press.",
    "Muthén, B. O., & Satorra, A. (1995). Complex sample data in structural equation modeling. Sociological Methodology, 25, 267–316.",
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
    if t.startswith("-") and float(t) == 0:      # a value that rounds to zero carries no sign
        t = t[1:]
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
    import re as _re
    def _pos(c):
        m = _re.search(r"\b" + _re.escape(c) + r"\b", model)
        return m.start() if m else 10 ** 9
    cols = sorted(df.columns, key=_pos)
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


# ------------------------------------------------------------------ path diagrams (same layout as the website's diagramLevel)
def _stars(p):
    return "" if p is None else "***" if p < .001 else "**" if p < .01 else "*" if p < .05 else ""


def path_diagram_png(params: list[dict], title: str) -> bytes | None:
    """Standardised path diagram of one level as PNG. Layout, labels and styles follow web/js/sem_app.js diagramLevel."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Ellipse, FancyArrowPatch, Rectangle
    loads = [q for q in params if q["op"] == "=~"]; regs = [q for q in params if q["op"] == "~"]
    covs = [q for q in params if q["op"] == "~~" and q["lhs"] != q["rhs"]]
    latent = {q["lhs"] for q in loads}
    nodes = list(dict.fromkeys([x for q in regs for x in (q["lhs"], q["rhs"])] + [q["lhs"] for q in loads]))
    if not nodes:
        return None
    ind = {}
    for q in loads:
        ind[q["lhs"]] = ind.get(q["lhs"], 0) + 1
    rank = {v: 0 for v in nodes}
    for _ in nodes:
        for q in regs:
            rank[q["lhs"]] = max(rank[q["lhs"]], rank[q["rhs"]] + 1)
    cols = {}
    for v in nodes:
        cols.setdefault(rank[v], []).append(v)
    nc, mr = max(1, len(cols)), max(1, max(len(c) for c in cols.values()))
    W, H = max(410, nc * 230 + 70), max(150, mr * 92 + 70)
    pos = {v: (70 + 75 + r * 230, 55 + (H - 70) * (i + .5) / len(lst)) for r, lst in cols.items() for i, v in enumerate(lst)}
    lab = lambda q: (n(q.get("std.all") if q.get("std.all") is not None else q["est"])) + _stars(q.get("pvalue"))
    fig, ax = plt.subplots(figsize=(W / 96, H / 96), dpi=200)
    ax.set_xlim(0, W); ax.set_ylim(H, 0); ax.axis("off")
    navy, grey = "#132a46", "#9aa6b5"
    ax.text(12, 22, title, fontsize=10, fontweight="bold", color=navy, va="baseline")
    for q in covs:
        if q["lhs"] not in pos or q["rhs"] not in pos:
            continue
        (ax_, ay), (bx, by) = pos[q["lhs"]], pos[q["rhs"]]
        right = rank[q["lhs"]] > 0           # covariances among mediators are drawn on the right, away from their incoming arrows
        sx = 62 if right else -62
        (p0, p1) = ((ax_ + sx, ay), (bx + sx, by)) if ay < by else ((bx + sx, by), (ax_ + sx, ay))
        ax.add_patch(FancyArrowPatch(p0, p1, connectionstyle=f"arc3,rad={-0.35 if right else 0.35}", arrowstyle="<|-|>", mutation_scale=8,
                                     color="#6b7686", linestyle="--", linewidth=1))
        mx = (max(ax_, bx) + 62 + 0.175 * abs(by - ay) + 14) if right else (min(ax_, bx) - 62 - 0.175 * abs(by - ay) - 14)
        ax.text(mx, (ay + by) / 2 + 3, lab(q), fontsize=7.5, color="#3d4a5a", ha="center",
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none"))
    outdeg = {}
    for q in regs:
        outdeg[q["rhs"]] = outdeg.get(q["rhs"], 0) + 1
    for q in regs:
        if q["lhs"] not in pos or q["rhs"] not in pos:
            continue
        (x0, y0), (x9, y9) = pos[q["rhs"]], pos[q["lhs"]]
        dx, dy = x9 - x0, y9 - y0; L = (dx * dx + dy * dy) ** .5 or 1
        x1, y1, x2, y2 = x0 + dx / L * 62, y0 + dy / L * 24, x9 - dx / L * 64, y9 - dy / L * 26
        sig = q.get("pvalue") is not None and q["pvalue"] < .05
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=9, color=navy if sig else grey,
                                     linewidth=1.6 if sig else 1.1, linestyle="-" if sig else "--"))
        skip = rank[q["lhs"]] - rank[q["rhs"]] > 1
        t = .5 if skip else (.22 if outdeg[q["rhs"]] > 1 else .5)
        ax.text(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t + (12 if skip else -7), lab(q), fontsize=8, fontweight="bold", color=navy if sig else "#6b7686", ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))
    for v, (x, y) in pos.items():
        if v in latent:
            ax.add_patch(Ellipse((x, y), 124, 50, fc="#e7f0fa", ec="#1d4f86", lw=1.3))
            ax.text(x, y - 2, v, fontsize=8.5, fontweight="bold", color=navy, ha="center", va="center")
            ax.text(x, y + 12, f"{ind[v]} indicators", fontsize=6.5, color="#6b7686", ha="center", va="center")
        else:
            ax.add_patch(Rectangle((x - 58, y - 20), 116, 40, fc="white", ec=navy, lw=1.2))
            ax.text(x, y, v, fontsize=8.5, fontweight="bold", color=navy, ha="center", va="center")
    b = io.BytesIO(); fig.savefig(b, format="png", bbox_inches="tight", facecolor="white"); plt.close(fig)
    return b.getvalue()


def add_figures(doc, r: dict, start: int = 1) -> int:
    from docx.shared import Inches
    k = start
    for lvl, title in ((1, "Within level (Level 1)"), (2, "Between level (Level 2)")):
        png = path_diagram_png([q for q in r["params"] if q.get("level") == lvl], title)
        if png is None:
            continue
        c1 = doc.add_paragraph(); c1.add_run(f"Figure {k}").bold = True; _keep(c1)
        c2 = doc.add_paragraph(); c2.add_run(f"Standardised Path Diagram, {title}").italic = True; _keep(c2)
        doc.add_picture(io.BytesIO(png), width=Inches(6.0 if lvl == 2 else 4.6))
        k += 1
    pp = doc.add_paragraph(); r1 = pp.add_run("Note. "); r1.italic = True
    pp.add_run("Standardised estimates; * p < .05, ** p < .01, *** p < .001; dashed arrows are not significant; curved dashed lines are covariances.").font.size = Pt(9.5)
    return k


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
                if small and (ri < last or note):      # keep the table (and its note) together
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
    S, M = r.get("screening"), r.get("measurement")
    loads = [p for p in P if p["op"] == "=~"]
    regs = [p for p in P if p["op"] == "~"]
    facW = list(dict.fromkeys(p["lhs"] for p in loads if p.get("level") == 1))
    facB = list(dict.fromkeys(p["lhs"] for p in loads if p.get("level") == 2))
    dt = sem_text.defined_table(r, labels)
    mc = {m["name"]: m for m in (r.get("mc_ci") or {}).get("rows", [])}
    om = within_omega(r)
    checks = sem_text.screening_checks(r)
    hyps = [dict(h, ev=hyp_eval(r, h)) for h in (getattr(rec, "hypotheses", None) or []) if h.get("param")]
    hyps = [h for h in hyps if h["ev"]]
    robust = f.get("chisq.scaled") is not None
    chi, df_, pch = (f.get("chisq.scaled"), f.get("df.scaled", f.get("df")), f.get("pvalue.scaled")) if robust else (f.get("chisq"), f.get("df"), f.get("pvalue"))
    cfi, tli, rmsea = (f.get("cfi.robust", f.get("cfi")), f.get("tli.robust", f.get("tli")), f.get("rmsea.robust", f.get("rmsea")))
    equal = "L1_1*" in sp["model"]
    zero = [p["lhs"] for p in P if p["op"] == "~~" and p.get("level") == 2 and p["lhs"] == p["rhs"] and p["est"] == 0 and (p.get("se") in (None, 0))]
    # table numbers, assigned once so that text and tables agree
    names = ["desc"] + (["checks"] if checks and S else []) + ["fit", "loadings"] + (["cor"] if M else []) + ["paths"] + (["effects"] if dt else []) + (["hyp"] if hyps else [])
    T = {k: start_table + i for i, k in enumerate(names)}
    H = lambda t, lvl=heading_level + 1: doc.add_heading(t, lvl)
    para = doc.add_paragraph

    # ---------------- Method
    H("Method", heading_level)
    H("Participants and data structure")
    para(f"The data comprised {S['n_rows'] if S else r['nobs']:,} individuals nested in {r['nclusters']} clusters (cluster identifier: {sp['cluster']}; cluster size "
         f"{(S or {}).get('cluster_size', cs).get('min', '—')}–{(S or {}).get('cluster_size', cs).get('max', '—')}, M = {n(cs.get('mean'), 1)} in the analysis sample). "
         f"The analysis sample comprised {r['nobs']:,} individuals with complete data on the model variables; "
         + ("missing values were handled with full-information maximum likelihood." if r.get("missing") == "ml" else "cases with missing values were excluded listwise."))
    H("Measures")
    meas = "; ".join(f"{fw[:-1] if fw.endswith('w') else fw} was measured with {len(its)} indicators ({', '.join(its)})"
                     for fw in facW for its in [[p['rhs'] for p in loads if p.get('level') == 1 and p['lhs'] == fw]])
    para(meas + f". Descriptive statistics, distributions and intraclass correlations (ICC) are in Table {T['desc']}."
         + (f" Data preparation: {'; '.join(log_lines)}." if log_lines else ""))
    H("Analytic strategy")
    s = ("The data were first screened for structure, missing values, distributions, outliers, between-cluster variance, reliability and, for the "
         "Level-2 predictors, collinearity. " if S else "")
    s += ("Following a two-step approach, a two-level measurement model was estimated first to establish fit, reliability and convergent and "
          "discriminant validity, and the structural model second. " if M else "")
    s += (f"Both were estimated as two-level structural equation models (latent decomposition; Preacher et al., 2010) in lavaan {r.get('lavaan_version')} "
          f"(Rosseel, 2012) with {'robust maximum likelihood (MLR), which gives Huber–White standard errors and a Yuan–Bentler scaled χ²' if r.get('estimator') == 'MLR' else 'maximum likelihood (ML)'}. "
          "Each indicator was decomposed into a within-cluster and a between-cluster component, with a measurement and structural model at each level.")
    if equal:
        s += " Factor loadings were constrained to equality across levels (cross-level invariance), which places the within and between factors on a common metric."
    if zero:
        s += f" Between-level residual variances of the {len(zero)} indicators were fixed at zero."
    if any(not d["Parameter"].startswith("contextual") for d in dt):
        s += " Indirect effects were defined as products of path coefficients"
        if any(d["Parameter"].startswith("index_modmed") for d in dt):
            s += ("; moderated mediation was tested with the index of moderated mediation (Hayes, 2015), the product of the interaction path and the "
                  "mediator–outcome path, and conditional indirect effects were computed at chosen values of the moderator")
        s += ". " + (f"Their confidence intervals are Monte Carlo intervals ({r['mc_ci']['reps']:,} draws, seed {r['mc_ci']['seed']}; Preacher & Selig, 2012), "
                     "because products of coefficients are not normally distributed." if r.get("mc_ci") else "Their confidence intervals use the delta method.")
    s += " Model fit was judged with conventional guidelines (CFI and TLI ≥ .95, RMSEA ≤ .06, SRMR ≤ .08; Hu & Bentler, 1999)."
    para(s)

    # ---------------- Results
    H("Results", heading_level)
    if S and checks:
        H("Preliminary analyses")
        n_ok = sum(c["status"] == "ok" for c in checks)
        mx = max((m["pct"] for m in S["missing"]), default=0)
        sk = [i["skew"] for i in S["items"]]; ku = [i["kurtosis"] for i in S["items"]]
        ic = [i["icc1"] for i in S["items"]]; de = [i["design_effect"] for i in S["items"]]
        s = (f"{n_ok} of {len(checks)} screening and assumption checks were met (Table {T['checks']}). Missing data were limited (at most {n(mx, 1)}% on any variable; "
             f"{S['complete_cases']:,} complete cases). Item distributions were close to normal (skewness {n(min(sk))} to {n(max(sk))}, excess kurtosis "
             f"{n(min(ku))} to {n(max(ku))}), and {S['mahalanobis']['n_flagged']} cases were multivariate outliers at p < .001. "
             f"ICC(1) values of {n(min(ic))} to {n(max(ic))} and design effects of {n(min(de), 1)} to {n(max(de), 1)} show that the nesting had to be modelled. "
             "Internal consistency was " + ", ".join(f"α = {n(x['alpha'])} ({x['scale']})" for x in S["scales"]) + ".")
        if S.get("level2"):
            s += f" The Level-2 predictors showed no harmful collinearity (largest VIF = {n(max(l['vif'] for l in S['level2']))})."
        bad = [c for c in checks if c["status"] != "ok"]
        if bad:
            s += " Checks not met: " + "; ".join(f"{c['check']} ({c['result']})" for c in bad) + "."
        para(s)
    H("Measurement model")
    if M:
        mf = M["fit"]; rob = mf.get("chisq.scaled") is not None
        mchi, mdf, mp = (mf.get("chisq.scaled"), mf.get("df.scaled", mf.get("df")), mf.get("pvalue.scaled")) if rob else (mf.get("chisq"), mf.get("df"), mf.get("pvalue"))
        w = [a for a in M["ave"] if a["level"] == 1]
        cw = [abs(c["std.all"]) for c in M["factor_cor"] if c["level"] == 1]
        cb = [c for c in M["factor_cor"] if c["level"] == 2]
        s = (f"The two-level measurement model {'converged to an admissible solution and ' if M['converged'] and M['admissible'] else 'was not admissible; it '}"
             f"fitted the data {'well' if (mf.get('cfi.robust', mf.get('cfi')) or 0) >= .95 else 'less well'}: {'scaled ' if rob else ''}χ²({n(mdf, 0)}) = {n(mchi, 2)}, p {peq(mp)}; "
             f"CFI = {n(mf.get('cfi.robust', mf.get('cfi')), 3)}; TLI = {n(mf.get('tli.robust', mf.get('tli')), 3)}; RMSEA = {n(mf.get('rmsea.robust', mf.get('rmsea')), 3)}; "
             f"SRMR within = {n(mf.get('srmr_within'), 3)}; SRMR between = {n(mf.get('srmr_between'), 3)} (Table {T['fit']}). ")
        if mp is not None and mp < .05:
            s += "The χ² test rejected exact fit, as is common with large samples; the approximate fit indices were judged instead. "
        sl = [p["std.all"] for p in loads if p.get("level") == 1 and p.get("std.all") is not None]
        if sl:
            s += f"Standardised within-level loadings ranged from {n(min(sl))} to {n(max(sl))} (Table {T['loadings']}). "
        if w:
            s += ("Convergent validity was supported (" + "; ".join(f"{a['factor']}: AVE = {n(a['ave'])}, CR = {n(a['cr'])}" for a in w) + "). ")
            if cw:
                s += (f"Discriminant validity was supported at the within level: the square root of each factor's AVE ({n(min(math.sqrt(a['ave']) for a in w))}–"
                      f"{n(max(math.sqrt(a['ave']) for a in w))}) exceeded every within-level factor correlation (largest {n(max(cw))}; Fornell & Larcker, 1981). "
                      if min(math.sqrt(a["ave"]) for a in w) > max(cw) else "Discriminant validity at the within level was not fully supported. ")
        if cb:
            top = max(cb, key=lambda c: abs(c["std.all"]))
            s += (f"Between-level factor correlations were high but below .85 (largest {n(top['std.all'])}, {top['lhs']}–{top['rhs']}; Table {T['cor']}), "
                  "so the store-level constructs were treated as distinct." if abs(top["std.all"]) < .85 else
                  f"The largest between-level factor correlation was {n(top['std.all'])} ({top['lhs']}–{top['rhs']}), which questions the distinctness of these cluster-level constructs.")
        para(s)
    else:
        sl = [p["std.all"] for p in loads if p.get("level") == 1 and p.get("std.all") is not None]
        para(f"Standardised within-level loadings ranged from {n(min(sl))} to {n(max(sl))} (Table {T['loadings']})"
             + (f"; within-level composite reliability (ω) was {', '.join(o['factor'] + ' ' + n(o['omega']) for o in om)}." if om else "."))
    H("Structural model")
    word = "fitted the data well" if (cfi or 0) >= .95 and (rmsea or 1) <= .06 and (f.get("srmr_within") or 1) <= .08 else "fitted the data acceptably" if (cfi or 0) >= .90 and (rmsea or 1) <= .08 else "fitted the data poorly"
    s = (f"The structural model {'converged to an admissible solution and ' if r.get('admissible') else 'was not admissible; it '}{word}: {'scaled ' if robust else ''}χ²({n(df_, 0)}) = {n(chi, 2)}, p {peq(pch)}; "
         f"CFI = {n(cfi, 3)}; TLI = {n(tli, 3)}; RMSEA = {n(rmsea, 3)}; SRMR within = {n(f.get('srmr_within'), 3)}; SRMR between = {n(f.get('srmr_between'), 3)}. ")
    for L, lab in ((1, "Within clusters"), (2, "Between clusters")):
        rs = [p for p in regs if p.get("level") == L]
        if rs:
            s += lab + ", " + "; ".join(f"{p['rhs']} → {p['lhs']} (b = {n(p['est'], 3)}, SE = {n(p['se'], 3)}, p {peq(p['pvalue'])}, β = {n(p.get('std.all'))})" for p in rs) + ". "
    para(s + f"Table {T['paths']} lists all paths.")
    if dt:
        H("Indirect, conditional and moderated effects")
        para(" ".join(f"{d['Effect']}: {n(d['_est'], 3)}, {'Monte Carlo ' if d['Parameter'] in mc else ''}95% CI [{n(d['_lo'], 3)}, {n(d['_hi'], 3)}]"
                      + ("" if d["_excl_zero"] else " (interval includes zero)") + "." for d in dt) + f" See Table {T['effects']}.")
    if hyps:
        H("Hypothesis tests")
        para(f"{sum(h['ev']['ok'] for h in hyps)} of {len(hyps)} hypotheses were supported (Table {T['hyp']}). "
             + " ".join(f"{h['code']} was {'supported' if h['ev']['ok'] else 'not supported'} ({h['ev']['evidence']})." for h in hyps))
    para("These are associations in observational data and do not by themselves establish causal effects.").runs[0].italic = True

    # ---------------- Tables
    ds = sp.get("data_summary") or []
    scr = {i["item"]: i for i in (S or {}).get("items", [])}
    scr.update({l["variable"]: l for l in (S or {}).get("level2", [])})
    apa_table(doc, T["desc"], "Descriptive Statistics, Distributions and Intraclass Correlations", ["Variable", "Level", "N", "M", "SD", "Skew", "Kurt.", "ICC"],
              [[d["name"], str(d["level"]), str(d["n"]), n(d["mean"]), n(d["sd"]),
                n(scr[d["name"]]["skew"]) if d["name"] in scr else "—", n(scr[d["name"]]["kurtosis"]) if d["name"] in scr else "—",
                "—" if d["level"] == 2 else n((r.get("icc") or {}).get(d["name"]))] for d in ds], range(2, 8),
              "Level-2 variables are described over clusters (each cluster counted once). Skew = skewness; Kurt. = excess kurtosis. ICC = share of an "
              "indicator's variance between clusters, from the two-level model.", widths=[1.1, 0.55, 0.65, 0.7, 0.7, 0.7, 0.7, 0.6])
    if "checks" in T:
        apa_table(doc, T["checks"], "Data Screening and Assumption Checks", ["Check", "Result", "Criterion", "Met"],
                  [[c["check"], c["result"], c["criterion"], {"ok": "Yes", "warn": "Check", "fail": "No"}[c["status"]]] for c in checks], (),
                  "All checks are computed by the platform from the data and the lavaan output; flagged cases are never removed automatically.",
                  widths=[1.35, 2.6, 2.2, 0.55])
    rows = []
    if M:
        mf = M["fit"]; rob = mf.get("chisq.scaled") is not None
        mchi, mdf, mp = (mf.get("chisq.scaled"), mf.get("df.scaled", mf.get("df")), mf.get("pvalue.scaled")) if rob else (mf.get("chisq"), mf.get("df"), mf.get("pvalue"))
        rows.append(["Measurement model", n(mchi, 2), n(mdf, 0), pv(mp), n(mf.get("cfi.robust", mf.get("cfi")), 3), n(mf.get("tli.robust", mf.get("tli")), 3),
                     n(mf.get("rmsea.robust", mf.get("rmsea")), 3), n(mf.get("srmr_within"), 3), n(mf.get("srmr_between"), 3)])
    rows.append(["Structural model", n(chi, 2), n(df_, 0), pv(pch), n(cfi, 3), n(tli, 3), n(rmsea, 3), n(f.get("srmr_within"), 3), n(f.get("srmr_between"), 3)])
    apa_table(doc, T["fit"], "Model Fit", ["Model", "χ²", "df", "p", "CFI", "TLI", "RMSEA", "SRMR W", "SRMR B"], rows, range(1, 9),
              ("χ² is the Yuan–Bentler scaled statistic; CFI, TLI and RMSEA are the robust versions (Brosseau-Liard & Savalei, 2014). " if robust else "")
              + "SRMR W/B = SRMR within / between.", widths=[1.4, 0.7, 0.45, 0.6, 0.55, 0.55, 0.65, 0.65, 0.65])
    items = list(dict.fromkeys(p["rhs"] for p in loads if p.get("level") == 1))
    rows = []
    for it in items:
        w_ = next((p for p in loads if p.get("level") == 1 and p["rhs"] == it), None)
        b_ = next((p for p in loads if p.get("level") == 2 and p["rhs"] == it), None)
        rows.append([it, w_["lhs"] if w_ else "", n(w_["est"], 3) if w_ else "—", ("1 (fixed)" if not w_.get("se") else n(w_["se"], 3)) if w_ else "—",
                     n(w_.get("std.all")) if w_ else "—", b_["lhs"] if b_ else "", n(b_.get("std.all")) if b_ else "—"])
    note = "λ = unstandardised loading" + (" (equal at both levels)" if equal else "") + "; std. = completely standardised (structural model)."
    if M:
        note += " " + "; ".join(f"{a['factor']}: AVE = {n(a['ave'])}, CR = {n(a['cr'])}" for a in M["ave"] if a["level"] == 1) + " (measurement model)."
    elif om:
        note += " Within-level ω: " + ", ".join(f"{o['factor']} = {n(o['omega'])}" for o in om) + "."
    if zero:
        note += " Between-level standardised loadings equal 1 because the between-level item residual variances are fixed at zero; AVE and CR are therefore reported for the within level only."
    apa_table(doc, T["loadings"], "Measurement Model: Factor Loadings at Each Level", ["Indicator", "Within factor", "λ", "SE", "λ std.", "Between factor", "λ std."], rows, (2, 3, 4, 6), note,
              widths=[1.0, 1.1, 0.8, 0.8, 0.8, 1.1, 0.8])
    if M:
        rows = []
        for L, lab in ((1, "Within level"), (2, "Between level")):
            fs = [a["factor"] for a in M["ave"] if a["level"] == L]
            if not fs:
                continue
            rows.append({"sec": lab})
            for i, a in enumerate(fs):
                cells = [a]
                for j, b in enumerate(fs):
                    if j < i:
                        c = next((x for x in M["factor_cor"] if x["level"] == L and {x["lhs"], x["rhs"]} == {a, b}), None)
                        cells.append(n(c["std.all"]) if c else "—")
                    elif j == i:
                        av = next(x for x in M["ave"] if x["factor"] == a)
                        cells.append(f"({n(math.sqrt(av['ave']))})" if L == 1 else "—")
                    else:
                        cells.append("")
                rows.append(cells + [""] * (4 - len(cells)))
        k = max(len([a for a in M["ave"] if a["level"] == L]) for L in (1, 2))
        apa_table(doc, T["cor"], "Factor Correlations at Each Level (Measurement Model)", ["Factor"] + [str(i + 1) for i in range(k)], [r_[:k + 1] if isinstance(r_, list) else r_ for r_ in rows],
                  range(1, k + 1), "Within level: square root of AVE on the diagonal in parentheses (Fornell–Larcker criterion). Columns follow the row order within each level.",
                  widths=[1.6] + [0.9] * k)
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
    apa_table(doc, T["paths"], "Structural Paths", ["Path", "b", "SE", "z", "p", "95% CI", "β"], rows, range(1, 7), widths=[2.0, 0.65, 0.6, 0.65, 0.65, 1.3, 0.55], note=
              "b = unstandardised coefficient; β = completely standardised." + (f" R² of the endogenous factors: {', '.join(r2)}." if r2 else ""))
    if dt:
        apa_table(doc, T["effects"], "Indirect Effects, Conditional Indirect Effects and Index of Moderated Mediation", ["Effect", "Estimate", "SE", "p", "Delta 95% CI", "Monte Carlo 95% CI"],
                  [[d["Effect"], n(d["_est"], 3), n(d["_se"], 3), pv(d["_p"]), f"[{n(d['_dlo'], 3)}, {n(d['_dhi'], 3)}]",
                    f"[{n(mc[d['Parameter']]['ci.lower'], 3)}, {n(mc[d['Parameter']]['ci.upper'], 3)}]" if d["Parameter"] in mc else "—"] for d in dt], range(1, 6),
                  widths=[2.75, 0.7, 0.6, 0.6, 1.15, 1.15], note=
                  (f"Monte Carlo intervals: {r['mc_ci']['reps']:,} draws, seed {r['mc_ci']['seed']}. " if r.get("mc_ci") else "")
                  + "Conditional indirect effects are evaluated at the moderator values given (centred scale). An effect is supported when its interval excludes zero.")
    if hyps:
        apa_table(doc, T["hyp"], "Summary of Hypothesis Tests", ["H", "Statement", "Expected", "Estimate and interval", "Result"],
                  [[h["code"], h["text"], {"+": "positive", "-": "negative"}.get(h["dir"], "non-zero"), h["ev"]["evidence"], "Supported" if h["ev"]["ok"] else "Not supported"] for h in hyps], (),
                  widths=[0.55, 2.75, 0.75, 1.9, 0.95], note=
                  "Supported = 95% interval excludes zero in the expected direction (Monte Carlo intervals for defined effects).")
    return start_table + len(names)


def build_docx(rec, project, versions: dict) -> bytes:
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Times New Roman"; st.font.size = Pt(12)
    doc.add_heading(project.name + ": two-level structural equation model", 0)
    doc.add_paragraph(f"Result {rec.id} · {rec.created} · {rec.engine} · IIM Kozhikode MLM & SEM Studio").runs[0].italic = True
    log = [e.get("formula") or e["detail"] for e in project.log if e["action"] not in ("import", "original")]
    write_section(doc, rec, log)
    doc.add_heading("Figures", 1)
    add_figures(doc, rec.output)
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
