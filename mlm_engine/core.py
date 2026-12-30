"""
IIM Kozhikode MLM Engine — statistical core.

Two-level linear mixed models (Level-1 units nested in Level-2 groups), estimated
with statsmodels MixedLM. Every quantity reported by the app is computed here.

Model-building sequence (Hofmann, 1997; Raudenbush & Bryk, 2002; Aguinis et al., 2013):
    M0  null (random intercept, no predictors)
    M1  + Level-1 predictors (fixed slopes)
    M2  + Level-2 predictors (aggregation justified first)
    M3  + random slopes for selected Level-1 predictors
    M4  + cross-level interactions
"""
from __future__ import annotations

import math
import re
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.stats.outliers_influence import variance_inflation_factor

warnings.filterwarnings("ignore")

OPTIMIZERS = ["lbfgs", "bfgs", "cg", "powell"]   # always tried; the converged solution with the highest likelihood is kept
FALLBACK_OPTIMIZERS = [("nm", 1500)]               # Nelder–Mead only when none of the above converges (it is very slow)


# --------------------------------------------------------------------------- configuration
def plural(noun: str) -> str:
    """English plural of a group noun (branch -> branches, class -> classes, company -> companies)."""
    w = str(noun or "group")
    lw = w.lower()
    if lw.endswith(("s", "x", "z", "ch", "sh")):
        return w + "es"
    if len(lw) > 1 and lw.endswith("y") and lw[-2] not in "aeiou":
        return w[:-1] + "ies"
    return w + "s"


@dataclass
class L1Var:
    name: str                      # column in the data
    kind: str = "continuous"       # continuous | categorical
    center: str = "cwc"            # cwc | gmc | none (continuous only)
    add_group_mean: bool = False   # put the group mean at Level 2 (between effect)
    reference: str | None = None   # reference category (categorical only)
    label: str | None = None


@dataclass
class L2Var:
    name: str                      # new name of the Level-2 variable
    source: str = "group"          # group = already constant within groups; aggregate = mean of a Level-1 column
    column: str | None = None      # column holding the values (for aggregate: the Level-1 column)
    kind: str = "continuous"       # continuous | categorical
    center: str = "gmc"            # gmc | none
    reference: str | None = None
    items: list[str] = field(default_factory=list)   # item columns for rwg(J) / AD(J)
    scale_points: int | None = None                  # number of response options A
    null_variance: float | None = None               # custom sigma^2_EU; default uniform (A^2-1)/12
    agg_basis: str = "all"         # all = all available respondents; analysis = analysis sample only
    label: str | None = None


@dataclass
class ModelConfig:
    group: str
    outcome: str
    l1: list[L1Var] = field(default_factory=list)
    l2: list[L2Var] = field(default_factory=list)
    random_slopes: list[str] = field(default_factory=list)          # L1 continuous names
    cross_level: list[tuple[str, str]] = field(default_factory=list)  # (L1 name, L2 name)
    re_cov: str = "unstructured"   # unstructured | diagonal
    alpha: float = 0.05
    bootstrap: int = 1000
    seed: int = 2026
    min_group_size: int = 1
    influence: bool = True
    outcome_label: str | None = None
    group_label: str | None = None
    hypotheses: list = field(default_factory=list)   # list of dicts, see journal.evaluate_hypotheses
    hyp_tails: str = "two"         # two | one (one-tailed only for directional hypotheses)
    hyp_model: str = "entry"       # entry = model in which the effect is introduced | final = final model
    scales: dict = field(default_factory=dict)       # scale name -> {items, alpha, min, max, ...} (for the Measures section)


# --------------------------------------------------------------------------- helpers
def F_short(lbl: str) -> str:
    for suf in [" (centred within group)", " (grand-mean centred)"]:
        lbl = lbl.replace(suf, "")
    return lbl


def safe_name(s: str, taken: set[str]) -> str:
    base = re.sub(r"[^0-9a-zA-Z_]", "_", str(s)).strip("_") or "v"
    if base[0].isdigit():
        base = "v_" + base
    out, k = base, 2
    while out in taken:
        out = f"{base}_{k}"
        k += 1
    taken.add(out)
    return out


def fmt_p(p: float) -> str:
    if p is None or not np.isfinite(p):
        return "—"
    if p < .001:
        return "< .001"
    return ("= " + f"{p:.3f}".lstrip("0")) if p < 1 else "= 1.000"


def p_apa(p: float) -> str:
    return "p " + fmt_p(p)


def num(x: float, d: int = 2) -> str:
    if x is None or not np.isfinite(x):
        return "—"
    if x != 0 and abs(x) < 0.5 * 10 ** (-d):
        d = min(-math.floor(math.log10(abs(x))) + 1, 8)   # small but non-zero: two significant digits
    s = f"{x:,.{d}f}"
    return s.replace("-", "−")


def nolead(x: float, d: int = 2) -> str:
    """APA style for statistics bounded by 1 (no leading zero)."""
    if x is None or not np.isfinite(x):
        return "—"
    s = f"{x:.{d}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    s = s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s
    return s.replace("-", "−")


def mixture_p(lr: float, df_low: int, df_high: int) -> float:
    """50:50 mixture of chi-square(df_low) and chi-square(df_high) (Stram & Lee, 1994)."""
    lr = max(lr, 0.0)
    pl = 1.0 if df_low == 0 else stats.chi2.sf(lr, df_low)
    if df_low == 0:
        pl = 0.0 if lr > 0 else 1.0
    return 0.5 * pl + 0.5 * stats.chi2.sf(lr, df_high)


# --------------------------------------------------------------------------- reliability & agreement
def cronbach_alpha(df: pd.DataFrame) -> float:
    d = df.dropna()
    k = d.shape[1]
    if k < 2 or len(d) < 3:
        return float("nan")
    tv = d.sum(axis=1).var(ddof=1)
    return float(k / (k - 1) * (1 - d.var(ddof=1).sum() / tv)) if tv > 0 else float("nan")


def build_scale(df: pd.DataFrame, items: list[str], reverse: list[str], points_min: float, points_max: float,
                min_items: int, method: str = "mean") -> tuple[pd.Series, dict]:
    X = df[items].apply(pd.to_numeric, errors="coerce").copy()
    for c in reverse:
        X[c] = points_min + points_max - X[c]
    answered = X.notna().sum(axis=1)
    score = (X.mean(axis=1) if method == "mean" else X.sum(axis=1, min_count=1)).where(answered >= min_items)
    itc = {}
    for c in items:
        rest = X.drop(columns=c).mean(axis=1)
        itc[c] = float(X[c].corr(rest))
    alpha = cronbach_alpha(X)
    alpha_if = {c: cronbach_alpha(X.drop(columns=c)) for c in items} if len(items) > 2 else {}
    return score, dict(alpha=alpha, item_total=itc, alpha_if_deleted=alpha_if, n_scored=int(score.notna().sum()),
                       n_missing=int(score.isna().sum()), reversed=list(reverse))


def anova_icc(y: pd.Series, g: pd.Series) -> dict:
    d = pd.DataFrame({"y": y, "g": g}).dropna()
    grp = d.groupby("g")["y"]
    n = grp.size()
    n = n[n > 0]
    N, J = int(n.sum()), int(len(n))
    if J < 2 or N - J < 1:
        return dict(icc1=np.nan, icc2=np.nan, F=np.nan, df1=np.nan, df2=np.nan, p=np.nan, msb=np.nan, msw=np.nan, n0=np.nan, k=np.nan)
    gm = grp.mean()
    msb = float((n * (gm - d.y.mean()) ** 2).sum() / (J - 1))
    msw = float(((d.y - grp.transform("mean")) ** 2).sum() / (N - J))
    n0 = float((N - (n ** 2).sum() / N) / (J - 1))
    icc1 = (msb - msw) / (msb + (n0 - 1) * msw)
    icc2 = (msb - msw) / msb if msb > 0 else np.nan
    F = msb / msw if msw > 0 else np.nan
    return dict(icc1=float(icc1), icc2=float(icc2), F=float(F), df1=J - 1, df2=N - J,
                p=float(stats.f.sf(F, J - 1, N - J)), msb=msb, msw=msw, n0=n0, k=float(n.mean()))


