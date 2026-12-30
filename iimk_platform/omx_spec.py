"""Advanced multilevel models (OpenMx): specification, checks, model equations, interpretation and a reproducible R script.

The specification mirrors iimk_platform/r/omx_lib.R. Every number shown to users comes from the R output object.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")   # no dots: OpenMx reads "a.b" as model.parameter
R_DIR = Path(__file__).resolve().parent / "r"


@dataclass
class OmxSpec:
    cluster2: str = ""
    cluster3: str = ""
    factors: list[dict] = field(default_factory=list)            # {"name", "items": [...]}
    regressions: list[dict] = field(default_factory=list)        # {"y", "x": [...]}
    random_intercepts: list[dict] = field(default_factory=list)  # {"var", "levels": ["2", "3"]}
    random_slopes: list[dict] = field(default_factory=list)      # {"y", "x", "levels": [...]}
    level2_predictors: list[dict] = field(default_factory=list)  # {"target": "ri:VAR" | "rs:Y:X", "x": [...]}
    level3_predictors: list[dict] = field(default_factory=list)
    random_cov: bool = True
    covariances: list[list[str]] = field(default_factory=list)
    null_models: bool = True
    lme4_check: bool = True

    @property
    def three(self) -> bool:
        return bool(self.cluster3)

    def payload(self) -> dict:
        d = asdict(self)
        d["factors"] = [f for f in d["factors"] if f.get("name") and f.get("items")]
        d["regressions"] = [r for r in d["regressions"] if r.get("y") and r.get("x")]
        d["random_intercepts"] = [r for r in d["random_intercepts"] if r.get("var") and r.get("levels")]
        d["random_slopes"] = [r for r in d["random_slopes"] if r.get("y") and r.get("x") and r.get("levels")]
        for k in ("level2_predictors", "level3_predictors"):
            d[k] = [p for p in d[k] if p.get("target") and p.get("x")]
        if not self.three:
            d["level3_predictors"] = []
            d["random_intercepts"] = [dict(r, levels=[lv for lv in r["levels"] if lv == "2"]) for r in d["random_intercepts"]]
            d["random_intercepts"] = [r for r in d["random_intercepts"] if r["levels"]]
            d["random_slopes"] = [dict(r, levels=[lv for lv in r["levels"] if lv == "2"]) for r in d["random_slopes"]]
            d["random_slopes"] = [r for r in d["random_slopes"] if r["levels"]]
        return d

    # ---- roles
    def factor_names(self) -> list[str]:
        return [f["name"] for f in self.payload()["factors"]]

    def items(self) -> list[str]:
        return sorted({i for f in self.payload()["factors"] for i in f["items"]})

    def l1_vars(self) -> list[str]:
        p = self.payload()
        v = set(self.items())
        for r in p["regressions"]:
            v.add(r["y"]); v.update(r["x"])
        for r in p["random_intercepts"]:
            v.add(r["var"])
        for r in p["random_slopes"]:
            v.update([r["y"], r["x"]])
        return sorted(v - set(self.factor_names()))

    def l2_vars(self) -> list[str]:
        return sorted({x for q in self.payload()["level2_predictors"] for x in q["x"]})

    def l3_vars(self) -> list[str]:
        return sorted({x for q in self.payload()["level3_predictors"] for x in q["x"]})

    def targets(self) -> list[tuple[str, str]]:
        """(key, label) of every random-effect target (random intercepts and slopes)."""
        p = self.payload()
        out = [(f"ri:{r['var']}", f"Intercept of {r['var']}") for r in p["random_intercepts"]]
        out += [(f"rs:{r['y']}:{r['x']}", f"Slope of {r['x']} on {r['y']}") for r in p["random_slopes"]]
        return out


def check(spec: OmxSpec, df: pd.DataFrame) -> list[str]:
    """Problems that must be fixed before the model can run (empty list = ready)."""
    probs: list[str] = []
    p = spec.payload()
    cols = set(df.columns)
    if not spec.cluster2 or spec.cluster2 not in cols:
        return ["Choose the Level-2 cluster identifier."]
    if spec.three:
        if spec.cluster3 not in cols:
            return ["The Level-3 identifier is not a column of the data."]
        if spec.cluster3 == spec.cluster2:
            return ["Level 2 and Level 3 need different identifiers."]
        k = df[[spec.cluster2, spec.cluster3]].dropna().drop_duplicates().groupby(spec.cluster2)[spec.cluster3].nunique()
        if (k > 1).any():
            probs.append(f"{int((k > 1).sum())} {spec.cluster2} units appear in more than one {spec.cluster3}: Level 2 must be nested in Level 3. "
                         "Create a unique Level-2 ID (for example School_ID + Class_ID) on the Data page.")
    facs = spec.factor_names()
    for f in p["factors"]:
        if not NAME.match(f["name"]):
            probs.append(f"Factor name '{f['name']}': use letters, digits and _ only, starting with a letter.")
        if f["name"] in cols:
            probs.append(f"Factor name '{f['name']}' is also a column name: rename the factor.")
        if len(f["items"]) < 3:
            probs.append(f"Factor {f['name']} needs at least three indicators in this module.")
    if len(set(facs)) != len(facs):
        probs.append("Two factors have the same name.")
    all_vars = spec.l1_vars() + spec.l2_vars() + spec.l3_vars()
    for v in all_vars:
        if v not in cols:
            probs.append(f"'{v}' is not a column of the data.")
        elif not NAME.match(v):
            probs.append(f"Variable '{v}' contains characters OpenMx cannot use (only letters, digits and _): rename it on the Data page.")
        elif not pd.api.types.is_numeric_dtype(df[v]):
            probs.append(f"'{v}' is not numeric: recode it on the Data page (e.g. a 0/1 indicator).")
    if probs:
        return probs
    if not p["random_intercepts"] and not p["random_slopes"]:
        probs.append("Add at least one random intercept or random slope: otherwise the model is not multilevel.")
    ys = {r["y"] for r in p["regressions"]}
    for r in p["random_intercepts"]:
        if r["var"] not in ys and r["var"] not in facs and r["var"] not in set(spec.items()):
            if any(r["var"] in q["x"] for q in p["regressions"]):
                probs.append(f"'{r['var']}' is only a predictor: a random intercept belongs to an outcome or a factor.")
    for r in p["random_slopes"]:
        if r["x"] in facs:
            probs.append(f"Random slope of the factor {r['x']}: random slopes of latent predictors need numerical integration (Mplus) and are not available. Use an observed predictor.")
        elif not any(q["y"] == r["y"] and r["x"] in q["x"] for q in p["regressions"]):
            probs.append(f"Add the fixed effect {r['y']} ← {r['x']} under Level-1 regressions before making its slope random.")
    for lv, key, cl in (("2", "level2_predictors", spec.cluster2), ("3", "level3_predictors", spec.cluster3)):
        valid = {t for t, _ in spec.targets()} | {f"ri:{r['y']}" for r in p["regressions"]}
        for q in p[key]:
            if q["target"] not in valid:
                probs.append(f"Level-{lv} predictor target {q['target']} is not an outcome intercept or a random slope of the model.")
            for x in q["x"]:
                if x in df.columns and cl in df.columns:
                    varies = df[[cl, x]].dropna().groupby(cl)[x].nunique().gt(1).any()
                    if varies:
                        probs.append(f"'{x}' varies within {cl} units, so it is not a Level-{lv} variable. Use its unit mean (Data page → centring) or another variable.")
    for q in p["level2_predictors"] + p["level3_predictors"]:
        t = q["target"]
        if t.startswith("rs:"):
            _, y, x = t.split(":")
            if not any(r["y"] == y and r["x"] == x for r in p["random_slopes"]) and not any(r["y"] == y and x in r["x"] for r in p["regressions"]):
                probs.append(f"The slope {y} ← {x} must be a Level-1 regression before it can be moderated.")
    return probs


def complexity(spec: OmxSpec, n: int) -> tuple[str, str]:
    """Rough guide to run time (from timings on 2 CPU cores): ('fast'|'slow'|'very slow', message)."""
    p = spec.payload()
    lat = bool(p["factors"]); slopes = bool(p["random_slopes"])
    if slopes and lat:
        return "very slow", (f"Latent factors combined with random slopes cannot use OpenMx's fast multilevel algorithm. In our tests a two-level model "
                             f"with 6,900 cases took about 12 minutes, and a three-level one had not finished after 13 minutes, on 2 CPU cores; with {n:,} cases plan "
                             "accordingly. The analysis runs in the background (time limit set by IIMK_OMX_TIMEOUT, default 60 minutes); try a subset first.")
    if slopes:
        return "slow", f"Random slopes: about 40 seconds for 7,000 cases in three levels in our tests; expect up to a few minutes for {n:,} cases."
    return "fast", "Random intercepts only: usually under a minute."


# ------------------------------------------------------------------------------------------------ equations (teaching)
def equations(spec: OmxSpec) -> list[str]:
    """LaTeX lines describing the model level by level (outcomes with random effects)."""
    p = spec.payload()
    out = []
    sub = "ijk" if spec.three else "ij"
    s2 = "jk" if spec.three else "j"
    tex = lambda v: r"\text{" + v.replace("_", r"\_") + "}"
    for r in p["regressions"]:
        y = r["y"]
        rs = [s for s in p["random_slopes"] if s["y"] == y]
        terms = [r"\pi_{0" + s2 + "}"]
        for k, x in enumerate(r["x"], 1):
            coef = r"\pi_{" + str(k) + s2 + "}" if any(s["x"] == x for s in rs) or any(q["target"] == f"rs:{y}:{x}" for q in p["level2_predictors"] + p["level3_predictors"]) else r"\beta_{" + str(k) + "}"
            terms.append(coef + r"\," + tex(x) + "_{" + sub + "}")
        out.append(r"\text{Level 1: } " + tex(y) + "_{" + sub + "} = " + " + ".join(terms) + r" + e_{" + sub + "}")
        l2 = lambda key: [x for q in p["level2_predictors"] if q["target"] == key for x in q["x"]]
        l3 = lambda key: [x for q in p["level3_predictors"] if q["target"] == key for x in q["x"]]
        ri = next((q for q in p["random_intercepts"] if q["var"] == y), None)
        eq = r"\pi_{0" + s2 + "} = " + (r"\beta_{00k}" if spec.three else r"\gamma_{00}") + "".join(r" + \gamma_{0" + str(m) + r"}\," + tex(x) + "_{" + s2 + "}" for m, x in enumerate(l2(f"ri:{y}"), 1))
        if ri and "2" in ri["levels"]:
            eq += r" + r_{0" + s2 + "}"
        out.append(r"\text{Level 2: } " + eq)
        for k, x in enumerate(r["x"], 1):
            key = f"rs:{y}:{x}"
            if any(s["x"] == x for s in rs) or l2(key) or l3(key):
                s = next((s for s in rs if s["x"] == x), {"levels": []})
                e = r"\pi_{" + str(k) + s2 + r"} = \gamma_{" + str(k) + "0}" + "".join(r" + \gamma_{" + str(k) + str(m) + r"}\," + tex(z) + "_{" + s2 + "}" for m, z in enumerate(l2(key), 1))
                if "2" in s["levels"]:
                    e += r" + r_{" + str(k) + s2 + "}"
                out.append(r"\text{Level 2: } " + e)
        if spec.three:
            e = r"\beta_{00k} = \gamma_{000}" + "".join(r" + \gamma_{00" + str(m) + r"}\," + tex(x) + "_{k}" for m, x in enumerate(l3(f"ri:{y}"), 1))
            if ri and "3" in ri["levels"]:
                e += r" + u_{00k}"
            out.append(r"\text{Level 3: } " + e)
    for f in p["factors"]:
        out.append(r"\text{Measurement: } " + ", ".join(tex(i) for i in f["items"]) + r" \leftarrow " + tex(f["name"]) +
                   (r"\text{ (with random intercepts of the factor at level" + ("s 2 and 3" if any(q["var"] == f["name"] and len(q["levels"]) == 2 for q in p["random_intercepts"]) else " 2") + ")}" if any(q["var"] == f["name"] for q in p["random_intercepts"]) else ""))
    return out


# ------------------------------------------------------------------------------------------------ results
TYPE_ORDER = ["Level-1 regression (fixed effect)", "Intercept", "Level-2 predictor of a random intercept", "Level-3 predictor of a random intercept",
              "Cross-level moderation (predictor of a random slope)", "Random-effect variance", "Random-effect covariance",
              "Residual variance, Level 1", "Factor loading", "Factor (residual) variance, Level 1", "Factor variance, Level 1",
              "Factor regressed on an observed predictor (allows their correlation)", "Residual covariance, Level 1"]


def nice_name(p: dict) -> str:
    lhs, rhs = p["lhs"], p["rhs"]
    pretty = lambda s: (re.sub(r"^ri(\d)_", r"random intercept (L\1) of ", s) if s.startswith("ri") else
                        re.sub(r"^rs(\d)_(.+)__(.+)$", r"random slope (L\1) of \3 on \2", s) if s.startswith("rs") else s)
    if p["op"] == "~":
        return f"{pretty(lhs)} ← {rhs}"
    if p["op"] == "=~":
        return f"{lhs} → {rhs}"
    if p["op"] == "~1":
        return f"{lhs} (intercept)"
    if p["op"] == "~~":
        return f"Var[{pretty(lhs)}]" if lhs == rhs else f"Cov[{pretty(lhs)}, {pretty(rhs)}]"
    return f"{lhs} {p['op']} {rhs}"


def params_frame(out: dict) -> pd.DataFrame:
    rows = []
    for p in out.get("params", []):
        rows.append({"Type": p["type"], "Level": p["level"], "Parameter": nice_name(p), "Estimate": p["est"], "SE": p["se"], "z": p["z"],
                     "p": p["pvalue"], "CI lower": p["ci.lower"], "CI upper": p["ci.upper"], "label": p["label"]})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["_o"] = df["Type"].map({t: i for i, t in enumerate(TYPE_ORDER)}).fillna(99)
    return df.sort_values(["_o", "Level"]).drop(columns="_o").reset_index(drop=True)


def _p(p):
    return "—" if p is None or (isinstance(p, float) and np.isnan(p)) else ("< .001" if p < 0.001 else f"= {p:.3f}".replace("0.", "."))


def interpret(out: dict, spec: OmxSpec) -> list[str]:
    s = []
    lv = f"{out['n1']:,} observations in {out['n2']:,} Level-2 units" + (f" and {out['n3']:,} Level-3 units" if spec.three else "")
    s.append(f"The model was estimated by maximum likelihood (OpenMx {out['OpenMx_version']}) with {lv}"
             + (f"; {out['dropped']:,} rows with missing values were excluded" if out.get("dropped") else "") + ". "
             + ("The optimiser reached a solution (status 0)." if out.get("openmx_status") == 0 else f"OpenMx status {out.get('openmx_status')}: check the warnings before interpreting."))
    for d in out.get("decomposition") or []:
        parts = [f"{d['icc2'] * 100:.1f}% between Level-2 units"]
        if spec.three:
            parts.append(f"{d['icc3'] * 100:.1f}% between Level-3 units")
        s.append(f"Variance of {d['var']} (intercept-only model): " + " and ".join(parts) + f"; {(1 - d['icc2'] - d['icc3']) * 100:.1f}% within units. "
                 f"The model explains {d['prv1'] * 100:.1f}% of the Level-1 variance" + (f", {d['prv2'] * 100:.1f}% of the Level-2 intercept variance" if d.get("prv2") is not None and not pd.isna(d.get("prv2")) else "")
                 + (f" and {d['prv3'] * 100:.1f}% of the Level-3 intercept variance" if spec.three and d.get("prv3") is not None and not pd.isna(d.get("prv3")) else "") + "."
                 + (" " + d["prv_note"] if d.get("prv_note") else ""))
    for p in out.get("params", []):
        if p["pvalue"] is None:
            continue
        sig = p["pvalue"] < 0.05
        if p["type"] == "Level-1 regression (fixed effect)":
            s.append(f"{p['rhs']} → {p['lhs']}: b = {p['est']:.3f} (SE = {p['se']:.3f}), p {_p(p['pvalue'])}"
                     + (f" — a one-unit increase in {p['rhs']} goes with {abs(p['est']):.3f} units {'higher' if p['est'] > 0 else 'lower'} {p['lhs']}." if sig else " — not statistically significant."))
        elif p["type"] == "Cross-level moderation (predictor of a random slope)":
            m = re.match(r"^rs\d_(.+)__(.+)$", p["lhs"])
            y, x = (m.group(1), m.group(2)) if m else (p["lhs"], "")
            s.append(f"Cross-level moderation: the effect of {x} on {y} changes by {p['est']:.3f} (SE = {p['se']:.3f}, p {_p(p['pvalue'])}) for each unit of {p['rhs']}"
                     + (" — significant: the slope depends on this higher-level variable." if sig else " — not significant."))
        elif "predictor of a random intercept" in p["type"]:
            m = re.match(r"^ri(\d)_(.+)$", p["lhs"])
            s.append(f"Level-{m.group(1) if m else '?'} effect of {p['rhs']} on {m.group(2) if m else p['lhs']}: {p['est']:.3f} (SE = {p['se']:.3f}, p {_p(p['pvalue'])})"
                     + (" — significant." if sig else " — not significant."))
    rv = [p for p in out.get("params", []) if p["type"] == "Random-effect variance" and p["lhs"].startswith("rs")]
    for p in rv:
        s.append(f"The slope varies across units: variance {p['est']:.4f} (SD {np.sqrt(max(p['est'], 0)):.3f}). Wald tests are not valid for variances; "
                 "compare with a model without this random slope (likelihood-ratio test) to test it.")
    if out.get("lme4", {}).get("status") == "ok":
        s.append(f"Independent check: lme4 {out['lme4']['lme4_version']} fitted the same model; the largest difference between the two programs is {out['lme4']['max_abs_diff']:.2e}.")
    return s


# ------------------------------------------------------------------------------------------------ reproducible script
def r_script(spec: OmxSpec, data_file: str = "data.csv") -> str:
    lib = (R_DIR / "omx_lib.R").read_text(encoding="utf-8")
    js = json.dumps(spec.payload(), indent=1)
    keep = sorted(set([spec.cluster2] + ([spec.cluster3] if spec.three else []) + spec.l1_vars() + spec.l2_vars() + spec.l3_vars()))
    return f"""# Reproduces an 'Advanced multilevel' analysis from the IIM Kozhikode MLM & SEM Studio (OpenMx, maximum likelihood).
# Needs: install.packages(c("OpenMx", "jsonlite")). The model builder below is the Studio's own code (omx_lib.R).
{lib}
library(jsonlite)
spec <- fromJSON('{js.replace(chr(39), chr(92) + chr(39))}', simplifyVector = FALSE)
d <- read.csv("{data_file}")
need <- c({", ".join(f'"{v}"' for v in keep)})
d <- d[complete.cases(d[, need]), need]
d[[spec$cluster2]] <- factor(d[[spec$cluster2]])
if (nzchar(spec$cluster3)) d[[spec$cluster3]] <- factor(d[[spec$cluster3]])
fit <- omx_fit(omx_build(spec, d))
summary(fit)
do.call(rbind, lapply(omx_params(fit), as.data.frame))
"""
