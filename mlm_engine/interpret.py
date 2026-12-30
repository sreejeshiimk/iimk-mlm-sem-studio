"""Plain-language interpretations and equations for every stage of the analysis."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .core import fmt_p, nolead, num, plural


def tex_name(s: str) -> str:
    s = str(s)
    for a, b in [("\\", r"\backslash "), ("_", r"\_"), ("&", r"\&"), ("%", r"\%"), ("#", r"\#"), ("$", r"\$"), ("{", r"\{"), ("}", r"\}"), ("^", r"\^{}"), ("~", r"\~{}")]:
        s = s.replace(a, b)
    return r"\text{" + s + "}"


def stat_str(row, alpha) -> str:
    return (f"b = {num(row.b)}, SE = {num(row.se)}, z = {num(row.z)}, p {fmt_p(row.p)}, "
            f"{int(round((1 - alpha) * 100))}% CI [{num(row.lo)}, {num(row.hi)}]")


def sig_phrase(p, alpha) -> str:
    a = nolead(alpha, 2)
    return (f"This effect is statistically significant (α = {a})." if p < alpha else
            f"This effect is not statistically significant (α = {a}); the data are consistent with no effect.")


def direction(b, up="higher", down="lower"):
    return up if b >= 0 else down


class Ctx:
    def __init__(self, eng):
        self.e = eng
        self.R = eng.R
        self.cfg = eng.cfg
        self.Y = eng.cfg.outcome_label or eng.cfg.outcome
        self.G = (eng.cfg.group_label or "group").lower()


def short(lbl: str) -> str:
    for suf in [" (centred within group)", " (grand-mean centred)"]:
        lbl = lbl.replace(suf, "")
    return lbl


def coef_text(c: Ctx, row, model_key) -> str:
    e, Y, alpha = c.e, c.Y, c.cfg.alpha
    t, b = row.term, row.b
    k = e.kind.get(t, "")
    lab = short(e.lab.get(t, t))
    s = stat_str(row, alpha)
    if t == "Intercept":
        in_model = set(c.R["models"][model_key]["table"].term)
        cwc = [short(e.lab[x]) for x in e.l1_terms if x in in_model and e.cent.get(x) == "cwc"]
        gmc = [short(e.lab[x]) for x in e.l1_terms + e.l2_terms if x in in_model and (e.cent.get(x) == "gmc" or "(grand-mean centred)" in e.lab[x]
                                                                                   or e.kind.get(x) == "l2_groupmean")]
        uncent = [short(e.lab[x]) for x in e.l1_terms + e.l2_terms if x in in_model and (e.cent.get(x) == "none" or (e.kind.get(x) == "l2" and "(grand-mean centred)" not in e.lab[x]))]
        refs = [f"{m['label']} = {m['ref']}" for m in list(e.l1_map.values()) + list(e.l2_map.values())
                if m.get("kind") == "categorical" and any(tt in in_model for tt in m["terms"])]
        parts = []
        if cwc:
            parts.append(f"a case at its own {c.G}'s average on " + ", ".join(cwc))
        if gmc:
            parts.append("at the overall mean of " + ", ".join(gmc))
        if refs:
            parts.append("in the reference categories (" + "; ".join(refs) + ")")
        if uncent:
            parts.append("with " + ", ".join(uncent) + " at zero")
        if not parts:
            parts = ["a typical case"]
        txt = f"**Intercept.** The expected {Y} is {num(b)} for " + ", ".join(parts) + f", in an average {c.G} ({s})."
        return txt
    per_sd = ""
    sd = e.sd_term.get(t)
    if sd and k not in ("dummy", "l2_dummy", "cross") and np.isfinite(sd):
        per_sd = f" Per standard deviation of the predictor (SD = {num(sd)}), the expected difference is {num(b * sd)} units."
    if k == "l1_cwc":
        txt = (f"**{lab} (within {plural(c.G)}).** A case that scores one unit higher on {lab} than the average of its own {c.G} is expected to have a {Y} "
               f"that is {num(abs(b))} units {direction(b)}, holding the other predictors constant ({s}).{per_sd} {sig_phrase(row.p, alpha)}")
    elif k in ("l1_gmc", "l1_none"):
        txt = (f"**{lab}.** Each one-unit increase in {lab} is associated with a {Y} that is {num(abs(b))} units {direction(b)}, holding the other predictors constant ({s}).{per_sd} "
               f"Because {lab} is not centred within {plural(c.G)}, this slope mixes within-{c.G} and between-{c.G} differences. {sig_phrase(row.p, alpha)}")
    elif k == "l2_groupmean":
        txt = (f"**{lab} (between {plural(c.G)}).** {plural(c.G).capitalize()} whose average is one unit higher have an expected mean {Y} that is {num(abs(b))} units "
               f"{direction(b)}, holding the other predictors constant ({s}).{per_sd} {sig_phrase(row.p, alpha)}")
    elif k == "l2":
        txt = (f"**{lab}.** {plural(c.G).capitalize()} that are one unit higher on {lab} have an expected {Y} that is {num(abs(b))} units {direction(b)} "
               f"for their members, holding the other predictors constant ({s}).{per_sd} {sig_phrase(row.p, alpha)}")
    elif k in ("dummy", "l2_dummy"):
        txt = (f"**{lab}.** Holding the other predictors constant, this category scores {num(abs(b))} units {direction(b)} on {Y} than the reference category ({s}). "
               f"{sig_phrase(row.p, alpha)}")
    elif k == "cross":
        info = next(i for i in e.int_info if i["term"] == t)
        if info.get("cat"):
            txt = (f"**Cross-level interaction: {info['x_label']} × {info['w_label']} ({info['level']} vs {info['ref']}).** The within-{c.G} slope of {info['x_label']} on {Y} "
                   f"is {num(abs(b))} units {'steeper (more positive)' if b >= 0 else 'flatter (less positive)'} in {info['level']} {plural(c.G)} than in {info['ref']} {plural(c.G)}, "
                   f"the reference category ({s}). {sig_phrase(row.p, alpha)}")
        else:
            txt = (f"**Cross-level interaction: {info['x_label']} × {info['w_label']}.** For each one-unit increase in {info['w_label']}, the within-{c.G} slope of "
                   f"{info['x_label']} on {Y} {'increases' if b >= 0 else 'decreases'} by {num(abs(b))} ({s}). {sig_phrase(row.p, alpha)}")
    else:
        txt = f"**{lab}.** b = {num(b)} ({s})."
    return txt


# --------------------------------------------------------------------------- equations
def _wrap(lhs, terms, per=3, sep=" + "):
    """Break a long TeX equation into an aligned block with `per` terms per line."""
    if len(terms) <= per + 1:
        return lhs + " " + sep.join(terms)
    chunks = [sep.join(terms[i:i + per]) for i in range(0, len(terms), per)]
    joiner = (r" \\ &\quad " + ("+ " if sep.strip() == "+" else ""))
    return r"\begin{aligned} " + lhs + " &\\; " + joiner.join(chunks) + r" \end{aligned}"


def equations(c: Ctx, key: str) -> dict:
    e, R = c.e, c.R
    m = R["models"][key]
    tab = m["table"].set_index("term")
    l1 = [t for t in e.l1_terms if t in tab.index]
    l2 = [t for t in e.l2_terms if t in tab.index]
    ints = [t for t in e.int_terms if t in tab.index]
    slopes = m["re_terms"]
    Y = tex_name(short(c.Y))
    lines = []
    # Level 1
    l1s = [r"\beta_{0j}"] + [rf"\beta_{{{k + 1}j}}\,{tex_name(short(e.lab[t]))}" for k, t in enumerate(l1)] + [r"r_{ij}"]
    lines.append(_wrap(rf"\text{{Level 1: }}\; {Y}_{{ij}} =", l1s))
    # Level 2 intercept
    w_idx = {t: q + 1 for q, t in enumerate(l2)}
    l2s = [r"\gamma_{00}"] + [rf"\gamma_{{0{w_idx[t]}}}\,{tex_name(short(e.lab[t]))}_j" for t in l2] + [r"u_{0j}"]
    lines.append(_wrap(r"\text{Level 2: }\; \beta_{0j} =", l2s))
    for k, t in enumerate(l1):
        terms = [rf"\gamma_{{{k + 1}0}}"]
        for it in e.int_info:
            if it["x"] == t and it["term"] in ints:
                q = w_idx.get(it["w"], "?")
                terms.append(rf"\gamma_{{{k + 1}{q}}}\,{tex_name(short(e.lab[it['w']]))}_j")
        rnd = rf" + u_{{{k + 1}j}}" if t in slopes else ""
        lines.append(rf"\phantom{{\text{{Level 2: }}}}\; \beta_{{{k + 1}j}} = " + " + ".join(terms) + rnd)
    # fitted combined equation
    def f2(v):  # two decimals, or two significant digits for small non-zero values
        return num(v).replace("−", "-").replace(",", "")

    def sgn(v):
        return ("+ " if v >= 0 else "- ") + f2(abs(v))
    fitted = [f2(tab.loc['Intercept', 'b'])]
    plain = [f2(tab.loc['Intercept', 'b']).replace("-", "−")]
    for t in l1 + l2 + ints:
        fitted.append(rf"{sgn(tab.loc[t, 'b'])}\,{tex_name(short(e.lab[t]))}")
        plain.append(f"{'+' if tab.loc[t, 'b'] >= 0 else '−'} {f2(abs(tab.loc[t, 'b']))}({short(e.lab[t])})")
    fit_tex = _wrap(rf"\widehat{{{Y}}}_{{ij}} =", fitted, per=2, sep=" ")
    var = rf"\hat\sigma^2 = {f2(m['vc']['sigma2'])},\; \hat\tau_{{00}} = {f2(m['vc']['tau']['Intercept'])}"
    for k, t in enumerate(l1):
        if t in slopes:
            var += rf",\; \hat\tau_{{{k + 1}{k + 1}}} = {f2(m['vc']['tau'][t])}"
    # word-processor version: _{..} marks subscripts
    doc = []
    yn = short(c.Y)
    doc.append(f"Level 1:  {yn}_{{ij}} = " + " + ".join(["β_{0j}"] + [f"β_{{{k + 1}j}}({short(e.lab[t])})" for k, t in enumerate(l1)]) + " + r_{ij}")
    doc.append("Level 2:  β_{0j} = " + " + ".join(["γ_{00}"] + [f"γ_{{0{w_idx[t]}}}({short(e.lab[t])})" for t in l2]) + " + u_{0j}")
    for k, t in enumerate(l1):
        terms = [f"γ_{{{k + 1}0}}"]
        for it in e.int_info:
            if it["x"] == t and it["term"] in ints:
                terms.append(f"γ_{{{k + 1}{w_idx.get(it['w'], '?')}}}({short(e.lab[it['w']])})")
        doc.append(f"              β_{{{k + 1}j}} = " + " + ".join(terms) + (f" + u_{{{k + 1}j}}" if t in slopes else ""))
    fitted_doc = f"Predicted {yn}_{{ij}} = " + " ".join(plain)
    return dict(lines=lines, fitted=fit_tex, variance=var, plain=f"Ŷij = " + " ".join(plain), doc=doc, fitted_doc=fitted_doc)


# --------------------------------------------------------------------------- stage texts
def build_interpretations(eng):
    c = Ctx(eng)
    R, cfg = c.R, c.cfg
    Y, G = c.Y, c.G
    a = cfg.alpha
    T = {}
    E = {k: equations(c, k) for k in R["models"]}
    R["equations"] = E

    # ---------- data
    ex = "; ".join(f"{n} with missing or invalid {col}" for col, n in R["exclusions"]) or "none"
    gs = R["group_sizes"]
    T["data"] = [
        f"The analysis sample contains **N = {R['N']:,} cases in J = {R['J']:,} {plural(G)}** (from {R['n_raw']:,} rows in the file). Exclusions, applied in order: {ex}. "
        f"The same sample is used for every model so that the models can be compared.",
        f"{G.capitalize()} sizes range from {gs['min']} to {gs['max']} (mean {num(gs['mean'])}, median {num(gs['median'], 1)}).",
    ]

    # ---------- null
    n = R["null"]
    ci = n["icc_ci"]
    ci_txt = f", 95% bootstrap CI [{nolead(ci[0])}, {nolead(ci[1])}]" if np.isfinite(ci[0]) else ""
    T["M0"] = [
        f"**Grand mean.** The average {G} has an expected {Y} of γ₀₀ = {num(n['g00'])} (SE = {num(n['se_g00'])}).",
        f"**Variance partition.** Between-{G} variance τ₀₀ = {num(n['tau00'])}; within-{G} variance σ² = {num(n['sigma2'])}. "
        f"**ICC = {nolead(n['icc'], 3)}{ci_txt}**: {num(100 * n['icc'], 1)}% of the variance in {Y} lies between {plural(G)} and {num(100 * (1 - n['icc']), 1)}% within {plural(G)}. "
        f"Equivalently, two cases from the same {G} have {Y} scores correlated at about {nolead(n['icc'])}.",
        f"**Is the {G}-level variance greater than zero?** Likelihood-ratio test against a single-level model: χ̄² = {num(n['LR'])}, p {fmt_p(n['LR_p'])} "
        f"(boundary-corrected 50:50 mixture of χ²(0) and χ²(1); Stram & Lee, 1994). One-way ANOVA: F({n['df1']}, {n['df2']}) = {num(n['F'])}, p {fmt_p(n['F_p'])}.",
        f"**Design effect = {num(n['deff'])}**: the {R['N']:,} clustered cases carry the information of about {n['neff']:,.0f} independent cases for {G}-level questions. "
        f"Reliability of {G} means of {Y}: ICC(2) = {nolead(n['icc2'])}.",
        f"**Empirical-Bayes {G} means.** Reliabilities λ_{{j}} range from {nolead(n['lambda_min'])} to {nolead(n['lambda_max'])}; small {plural(G)} are pulled most toward the grand mean. "
        f"{n['n_distinct']} of {R['J']} {plural(G)} have 95% intervals that exclude the grand mean.",
    ]
    if n["LR_p"] < a:
        T["M0_decision"] = f"Decision: {Y} varies significantly between {plural(G)}, so a multilevel model is required. Proceed to Level-1 predictors."
    else:
        T["M0_decision"] = (f"Decision: the {G}-level variance is not significantly different from zero. A multilevel model is still appropriate if Level-2 predictors "
                            f"are of interest, because ignoring nesting can still bias standard errors (Lai & Kwok, 2015), but expect small {G}-level effects.")

    # ---------- M1
    def model_texts(key, prev):
        m = R["models"][key]
        out = []
        for _, row in m["table"].iterrows():
            out.append(coef_text(c, row, key))
        return out
    M = R["models"]
    cmp_ = R["comparison"].set_index("model")
    if "M1" in M:
        t = model_texts("M1", "M0")
        ve = R["variance_explained"]
        s0, s1 = M["M0"]["vc"]["sigma2"], M["M1"]["vc"]["sigma2"]
        t0, t1 = M["M0"]["vc"]["tau"]["Intercept"], M["M1"]["vc"]["tau"]["Intercept"]
        row = cmp_.loc["M1"]
        t.append(f"**Variance explained.** σ² fell from {num(s0)} to {num(s1)}: the Level-1 predictors explain {num(100 * ve['sigma2_M1'], 1)}% of the within-{G} variance. "
                 f"τ₀₀ changed from {num(t0)} to {num(t1)}." + (" A rise in τ₀₀ is expected when predictors are centred within groups: they cannot explain between-group "
                 "differences, and the null-model τ₀₀ was estimated net of σ²/n (Snijders & Bosker, 2012)." if t1 > t0 else ""))
        t.append(f"**Model fit.** Deviance (ML) fell by {num(row.chi2)}, χ²({int(row.df)}) = {num(row.chi2)}, p {fmt_p(row.p)}. "
                 f"Snijders–Bosker R²₁ = {nolead(ve['sb_R2_M1'])}; marginal R² = {nolead(R['r2_ns']['M1']['marginal'])} (Nakagawa & Schielzeth, 2013).")
        T["M1"] = t

    # ---------- aggregation
    ag = []
    for en in R["aggregation"]:
        s = [f"**{en['label']}** (aggregated from {en['column']}): ICC(1) = {nolead(en['icc1'])}, F({en['df1']}, {en['df2']}) = {num(en['F'])}, p {fmt_p(en['p'])}; "
             f"ICC(2) = {nolead(en['icc2'])} (average group size k = {num(en['k'])})."]
        if "rwg_median" in en:
            nm = "r_wg(J)" if en["multi_item"] else "r_wg"
            s.append(f"Within-group agreement ({nm}, {en['null_label']} null distribution, σ²EU = {num(en['null_var'])}): mean = {nolead(en['rwg_mean'])}, "
                     f"median = {nolead(en['rwg_median'])}; {num(100 * en['rwg_pct70'], 1)}% of {en['rwg_n']} groups reach .70 ({en['rwg_low']} below). "
                     f"Average deviation AD: median = {num(en['ad_median'])} (criterion ≤ {num(en['ad_cut'])}; met by {num(100 * en['ad_pct'], 1)}% of groups; Burke & Dunlap, 2002).")
        else:
            s.append("No item-level information with a known number of response options was supplied, so within-group agreement (r_wg) was not computed. "
                     "Agreement is required only for consensus (shared) constructs; for compositional constructs (averages of individual attributes) ICC(1) and ICC(2) suffice (Chan, 1998).")
        crit = "; ".join(f"{k}: {'met' if ok else 'not met'}" for k, ok in en["criteria"])
        s.append(f"Criteria — {crit}. **Aggregation is {en['decision']}.**")
        ag.append(" ".join(s))
    T["aggregation"] = ag

    # ---------- M2
    if "M2" in M:
        t = [coef_text(c, row, "M2") for _, row in M["M2"]["table"].iterrows() if row.term in eng.l2_terms]
        for cx in R.get("contextual", []):
            t.append(f"**Contextual effect of {cx['variable']}.** Within-{G} slope = {num(cx['within'])}; between-{G} slope = {num(cx['between'])}; "
                     f"contextual effect (extra effect of the {G} average beyond one’s own score) = {num(cx['contextual'])}, SE = {num(cx['se'])}, z = {num(cx['z'])}, p {fmt_p(cx['p'])}.")
        ve = R["variance_explained"]
        row = cmp_.loc["M2"]
        t.append(f"**Variance explained.** τ₀₀ fell from {num(M.get('M1', M['M0'])['vc']['tau']['Intercept'])} to {num(M['M2']['vc']['tau']['Intercept'])}: the Level-2 predictors explain "
                 f"{num(100 * ve['tau00_M2'], 1)}% of the between-{G} intercept variance left after the previous model. The conditional ICC is {nolead(ve['icc_cond_M2'])}"
                 + (f" — {G}-level differences remain after the predictors." if ve['icc_cond_M2'] > .05 else "."))
        t.append(f"**Model fit.** χ²({int(row.df)}) = {num(row.chi2)}, p {fmt_p(row.p)} (ML deviance test against the previous model). Snijders–Bosker R²₁ = {nolead(ve['sb_R2_M2'])}; "
                 f"marginal R² = {nolead(R['r2_ns']['M2']['marginal'])}, conditional R² = {nolead(R['r2_ns']['M2']['conditional'])}.")
        T["M2"] = t
        T["M2_all"] = [coef_text(c, row, "M2") for _, row in M["M2"]["table"].iterrows()]

    # ---------- M3
    if "M3" in M:
        m3 = M["M3"]
        row = cmp_.loc["M3"]
        t = []
        tab = m3["table"].set_index("term")
        for st in eng.slope_terms:
            tau = m3["vc"]["tau"][st]
            g = tab.loc[st, "b"]
            sd = math.sqrt(max(tau, 0))
            t.append(f"**Random slope of {short(eng.lab[st])}.** Average slope γ = {num(g)} (SE = {num(tab.loc[st, 'se'])}); slope variance τ = {num(tau)} (SD = {num(sd)}). "
                     f"95% of {plural(G)} are expected to have slopes between {num(g - 1.96 * sd)} and {num(g + 1.96 * sd)} (plausible-value range; Raudenbush & Bryk, 2002).")
            cv = m3["vc"]["corr"].get(("Intercept", st))
            if cv is not None and np.isfinite(cv):
                t.append(f"Intercept–slope correlation = {nolead(cv)}: {plural(G)} with higher {Y} {'tend to have steeper' if cv > .1 else 'tend to have flatter' if cv < -.1 else 'do not systematically differ in their'} slopes.")
        t.append(f"**Test.** {row.test}: LR = {num(row.chi2)}, p {fmt_p(row.p)}. "
                 + ("The slope varies significantly across groups: a single average slope would hide real differences."
                    if row.p < a else "The slope variance is not significant. A theory-driven cross-level interaction may still be tested, because slope-variance tests have low power (LaHuis & Ferguson, 2009; Aguinis et al., 2013)."))
        T["M3"] = t

    # ---------- M4
    if "M4" in M:
        t = [coef_text(c, row, "M4") for _, row in M["M4"]["table"].iterrows() if row.term in eng.int_terms]
        for pr in R["probing"]:
            if pr.get("cat"):
                ss = "; ".join(f"{p['level']}: slope = {num(p['slope'])}, SE = {num(p['se'])}, p {fmt_p(p['p'])}" for p in pr["simple"])
                t.append(f"**Simple slopes of {pr['x_label']} in each category of {pr['w_label']}** (Preacher et al., 2006) — {ss}.")
                t.append(f"**Where the effect holds.** The slope of {pr['x_label']} is {pr['region']}; {pr['n_sig_groups']} of {R['J']} {plural(G)} belong to categories with a significant slope.")
            else:
                ss = "; ".join(f"{p['level']} ({pr['w_label']} = {num(p['w_raw'])}): slope = {num(p['slope'])}, SE = {num(p['se'])}, p {fmt_p(p['p'])}" for p in pr["simple"])
                t.append(f"**Simple slopes of {pr['x_label']}** (Preacher et al., 2006) — {ss}.")
                t.append(f"**Johnson–Neyman region.** The slope of {pr['x_label']} is {pr['region']}; {pr['n_sig_groups']} of {R['J']} {plural(G)} fall where it is significant.")
            if pr["slope_var"]:
                t3, t4, red = pr["slope_var"]
                t.append(f"**Slope variance explained.** τ for {pr['x_label']} fell from {num(t3)} to {num(t4)}: {pr['w_label']} explains {num(100 * red, 1)}% of the between-{G} variation in this slope.")
        row = cmp_.loc["M4"]
        t.append(f"**Model fit.** χ²({int(row.df)}) = {num(row.chi2)}, p {fmt_p(row.p)} (ML deviance test against the previous model).")
        T["M4"] = t

    # ---------- comparison
    C = R["comparison"]
    best_aic = C.loc[C.AIC.idxmin(), "model"]
    best_bic = C.loc[C.BIC.idxmin(), "model"]
    t = [f"Lowest AIC: **{best_aic}**; lowest BIC: **{best_bic}** (smaller is better; BIC penalises extra parameters more strongly)."]
    for _, r in C.iterrows():
        if pd.notna(r.get("vs")):
            t.append(f"{r.model} vs {r.vs}: {r.test} = {num(r.chi2)}, p {fmt_p(r.p)} → {'the added terms improve fit' if r.p < a else 'no significant improvement'}.")
    t.append("Deviance tests of fixed effects use maximum likelihood (ML); the random-slope test uses REML because the fixed part is unchanged; "
             "all reported estimates are REML (Snijders & Bosker, 2012).")
    T["comparison"] = t

    # ---------- assumptions
    A = R["assumptions"]
    t = []
    nt = A["norm_test"]
    t.append(f"**Level-1 residuals (Model {A['model'][1:]}).** Skewness = {num(A['skew'])}, excess kurtosis = {num(A['kurt'])}; {nt[0]} = {num(nt[1], 3)}, p {fmt_p(nt[2])}. "
             + ("Skewness and kurtosis are within ±1, so the normality assumption is reasonable; with large samples formal tests flag trivial departures."
                if abs(A['skew']) < 1 and abs(A['kurt']) < 1 else "The residual distribution departs noticeably from normality; consider transforming the outcome or using robust standard errors."))
    t.append(f"**Outliers.** {A['n_outliers']} case{'s' if A['n_outliers'] != 1 else ''} ({num(100 * A['pct_outliers'], 1)}%) have standardised residuals beyond ±3 "
             f"({'about what normal sampling produces' if A['pct_outliers'] < .01 else 'more than expected; inspect them'}).")
    if "levene" in A:
        st, p, k = A["levene"]
        t.append(f"**Equal residual variance across {plural(G)}** (Brown–Forsythe test, {k} {plural(G)} with ≥ 2 cases): W = {num(st)}, p {fmt_p(p)}. "
                 + ("No evidence of heteroscedasticity." if p >= a else "Residual variance differs across groups; interpret standard errors with caution."))
    for k_, v in A["re_tests"].items():
        nm = "intercepts" if k_ in ("Intercept", "Group") else f"slopes ({short(eng.lab.get(k_, k_.replace('slope_', '')))})"
        t.append(f"**Level-2 random {nm}.** Shapiro–Wilk W = {num(v['W'], 3)}, p {fmt_p(v['p'])}; skewness = {num(v['skew'])}. "
                 f"Empirical-Bayes estimates are shrunken, so this check is approximate.")
    if A["vif"]:
        mx = max(A["vif"].values())
        t.append(f"**Multicollinearity.** Largest VIF = {num(mx)} " + ("(below 5: no concern)." if mx < 5 else "(above 5: predictors overlap; interpret their separate effects cautiously)."))
    if "dfbetas" in A:
        ngrp = len(set(g for v in A["influential"].values() for g in v))
        worst = max(A["dfbetas_max"], key=A["dfbetas_max"].get)
        t.append(f"**Influential {plural(G)}.** Each {G} was left out in turn and the final model re-estimated (DFBETAS; Belsley et al., 1980). "
                 f"{ngrp} {plural(G)} exceed the conventional cut-off 2/√J = {num(A['dfbetas_cut'])} for at least one coefficient; the largest change is "
                 f"{num(A['dfbetas_max'][worst])} standard errors ({short(worst)}). " + (f"No significance decision changes when any single {G} is removed." if not A["flips"]
                 else f"The significance decision changes for: {', '.join(A['flips'])} when certain {plural(G)} are removed — report this sensitivity."))
    for k_, m in R["models"].items():
        for msg in m.get("messages", []):
            t.append(f"**{k_} estimation note.** {msg}")
    T["assumptions"] = t
    R["text"] = T