def _reml_icc_from_stats(n, s, ss):
    """REML ICC of the random-intercept null model computed from group sufficient statistics.

    n, s, ss: arrays (B x J) of group sizes, sums and sums of squares. The profiled REML criterion
    for rho = tau00 / sigma2 is (N - 1) log Q(rho) + sum_j log(rho + 1/n_j) + log sum_j 1/(rho + 1/n_j),
    with Q = W + sum_j (ybar_j - mu_hat)^2 / (rho + 1/n_j). It is minimised over rho >= 0
    (grid on the ICC scale followed by golden-section refinement); ICC = rho / (1 + rho).
    """
    n = np.atleast_2d(n).astype(float); s = np.atleast_2d(s); ss = np.atleast_2d(ss)
    N = n.sum(1)
    ybar = s / n
    W = (ss - s ** 2 / n).sum(1)

    def crit(icc):  # icc: (B,) in [0, 1)
        rho = icc / (1 - icc)
        v = rho[:, None] + 1 / n
        w = 1 / v
        mu = (w * ybar).sum(1) / w.sum(1)
        Q = W + (w * (ybar - mu[:, None]) ** 2).sum(1)
        return (N - 1) * np.log(Q) + np.log(v).sum(1) + np.log(w.sum(1))

    grid = np.concatenate([[0.0], np.linspace(0.0025, 0.9975, 400)])
    vals = np.stack([crit(np.full(len(N), g)) for g in grid], axis=1)
    k = vals.argmin(1)
    lo = grid[np.maximum(k - 1, 0)]; hi = grid[np.minimum(k + 1, len(grid) - 1)]
    gr = (math.sqrt(5) - 1) / 2
    a, b = lo.copy(), hi.copy()
    c, d = b - gr * (b - a), a + gr * (b - a)
    fc, fd = crit(c), crit(d)
    for _ in range(60):
        left = fc < fd
        b = np.where(left, d, b); a = np.where(left, a, c)
        d_new = np.where(left, c, a + gr * (b - a)); c_new = np.where(left, b - gr * (b - a), d)
        c, d = c_new, d_new
        fc, fd = crit(c), crit(d)
    est = (a + b) / 2
    # boundary: keep 0 when the criterion is lowest there
    at0 = crit(np.zeros(len(N))) <= crit(est)
    return np.where(at0, 0.0, est)


def icc_bootstrap(y: pd.Series, g: pd.Series, B: int, seed: int) -> tuple[float, float]:
    """Percentile CI for the REML ICC of the null model, resampling whole groups (cluster bootstrap).
    Each resample is re-estimated by REML (closed-form profile likelihood), so the interval refers to the
    same estimator as the reported ICC."""
    d = pd.DataFrame({"y": pd.to_numeric(y, errors="coerce"), "g": g}).dropna()
    agg = d.groupby("g")["y"].agg(["size", "sum", lambda s_: float((s_ ** 2).sum())])
    agg.columns = ["n", "s", "ss"]
    n, s, ss = agg.n.values.astype(float), agg.s.values.astype(float), agg.ss.values.astype(float)
    J = len(n)
    if J < 3 or B < 50:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    out = []
    for start in range(0, B, 250):          # chunks keep memory small in the browser
        bb = min(250, B - start)
        idx = rng.integers(0, J, size=(bb, J))
        out.append(_reml_icc_from_stats(n[idx], s[idx], ss[idx]))
    icc = np.concatenate(out)
    return tuple(np.nanpercentile(icc, [2.5, 97.5]).tolist())


def rwg_by_group(df: pd.DataFrame, items: list[str], group: str, A: int, null_var: float | None) -> pd.DataFrame:
    """r_wg (one item) or r_wg(J) (several items), James et al. (1984);
    AD_M(J) average deviation, Burke, Finkelstein & Dusig (1999). Out-of-range r_wg truncated to 0."""
    eu = null_var if null_var else (A ** 2 - 1) / 12.0
    rows = []
    for gid, g in df.groupby(group):
        X = g[items].apply(pd.to_numeric, errors="coerce").dropna(how="all")
        if len(X) < 2:
            rows.append(dict(group=gid, n=len(X), rwg=np.nan, ad=np.nan))
            continue
        s2 = X.var(ddof=1).mean()
        Jn = len(items)
        r = s2 / eu
        if Jn == 1:
            rwg = 1 - r
        else:
            rwg = (Jn * (1 - r)) / (Jn * (1 - r) + r) if r < 1 else 0.0
        rwg = max(0.0, min(1.0, rwg)) if np.isfinite(rwg) else np.nan
        ad = float((X - X.mean()).abs().mean().mean())
        rows.append(dict(group=gid, n=len(X), rwg=float(rwg), ad=ad))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- model fitting
@dataclass
class Fit:
    name: str
    formula: str
    re_terms: list[str]
    reml: bool
    result: Any = None
    converged: bool = False
    optimizer: str = ""
    llf: float = np.nan
    messages: list[str] = field(default_factory=list)


def fit_mixed(formula: str, data: pd.DataFrame, group: str, re_terms: list[str], reml: bool, cov: str = "unstructured",
              start=None) -> Fit:
    """Fit with several optimisers; keep the converged solution with the highest log-likelihood."""
    if re_terms and cov == "diagonal":
        re_formula, vc = "1", {f"slope_{t}": f"0 + {t}" for t in re_terms}
    else:
        re_formula, vc = ("1 + " + " + ".join(re_terms)) if re_terms else "1", None
    st = dict(best=None, best_any=None, bm=None)
    tried = []

    def attempt(m, maxit):
        try:
            mod = smf.mixedlm(formula, data, groups=data[group], re_formula=re_formula, vc_formula=vc)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                r = mod.fit(reml=reml, method=m, maxiter=maxit, start_params=start)
        except Exception:  # noqa: BLE001
            tried.append((m, np.nan, False))
            return
        sane = (np.isfinite(r.llf) and np.all(np.isfinite(np.asarray(r.fe_params))) and np.isfinite(r.scale) and r.scale > 0
                and np.all(np.isfinite(np.asarray(r.cov_re))))
        if not sane:   # some optimisers report "converged" with an infinite likelihood and degenerate estimates
            tried.append((m, np.nan, False))
            return
        ok = bool(r.converged)
        tried.append((m, r.llf, ok))
        if st["best_any"] is None or r.llf > st["best_any"].llf + 1e-7:
            st["best_any"] = r
        if ok and (st["best"] is None or r.llf > st["best"].llf + 1e-7):
            st["best"], st["bm"] = r, m

    for m in OPTIMIZERS:
        attempt(m, 10000)
    if st["best"] is None:
        for m, maxit in FALLBACK_OPTIMIZERS:
            attempt(m, maxit)
    best, best_any, bm = st["best"], st["best_any"], st["bm"]
    f = Fit(name="", formula=formula, re_terms=list(re_terms), reml=reml)
    if best is not None:
        f.result, f.converged, f.optimizer, f.llf = best, True, bm, float(best.llf)
    elif best_any is not None:
        f.result, f.converged, f.optimizer, f.llf = best_any, False, "best available", float(best_any.llf)
        f.messages.append("No optimiser reported convergence; the estimates shown are the best available and should be treated with caution.")
    else:
        f.messages.append("The model could not be estimated.")
    return f


