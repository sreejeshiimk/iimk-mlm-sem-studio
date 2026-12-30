"""Deterministic (non-AI) interpretation text and reproducible R scripts for CFA, multilevel SEM and GLMM results."""
from __future__ import annotations

import math


def _f(x, d=3):
    return "—" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{d}f}"


def _p(p):
    return "—" if p is None else ("< .001" if p < .001 else "= " + f"{p:.3f}".lstrip("0"))


def fit_sentences(fit: dict, estimator: str, two_level: bool = False) -> list[str]:
    robust = estimator in ("MLR", "WLSMV")
    chi = fit.get("chisq.scaled") if robust and fit.get("chisq.scaled") is not None else fit.get("chisq")
    pv = fit.get("pvalue.scaled") if robust and fit.get("pvalue.scaled") is not None else fit.get("pvalue")
    cfi = fit.get("cfi.robust") if robust and fit.get("cfi.robust") is not None else fit.get("cfi")
    tli = fit.get("tli.robust") if robust and fit.get("tli.robust") is not None else fit.get("tli")
    rmsea = fit.get("rmsea.robust") if robust and fit.get("rmsea.robust") is not None else fit.get("rmsea")
    lab = "robust (scaled) " if robust else ""
    s = [f"Model fit ({lab}{estimator}): χ²({_f(fit.get('df'), 0)}) = {_f(chi, 2)}, p {_p(pv)}; CFI = {_f(cfi)}, TLI = {_f(tli)}, RMSEA = {_f(rmsea)}"
         + (f", SRMR within = {_f(fit.get('srmr_within'))}, SRMR between = {_f(fit.get('srmr_between'))}." if two_level else f", SRMR = {_f(fit.get('srmr'))}.")]
    notes = []
    if cfi is not None:
        notes.append("CFI/TLI near or above .95" if cfi >= .95 and (tli or 0) >= .95 else "CFI/TLI below the commonly used .95 guideline" if cfi < .90 else "CFI/TLI between .90 and .95")
    if rmsea is not None:
        notes.append("RMSEA at or below .06" if rmsea <= .06 else "RMSEA above .08" if rmsea > .08 else "RMSEA between .06 and .08")
    if notes:
        s.append("Against the usual heuristics (Hu & Bentler, 1999): " + "; ".join(notes) + ". These cut-offs are rough guides that depend on model size, "
                 "estimator and data; judge fit together with residuals and theory, not by a single number.")
    if two_level and fit.get("srmr_between") is not None and fit["srmr_between"] > .08:
        s.append("SRMR between is above .08: the between-level part of the model reproduces the cluster-level covariances less well. "
                 "Between-level fit rests on the number of clusters, not individuals.")
    return s


def cfa_text(r: dict) -> list[str]:
    out = []
    if not r.get("admissible", True):
        out.append("⚠️ The solution is not admissible (e.g. a negative variance or a correlation above 1). Do not interpret it before resolving the cause.")
    out += fit_sentences(r["fit"], r["estimator"])
    loads = [p for p in r["params"] if p["op"] == "=~"]
    if loads:
        lo = min(loads, key=lambda p: p["std.all"] if p["std.all"] is not None else 9)
        out.append(f"Standardised loadings range from {_f(min(p['std.all'] for p in loads), 2)} to {_f(max(p['std.all'] for p in loads), 2)}; "
                   f"the weakest indicator is {lo['rhs']} on {lo['lhs']}.")
    if r.get("omega"):
        out.append("Composite reliability (ω): " + "; ".join(f"{k} {_f(v, 2)}" for k, v in r["omega"].items()) + ". Values of about .70 or higher are usually considered adequate.")
    if r.get("ave"):
        out.append("Average variance extracted (AVE): " + "; ".join(f"{k} {_f(v, 2)}" for k, v in r["ave"].items()) + ". AVE below .50 means a factor explains less than half of its indicators' variance.")
    if r.get("htmt"):
        names, M = r["htmt"]["names"], r["htmt"]["matrix"]
        hi = [(names[i], names[j], M[i][j]) for i in range(len(names)) for j in range(i) if M[i][j] is not None and M[i][j] > .85]
        out.append("Discriminant validity (HTMT): " + ("all ratios are below .85." if not hi else
                   "; ".join(f"{a}–{b} = {_f(v, 2)}" for a, b, v in hi) + " exceed .85, so these constructs may not be empirically distinct."))
    return out


