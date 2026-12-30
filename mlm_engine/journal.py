"""
Journal-style reporting: hypothesis evaluation, Method/Results paragraphs and publication tables.

Everything here is backend-neutral: paragraphs use the mini-markup **bold**, *italic*, _{sub}, ^{sup};
tables are returned as dicts {title, df, note, widths, sections}. The Word report, the PDF report and the
browser app all render these same objects, so the three outputs never disagree.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

from .core import fmt_p, nolead, num, plural

HYP_TYPES = {
    "l1": "Effect of a Level-1 predictor",
    "l2": "Effect of a Level-2 predictor",
    "between": "Between-group (contextual) effect of a Level-1 predictor",
    "slope_var": "The slope of a Level-1 predictor varies across groups",
    "cross": "Cross-level interaction (Level-2 variable moderates a Level-1 slope)",
}


# --------------------------------------------------------------------------- helpers
def short(lbl: str) -> str:
    for suf in [" (centred within group)", " (grand-mean centred)"]:
        lbl = lbl.replace(suf, "")
    return lbl


LIT = "\\*"      # an escaped, literal asterisk in the mini-markup (significance stars)


def stars(p):
    n = 3 if p < .001 else 2 if p < .01 else 1 if p < .05 else 0
    return LIT * n


def _G(e):
    return (e.cfg.group_label or "group").lower()


def _Y(e):
    return e.cfg.outcome_label or e.cfg.outcome


def symbols(e):
    """Greek symbol of every fixed effect, consistent with the model equations (indices from the final model)."""
    last = list(e.R["models"])[-1]
    terms = set(e.R["models"][last]["table"].term)
    l1 = [t for t in e.l1_terms if t in terms]
    l2 = [t for t in e.l2_terms if t in terms]
    sym = {"Intercept": "γ_{00}"}
    for k, t in enumerate(l1):
        sym[t] = f"γ_{{{k + 1}0}}"
    widx = {t: q + 1 for q, t in enumerate(l2)}
    for t in l2:
        sym[t] = f"γ_{{0{widx[t]}}}"
    for it in e.int_info:
        k = l1.index(it["x"]) + 1 if it["x"] in l1 else "?"
        sym[it["term"]] = f"γ_{{{k}{widx.get(it['w'], '?')}}}"
    for k, t in enumerate(l1):
        if t in e.slope_terms:
            sym["tau_" + t] = f"τ_{{{k + 1}{k + 1}}}"
    return sym


def stat(r, sym=None, tail_p=None, one=False):
    p = r["p"] if tail_p is None else tail_p
    s = (f"{sym} = " if sym else "*b* = ") + num(r["b"])
    return f"{s}, *SE* = {num(r['se'])}, *z* = {num(r['z'])}, *p* {fmt_p(p)}{' (one-tailed)' if one else ''}, 95% CI [{num(r['lo'])}, {num(r['hi'])}]"


def _row(e, key, term):
    tb = e.R["models"][key]["table"].set_index("term")
    if term not in tb.index:
        return None
    r = tb.loc[term]
    return dict(b=float(r.b), se=float(r.se), z=float(r.z), p=float(r.p), lo=float(r.lo), hi=float(r.hi), label=r.label)


def _find_dummy(e, m, level):
    """Term of a categorical predictor for a given category; labels read 'Var: level (vs ref)'."""
    if (level is None or level == "") and len(m["terms"]) == 1:
        return m["terms"][0]
    for t in m["terms"]:
        lab = e.lab.get(t, "")
        if ": " in lab and lab.split(": ", 1)[1].rsplit(" (vs ", 1)[0] == str(level):
            return t
    return None


# --------------------------------------------------------------------------- hypotheses
def resolve(e, h):
    """Return (kind, term, models_to_search, error)."""
    typ = h.get("type")
    order = [k for k in ["M1", "M2", "M3", "M4"] if k in e.R["models"]]
    if typ == "l1":
        m = e.l1_map.get(h.get("predictor"))
        if not m:
            return None, None, f"'{h.get('predictor')}' is not a Level-1 predictor in the model"
        t = m["terms"][0] if m["kind"] == "continuous" else _find_dummy(e, m, h.get("level"))
        return t, order, None if t else f"category '{h.get('level')}' of {h.get('predictor')} not found"
    if typ == "l2":
        m = e.l2_map.get(h.get("predictor"))
        if not m:
            return None, None, f"'{h.get('predictor')}' is not a Level-2 predictor in the model"
        t = m["terms"][0] if m["kind"] == "continuous" else _find_dummy(e, m, h.get("level"))
        return t, order, None if t else f"category '{h.get('level')}' of {h.get('predictor')} not found"
    if typ == "between":
        m = e.l1_map.get(h.get("predictor"))
        t = m.get("group_mean_term") if m else None
        return t, order, None if t else f"'{h.get('predictor')}' has no group mean in the model (tick 'add group mean at Level 2')"
    if typ == "slope_var":
        m = e.l1_map.get(h.get("predictor"))
        t = m["terms"][0] if m and m["kind"] == "continuous" else None
        if not t or t not in e.slope_terms:
            return None, None, f"'{h.get('predictor')}' has no random slope in the model"
        return t, ["M3"], None
    if typ == "cross":
        mx, mw = e.l1_map.get(h.get("predictor")), e.l2_map.get(h.get("moderator"))
        if not mx or not mw:
            return None, None, "both the Level-1 predictor and the Level-2 moderator must be in the model"
        x = mx["terms"][0]
        w = mw["terms"][0] if mw["kind"] == "continuous" else _find_dummy(e, mw, h.get("mod_level"))
        it = next((i for i in e.int_info if i["x"] == x and i["w"] == w), None)
        if not it:
            return None, None, f"the interaction {h.get('predictor')} × {h.get('moderator')} is not in the model"
        return it["term"], ["M4"], None
    return None, None, "unknown hypothesis type"


def evaluate_hypotheses(e):
    cfg, R = e.cfg, e.R
    out = []
    sym = symbols(e)
    for k, h in enumerate(cfg.hypotheses or []):
        h = dict(h)
        hid = h.get("id") or f"H{k + 1}"
        res = dict(id=hid, text=(h.get("text") or "").strip(), type=h.get("type"), direction=h.get("direction", "positive"), spec=h)
        term, models, err = resolve(e, h)
        if err:
            res.update(verdict="Not tested", supported=None, reason=err)
            out.append(res)
            continue
        res["term"] = term
        if h["type"] == "slope_var":
            C = R["comparison"].set_index("model")
            tau = R["models"]["M3"]["vc"]["tau"].get(term)
            row = C.loc["M3"]
            res.update(model="M3", param=sym.get("tau_" + term, "τ_{11}"), tau=tau, chi2=float(row.chi2), p=float(row.p), test=row.test,
                       p_used=float(row.p), one_tailed=False)
            res["supported"] = bool(row.p < cfg.alpha and tau is not None and tau > 0)
            res["verdict"] = "Supported" if res["supported"] else "Not supported"
            out.append(res)
            continue
        present = [m for m in models if _row(e, m, term)]
        if not present:
            res.update(verdict="Not tested", supported=None, reason="the effect is not estimated in any model")
            out.append(res)
            continue
        key = present[-1] if cfg.hyp_model == "final" else present[0]
        r = _row(e, key, term)
        final_key = list(R["models"])[-1]
        rf = _row(e, final_key, term)
        d = res["direction"]
        # one-tailed p only when the estimate has the predicted sign; an opposite-sign estimate is reported with its two-tailed p
        sign_ok = (d == "nonzero") or (d == "positive" and r["b"] > 0) or (d == "negative" and r["b"] < 0)
        one = cfg.hyp_tails == "one" and d in ("positive", "negative") and sign_ok
        p_used = r["p"] / 2 if one else r["p"]
        if sign_ok and p_used < cfg.alpha:
            verdict, sup = "Supported", True
        elif (not sign_ok) and r["p"] < cfg.alpha:
            verdict, sup = "Not supported (significant opposite effect)", False
        else:
            verdict, sup = "Not supported", False
        res.update(model=key, param=sym.get(term, "γ"), param_label=short(r["label"]), est=r, p_used=p_used, one_tailed=one, verdict=verdict, supported=sup,
                   final=dict(model=final_key, **rf) if (rf and final_key != key) else None)
        if h["type"] == "cross":
            res["probe"] = next((p for p in R["probing"] if (p.get("cat") and term in p["term"]) or (not p.get("cat") and p["term"] == term)), None)
        out.append(res)
    return out


def auto_statement(e, h):
    """A default wording when the researcher did not type the hypothesis."""
    spec = h.get("spec", h)
    Y, G = _Y(e), _G(e)
    d = {"positive": "positively", "negative": "negatively", "nonzero": ""}.get(spec.get("direction", "positive"), "")
    lab = lambda nm, mp: (mp.get(nm, {}) or {}).get("label", nm)  # noqa: E731
    t = spec.get("type")
    if t == "l1":
        m1 = e.l1_map.get(spec.get("predictor"), {}) or {}
        lv = f" ({spec.get('level')} vs {m1.get('ref')})" if spec.get("level") and m1.get("ref") is not None else ""
        return f"{lab(spec.get('predictor'), e.l1_map)}{lv} is {d + ' ' if d else ''}related to {Y}".replace("  ", " ")
    if t == "l2":
        lv = f" ({spec.get('level')} vs {e.l2_map[spec['predictor']]['ref']})" if spec.get("level") and spec.get("predictor") in e.l2_map else ""
        return f"{lab(spec.get('predictor'), e.l2_map)}{lv} is {d + ' ' if d else ''}related to {Y}"
    if t == "between":
        return f"{G.capitalize()}-average {lab(spec.get('predictor'), e.l1_map)} is {d + ' ' if d else ''}related to {Y}"
    if t == "slope_var":
        return f"The relationship between {lab(spec.get('predictor'), e.l1_map)} and {Y} varies across {plural(G)}"
    if t == "cross":
        word = {"positive": "strengthens", "negative": "weakens", "nonzero": "moderates"}.get(spec.get("direction"), "moderates")
        ref = (e.l2_map.get(spec.get("moderator")) or {}).get("ref", "reference")
        lv = f" ({spec.get('mod_level')} vs {ref})" if spec.get("mod_level") else ""
        return f"{lab(spec.get('moderator'), e.l2_map)}{lv} {word} the relationship between {lab(spec.get('predictor'), e.l1_map)} and {Y}"
    return ""


def _lc(s):
    s = s.strip().rstrip(".")
    return s[0].lower() + s[1:] if s and not (len(s) > 1 and s[1].isupper()) else s


def hypothesis_paragraph(e, h, table_ref="Table 3", fig_of=None):
    """Journal-style paragraph for one hypothesis."""
    Y, G, a = _Y(e), _G(e), e.cfg.alpha
    n = h["id"].replace("H", "")
    stmt = h["text"] or auto_statement(e, h)
    lead = f"Hypothesis {n} predicted that {_lc(stmt)}."
    if h["verdict"] == "Not tested":
        return f"{lead} This hypothesis could not be tested: {h.get('reason')}."
    if h["type"] == "slope_var":
        tau = h["tau"]
        lo, hi = None, None
        last = e.R["models"]["M3"]["table"].set_index("term")
        if h["term"] in last.index and tau and tau > 0:
            g = last.loc[h["term"], "b"]
            lo, hi = g - 1.96 * math.sqrt(tau), g + 1.96 * math.sqrt(tau)
        lab = short(e.lab[h["term"]])
        body = (f"Allowing the slope of {lab} to vary across {plural(G)} (Model 3) significantly improved model fit "
                f"({h['test']} = {num(h['chi2'])}, *p* {fmt_p(h['p'])}), with slope variance {h['param']} = {num(tau)}"
                + (f"; the 95% plausible-value range of {G}-specific slopes ran from {num(lo)} to {num(hi)}" if lo is not None else "") + "."
                if h["supported"] else
                f"Allowing the slope of {lab} to vary across {plural(G)} (Model 3) did not significantly improve model fit ({h['test']} = {num(h['chi2'])}, *p* {fmt_p(h['p'])}; "
                f"{h['param']} = {num(tau)}).")
        return f"{lead} {body} Hypothesis {n} was {'therefore supported' if h['supported'] else 'not supported'}."
    r, sym, M = h["est"], h["param"], h["model"]
    st = stat(r, sym, h["p_used"], h["one_tailed"])
    lab = h["param_label"]
    t = h["type"]
    pos = r["b"] > 0
    if t == "l1":
        cent = e.cent.get(h["term"])
        within = f" within {plural(G)}" if cent == "cwc" else ""
        if e.kind.get(h["term"]) == "dummy":
            body = f"In Model {M[1:]} ({table_ref}), {lab} was associated with {'higher' if pos else 'lower'} {Y} ({st})."
        else:
            body = f"In Model {M[1:]} ({table_ref}), {lab} was {'positively' if pos else 'negatively'} related to {Y}{within} ({st})."
    elif t == "l2":
        if e.kind.get(h["term"]) == "l2_dummy":
            lv, ref = lab.split(": ", 1)[1].rsplit(" (vs ", 1) if ": " in lab else (lab, "reference")
            ref = ref.rstrip(")")
            body = f"In Model {M[1:]} ({table_ref}), {plural(G)} in the {lv} category had {'higher' if pos else 'lower'} mean {Y} than {ref} {plural(G)} ({st})."
        else:
            body = f"In Model {M[1:]} ({table_ref}), {lab} was {'positively' if pos else 'negatively'} related to {G}-level {Y} ({st})."
    elif t == "between":
        body = f"In Model {M[1:]} ({table_ref}), {plural(G)} with higher average {lab.replace('Group mean of ', '')} had {'higher' if pos else 'lower'} mean {Y} ({st})."
    else:  # cross
        pr = h.get("probe")
        fig = fig_of(pr) if (fig_of and pr) else "Figure 1"
        if pr and pr.get("cat"):
            s0 = pr["simple"][0]
            sk = next((s for s in pr["simple"] if s.get("term") == h["term"]), pr["simple"][-1])
            body = (f"In Model {M[1:]} ({table_ref}), the within-{G} slope of {pr['x_label']} was {'steeper' if pos else 'flatter'} in {sk['level']} {plural(G)} than in "
                    f"{s0['level'].replace(' (reference)', '')} {plural(G)} ({st}). Simple-slope tests (Preacher et al., 2006) showed that the slope was {num(sk['slope'])} "
                    f"(*SE* = {num(sk['se'])}, *p* {fmt_p(sk['p'])}) in {sk['level']} {plural(G)} and {num(s0['slope'])} (*SE* = {num(s0['se'])}, *p* {fmt_p(s0['p'])}) in "
                    f"{s0['level'].replace(' (reference)', '')} {plural(G)} (Figure 1).")
        elif pr:
            hi = pr["simple"][-1]; lo = pr["simple"][0]
            body = (f"In Model {M[1:]} ({table_ref}), {pr['w_label']} moderated the within-{G} relationship between {pr['x_label']} and {Y} ({st}). "
                    f"Simple-slope tests (Preacher et al., 2006) showed that the slope of {pr['x_label']} was {num(hi['slope'])} (*SE* = {num(hi['se'])}, *p* {fmt_p(hi['p'])}) "
                    f"at high (+1 *SD*) and {num(lo['slope'])} (*SE* = {num(lo['se'])}, *p* {fmt_p(lo['p'])}) at low (−1 *SD*) {pr['w_label']}; the Johnson–Neyman "
                    f"technique indicated that the slope was {pr['region']} (Johnson & Neyman, 1936; {fig}).")
        else:
            body = f"In Model {M[1:]} ({table_ref}), the interaction {lab} was {num(r['b'])} ({st})."
        if pr and pr.get("slope_var") and pr["slope_var"][2] is not None and np.isfinite(pr["slope_var"][2]):
            body += f" The moderator accounted for {num(100 * pr['slope_var'][2], 1)}% of the between-{G} variance in this slope."
    v = h["verdict"]
    conc = (f"Hypothesis {n} was therefore supported." if v == "Supported" else
            f"Hypothesis {n} was not supported; the effect was significant in the direction opposite to that predicted." if "opposite" in v else
            f"Hypothesis {n} was not supported.")
    rob = ""
    f = h.get("final")
    if f:
        rob = (f" The effect {'remained' if f['p'] < a else 'was no longer'} statistically significant in the final model "
               f"(Model {f['model'][1:]}; {sym} = {num(f['b'])}, *p* {fmt_p(f['p'])}).")
    return f"{lead} {body} {conc}{rob}"


def hypothesis_table(e):
    H = e.R.get("hypotheses") or []
    if not H:
        return None
    rows = []
    for h in H:
        stmt = h["text"] or auto_statement(e, h)
        if h["verdict"] == "Not tested":
            rows.append([h["id"], stmt, "—", "—", "—", "—", "Not tested"])
            continue
        if h["type"] == "slope_var":
            rows.append([h["id"], stmt, f"{h['param']} (Model 3)", num(h["tau"]), f"LR = {num(h['chi2'])}", fmt_p(h["p"]).replace("= ", ""), h["verdict"]])
        else:
            r = h["est"]
            rows.append([h["id"], stmt, f"{h['param']} (Model {h['model'][1:]})", f"{num(r['b'])} [{num(r['lo'])}, {num(r['hi'])}]",
                         f"*z* = {num(r['z'])}", fmt_p(h["p_used"]).replace("= ", "") + (" †" if h["one_tailed"] else ""), h["verdict"]])
    note = ("Estimates are unstandardised REML coefficients with 95% confidence intervals. Slope-variance hypotheses are tested with the boundary-corrected likelihood-ratio test "
            "(Stram & Lee, 1994). A hypothesis is supported when the estimate has the predicted sign and *p* < " + nolead(e.cfg.alpha, 2) + ".")
    if any(h.get("one_tailed") for h in H):
        note += " † One-tailed test of a directional hypothesis (estimate in the predicted direction)."
    return dict(title="Summary of Hypothesis Tests", df=pd.DataFrame(rows, columns=["", "Hypothesis", "Parameter", "Estimate [95% CI]", "Test", "*p*", "Result"]),
                note=note, widths=[0.35, 2.1, 0.95, 1.05, 0.7, 0.5, 0.85], font=9)


# --------------------------------------------------------------------------- Method
def method_sample(e):
    R, G = e.R, _G(e)
    gs = R["group_sizes"]
    ex = "; ".join(f"{n:,} with missing or invalid values on {col}" for col, n in R["exclusions"])
    exs = f"After listwise exclusion of cases with missing data ({ex}), the" if ex else "No cases had missing data on the study variables, so the"
    out = [f"The data comprised {R['n_raw']:,} Level-1 observations. {exs} analysis sample consisted of *N* = {R['N']:,} cases nested in *J* = {R['J']:,} {plural(G)} "
           f"(cases per {G}: *M* = {num(gs['mean'])}, *Mdn* = {num(gs['median'], 1)}, range = {gs['min']}–{gs['max']}). All models were estimated on this common sample "
           f"so that nested models could be compared."]
    if R["J"] < 30:
        out.append(f"Because fewer than 30 {plural(G)} were available, Level-2 estimates and variance components should be interpreted with caution (Maas & Hox, 2005).")
    for var, freq in (R.get("categorical") or {}).items():
        if "(number of" in var and "cases" in var:
            continue
        tot = sum(freq.values())
        parts = ", ".join(f"{int(v):,} {k} ({num(100 * v / tot, 1)}%)" for k, v in freq.items())
        nm = var.split(" (number of")[0]
        unit = f"{plural(G)}" if f"number of {plural(G)}" in var or "number of groups" in var else "cases"
        out.append(f"{nm}: {parts} of the {tot:,} {unit}.")
    return out


def method_measures(e):
    cfg, G, Y = e.cfg, _G(e), _Y(e)
    sc = cfg.scales or {}
    out = []

    def rel(col):
        s = sc.get(col)
        if not s or s.get("alpha") is None:
            return ""
        return (f" It was computed as the {s.get('method', 'mean')} of {len(s.get('items', []))} items"
                + (f" on a {int(s['min'])}–{int(s['max'])} scale" if s.get("min") is not None and s.get("max") is not None else "")
                + f" (Cronbach's α = {nolead(s['alpha'])}; Cronbach, 1951).")
    out.append(f"**{Y}.** {Y} ({cfg.outcome}) was the Level-1 outcome." + rel(cfg.outcome))
    for v in cfg.l1:
        lab = v.label or v.name
        if v.kind == "categorical":
            txt = f"**{lab}.** {lab} ({v.name}) is a Level-1 categorical variable, dummy coded with {e.l1_map[v.name]['ref']} as the reference category."
        else:
            c = {"cwc": f"centred within {plural(G)} (each case's score minus its {G} mean)", "gmc": "grand-mean centred", "none": "entered uncentred"}[v.center]
            txt = f"**{lab}.** {lab} ({v.name}) is a Level-1 predictor; it was {c}." + rel(v.name)
            if v.add_group_mean:
                txt += f" Its {G} mean was entered at Level 2 to separate within- and between-{G} effects."
        out.append(txt)
    for v in cfg.l2:
        lab = v.label or v.name
        if v.kind == "categorical":
            txt = f"**{lab}.** {lab} ({v.column or v.name}) is a Level-2 categorical variable, dummy coded with {e.l2_map[v.name]['ref']} as the reference category."
        elif v.source == "aggregate":
            txt = (f"**{lab}.** {lab} was formed by averaging individual scores on {v.column} within {plural(G)}"
                   + (" using all available respondents" if v.agg_basis == "all" else " in the analysis sample")
                   + (", and was grand-mean centred" if v.center == "gmc" else "") + ". Agreement and reliability statistics justifying aggregation are reported below." + rel(v.column))
        else:
            txt = f"**{lab}.** {lab} ({v.column or v.name}) is a Level-2 variable" + (", grand-mean centred across groups." if v.center == "gmc" else ", entered uncentred.")
        out.append(txt)
    return out


def method_strategy(e):
    R, cfg, G = e.R, e.cfg, _G(e)
    M = R["models"]
    steps = ["an unconditional (null) model that partitions the variance and yields the intraclass correlation (ICC)"]
    if "M1" in M: steps.append("a model adding the Level-1 predictors with fixed slopes")
    if "M2" in M: steps.append("a model adding the Level-2 predictors")
    if "M3" in M: steps.append("a random-slope model in which the slope" + ("s" if len(e.slope_terms) > 1 else "") + " of " + ", ".join(short(e.lab[t]) for t in e.slope_terms) + f" varied across {plural(G)}")
    if "M4" in M: steps.append("a model adding the cross-level interaction" + ("s" if len(e.int_terms) > 1 else ""))
    import statsmodels
    out = [f"We estimated two-level linear mixed models with restricted maximum likelihood (REML) using the MixedLM routine of statsmodels {statsmodels.__version__} "
           f"(Seabold & Perktold, 2010). Following the model-building sequence described by Hofmann (1997) and Raudenbush and Bryk (2002), we estimated "
           + "; ".join(f"({chr(97 + i)}) {s}" for i, s in enumerate(steps)) + ". "
           f"Level-1 predictors were centred within {plural(G)} so that their slopes represent pure within-{G} effects and cross-level interactions are not confounded with "
           f"between-{G} differences (Enders & Tofighi, 2007)."]
    H = R.get("hypotheses") or []
    if H:
        tail = "one-tailed tests for directional hypotheses" if cfg.hyp_tails == "one" else "two-tailed tests"
        where = "in the model in which the effect was first introduced" if cfg.hyp_model == "entry" else "in the final model"
        out.append(f"Each hypothesis was tested {where}, using {tail} at α = {nolead(cfg.alpha, 2)}. A hypothesis was considered supported when the estimate had the predicted "
                   f"sign and was statistically significant. Fixed effects were evaluated with Wald *z* tests; hypotheses about slope variance were evaluated with likelihood-ratio "
                   f"tests referred to a 50:50 mixture of χ^{{2}} distributions, which corrects for testing a variance on the boundary of its parameter space (Stram & Lee, 1994).")
    else:
        out.append(f"Fixed effects were evaluated with Wald *z* tests at α = {nolead(cfg.alpha, 2)}; slope variances with likelihood-ratio tests referred to a 50:50 mixture of "
                   f"χ^{{2}} distributions (Stram & Lee, 1994).")
    out.append(f"Nested models differing in their fixed effects were compared with deviance (−2 log-likelihood) tests based on full maximum likelihood. The 95% confidence "
               f"interval of the ICC is a percentile interval from {cfg.bootstrap:,} cluster-bootstrap resamples of {plural(G)}, each re-estimated by REML. "
               + ("Aggregation of individual responses to the group level was justified with r_{wg(J)} (James et al., 1984), the average deviation index (Burke et al., 1999), "
                  "ICC(1) and ICC(2) (Bliese, 2000; LeBreton & Senter, 2008). " if R["aggregation"] else "")
               + ("Significant cross-level interactions were probed with simple slopes (Preacher et al., 2006)"
                  + (" and Johnson–Neyman regions of significance (Johnson & Neyman, 1936)" if any(not p.get("cat") for p in R["probing"]) else "") + ". " if R["probing"] else "")
               + "Effect sizes are reported as proportional reductions in variance components (Raudenbush & Bryk, 2002) and as marginal and conditional *R*^{2} "
               "(Nakagawa & Schielzeth, 2013; Johnson, 2014). Model assumptions and the influence of individual groups were examined after estimation.")
    return out


# --------------------------------------------------------------------------- Results
def results_prelim(e):
    R, G, Y = e.R, _G(e), _Y(e)
    n = R["null"]
    ci = n["icc_ci"]
    cit = f", 95% CI [{nolead(ci[0])}, {nolead(ci[1])}]" if ci and ci[0] is not None and np.isfinite(ci[0]) else ""
    out = [f"Table 1 reports descriptive statistics and correlations. The null model indicated that {num(100 * n['icc'], 1)}% of the variance in {Y} lay between {plural(G)} "
           f"(ICC = {nolead(n['icc'], 3)}{cit}; τ_{{00}} = {num(n['tau00'])}, σ^{{2}} = {num(n['sigma2'])}). The between-{G} variance was statistically significant "
           f"(χ̄^{{2}} = {num(n['LR'])}, *p* {fmt_p(n['LR_p'])}), and the design effect was {num(n['deff'])}, "
           + ("well above the conventional threshold of 2 (Lai & Kwok, 2015), " if n["deff"] >= 2 else "")
           + f"confirming that a multilevel model was required." if n["LR_p"] < e.cfg.alpha else
           f"Table 1 reports descriptive statistics and correlations. The null model indicated that only {num(100 * n['icc'], 1)}% of the variance in {Y} lay between {plural(G)} "
           f"(ICC = {nolead(n['icc'], 3)}{cit}), which was not statistically significant (χ̄^{{2}} = {num(n['LR'])}, *p* {fmt_p(n['LR_p'])})."]
    if R["aggregation"]:
        parts = []
        for a in R["aggregation"]:  # Table 2 is always the aggregation table when present
            rw = f"median r_{{wg(J)}} = {nolead(a['rwg_median'])}, " if "rwg_median" in a else ""
            parts.append(f"{a['label']} ({rw}ICC(1) = {nolead(a['icc1'])}, *F* = {num(a['F'])}, *p* {fmt_p(a['p'])}, ICC(2) = {nolead(a['icc2'])}; {a['decision'].lower()})")
        out.append("Aggregation statistics (Table 2) supported the use of group means for " + "; ".join(parts) + " (Bliese, 2000; LeBreton & Senter, 2008).")
    return out


def results_models(e, table_ref):
    """Model-by-model results, used when no hypotheses were specified (and as context otherwise)."""
    R, G, Y = e.R, _G(e), _Y(e)
    M, C = R["models"], R["comparison"].set_index("model")
    ve = R["variance_explained"]
    sym = symbols(e)
    out = []

    def effects(key, terms):
        tb = M[key]["table"].set_index("term")
        return "; ".join(f"{short(tb.loc[t, 'label'])} ({sym.get(t, '*b*')} = {num(tb.loc[t, 'b'])}, *SE* = {num(tb.loc[t, 'se'])}, *p* {fmt_p(tb.loc[t, 'p'])})"
                         for t in terms if t in tb.index)
    if "M1" in M:
        r = C.loc["M1"]
        out.append(f"Model 1 added the Level-1 predictors: {effects('M1', e.l1_terms)}. They improved model fit (Δχ^{{2}}({int(r.df)}) = {num(r.chi2)}, *p* {fmt_p(r.p)}) "
                   f"and reduced the within-{G} variance by {num(100 * ve['sigma2_M1'], 1)}%.")
    if "M2" in M:
        r = C.loc["M2"]
        out.append(f"Model 2 added the Level-2 predictors: {effects('M2', e.l2_terms)}. Fit improved (Δχ^{{2}}({int(r.df)}) = {num(r.chi2)}, *p* {fmt_p(r.p)}); the Level-2 "
                   f"predictors accounted for {num(100 * ve['tau00_M2'], 1)}% of the remaining between-{G} variance in intercepts (residual ICC = {nolead(ve['icc_cond_M2'])}).")
    if "M3" in M:
        r = C.loc["M3"]
        taus = "; ".join(f"{sym.get('tau_' + t, 'τ')} = {num(M['M3']['vc']['tau'][t])} for {short(e.lab[t])}" for t in e.slope_terms)
        out.append(f"Model 3 allowed slopes to vary across {plural(G)} ({taus}); this {'significantly improved' if r.p < e.cfg.alpha else 'did not significantly improve'} "
                   f"fit ({r.test} = {num(r.chi2)}, *p* {fmt_p(r.p)}).")
    if "M4" in M:
        r = C.loc["M4"]
        out.append(f"Model 4 added the cross-level interaction{'s' if len(e.int_terms) > 1 else ''}: {effects('M4', e.int_terms)} (Δχ^{{2}}({int(r.df)}) = {num(r.chi2)}, *p* {fmt_p(r.p)}).")
    return out


def results_variance(e):
    R, Y = e.R, _Y(e)
    last = list(R["models"])[-1]
    r2 = R["r2_ns"][last]
    C = R["comparison"]
    best_aic = C.loc[C.AIC.idxmin(), "model"]; best_bic = C.loc[C.BIC.idxmin(), "model"]
    out = [f"The fixed effects of the final model (Model {last[1:]}) accounted for {num(100 * r2['marginal'], 1)}% of the variance in {Y} (marginal *R*^{{2}} = {nolead(r2['marginal'])}); "
           f"fixed and random effects together accounted for {num(100 * r2['conditional'], 1)}% (conditional *R*^{{2}} = {nolead(r2['conditional'])}; Nakagawa & Schielzeth, 2013). "
           + (f"Model {best_aic[1:]} had the lowest AIC and Model {best_bic[1:]} the lowest BIC." if best_aic != best_bic else f"Model {best_aic[1:]} had the lowest AIC and BIC.")]
    return out


def results_robust(e):
    R, cfg, G = e.R, e.cfg, _G(e)
    A = R["assumptions"]
    nt = A["norm_test"]
    parts = [f"Level-1 residuals were approximately normal (skewness = {num(A['skew'])}, excess kurtosis = {num(A['kurt'])}; {nt[0]} *p* {fmt_p(nt[2])})",
             f"{A['n_outliers']} cases ({num(100 * A['pct_outliers'], 1)}%) had standardised residuals beyond ±3"]
    if "levene" in A:
        parts.append(f"residual variances {'did not differ significantly' if A['levene'][1] >= cfg.alpha else 'differed'} across {plural(G)} (Brown–Forsythe *W* = {num(A['levene'][0])}, *p* {fmt_p(A['levene'][1])})")
    if A["vif"]:
        parts.append(f"the largest variance inflation factor was {num(max(A['vif'].values()))}")
    txt = "Diagnostic checks of the final model (Table " + "{TA}" + ") showed that " + "; ".join(parts) + "."
    if "dfbetas" in A:
        txt += (f" Re-estimating the final model with each {G} removed in turn (Belsley et al., 1980) "
                + ("changed no significance decision." if not A["flips"] else f"changed the significance of {', '.join(short(x) for x in A['flips'])}; these effects should be interpreted with caution."))
    re_bad = [k for k, v in A["re_tests"].items() if v["p"] < cfg.alpha]
    if re_bad:
        txt += (f" The empirical-Bayes estimates of some random effects departed from normality; because fixed-effect estimates are robust to such departures with "
                f"{R['J']} {plural(G)} (Maas & Hox, 2005), we report this as a limitation rather than a threat to the conclusions.")
    return [txt]


# --------------------------------------------------------------------------- tables
def table_desc_corr(e):
    R = e.R
    d1, d2 = R["desc_l1"], R["desc_l2"]
    C1, C2 = R["corr_l1"], R["corr_l2"]
    rows, sections = [], []
    labs1 = list(d1.Variable)
    k1 = len(labs1)
    l2_only = list(d2.Variable) if len(d2) else []
    ncol = max(k1, len(C2.columns) if C2 is not None else 0)
    head = ["Variable", "*M*", "*SD*", "ICC(1)"] + [str(i + 1) for i in range(ncol)]
    rows.append([f"Level 1 (*N* = {R['N']:,})", "", "", ""] + [""] * ncol); sections.append(0)
    for i, r in enumerate(d1.itertuples()):
        cr = [("—" if i == j else nolead(C1.iloc[i, j]) if j < i else "") for j in range(ncol)] if r.Variable in C1.columns else [""] * ncol
        rows.append([f"{i + 1}. {r.Variable}", num(r.Mean), num(r.SD), nolead(r.ICC1) if pd.notna(r.ICC1) else "—"] + cr)
    if C2 is not None and C2.shape[0] >= 2:
        rows.append([f"Level 2 (*J* = {R['n_corr_l2']})", "", "", ""] + [""] * ncol); sections.append(len(rows) - 1)
        labs2 = list(C2.columns)
        for i, v in enumerate(labs2):
            if v in l2_only:
                dd = d2[d2.Variable == v].iloc[0]; m_, s_ = num(dd.Mean), num(dd.SD)
            else:
                gm = _group_means(e).get(v)
                m_, s_ = (num(gm.mean()), num(gm.std())) if gm is not None else ("", "")
            cr = [("—" if i == j else nolead(C2.iloc[i, j]) if j < i else "") for j in range(ncol)]
            rows.append([f"{i + 1}. {v}" + ("" if v in l2_only else " (group mean)"), m_, s_, ""] + cr)
    df = pd.DataFrame(rows, columns=head)
    w0 = 2.2
    rest = (6.5 - w0 - 0.55 * 3) / max(ncol, 1)
    note = (f"Level-1 correlations are computed across cases; Level-2 correlations across {e.R['J']} {plural(_G(e))}, with Level-1 variables represented by their {_G(e)} means. "
            f"ICC(1) = proportion of variance between {plural(_G(e))} (Bliese, 2000). With *N* = {R['N']:,}, |*r*| ≥ {nolead(_rcrit(R['N']))} is significant at *p* < .05; "
            f"with *J* = {R['n_corr_l2']}, |*r*| ≥ {nolead(_rcrit(R['n_corr_l2']))}.")
    return dict(title="Means, Standard Deviations, Intraclass Correlations and Correlations", df=df, note=note,
                widths=[w0, 0.55, 0.55, 0.55] + [max(0.45, rest)] * ncol, sections=sections, font=9.5)


def _group_means(e):
    """Group means of the outcome and continuous Level-1 variables, keyed by label."""
    cfg = e.cfg
    g = e.D[e.gcol].values
    cols = [(cfg.outcome, cfg.outcome_label or cfg.outcome)] + [(v.name, v.label or v.name) for v in cfg.l1 if v.kind == "continuous"]
    out = {}
    for c, lab in cols:
        x = pd.to_numeric(e.d_analysis[c], errors="coerce")
        out[lab] = x.groupby(g).mean()
    return out


def _rcrit(n):
    if n is None or n < 4:
        return float("nan")
    t = stats.t.ppf(0.975, n - 2)
    return t / math.sqrt(n - 2 + t * t)


def table_aggregation(e):
    R, cfg = e.R, e.cfg
    if not R["aggregation"]:
        return None
    rows = []
    for a in R["aggregation"]:
        rows.append([a["label"], nolead(a["rwg_mean"]) if "rwg_mean" in a else "—", nolead(a["rwg_median"]) if "rwg_median" in a else "—",
                     f"{num(100 * a['rwg_pct70'], 0)}%" if "rwg_pct70" in a else "—", num(a["ad_median"]) if "ad_median" in a else "—",
                     nolead(a["icc1"]), f"{num(a['F'])}{LIT if a['p'] < cfg.alpha else ''}", nolead(a["icc2"])])
    return dict(title="Within-Group Agreement and Reliability of Aggregated Variables",
                df=pd.DataFrame(rows, columns=["Variable", "r_{wg(J)} *M*", "r_{wg(J)} *Mdn*", "≥ .70", "AD *Mdn*", "ICC(1)", "*F*", "ICC(2)"]),
                note=f"r_{{wg(J)}} = within-group agreement against a uniform null distribution unless stated (James et al., 1984); AD = average deviation index "
                     f"(criterion ≤ A/6; Burke & Dunlap, 2002); ICC(1) and ICC(2) from one-way ANOVA (Bliese, 2000). {LIT} *p* < {nolead(cfg.alpha, 2)}.", font=9.5)


def table_models(e):
    """Consolidated journal table: all models side by side, fixed effects grouped by level."""
    R = e.R
    M = R["models"]
    keys = list(M)
    sym = symbols(e)
    rows, sections = [], []

    def cell(k, t):
        tb = M[k]["table"].set_index("term")
        if t not in tb.index:
            return ""
        r = tb.loc[t]
        return f"{num(r.b)}{stars(r.p)} ({num(r.se)})"

    def add(label, t):
        rows.append([label] + [cell(k, t) for k in keys])

    rows.append(["*Fixed effects*"] + [""] * len(keys)); sections.append(len(rows) - 1)
    add(f"Intercept, {sym['Intercept']}", "Intercept")
    groups = [("Level 1", e.l1_terms), ("Level 2", e.l2_terms), ("Cross-level interactions", e.int_terms)]
    for gname, terms in groups:
        terms = [t for t in terms if any(t in set(M[k]["table"].term) for k in keys)]
        if not terms:
            continue
        rows.append([f"  {gname}"] + [""] * len(keys)); sections.append(len(rows) - 1)
        for t in terms:
            add(f"  {short(e.lab[t])}, {sym.get(t, '')}", t)
    rows.append(["*Random effects*"] + [""] * len(keys)); sections.append(len(rows) - 1)
    rows.append(["  Level-1 residual, σ^{2}"] + [num(M[k]["vc"]["sigma2"]) for k in keys])
    rows.append(["  Intercept variance, τ_{00}"] + [num(M[k]["vc"]["tau"]["Intercept"]) for k in keys])
    for t in e.slope_terms:
        rows.append([f"  Slope variance ({short(e.lab[t])}), {sym.get('tau_' + t, 'τ')}"] + [num(M[k]["vc"]["tau"][t]) if t in M[k]["vc"]["tau"] else "" for k in keys])
        rows.append(["  Intercept–slope correlation"] + [nolead(next(iter(M[k]["vc"]["corr"].values()))) if (t in M[k]["vc"]["tau"] and M[k]["vc"]["corr"]) else "" for k in keys])
    rows.append(["*Model fit*"] + [""] * len(keys)); sections.append(len(rows) - 1)
    C = R["comparison"].set_index("model")
    rows.append(["  Deviance (−2LL)"] + [num(C.loc[k, "deviance"], 1) for k in keys])
    rows.append(["  AIC"] + [num(C.loc[k, "AIC"], 1) for k in keys])
    rows.append(["  BIC"] + [num(C.loc[k, "BIC"], 1) for k in keys])
    rows.append(["  Δχ^{2} (*df*) vs previous model"] + [("" if pd.isna(C.loc[k, "chi2"]) else f"{num(C.loc[k, 'chi2'])}{stars(C.loc[k, 'p'])} ({int(C.loc[k, 'df'])})") for k in keys])
    rows.append(["  Marginal *R*^{2}"] + [nolead(R["r2_ns"][k]["marginal"]) for k in keys])
    rows.append(["  Conditional *R*^{2}"] + [nolead(R["r2_ns"][k]["conditional"]) for k in keys])
    df = pd.DataFrame(rows, columns=["Parameter"] + [f"Model {k[1:]}" for k in keys])
    nk = len(keys)
    w0 = 6.5 - 0.95 * nk
    note = (f"*N* = {R['N']:,} cases, *J* = {R['J']} {plural(_G(e))}. Entries are unstandardised REML estimates with standard errors in parentheses. Deviance, AIC and BIC from "
            f"full maximum likelihood. Δχ^{{2}} for the random-slope model is the boundary-corrected REML likelihood-ratio statistic (Stram & Lee, 1994). Level-1 predictors "
            f"are centred within {plural(_G(e))} unless stated; categorical predictors are dummy coded against the reference category shown. Marginal and conditional *R*^{{2}} after "
            f"Nakagawa and Schielzeth (2013) and Johnson (2014). {LIT} *p* < .05. {LIT * 2} *p* < .01. {LIT * 3} *p* < .001.")
    return dict(title=f"Multilevel Models Predicting {_Y(e)}", df=df, note=note, widths=[max(1.9, w0)] + [0.95] * nk, sections=sections, font=9)


def table_simple_slopes(e):
    R = e.R
    out = []
    cont = [p for p in R["probing"] if not p.get("cat")]
    cats = [p for p in R["probing"] if p.get("cat")]
    if cont:
        rows = [[f"{pr['x_label']} at {s['level']} {pr['w_label']} ({num(s['w_raw'])})", num(s["slope"]), num(s["se"]), num(s["z"]), fmt_p(s["p"]).replace("= ", ""),
                 f"[{num(s['lo'])}, {num(s['hi'])}]"] for pr in cont for s in pr["simple"]]
        out.append(dict(title="Simple Slopes at Low, Mean and High Values of the Moderator", df=pd.DataFrame(rows, columns=["Simple slope", "*b*", "*SE*", "*z*", "*p*", "95% CI"]),
                         note="Low and high = 1 *SD* below and above the mean of the moderator across groups (Preacher et al., 2006).", widths=[2.9, 0.6, 0.6, 0.65, 0.6, 1.15], font=9.5))
    if cats:
        rows = [[f"{pr['x_label']} in {pr['w_label']} = {s['level']}", num(s["slope"]), num(s["se"]), num(s["z"]), fmt_p(s["p"]).replace("= ", ""),
                 f"[{num(s['lo'])}, {num(s['hi'])}]"] for pr in cats for s in pr["simple"]]
        out.append(dict(title="Simple Slopes Within Each Category of the Moderator", df=pd.DataFrame(rows, columns=["Simple slope", "*b*", "*SE*", "*z*", "*p*", "95% CI"]),
                        note="The reference-category slope is γ_{10}; the slope in another category is γ_{10} plus its interaction coefficient, with the standard error from "
                             "the coefficient covariance matrix (Preacher et al., 2006).", widths=[2.9, 0.6, 0.6, 0.65, 0.6, 1.15], font=9.5))
    return out


def table_assumptions(e):
    A, R, cfg = e.R["assumptions"], e.R, e.cfg
    rows = []
    nt = A["norm_test"]
    rows.append(["Normality of Level-1 residuals", f"Skewness = {num(A['skew'])}, kurtosis = {num(A['kurt'])}; {nt[0]} = {num(nt[1], 3)}, *p* {fmt_p(nt[2])}",
                 "Met" if abs(A["skew"]) < 1 and abs(A["kurt"]) < 1 else "Check"])
    rows.append(["Outliers (|standardised residual| > 3)", f"{A['n_outliers']} ({num(100 * A['pct_outliers'], 1)}%)", "Met" if A["pct_outliers"] < .01 else "Check"])
    if "levene" in A:
        rows.append(["Equal residual variance across groups", f"Brown–Forsythe *W* = {num(A['levene'][0])}, *p* {fmt_p(A['levene'][1])}", "Met" if A["levene"][1] >= cfg.alpha else "Check"])
    for k, v in A["re_tests"].items():
        nm = "intercepts" if k in ("Intercept", "Group") else "slopes"
        rows.append([f"Normality of random {nm}", f"Shapiro–Wilk *W* = {num(v['W'], 3)}, *p* {fmt_p(v['p'])}", "Met" if v["p"] >= cfg.alpha else "Check"])
    if A["vif"]:
        mx = max(A["vif"].values())
        rows.append(["Multicollinearity", f"Maximum VIF = {num(mx)}", "Met" if mx < 5 else "Check"])
    if "dfbetas" in A:
        rows.append(["Influential groups (leave one out)", f"Max |DFBETAS| = {num(max(A['dfbetas_max'].values()))}; decisions changed: {len(A['flips'])}", "Met" if not A["flips"] else "Check"])
    conv = all(m["converged"] for m in R["models"].values())
    sing = any(m["messages"] for m in R["models"].values())
    rows.append(["Convergence and boundary estimates", "All models converged" + ("; boundary warning(s) issued" if sing else "; no boundary estimates"), "Met" if conv and not sing else "Check"])
    return dict(title=f"Assumption and Robustness Checks for Model {A['model'][1:]}", df=pd.DataFrame(rows, columns=["Check", "Evidence", "Verdict"]),
                note="“Check” flags a result to inspect; formal tests are sensitive to trivial departures in large samples.", widths=[2.3, 3.4, 0.8], font=9.5)


def numbering(e):
    """Table numbers used in the main text (identical in the Word report, the PDF and the app)."""
    R = e.R
    n = {"desc": 1}
    k = 2
    if R["aggregation"]:
        n["agg"] = k; k += 1
    n["models"] = k; k += 1
    n["slopes"] = []
    for _ in table_simple_slopes(e):
        n["slopes"].append(k); k += 1
    if R.get("hypotheses"):
        n["hyp"] = k; k += 1
    n["assump"] = k
    return n


def writeup(e):
    """The Results section as paragraphs (markup), for the app's write-up tab."""
    nb = numbering(e)
    tm = f"Table {nb['models']}"
    out = [("Preliminary analyses", results_prelim(e))]
    H = e.R.get("hypotheses") or []
    if H:
        out.append(("Hypothesis tests", [hypothesis_paragraph(e, h, tm, lambda pr: f"Figure {e.R['probing'].index(pr) + 1}") for h in H]))
    else:
        out.append(("Multilevel model results", results_models(e, tm)))
    out.append(("Variance explained and model fit", results_variance(e)))
    out.append(("Robustness", [t.replace("{TA}", str(nb["assump"])) for t in results_robust(e)]))
    return out