def variance_components(res, re_terms: list[str], cov: str) -> dict:
    out = {"tau": {}, "cov": {}, "corr": {}, "sigma2": float(res.scale)}
    names = ["Intercept"] + list(re_terms)
    if cov == "diagonal" and re_terms:
        out["tau"]["Intercept"] = float(res.cov_re.iloc[0, 0])
        vc = dict(zip(res.model.exog_vc.names, np.atleast_1d(res.vcomp)))
        for t in re_terms:
            out["tau"][t] = float(vc.get(f"slope_{t}", np.nan))
        return out
    C = res.cov_re
    C.index = names[: C.shape[0]]
    C.columns = names[: C.shape[1]]
    for a in C.index:
        out["tau"][a] = float(C.loc[a, a])
    for i, a in enumerate(C.index):
        for b in C.index[i + 1:]:
            out["cov"][(a, b)] = float(C.loc[a, b])
            d = math.sqrt(max(C.loc[a, a], 0) * max(C.loc[b, b], 0))
            out["corr"][(a, b)] = float(C.loc[a, b] / d) if d > 0 else np.nan
    return out


def singular_flags(vc: dict, y_var: float, lab: dict | None = None) -> list[str]:
    lab = lab or {}
    L = lambda k: "intercept" if k == "Intercept" else "slope of " + lab.get(k, k)  # noqa: E731
    msgs = []
    for k, v in vc["tau"].items():
        if not np.isfinite(v) or v < 1e-6 * max(y_var, 1e-12):
            msgs.append(f"The variance of the random {L(k)} is estimated at (or very near) zero: a boundary (singular) fit. Consider removing this random effect.")
    for k, r in vc["corr"].items():
        if np.isfinite(r) and abs(r) > 0.99:
            msgs.append(f"The correlation between the random {L(k[0])} and the random {L(k[1])} is ±1: a singular fit. Re-run with the diagonal covariance option.")
    return msgs


_FE_COV_CACHE: dict = {}


def fe_cov(res) -> pd.DataFrame:
    """Covariance of the fixed effects, (X' V^-1 X)^-1, evaluated at the estimated variance components.

    This is the conditional (GLS) covariance that lme4 reports. statsmodels' own ``bse_fe`` is taken from the
    joint information matrix of fixed effects and variance parameters, which inflates fixed-effect standard
    errors in random-slope models (v1.2.x defect D1; benchmarked against lme4 1.1-35).
    """
    key = id(res)
    if key in _FE_COV_CACHE and _FE_COV_CACHE[key][0] is res:
        return _FE_COV_CACHE[key][1]
    from statsmodels.regression.mixed_linear_model import _smw_solver
    mod, scale = res.model, float(res.scale)
    if mod.k_re:
        psi = np.atleast_2d(np.asarray(res.cov_re, dtype=float)) / scale
        w, v = np.linalg.eigh(psi)
        keep = np.flatnonzero(w >= 1e-12)
        psi_inv = (v[:, keep] / w[keep]) @ v[:, keep].T
    else:
        psi_inv = np.empty((0, 0))
    vcomp = np.asarray(getattr(res, "vcomp", np.empty(0)), dtype=float) / scale
    xtvx = 0.0
    for gi, _ in enumerate(mod.group_labels):
        vc_var = mod._expand_vcomp(vcomp, gi)
        if vc_var.size:
            vc_inv = np.zeros_like(vc_var)
            ok = vc_var >= 1e-12
            vc_inv[ok] = 1.0 / vc_var[ok]
        else:
            vc_inv = np.empty(0)
        solver = _smw_solver(1.0, mod._aex_r[gi], mod._aex_r2[gi], psi_inv, vc_inv)
        X = mod.exog_li[gi]
        xtvx = xtvx + X.T @ solver(X)
    cov = scale * np.linalg.pinv(np.atleast_2d(xtvx))
    out = pd.DataFrame(cov, index=mod.exog_names, columns=mod.exog_names)
    _FE_COV_CACHE[key] = (res, out)
    return out