def msem_text(r: dict, labels: dict | None = None) -> list[str]:
    out = []
    if not r.get("admissible", True):
        out.append("⚠️ The solution is not admissible (e.g. a negative variance). Common remedies in two-level models: equal loadings across levels, "
                   "or fixing a between-level residual variance at zero when it is estimated slightly below zero — with a stated reason.")
    out += fit_sentences(r["fit"], r["estimator"], two_level=True)
    out.append(f"The model used {r['nobs']} individuals in {r['nclusters']} clusters.")
    for p in r["params"]:
        if p["op"] == "~":
            lvl = "within clusters" if p["level"] == 1 else "between clusters"
            sig = "statistically significant" if p["pvalue"] is not None and p["pvalue"] < .05 else "not statistically significant"
            out.append(f"{lvl.capitalize()}: {p['rhs']} → {p['lhs']}: b = {_f(p['est'])} (SE = {_f(p['se'])}, p {_p(p['pvalue'])}; standardised {_f(p['std.all'], 2)}), {sig}.")
    for d in defined_table(r, labels):
        ci = d.get("MC 95% CI") or d["Delta 95% CI"]
        how = "Monte Carlo" if d.get("MC 95% CI") else "delta-method"
        excl = d.get("_excl_zero")
        verdict = "" if excl is None else (" The interval excludes zero." if excl else " The interval includes zero.")
        out.append(f"{d['Effect']} ({d['Parameter']}): {d['Estimate']}, {how} 95% CI {ci}.{verdict}")
    if r.get("icc"):
        out.append("Intraclass correlations of the observed variables: " + ", ".join(f"{k} {_f(v, 2)}" for k, v in r["icc"].items() if v is not None) + ".")
    out.append("Effects are associations in observational data; they do not by themselves establish causality.")
    return out


def _kind(name: str) -> str:
    for pre, lab in (("contextual", "Contextual effect (between − within)"), ("total_indirect", "Total indirect effect"),
                     ("contrast", "Contrast of indirect effects"), ("index_modmed", "Index of moderated mediation"),
                     ("cond_indirect", "Conditional indirect effect"), ("indirect", "Indirect effect")):
        if name.startswith(pre):
            return lab
    return "Defined parameter"


def defined_table(r: dict, labels: dict | None = None) -> list[dict]:
    """One row per defined (:=) parameter: description, estimate, delta-method SE/CI and the Monte Carlo CI when present."""
    labels = labels or r.get("defined_labels") or {}
    mc = {m["name"]: m for m in (r.get("mc_ci") or {}).get("rows", [])}
    rows = []
    for p in r["params"]:
        if p["op"] != ":=":
            continue
        m = mc.get(p["lhs"])
        lo, hi = (m["ci.lower"], m["ci.upper"]) if m else (p.get("ci.lower"), p.get("ci.upper"))
        row = {"Parameter": p["lhs"], "Effect": labels.get(p["lhs"], _kind(p["lhs"])), "Definition": p["rhs"],
               "Estimate": _f(p["est"]), "SE": _f(p["se"]), "p": _p(p["pvalue"]).replace("= ", ""),
               "Delta 95% CI": f"[{_f(p.get('ci.lower'))}, {_f(p.get('ci.upper'))}]"}
        if m:
            row["MC 95% CI"] = f"[{_f(m['ci.lower'])}, {_f(m['ci.upper'])}]"
        row["_excl_zero"] = None if lo is None or hi is None else bool(lo > 0 or hi < 0)
        row.update(_est=p["est"], _se=p["se"], _p=p["pvalue"], _lo=lo, _hi=hi, _dlo=p.get("ci.lower"), _dhi=p.get("ci.upper"))
        rows.append(row)
    return rows


def glmm_text(r: dict, labels: dict | None = None) -> list[str]:
    labels = labels or {}
    eff = "odds ratio" if r["family"] == "binomial" else "rate ratio"
    out = [f"Generalized linear mixed model ({r['family']}, {r['link']} link; {r['estimation']}); N = {r['nobs']}, clusters = {list(r['ngroups'].values())[0]}."]
    for t in r["table"]:
        if t["term"] == "Intercept":
            continue
        out.append(f"{labels.get(t['term'], t['term'])}: b = {_f(t['b'])} on the {r['link']} scale (SE = {_f(t['se'])}, p {_p(t['p'])}); "
                   f"{eff} = {_f(t['exp_b'], 2)} [{_f(t['exp_lo'], 2)}, {_f(t['exp_hi'], 2)}]. These are cluster-specific (conditional) effects: "
                   f"they compare individuals within the same cluster, holding the random effect fixed.")
    if r.get("icc_latent") is not None:
        out.append(f"Latent-scale ICC = {_f(r['icc_latent'])}. {r.get('icc_note', '')}")
    elif r.get("icc_note"):
        out.append(r["icc_note"])
    if r.get("singular"):
        out.append("⚠️ Singular fit: a random-effect variance is estimated at or near zero; simplify the random part.")
    return out


# ------------------------------------------------------------------------------------------ R scripts
def r_script_lavaan(model: str, data_file: str, args: dict, two_level: bool) -> str:
    def rv(v):
        return "TRUE" if v is True else "FALSE" if v is False else f'"{v}"' if isinstance(v, str) else str(v)
    a = ", ".join(f"{k} = {rv(v)}" for k, v in args.items())
    fn = "sem" if two_level else "cfa"
    mc_block = ("# Monte Carlo 95% confidence intervals for the defined effects (indirect, conditional indirect, moderated mediation)\n"
                "library(semTools); set.seed(20261230)\nmonteCarloCI(fit, nRep = 20000, level = 0.95)")
    return f"""# Reproducible script generated by the IIMK MLM & SEM Studio
# Requires R with lavaan{" and semTools" if not two_level else ""}. Data: {data_file} (export of the dataset version used)
library(lavaan)
d <- read.csv("{data_file}")
model <- '
{model}
'
fit <- {fn}(model, data = d, {a})
summary(fit, fit.measures = TRUE, standardized = TRUE, rsquare = TRUE)
{mc_block if two_level and ":=" in model else "" if two_level else "library(semTools); compRelSEM(fit); AVE(fit); htmt(model, data = d)"}
"""


def r_script_lmer(outcome: str, terms: list[str], re_terms: list[str], group: str, data_file: str, ddf: str) -> str:
    re = f"(1 + {' + '.join(re_terms)} | {group})" if re_terms else f"(1 | {group})"
    return f"""# Reproducible script generated by the IIMK MLM & SEM Studio
library(lme4); library(lmerTest)
d <- read.csv("{data_file}")   # the engine's prepared (centred) design data
fit <- lmer({outcome} ~ {' + '.join(terms) or '1'} + {re}, data = d, REML = TRUE)
summary(fit, ddf = "{ddf}")
"""


def r_script_glmm(outcome: str, terms: list[str], re_terms: list[str], group: str, family: str, nagq: int, data_file: str) -> str:
    re = f"(1 + {' + '.join(re_terms)} | {group})" if re_terms else f"(1 | {group})"
    fam = "binomial" if family == "binomial" else "poisson"
    return f"""# Reproducible script generated by the IIMK MLM & SEM Studio
library(lme4)
d <- read.csv("{data_file}")
fit <- glmer({outcome} ~ {' + '.join(terms) or '1'} + {re}, data = d, family = {fam}, nAGQ = {nagq},
             control = glmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 2e5)))
summary(fit); exp(fixef(fit))
"""