# --------------------------------------------------------------------------- engine
class MLMEngine:
    def __init__(self, data: pd.DataFrame, cfg: ModelConfig, level2_data: pd.DataFrame | None = None,
                 level2_key: str | None = None, progress=None):
        self.raw = data.copy()
        self.cfg = cfg
        self.l2data = level2_data
        self.l2key = level2_key
        self.progress = progress or (lambda frac, msg: None)
        self.R: dict[str, Any] = {"warnings": [], "notes": []}

    # ---------------------------------------------------------- data preparation
    def prepare(self):
        cfg, R = self.cfg, self.R
        for v in cfg.l2:
            if v.source == "aggregate" and v.name == v.column:
                v.name = v.name + "_gmean"
        df = self.raw.copy()
        if self.l2data is not None and self.l2key:
            l2 = self.l2data.copy()
            dup = l2[self.l2key].duplicated().sum()
            if dup:
                R["warnings"].append(f"The Level-2 file has {dup} duplicated group IDs; the first row of each was kept.")
                l2 = l2.drop_duplicates(self.l2key)
            l2 = l2.rename(columns={self.l2key: cfg.group})
            l2[cfg.group] = l2[cfg.group].astype(str)
            df[cfg.group] = df[cfg.group].astype(str)
            overlap = [c for c in l2.columns if c in df.columns and c != cfg.group]
            l2 = l2.drop(columns=overlap)
            before = len(df)
            df = df.merge(l2, on=cfg.group, how="left", validate="many_to_one")
            unmatched = df[l2.columns.drop(cfg.group)].isna().all(axis=1).sum() if len(l2.columns) > 1 else 0
            R["merge"] = dict(rows=before, level2_rows=len(l2), unmatched_rows=int(unmatched))
        df[cfg.group] = df[cfg.group].astype(str)
        df = df[df[cfg.group].notna() & (df[cfg.group] != "nan") & (df[cfg.group] != "")]
        R["n_raw"] = len(self.raw)

        # aggregated Level-2 variables from all available respondents (before listwise deletion)
        agg_cols = {}
        for v in cfg.l2:
            if v.source == "aggregate" and v.agg_basis == "all":
                x = pd.to_numeric(df[v.column], errors="coerce")
                agg_cols[v.name] = x.groupby(df[cfg.group]).transform("mean")
        for k, s in agg_cols.items():
            df[k] = s

        # analysis sample: complete cases on all model variables (same sample for every model)
        needed = [cfg.outcome] + [v.name for v in cfg.l1]
        for v in cfg.l2:
            needed.append(v.name if v.source == "aggregate" and v.agg_basis == "all" else (v.column or v.name))
        steps, cur = [], df
        y = pd.to_numeric(cur[cfg.outcome], errors="coerce")
        excl = []
        mask = pd.Series(True, index=cur.index)
        for col in dict.fromkeys(needed):
            series = cur[col]
            is_cat = any((v.name == col and v.kind == "categorical") for v in cfg.l1) or any(
                ((v.column or v.name) == col and v.kind == "categorical") for v in cfg.l2)
            miss = series.isna() if is_cat else pd.to_numeric(series, errors="coerce").isna()
            new = miss & mask
            if new.sum():
                excl.append((col, int(new.sum())))
            mask &= ~miss
        d = cur[mask].copy()
        if cfg.min_group_size > 1:
            sizes = d.groupby(cfg.group)[cfg.outcome].transform("size")
            small = sizes < cfg.min_group_size
            if small.sum():
                excl.append((f"groups with fewer than {cfg.min_group_size} cases", int(small.sum())))
            d = d[~small].copy()
        R["exclusions"] = excl
        R["N"], R["J"] = len(d), d[cfg.group].nunique()
        sizes = d.groupby(cfg.group).size()
        R["group_sizes"] = dict(mean=float(sizes.mean()), median=float(sizes.median()), min=int(sizes.min()),
                                max=int(sizes.max()), singletons=int((sizes == 1).sum()))
        if R["J"] < 30:
            R["warnings"].append(f"Only {R['J']} groups. Level-2 effects and variance components are imprecise with fewer than about 30 groups (Maas & Hox, 2005); interpret Level-2 tests cautiously.")
        if R["group_sizes"]["singletons"]:
            R["notes"].append(f"{R['group_sizes']['singletons']} groups contain a single case. They contribute to the intercept but not to within-group estimates.")

        # build design
        taken: set[str] = {"Intercept"}
        self.lab: dict[str, str] = {}
        self.kind: dict[str, str] = {}
        D = pd.DataFrame(index=d.index)
        g = d[cfg.group].astype(str)
        self.gcol = safe_name("group_id", taken)
        D[self.gcol] = g.values
        self.ycol = safe_name(cfg.outcome, taken)
        D[self.ycol] = pd.to_numeric(d[cfg.outcome], errors="coerce").values
        self.lab[self.ycol] = cfg.outcome_label or cfg.outcome
        self.l1_terms, self.l2_terms, self.l1_map, self.l2_map = [], [], {}, {}
        self.cent: dict[str, str] = {}
        self.sd_term: dict[str, float] = {}
        self.raw_cols: dict[str, pd.Series] = {}

        for v in cfg.l1:
            lab = v.label or v.name
            if v.kind == "categorical":
                x = d[v.name].astype(str)
                levels = sorted(x.unique())
                ref = v.reference if v.reference in levels else levels[0]
                terms = []
                for lv in levels:
                    if lv == ref:
                        continue
                    t = safe_name(f"{v.name}_{lv}", taken)
                    D[t] = (x == lv).astype(float).values
                    self.lab[t] = f"{lab}: {lv} (vs {ref})"
                    self.kind[t] = "dummy"
                    terms.append(t)
                self.l1_terms += terms
                self.l1_map[v.name] = dict(terms=terms, kind="categorical", ref=ref, label=lab)
                continue
            x = pd.to_numeric(d[v.name], errors="coerce")
            gm = x.groupby(g).transform("mean")
            t = safe_name(v.name + ("_cwc" if v.center == "cwc" else "_gmc" if v.center == "gmc" else ""), taken)
            if v.center == "cwc":
                D[t] = (x - gm).values
            elif v.center == "gmc":
                D[t] = (x - x.mean()).values
            else:
                D[t] = x.values
            self.lab[t] = lab + {"cwc": " (centred within group)", "gmc": " (grand-mean centred)", "none": ""}[v.center]
            self.kind[t] = "l1_" + v.center
            self.cent[t] = v.center
            self.sd_term[t] = float(D[t].std())
            self.raw_cols[t] = x
            self.l1_terms.append(t)
            entry = dict(terms=[t], kind="continuous", center=v.center, label=lab)
            if v.add_group_mean:
                tg = safe_name(v.name + "_gm", taken)
                gvals = gm.groupby(g).first()
                D[tg] = (gm - gvals.mean()).values
                self.lab[tg] = f"Group mean of {lab}"
                self.kind[tg] = "l2_groupmean"
                self.sd_term[tg] = float(gvals.std())
                self.l2_terms.append(tg)
                entry["group_mean_term"] = tg
            self.l1_map[v.name] = entry

        for v in cfg.l2:
            lab = v.label or v.name
            if v.source == "aggregate":
                if v.agg_basis == "all":
                    x = pd.to_numeric(d[v.name], errors="coerce")
                else:
                    x = pd.to_numeric(d[v.column], errors="coerce").groupby(g).transform("mean")
            else:
                col = v.column or v.name
                if v.kind == "categorical":
                    x = d[col].astype(str)
                else:
                    x = pd.to_numeric(d[col], errors="coerce")
                nuniq = x.groupby(g).nunique()
                if (nuniq > 1).any():
                    R["warnings"].append(f"'{lab}' varies within {int((nuniq > 1).sum())} groups, so it is not a pure Level-2 variable. Its group mean was used.")
                    if v.kind != "categorical":
                        x = x.groupby(g).transform("mean")
                    else:
                        x = x.groupby(g).transform(lambda s: s.mode().iloc[0])
            if v.kind == "categorical":
                levels = sorted(x.unique())
                ref = v.reference if v.reference in levels else levels[0]
                terms = []
                for lv in levels:
                    if lv == ref:
                        continue
                    t = safe_name(f"{v.name}_{lv}", taken)
                    D[t] = (x == lv).astype(float).values
                    self.lab[t] = f"{lab}: {lv} (vs {ref})"
                    self.kind[t] = "l2_dummy"
                    terms.append(t)
                self.l2_terms += terms
                self.l2_map[v.name] = dict(terms=terms, kind="categorical", ref=ref, label=lab)
                continue
            gvals = x.groupby(g).first()
            t = safe_name(v.name + ("_c" if v.center == "gmc" else ""), taken)
            D[t] = (x - gvals.mean()).values if v.center == "gmc" else x.values
            self.lab[t] = lab + (" (grand-mean centred)" if v.center == "gmc" else "")
            self.kind[t] = "l2"
            self.sd_term[t] = float(gvals.std())
            self.l2_terms.append(t)
            self.l2_map[v.name] = dict(terms=[t], kind="continuous", label=lab, mean=float(gvals.mean()), sd=float(gvals.std()),
                                      min=float(gvals.min()), max=float(gvals.max()), center=v.center)
        self.D = D
        self.d_analysis = d
        R["y_sd"] = float(D[self.ycol].std())
        R["y_var"] = float(D[self.ycol].var())
        R["labels"] = self.lab

        # random slopes and interactions
        self.slope_terms = []
        for nm in cfg.random_slopes:
            m = self.l1_map.get(nm)
            if m and m["kind"] == "continuous":
                self.slope_terms.append(m["terms"][0])
        self.int_terms = []
        self.int_info = []
        self.int_groups = []          # one entry per requested L1 x L2 pair (a categorical moderator gives several terms)
        for a, b in cfg.cross_level:
            ma, mb = self.l1_map.get(a), self.l2_map.get(b)
            if not ma or not mb or ma["kind"] != "continuous":
                R["warnings"].append(f"Cross-level interaction {a} × {b} skipped: the Level-1 variable must be a continuous predictor and the Level-2 variable must be in the model.")
                continue
            ta = ma["terms"][0]
            grp = dict(x=ta, x_label=ma["label"], w_name=b, w_label=mb["label"], cat=mb["kind"] == "categorical", items=[])
            if mb["kind"] == "categorical":
                grp["ref"] = mb["ref"]
                for tb in mb["terms"]:
                    lv = self.lab[tb].split(": ", 1)[1].rsplit(" (vs ", 1)[0] if ": " in self.lab[tb] else tb
                    ti = safe_name(f"{ta}_x_{tb}", taken)
                    D[ti] = D[ta] * D[tb]
                    self.lab[ti] = f"{ma['label']} × {mb['label']}: {lv} (vs {mb['ref']})"
                    self.kind[ti] = "cross"
                    self.int_terms.append(ti)
                    info = dict(term=ti, x=ta, w=tb, x_label=ma["label"], w_label=mb["label"], w_info=mb, cat=True, level=lv, ref=mb["ref"])
                    self.int_info.append(info)
                    grp["items"].append(info)
            else:
                tb = mb["terms"][0]
                ti = safe_name(f"{ta}_x_{tb}", taken)
                D[ti] = D[ta] * D[tb]
                self.lab[ti] = f"{ma['label']} × {mb['label']}"
                self.kind[ti] = "cross"
                self.int_terms.append(ti)
                info = dict(term=ti, x=ta, w=tb, x_label=ma["label"], w_label=mb["label"], w_info=mb, cat=False)
                self.int_info.append(info)
                grp["items"].append(info)
            self.int_groups.append(grp)
            if ta not in self.slope_terms:
                R["notes"].append(f"{ma['label']} has no random slope. The cross-level interaction is still estimated, as recommended when theory specifies it (Aguinis et al., 2013), but there is no slope variance to explain.")
        # every predictor must carry unique information (no duplicates, constants or perfect linear combinations)
        self._check_identifiable(D)
        self.D = D
        self.progress(0.08, "Data prepared")

    def _check_identifiable(self, D):
        terms = self.l1_terms + self.l2_terms + self.int_terms
        if not terms:
            return
        X = np.column_stack([np.ones(len(D))] + [D[t].to_numpy(float) for t in terms])
        bad, kept = [], [np.ones(len(D))]
        for j, t in enumerate(terms):
            col = X[:, j + 1]
            if not np.isfinite(col).all():
                continue
            if np.nanstd(col) < 1e-12:
                bad.append((t, "has no variation in the analysis sample"))
                continue
            M_ = np.column_stack(kept + [col])
            if np.linalg.matrix_rank(M_, tol=1e-8 * max(1.0, np.abs(M_).max())) < M_.shape[1]:
                bad.append((t, "is a perfect linear combination of the predictors listed before it (for example, the same variable entered twice in different codings, or a dummy for every category)"))
                continue
            kept.append(col)
        if bad:
            msg = "; ".join(f"'{F_short(self.lab.get(t, t))}' {why}" for t, why in bad)
            raise ValueError(f"The model cannot be estimated because some predictors carry no unique information: {msg}. Remove the redundant predictor(s) on the model page.")

    # ---------------------------------------------------------- descriptives
    def descriptives(self):
        cfg, R, d, D = self.cfg, self.R, self.d_analysis, self.D
        g = D[self.gcol]
        l1cols = [(cfg.outcome, cfg.outcome_label or cfg.outcome)] + [(v.name, v.label or v.name) for v in cfg.l1 if v.kind == "continuous"]
        rows, cols = [], {}
        for c, lab in l1cols:
            x = pd.to_numeric(d[c], errors="coerce")
            ic = anova_icc(x, g)
            rows.append(dict(Variable=lab, Level=1, N=int(x.notna().sum()), Mean=x.mean(), SD=x.std(), Min=x.min(), Max=x.max(), ICC1=ic["icc1"]))
            cols[lab] = x.values
        l2rows, l2cols = [], {}
        for v in cfg.l2:
            if v.kind == "categorical":
                continue
            t = self.l2_map[v.name]["terms"][0]
            gvals = (D[t] + (self.l2_map[v.name]["mean"] if v.center == "gmc" else 0)).groupby(g).first()
            l2rows.append(dict(Variable=v.label or v.name, Level=2, N=len(gvals), Mean=gvals.mean(), SD=gvals.std(), Min=gvals.min(), Max=gvals.max(), ICC1=np.nan))
            l2cols[v.label or v.name] = gvals
        R["desc_l1"] = pd.DataFrame(rows)
        R["desc_l2"] = pd.DataFrame(l2rows)
        R["corr_l1"] = pd.DataFrame(cols).corr()
        gm = pd.DataFrame({k: pd.Series(v, index=d.index).groupby(g.values).mean() for k, v in cols.items()})
        for k, v in l2cols.items():
            gm[k] = v
        R["corr_l2"] = gm.corr()
        R["n_corr_l1"], R["n_corr_l2"] = len(d), len(gm)
        # categorical frequencies
        cats = {}
        for v in cfg.l1:
            if v.kind == "categorical":
                cats[v.label or v.name] = d[v.name].astype(str).value_counts().to_dict()
        for v in cfg.l2:
            if v.kind == "categorical" and v.name in self.l2_map:
                col = v.column or v.name
                per_group = d.groupby(g.values)[col].first().astype(str)
                cats[f"{v.label or v.name} (number of {plural(cfg.group_label.lower() if cfg.group_label else 'group')})"] = per_group.value_counts().to_dict()
                cats[f"{v.label or v.name} (number of cases)"] = d[col].astype(str).value_counts().to_dict()
        R["categorical"] = cats

    # ---------------------------------------------------------- models
    def _formula(self, terms):
        return f"{self.ycol} ~ " + (" + ".join(terms) if terms else "1")

    def _pack(self, f: Fit, label: str, re_terms):
        cfg = self.cfg
        res = f.result
        if res is None:
            return dict(label=label, ok=False, messages=f.messages)
        fe = res.fe_params
        V = fe_cov(res)
        se = pd.Series(np.sqrt(np.diag(V.values)), index=V.index).reindex(fe.index)
        z = fe / se
        p = 2 * stats.norm.sf(np.abs(z))
        zc = stats.norm.ppf(1 - cfg.alpha / 2)
        tab = pd.DataFrame({"term": fe.index, "b": fe.values, "se": se.values, "z": z.values, "p": p,
                            "lo": (fe - zc * se).values, "hi": (fe + zc * se).values})
        tab["label"] = [("Intercept" if t == "Intercept" else self.lab.get(t, t)) for t in tab.term]
        vc = variance_components(res, re_terms, cfg.re_cov)
        msgs = list(f.messages) + singular_flags(vc, self.R["y_var"], self.lab)
        return dict(label=label, ok=True, table=tab, vc=vc, llf=float(res.llf), converged=f.converged, optimizer=f.optimizer,
                    messages=msgs, re_terms=list(re_terms), formula=f.formula, n_fixed=len(fe), result=res, fe_cov=V)

    def fit_all(self):
        cfg, R, D = self.cfg, self.R, self.D
        specs = [("M0", "Null model", [])]
        if self.l1_terms:
            specs.append(("M1", "Level-1 predictors", self.l1_terms))
        if self.l2_terms:
            specs.append(("M2", "Level-2 predictors", self.l1_terms + self.l2_terms))
        if self.slope_terms:
            specs.append(("M3", "Random slope(s)", self.l1_terms + self.l2_terms))
        if self.int_terms:
            specs.append(("M4", "Cross-level interaction(s)", self.l1_terms + self.l2_terms + self.int_terms))
        R["models"], R["ml"] = {}, {}
        prog = 0.12
        for key, label, terms in specs:
            re_terms = self.slope_terms if key in ("M3", "M4") else []
            form = self._formula(terms)
            fr = fit_mixed(form, D, self.gcol, re_terms, reml=True, cov=cfg.re_cov)
            fm = fit_mixed(form, D, self.gcol, re_terms, reml=False, cov=cfg.re_cov)
            R["models"][key] = self._pack(fr, label, re_terms)
            R["ml"][key] = dict(llf=fm.llf, k=(len(terms) + 1) + self._n_re_params(re_terms) + 1, converged=fm.converged)
            prog += 0.11
            self.progress(min(prog, 0.7), f"{key} estimated")
        if not self.l2_terms:
            R["notes"].append("No Level-2 predictors were specified, so Model 2 is not estimated; later models build on Model 1.")

    def _n_re_params(self, re_terms):
        q = 1 + len(re_terms)
        return q * (q + 1) // 2 if self.cfg.re_cov == "unstructured" else q

    # ---------------------------------------------------------- null-model statistics
    def null_stats(self):
        cfg, R, D = self.cfg, self.R, self.D
        m0 = R["models"]["M0"]
        tau, s2 = m0["vc"]["tau"]["Intercept"], m0["vc"]["sigma2"]
        icc = tau / (tau + s2)
        nbar = R["group_sizes"]["mean"]
        deff = 1 + (nbar - 1) * icc
        ols = smf.ols(f"{self.ycol} ~ 1", D).fit()
        lr = 2 * (R["ml"]["M0"]["llf"] - ols.llf)
        p = mixture_p(lr, 0, 1)
        an = anova_icc(D[self.ycol], D[self.gcol])
        ci = icc_bootstrap(D[self.ycol], D[self.gcol], cfg.bootstrap, cfg.seed)
        # empirical Bayes group means
        res = m0["result"]
        g00 = m0["table"].b.iloc[0]
        n = D.groupby(self.gcol).size()
        re0 = pd.Series({k: float(v.iloc[0]) for k, v in res.random_effects.items()})
        eb = pd.DataFrame({"n": n, "obs_mean": D.groupby(self.gcol)[self.ycol].mean()})
        eb["eb"] = g00 + re0.reindex(eb.index)
        eb["lambda"] = tau / (tau + s2 / eb.n)
        eb["post_sd"] = np.sqrt(1 / (1 / tau + eb.n / s2)) if tau > 0 else 0.0
        z = stats.norm.ppf(0.975)
        eb["lo"], eb["hi"] = eb.eb - z * eb.post_sd, eb.eb + z * eb.post_sd
        eb["distinct"] = (eb.lo > g00) | (eb.hi < g00)
        icc2_y = nbar * icc / (1 + (nbar - 1) * icc)
        R["null"] = dict(g00=float(g00), se_g00=float(m0["table"].se.iloc[0]), tau00=tau, sigma2=s2, icc=icc, icc_ci=ci,
                         icc_anova=an["icc1"], F=an["F"], df1=an["df1"], df2=an["df2"], F_p=an["p"],
                         icc2=icc2_y, deff=deff, neff=R["N"] / deff, LR=lr, LR_p=p, eb=eb.reset_index().rename(columns={"index": "group", self.gcol: "group"}),
                         n_distinct=int(eb.distinct.sum()), lambda_min=float(eb["lambda"].min()), lambda_max=float(eb["lambda"].max()),
                         lambda_mean=float(eb["lambda"].mean()))
        self.progress(0.74, "Null-model statistics")

    # ---------------------------------------------------------- aggregation
    def aggregation(self):
        cfg, R = self.cfg, self.R
        out = []
        full = self.raw.copy()
        full[cfg.group] = full[cfg.group].astype(str)
        for v in cfg.l2:
            if v.source != "aggregate":
                continue
            base = full if v.agg_basis == "all" else self.d_analysis
            x = pd.to_numeric(base[v.column], errors="coerce")
            an = anova_icc(x, base[cfg.group])
            ml = None
            try:
                dd = pd.DataFrame({"x": x, "g": base[cfg.group]}).dropna()
                r = smf.mixedlm("x ~ 1", dd, groups=dd["g"]).fit(reml=True, method="lbfgs")
                ml = float(r.cov_re.iloc[0, 0] / (r.cov_re.iloc[0, 0] + r.scale))
            except Exception:  # noqa: BLE001
                pass
            entry = dict(name=v.name, label=v.label or v.name, column=v.column, icc1=an["icc1"], icc1_reml=ml, F=an["F"], df1=an["df1"],
                         df2=an["df2"], p=an["p"], icc2=an["icc2"], k=an["k"], items=list(v.items), A=v.scale_points)
            items = v.items or ([v.column] if v.scale_points else [])
            if items and v.scale_points:
                rw = rwg_by_group(base, items, cfg.group, v.scale_points, v.null_variance)
                r_ = rw.rwg.dropna()
                eu = v.null_variance if v.null_variance else (v.scale_points ** 2 - 1) / 12
                entry.update(rwg_table=rw, rwg_mean=float(r_.mean()), rwg_median=float(r_.median()), rwg_sd=float(r_.std()),
                             rwg_pct70=float((r_ >= .70).mean()), rwg_n=int(len(r_)), rwg_low=int((r_ < .70).sum()),
                             null_var=eu, null_label=("custom" if v.null_variance else "uniform"), multi_item=len(items) > 1,
                             ad_median=float(rw.ad.median()), ad_cut=v.scale_points / 6, ad_pct=float((rw.ad.dropna() <= v.scale_points / 6).mean()))
            # decision
            crit = []
            if "rwg_median" in entry:
                crit.append(("Within-group agreement (median r_wg ≥ .70)", entry["rwg_median"] >= .70))
            crit.append(("Between-group variance (ICC(1) > 0 and F significant)", an["icc1"] > 0 and an["p"] < cfg.alpha))
            crit.append(("Reliability of group means (ICC(2) ≥ .70)", an["icc2"] >= .70))
            entry["criteria"] = crit
            met = sum(c[1] for c in crit)
            entry["decision"] = ("supported" if met == len(crit) else "partially supported" if met >= len(crit) - 1 and crit[0][1] else "not supported")
            out.append(entry)
        R["aggregation"] = out
        self.progress(0.78, "Aggregation statistics")

    # ---------------------------------------------------------- comparison and variance explained
    def comparisons(self):
        R = self.R
        keys = list(R["models"].keys())
        N = R["N"]
        rows = []
        for i, k in enumerate(keys):
            ml = R["ml"][k]
            dev = -2 * ml["llf"]
            row = dict(model=k, label=R["models"][k]["label"], k=ml["k"], deviance=dev, AIC=dev + 2 * ml["k"], BIC=dev + ml["k"] * math.log(N))
            if i > 0:
                prev = keys[i - 1]
                dk = ml["k"] - R["ml"][prev]["k"]
                lr = 2 * (ml["llf"] - R["ml"][prev]["llf"])
                if k == "M3":
                    # random part changed, fixed part identical: REML LR with boundary-corrected reference
                    lr_reml = 2 * (R["models"]["M3"]["llf"] - R["models"][prev]["llf"])
                    q = len(self.slope_terms)
                    if q == 1 and self.cfg.re_cov == "unstructured":
                        p = mixture_p(lr_reml, 1, 2); test = "REML LR, ½χ²(1) + ½χ²(2)"
                    elif q == 1:
                        p = mixture_p(lr_reml, 0, 1); test = "REML LR, ½χ²(0) + ½χ²(1)"
                    else:
                        p = float(stats.chi2.sf(max(lr_reml, 0), dk)); test = f"REML LR, χ²({dk}) (conservative)"
                    row.update(vs=prev, chi2=lr_reml, df=dk, p=p, test=test, chi2_ml=lr)
                else:
                    row.update(vs=prev, chi2=lr, df=dk, p=float(stats.chi2.sf(max(lr, 0), dk)) if dk > 0 else np.nan, test=f"ML deviance, χ²({dk})")
            rows.append(row)
        comp = pd.DataFrame(rows)
        # a null-model-only analysis has no comparisons: keep the test columns so every consumer can index them
        for col in ("vs", "chi2", "df", "p", "test", "chi2_ml"):
            if col not in comp.columns:
                comp[col] = np.nan
        R["comparison"] = comp

        # variance explained
        M = R["models"]
        s0, t0 = M["M0"]["vc"]["sigma2"], M["M0"]["vc"]["tau"]["Intercept"]
        ve = {}
        if "M1" in M:
            ve["sigma2_M1"] = (s0 - M["M1"]["vc"]["sigma2"]) / s0
            ve["sb_R2_M1"] = 1 - (M["M1"]["vc"]["sigma2"] + M["M1"]["vc"]["tau"]["Intercept"]) / (s0 + t0)
        if "M2" in M:
            t1 = M.get("M1", M["M0"])["vc"]["tau"]["Intercept"]
            ve["tau00_M2"] = (t1 - M["M2"]["vc"]["tau"]["Intercept"]) / t1 if t1 > 0 else np.nan
            ve["tau00_M2_vs_M0"] = (t0 - M["M2"]["vc"]["tau"]["Intercept"]) / t0 if t0 > 0 else np.nan
            ve["sb_R2_M2"] = 1 - (M["M2"]["vc"]["sigma2"] + M["M2"]["vc"]["tau"]["Intercept"]) / (s0 + t0)
            ve["icc_cond_M2"] = M["M2"]["vc"]["tau"]["Intercept"] / (M["M2"]["vc"]["tau"]["Intercept"] + M["M2"]["vc"]["sigma2"])
        if "M3" in M and "M4" in M:
            ve["tau11_M4"] = {t: ((M["M3"]["vc"]["tau"][t] - M["M4"]["vc"]["tau"][t]) / M["M3"]["vc"]["tau"][t]) if M["M3"]["vc"]["tau"][t] > 0 else np.nan
                              for t in self.slope_terms}
        # Nakagawa & Schielzeth (2013) R2 with Johnson (2014) extension for random slopes
        ns = {}
        for k, m in M.items():
            res = m["result"]
            X = res.model.exog
            sf = float(np.var(X @ res.fe_params.values, ddof=0))
            Z = np.column_stack([np.ones(len(self.D))] + [self.D[t].values for t in m["re_terms"]])
            taus = m["vc"]["tau"]
            names = ["Intercept"] + m["re_terms"]
            Sig = np.zeros((len(names), len(names)))
            for i, a in enumerate(names):
                Sig[i, i] = taus[a]
                for j, b in enumerate(names):
                    if i < j:
                        c = m["vc"]["cov"].get((a, b), 0.0)
                        Sig[i, j] = Sig[j, i] = c
            sr = float(np.mean(np.einsum("ij,jk,ik->i", Z, Sig, Z)))
            se = m["vc"]["sigma2"]
            tot = sf + sr + se
            ns[k] = dict(marginal=sf / tot, conditional=(sf + sr) / tot, var_fixed=sf, var_random=sr, var_resid=se)
        R["variance_explained"] = ve
        R["r2_ns"] = ns
        self.progress(0.82, "Model comparison")

    # ---------------------------------------------------------- contextual effects
    def contextual(self):
        R = self.R
        out = []
        m2 = R["models"].get("M2")
        if not m2:
            return
        res = m2["result"]
        V = fe_cov(res)
        for nm, info in self.l1_map.items():
            if info["kind"] != "continuous" or "group_mean_term" not in info:
                continue
            w, b = info["terms"][0], info["group_mean_term"]
            bw, bb = res.fe_params[w], res.fe_params[b]
            if info["center"] == "cwc":
                est = bb - bw
                se = math.sqrt(V.loc[b, b] + V.loc[w, w] - 2 * V.loc[b, w])
                between = bb
            else:  # gmc/none + group mean: the group-mean coefficient is itself the contextual effect
                est, se = bb, math.sqrt(V.loc[b, b])
                between = bb + bw
            zz = est / se
            out.append(dict(variable=info["label"], within=float(bw), between=float(between), contextual=float(est), se=float(se),
                            z=float(zz), p=float(2 * stats.norm.sf(abs(zz))), center=info["center"]))
        R["contextual"] = out

    # ---------------------------------------------------------- cross-level probing
    def probe(self):
        R, cfg = self.R, self.cfg
        key = "M4" if "M4" in R["models"] else None
        R["probing"] = []
        if not key:
            return
        res = R["models"][key]["result"]
        V = fe_cov(res)
        zc = stats.norm.ppf(1 - cfg.alpha / 2)
        for grp in self.int_groups:
            if grp["cat"]:
                self._probe_categorical(grp, res, V, zc)
        for it in self.int_info:
            if it.get("cat"):
                continue
            x, w, t = it["x"], it["w"], it["term"]
            g1, g3 = res.fe_params[x], res.fe_params[t]
            v11, v33, v13 = V.loc[x, x], V.loc[t, t], V.loc[x, t]
            wi = it["w_info"]
            sd = wi["sd"]
            off = wi["mean"] if wi.get("center") == "gmc" else 0.0
            pts = []
            for lab, wv in [("−1 SD", -sd), ("Mean", 0.0), ("+1 SD", sd)]:
                wc = wv if wi.get("center") == "gmc" else wi["mean"] + wv
                slope = g1 + g3 * wc
                se = math.sqrt(v11 + wc ** 2 * v33 + 2 * wc * v13)
                pts.append(dict(level=lab, w_raw=(wc + off), slope=slope, se=se, z=slope / se, p=2 * stats.norm.sf(abs(slope / se)),
                                lo=slope - zc * se, hi=slope + zc * se))
            # Johnson–Neyman (Johnson & Neyman, 1936; Preacher et al., 2006)
            a = g3 ** 2 - zc ** 2 * v33
            b = 2 * (g1 * g3 - zc ** 2 * v13)
            c = g1 ** 2 - zc ** 2 * v11
            disc = b * b - 4 * a * c
            roots = []
            if disc >= 0 and abs(a) > 1e-14:
                roots = sorted([(-b - math.sqrt(disc)) / (2 * a) + off, (-b + math.sqrt(disc)) / (2 * a) + off])
            lo_w, hi_w = wi["min"], wi["max"]
            grid = np.linspace(lo_w, hi_w, 400)
            wc = grid - off if wi.get("center") == "gmc" else grid
            sl = g1 + g3 * wc
            se = np.sqrt(v11 + wc ** 2 * v33 + 2 * wc * v13)
            sig = (np.abs(sl / se) > zc)
            share = float(sig.mean())
            # describe region inside the observed range
            if sig.all():
                region = f"significant across the whole observed range of {it['w_label']} ({num(lo_w)} to {num(hi_w)})"
            elif not sig.any():
                region = f"not significant anywhere in the observed range of {it['w_label']} ({num(lo_w)} to {num(hi_w)})"
            else:
                ins = [r for r in roots if lo_w <= r <= hi_w]
                sig_side = "above" if sig[-1] else "below"
                if len(ins) == 1:
                    region = f"significant when {it['w_label']} is {sig_side} {num(ins[0])}"
                elif len(ins) >= 2:
                    mid = (ins[0] + ins[1]) / 2
                    midc = mid - off if wi.get("center") == "gmc" else mid
                    mid_sig = abs((g1 + g3 * midc) / math.sqrt(v11 + midc ** 2 * v33 + 2 * midc * v13)) > zc
                    region = (f"significant between {num(ins[0])} and {num(ins[1])}" if mid_sig else
                              f"significant outside the interval {num(ins[0])} to {num(ins[1])}")
                else:
                    region = f"significant over {num(100 * share, 0)}% of the observed range of {it['w_label']}"
            # how many groups fall in the significant region
            gw = self.D.groupby(self.gcol)[w].first().values
            gs = g1 + g3 * gw
            gse = np.sqrt(v11 + gw ** 2 * v33 + 2 * gw * v13)
            n_sig_groups = int((np.abs(gs / gse) > zc).sum())
            slope_var = None
            if "M3" in R["models"] and x in self.slope_terms:
                t3 = R["models"]["M3"]["vc"]["tau"].get(x)
                t4 = R["models"]["M4"]["vc"]["tau"].get(x)
                slope_var = (t3, t4, (t3 - t4) / t3 if t3 and t3 > 0 else np.nan)
            R["probing"].append(dict(cat=False, term=t, x=x, w=w, x_label=it["x_label"], w_label=it["w_label"], g10=g1, g11=g3, simple=pts, jn=roots,
                                     region=region, share_sig=share, n_sig_groups=n_sig_groups, grid=grid, slope=sl, se=se, w_offset=off,
                                     w_sd=sd, slope_var=slope_var))

    def _probe_categorical(self, grp, res, V, zc):
        """Simple slopes of a Level-1 predictor within each category of a categorical Level-2 moderator.
        Reference category: slope = g10; category k: slope = g10 + g1k, Var = V11 + Vkk + 2 V1k."""
        R = self.R
        x = grp["x"]
        g1 = res.fe_params[x]
        v11 = V.loc[x, x]
        pts = []

        def add(level, slope, var, term=None):
            se = math.sqrt(max(var, 0.0))
            z = slope / se if se > 0 else np.nan
            pts.append(dict(level=level, w_raw=None, slope=slope, se=se, z=z, p=2 * stats.norm.sf(abs(z)), lo=slope - zc * se, hi=slope + zc * se, term=term))
        add(f"{grp['ref']} (reference)", g1, v11)
        for it in grp["items"]:
            t = it["term"]
            add(it["level"], g1 + res.fe_params[t], v11 + V.loc[t, t] + 2 * V.loc[x, t], t)
        # groups in categories whose simple slope is significant
        gser = self.D.groupby(self.gcol)
        n_sig = 0
        sig_levels = set(p["level"] for p in pts if p["p"] < self.cfg.alpha)
        cat_of_group = pd.Series(f"{grp['ref']} (reference)", index=gser.size().index)
        for it in grp["items"]:
            on = gser[it["w"]].first() > 0.5
            cat_of_group[on] = it["level"]
        n_sig = int(cat_of_group.isin(sig_levels).sum())
        sig_txt = [p["level"] for p in pts if p["p"] < self.cfg.alpha]
        nonsig_txt = [p["level"] for p in pts if p["p"] >= self.cfg.alpha]
        region = ("significant in every category" if not nonsig_txt else "not significant in any category" if not sig_txt else
                  f"significant in {', '.join(sig_txt)} and not significant in {', '.join(nonsig_txt)}")
        slope_var = None
        if "M3" in R["models"] and x in self.slope_terms:
            t3 = R["models"]["M3"]["vc"]["tau"].get(x)
            t4 = R["models"]["M4"]["vc"]["tau"].get(x)
            slope_var = (t3, t4, (t3 - t4) / t3 if t3 and t3 > 0 else np.nan)
        R["probing"].append(dict(cat=True, term=[it["term"] for it in grp["items"]], x=x, w=[it["w"] for it in grp["items"]], x_label=grp["x_label"],
                                 w_label=grp["w_label"], ref=grp["ref"], g10=g1, simple=pts, jn=[], region=region, n_sig_groups=n_sig,
                                 slope_var=slope_var, items=grp["items"]))

    # ---------------------------------------------------------- assumptions
    def assumptions(self):
        R, cfg, D = self.R, self.cfg, self.D
        key = list(R["models"].keys())[-1]
        m = R["models"][key]
        res = m["result"]
        resid = pd.Series(np.asarray(res.resid), index=D.index)
        fitted = pd.Series(np.asarray(res.fittedvalues), index=D.index)
        A = dict(model=key)
        A["resid"], A["fitted"] = resid.values, fitted.values
        A["skew"], A["kurt"] = float(stats.skew(resid)), float(stats.kurtosis(resid))
        if len(resid) <= 5000:
            w, p = stats.shapiro(resid); A["norm_test"] = ("Shapiro–Wilk", float(w), float(p))
        else:
            k2, p = stats.normaltest(resid); A["norm_test"] = ("D’Agostino–Pearson K²", float(k2), float(p))
        sdr = resid / math.sqrt(m["vc"]["sigma2"])
        A["n_outliers"] = int((sdr.abs() > 3).sum())
        A["pct_outliers"] = float((sdr.abs() > 3).mean())
        A["outlier_rows"] = self.d_analysis.loc[sdr.abs() > 3].assign(std_resid=sdr[sdr.abs() > 3]).head(50)
        grp = [resid[D[self.gcol] == gg].values for gg in D[self.gcol].unique()]
        grp = [x for x in grp if len(x) >= 2]
        if len(grp) >= 2:
            st, p = stats.levene(*grp, center="median"); A["levene"] = (float(st), float(p), len(grp))
        # Level-2 random effects
        re = pd.DataFrame(res.random_effects).T
        names = ["Intercept"] + m["re_terms"]
        re.columns = names[: re.shape[1]] if self.cfg.re_cov == "unstructured" or not m["re_terms"] else re.columns
        A["re"] = re
        tests = {}
        for c in re.columns:
            v = re[c].dropna().values
            if len(v) >= 3 and np.std(v) > 0:
                w, p = stats.shapiro(v) if len(v) <= 5000 else stats.normaltest(v)
                tests[str(c)] = dict(W=float(w), p=float(p), skew=float(stats.skew(v)), kurt=float(stats.kurtosis(v)))
        A["re_tests"] = tests
        # multicollinearity (fixed-effects design, excluding the intercept)
        X = pd.DataFrame(res.model.exog, columns=res.model.exog_names)
        vif = {}
        cols = [c for c in X.columns if c != "Intercept"]
        if len(cols) >= 2:
            for i, c in enumerate(X.columns):
                if c == "Intercept":
                    continue
                try:
                    vif[self.lab.get(c, c)] = float(variance_inflation_factor(X.values, i))
                except Exception:  # noqa: BLE001
                    vif[self.lab.get(c, c)] = np.nan
        A["vif"] = vif
        # linearity: residual vs each continuous Level-1 predictor
        A["lin"] = {self.lab[t]: (self.D[t].values, resid.values) for t in self.l1_terms if self.kind.get(t, "").startswith("l1_")}
        # leave-one-group-out influence
        if cfg.influence:
            self.progress(0.86, "Influence analysis (leave one group out)")
            fe = res.fe_params
            se = pd.Series(np.sqrt(np.diag(fe_cov(res).values)), index=fe_cov(res).index).reindex(fe.index)
            groups = D[self.gcol].unique()
            J = len(groups)
            changes = []
            form = m["formula"]
            sp = res.params_object if hasattr(res, "params_object") else None
            for i, gg in enumerate(groups):
                sub = D[D[self.gcol] != gg]
                try:
                    re_formula = ("1 + " + " + ".join(m["re_terms"])) if m["re_terms"] and cfg.re_cov == "unstructured" else "1"
                    vc = {f"slope_{t}": f"0 + {t}" for t in m["re_terms"]} if (m["re_terms"] and cfg.re_cov == "diagonal") else None
                    r = smf.mixedlm(form, sub, groups=sub[self.gcol], re_formula=re_formula, vc_formula=vc).fit(
                        reml=True, method="lbfgs", start_params=sp, maxiter=2000)
                    changes.append(((r.fe_params - fe) / se).rename(gg))
                except Exception:  # noqa: BLE001
                    pass
                if i % 10 == 0:
                    self.progress(0.86 + 0.1 * i / J, f"Influence analysis {i}/{J}")
            if changes:
                C = pd.DataFrame(changes)
                cut = 2 / math.sqrt(J)
                A["dfbetas"] = C
                A["dfbetas_cut"] = cut
                A["influential"] = {self.lab.get(c, c) if c != "Intercept" else "Intercept": list(C.index[C[c].abs() > cut]) for c in C.columns}
                A["dfbetas_max"] = {self.lab.get(c, c) if c != "Intercept" else "Intercept": float(C[c].abs().max()) for c in C.columns}
                rng = {}
                for c in C.columns:
                    vals = fe[c] + C[c] * se[c]
                    rng[self.lab.get(c, c) if c != "Intercept" else "Intercept"] = (float(vals.min()), float(vals.max()), float(fe[c]))
                A["loo_range"] = rng
                # does any significance decision flip?
                flips = []
                zc = stats.norm.ppf(1 - cfg.alpha / 2)
                for c in C.columns:
                    vals = fe[c] + C[c] * se[c]
                    sig_full = abs(fe[c] / se[c]) > zc
                    sig_loo = (vals / se[c]).abs() > zc
                    if (sig_loo != sig_full).any():
                        flips.append(self.lab.get(c, c))
                A["flips"] = flips
        R["assumptions"] = A
        self.progress(0.97, "Assumption checks complete")

    # ---------------------------------------------------------- run
    def run(self):
        self.prepare()
        self.descriptives()
        self.fit_all()
        self.null_stats()
        self.aggregation()
        self.comparisons()
        self.contextual()
        self.probe()
        self.assumptions()
        from .interpret import build_interpretations  # noqa: WPS433
        build_interpretations(self)
        from .journal import evaluate_hypotheses  # noqa: WPS433
        self.R["hypotheses"] = evaluate_hypotheses(self)
        self.progress(1.0, "Done")
        return self.R
