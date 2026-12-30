"""
Bridge between the browser interface (HTML/JavaScript) and the MLM engine.

Every function takes and returns JSON-serialisable values. The browser runs this
module inside Pyodide (Python compiled to WebAssembly) in a Web Worker, so all
computation happens on the user's own computer.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import zipfile

import numpy as np
import pandas as pd

from . import APP_NAME, DEVELOPER, __version__
from . import figures as F
from .core import L1Var, L2Var, MLMEngine, ModelConfig, build_scale, fmt_p, nolead, num

S: dict = dict(df=None, l2df=None, l2key=None, name=None, l2name=None, scales={}, eng=None, R=None, spec=None, sheets=None, raw=None)


# ----------------------------------------------------------------------------- helpers
def _clean(x):
    """Make numpy/pandas values JSON-safe."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        v = float(x)
        return None if not math.isfinite(v) else v
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if x is pd.NA or x is pd.NaT:
        return None
    return x


def _out(obj) -> str:
    return json.dumps(_clean(obj), ensure_ascii=False)


def _png(fig, dpi=130) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
    F.plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (float, np.floating)):
        if not np.isfinite(v):
            return ""
        return float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (pd.Timestamp,)):
        return str(v)
    return v if isinstance(v, (int, str, bool)) else str(v)


def _table(df: pd.DataFrame, title=None, note=None, index=False, digits=None):
    d = df.copy()
    if index:
        d = d.reset_index()
    if digits is not None:
        for c in d.columns:
            if pd.api.types.is_float_dtype(d[c]):
                d[c] = d[c].map(lambda v: "" if pd.isna(v) else f"{v:.{digits}f}".replace("-", "−"))
    return dict(type="table", title=title, note=note, columns=[str(c) for c in d.columns],
                rows=[[_cell(v) for v in r] for r in d.itertuples(index=False)])


def _md(items, title=None):
    return dict(type="md", title=title, items=list(items) if isinstance(items, (list, tuple)) else [items])


def _is_num(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def _read(name: str, data: bytes, sheet=None) -> tuple[pd.DataFrame, list | None]:
    low = name.lower()
    if low.endswith((".xlsx", ".xlsm")):
        xl = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")
        sh = sheet if sheet in xl.sheet_names else xl.sheet_names[0]
        df = xl.parse(sh)
        df.columns = [str(c).strip() for c in df.columns]
        return df, xl.sheet_names
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    try:
        sep = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        sep = "\t" if low.endswith((".tsv", ".txt")) and "\t" in sample else ","
    df = pd.read_csv(io.StringIO(text), sep=sep)
    df.columns = [str(c).strip() for c in df.columns]
    # numbers written with decimal commas (e.g. 3,5) when the separator is ';'
    if sep == ";":
        for c in df.columns:
            if not _is_num(df[c]) and (df[c].dtype == object or pd.api.types.is_string_dtype(df[c])):
                conv = pd.to_numeric(df[c].astype(str).str.replace(",", ".", regex=False), errors="coerce")
                if conv.notna().sum() >= 0.9 * df[c].notna().sum() and df[c].notna().sum() > 0:
                    df[c] = conv
    return df, None


def _profile(df: pd.DataFrame) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        isnum = _is_num(s)
        nun = int(s.nunique(dropna=True))
        info = dict(name=str(c), numeric=isnum, distinct=nun, missing=int(s.isna().sum()))
        if isnum and s.notna().any():
            info.update(min=float(s.min()), max=float(s.max()), mean=float(s.mean()))
        if nun <= 60:
            info["levels"] = sorted(map(str, s.dropna().unique()))
        cols.append(info)
    prev = df.head(30)
    return dict(n=len(df), k=df.shape[1], columns=cols, missing_pct=float(df.isna().mean().mean() * 100) if df.shape[1] else 0.0,
                preview=dict(columns=[str(c) for c in prev.columns], rows=[[_cell(v) for v in r] for r in prev.itertuples(index=False)]))


def state() -> str:
    out = dict(has_data=S["df"] is not None, name=S["name"], l2name=S["l2name"], l2key=S["l2key"],
               scales={k: {kk: vv for kk, vv in v.items()} for k, v in S["scales"].items()}, has_results=S["R"] is not None, spec=S["spec"])
    if S["df"] is not None:
        out["profile"] = _profile(S["df"])
    if S["l2df"] is not None:
        out["l2profile"] = _profile(S["l2df"])
    return _out(out)


# ----------------------------------------------------------------------------- data
def load_file(name: str, data, sheet=None, level=1, key=None) -> str:
    data = bytes(data)
    df, sheets = _read(name, data, sheet)
    if df.shape[1] < 2 and level == 1:
        raise ValueError("The file has fewer than two columns. Check the separator (comma, semicolon or tab) or the sheet.")
    if level == 1:
        S.update(df=df, name=name + (f" [{sheet}]" if sheet else ""), scales={}, eng=None, R=None, sheets=sheets, raw=(name, data))
    else:
        if key is None or key not in df.columns:
            key = df.columns[0]
        S.update(l2df=df, l2key=key, l2name=name + (f" [{sheet}]" if sheet else ""), eng=None, R=None)
    return _out(dict(sheets=sheets, state=json.loads(state())))


def load_path(name: str, path: str, sheet=None, level=1, key=None) -> str:
    with open(path, "rb") as fh:
        data = fh.read()
    return load_file(name, data, sheet or None, int(level), key or None)


def write_outputs(title, author, affiliation, folder="/out") -> str:
    import os
    os.makedirs(folder, exist_ok=True)
    o = build_outputs(title, author, affiliation)
    for k, v in o.items():
        with open(f"{folder}/{k}", "wb") as fh:
            fh.write(v)
    return _out({k: len(v) for k, v in o.items()})


def validate_json(spec_json: str) -> str:
    return _out(validate(json.loads(spec_json)))


def set_l2_key(key: str) -> str:
    if S["l2df"] is not None and key in S["l2df"].columns:
        S["l2key"] = key
        S["eng"] = S["R"] = None
    return state()


def remove_l2() -> str:
    S.update(l2df=None, l2key=None, l2name=None, eng=None, R=None)
    return state()


def make_scale(name, items, reverse, lo, hi, min_items, method) -> str:
    df = S["df"]
    name = str(name).strip()
    if not name:
        raise ValueError("Give the scale a name.")
    if name in df.columns and name not in S["scales"]:
        raise ValueError(f"A column called '{name}' already exists. Choose another name.")
    if len(items) < 2:
        raise ValueError("Choose at least two items.")
    score, info = build_scale(df, list(items), list(reverse), float(lo), float(hi), int(min_items), method)
    df = df.copy()
    df[name] = score
    S["df"] = df
    S["scales"][name] = dict(items=list(items), reverse=list(reverse), min=float(lo), max=float(hi), min_items=int(min_items), method=method,
                             alpha=info["alpha"], item_total=info["item_total"], alpha_if_deleted=info["alpha_if_deleted"],
                             n_scored=info["n_scored"], n_missing=info["n_missing"])
    S["eng"] = S["R"] = None
    return state()


def remove_scale(name) -> str:
    if name in S["scales"]:
        S["df"] = S["df"].drop(columns=[name])
        S["scales"].pop(name)
        S["eng"] = S["R"] = None
    return state()


def transform(src, how, k, new) -> str:
    df = S["df"].copy()
    new = str(new).strip()
    if not new:
        raise ValueError("Give the new variable a name.")
    if new in df.columns:
        raise ValueError(f"A column called '{new}' already exists.")
    x = pd.to_numeric(df[src], errors="coerce")
    if how == "divide":
        if float(k) == 0:
            raise ValueError("The constant cannot be zero.")
        y = x / float(k)
    elif how == "log":
        y = np.log(x.where(x > 0))
    elif how == "z":
        y = (x - x.mean()) / x.std()
    elif how == "winsor":
        m, s = x.mean(), x.std()
        y = x.clip(m - 3 * s, m + 3 * s)
    else:
        raise ValueError("Unknown transformation.")
    df[new] = y
    S["df"] = df
    S["eng"] = S["R"] = None
    return state()


def group_info(group: str) -> str:
    """Columns constant within groups (candidate Level-2 variables), using the merged Level-2 file if present."""
    df = S["df"].copy()
    df[group] = df[group].astype(str)
    merged = df
    from_l2 = []
    if S["l2df"] is not None:
        l2 = S["l2df"].rename(columns={S["l2key"]: group}).drop_duplicates(group).copy()
        l2 = l2.drop(columns=[c for c in l2.columns if c in df.columns and c != group])
        l2[group] = l2[group].astype(str)
        from_l2 = [c for c in l2.columns if c != group]
        merged = df.merge(l2, on=group, how="left")
    g = merged[group]
    const, info = [], {}
    for c in merged.columns:
        if c == group:
            continue
        nun = merged.groupby(g)[c].nunique(dropna=True)
        if (nun <= 1).all() and merged[c].notna().any():
            const.append(c)
            s = merged[c]
            info[c] = dict(numeric=_is_num(s), levels=sorted(map(str, s.dropna().unique()))[:60], from_l2=c in from_l2)
    # group-level variables that carry identical information (e.g. a text label and its 0/1 code)
    dups = []
    if len(const) > 1:
        per = merged.groupby(g)[const].first()
        for i, a in enumerate(const):
            for b in const[i + 1:]:
                x = per[[a, b]].dropna().astype(str)
                if len(x) and x.groupby(a)[b].nunique().max() == 1 and x.groupby(b)[a].nunique().max() == 1:
                    dups.append([a, b])
    sizes = df.groupby(group).size()
    matched = None
    if S["l2df"] is not None:
        keys = set(S["l2df"][S["l2key"]].astype(str))
        matched = int(df[group].isin(keys).sum())
    return _out(dict(constant=const, info=info, duplicates=dups, J=int(sizes.size), n=len(df), mean=float(sizes.mean()), min=int(sizes.min()), max=int(sizes.max()),
                     matched=matched))


# ----------------------------------------------------------------------------- analysis
def _cfg(spec: dict) -> ModelConfig:
    l1 = [L1Var(name=v["name"], kind=v.get("kind", "continuous"), center=v.get("center", "cwc"), add_group_mean=bool(v.get("add_group_mean", False)),
                reference=v.get("reference"), label=v.get("label") or v["name"]) for v in spec.get("l1", [])]
    l2 = [L2Var(name=v["name"], source=v.get("source", "group"), column=v.get("column"), kind=v.get("kind", "continuous"), center=v.get("center", "gmc"),
                reference=v.get("reference"), items=list(v.get("items") or []), scale_points=(int(v["scale_points"]) if v.get("scale_points") else None),
                null_variance=(float(v["null_variance"]) if v.get("null_variance") else None), agg_basis=v.get("agg_basis", "all"),
                label=v.get("label") or v["name"]) for v in spec.get("l2", [])]
    return ModelConfig(group=spec["group"], outcome=spec["outcome"], l1=l1, l2=l2, random_slopes=list(spec.get("random_slopes", [])),
                       cross_level=[tuple(p) for p in spec.get("cross_level", [])], re_cov=spec.get("re_cov", "unstructured"),
                       alpha=float(spec.get("alpha", 0.05)), bootstrap=int(spec.get("bootstrap", 1000)), seed=int(spec.get("seed", 2026)),
                       min_group_size=int(spec.get("min_group_size", 1)), influence=bool(spec.get("influence", True)),
                       outcome_label=spec.get("outcome_label") or spec["outcome"], group_label=spec.get("group_label") or "Group",
                       hypotheses=[dict(h) for h in spec.get("hypotheses", []) if h.get("type")], hyp_tails=spec.get("hyp_tails", "two"),
                       hyp_model=spec.get("hyp_model", "entry"), scales={k: dict(v) for k, v in S["scales"].items()})


HYP_NEEDS = {"l1": "Level-1", "between": "Level-1", "slope_var": "Level-1", "cross": "Level-1", "l2": "Level-2"}


def validate_hypotheses(spec: dict) -> list[str]:
    """Check that every hypothesis refers to a term the model will estimate."""
    errs = []
    l1 = {v["name"]: v for v in spec.get("l1", [])}
    l2 = {v["name"]: v for v in spec.get("l2", [])}
    rs = set(spec.get("random_slopes", []))
    cl = {tuple(p) for p in spec.get("cross_level", [])}
    ids = []
    for k, h in enumerate(spec.get("hypotheses", [])):
        t = h.get("type")
        if not t:
            continue
        hid = (h.get("id") or f"H{k + 1}").strip()
        ids.append(hid)
        x, w = h.get("predictor"), h.get("moderator")
        if t in ("l1", "between", "slope_var", "cross") and x not in l1:
            errs.append(f"{hid}: choose a Level-1 predictor that is in the model.")
            continue
        if t == "l2" and x not in l2:
            errs.append(f"{hid}: choose a Level-2 predictor that is in the model.")
            continue
        v = l1.get(x) if t != "l2" else l2.get(x)
        if t in ("l1", "l2") and v.get("kind") == "categorical" and not h.get("level"):
            errs.append(f"{hid}: '{x}' is categorical; choose the category that is compared with the reference category.")
        elif t in ("l1", "l2") and v.get("kind") == "categorical" and str(h.get("level")) == str(v.get("reference")):
            errs.append(f"{hid}: '{h.get('level')}' is the reference category of '{x}'; choose another category to compare with it.")
        if t == "between" and (v.get("kind") == "categorical" or not v.get("add_group_mean")):
            errs.append(f"{hid}: a between-group hypothesis needs the group mean of '{x}' in the model (tick 'add group mean at Level 2').")
        if t in ("slope_var", "cross") and v.get("kind") == "categorical":
            errs.append(f"{hid}: random slopes and cross-level interactions need a continuous Level-1 predictor.")
        if t == "slope_var" and x not in rs:
            errs.append(f"{hid}: give '{x}' a random slope (Step 4) to test whether its slope varies across groups.")
        if t == "cross":
            if w not in l2:
                errs.append(f"{hid}: choose a Level-2 moderator that is in the model.")
            elif (x, w) not in cl:
                errs.append(f"{hid}: add the cross-level interaction {x} × {w} to the model.")
            elif l2[w].get("kind") == "categorical" and not h.get("mod_level"):
                errs.append(f"{hid}: the moderator '{w}' is categorical; choose the category compared with the reference.")
            elif l2[w].get("kind") == "categorical" and str(h.get("mod_level")) == str(l2[w].get("reference")):
                errs.append(f"{hid}: '{h.get('mod_level')}' is the reference category of '{w}'; choose another category.")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errs.append(f"Hypothesis labels must be unique ({', '.join(dup)}).")
    return errs


def validate(spec: dict) -> list[str]:
    df = S["df"]
    errs = []
    if df is None:
        return ["Load data first."]
    cols = set(df.columns)
    if spec.get("group") not in cols:
        errs.append("Choose the group ID column.")
    y = spec.get("outcome")
    if y not in cols:
        errs.append("Choose the outcome.")
    elif not _is_num(df[y]):
        errs.append(f"The outcome '{y}' is not numeric.")
    elif df[y].nunique() < 3:
        errs.append(f"The outcome '{y}' has fewer than three distinct values; a linear multilevel model is not appropriate.")
    if spec.get("group") == y:
        errs.append("The group ID and the outcome must be different columns.")
    names = [v["name"] for v in spec.get("l1", [])] + [v["name"] for v in spec.get("l2", [])]
    if len(set(names)) != len(names):
        errs.append("Two predictors have the same name. Rename the aggregated (Level-2) variable.")
    for v in spec.get("l2", []):
        if v.get("source") == "aggregate" and v["name"] in cols and v["name"] != v.get("column"):
            errs.append(f"The aggregated variable name '{v['name']}' already exists as a column. Choose a new name.")
        if v.get("source") == "aggregate" and v.get("items") and not v.get("scale_points"):
            errs.append(f"Give the number of response options for '{v.get('label') or v['name']}' so that r_wg can be computed.")
    for v in spec.get("l1", []) + [x for x in spec.get("l2", []) if x.get("source") == "group"]:
        col = v.get("column") or v["name"]
        if v.get("kind") == "categorical" and col in cols and df[col].nunique() > 50:
            errs.append(f"'{col}' has {df[col].nunique():,} categories; a categorical predictor needs 50 or fewer (an ID column cannot be a predictor).")
    for v in spec.get("l1", []):
        if v["name"] in (y, spec.get("group")):
            errs.append(f"'{v['name']}' cannot be both a predictor and the outcome/group ID.")
        if v.get("kind", "continuous") == "continuous" and v["name"] in cols and not _is_num(df[v["name"]]):
            errs.append(f"'{v['name']}' is not numeric; set its type to categorical.")
    if not errs:
        errs += validate_hypotheses(spec)
    return errs


def run(spec_json: str, progress=None) -> str:
    spec = json.loads(spec_json)
    errs = validate(spec)
    if errs:
        raise ValueError(" ".join(errs))
    cfg = _cfg(spec)
    prog = (lambda f, m: progress(float(f), str(m))) if progress else None
    eng = MLMEngine(S["df"], cfg, level2_data=S["l2df"], level2_key=S["l2key"], progress=prog)
    R = eng.run()
    S.update(eng=eng, R=R, spec=spec)
    return results()


# ----------------------------------------------------------------------------- presentation of results
def _coef_table(m, title=None):
    t = m["table"]
    rows = [[F.short(r.label), num(r.b, 3), num(r.se, 3), num(r.z, 2), fmt_p(r.p).replace("= ", ""), f"[{num(r.lo, 2)}, {num(r.hi, 2)}]",
             "***" if r.p < .001 else "**" if r.p < .01 else "*" if r.p < .05 else ""] for r in t.itertuples()]
    return dict(type="table", title=title or "Fixed effects (REML)", columns=["Term", "b", "SE", "z", "p", "95% CI", ""], rows=rows,
                note="* p < .05, ** p < .01, *** p < .001. Wald z tests.", align="coef")


def _var_table(m, eng):
    vc = m["vc"]
    rows = [["σ² (Level-1 residual)", num(vc["sigma2"], 3)]]
    for k, v in vc["tau"].items():
        rows.append(["τ₀₀ (intercept variance)" if k == "Intercept" else f"τ₁₁ (slope variance: {F.short(eng.lab.get(k, k))})", num(v, 3)])
    for (a, b), v in vc["cov"].items():
        rows.append([f"τ₀₁ (covariance: {'intercept' if a == 'Intercept' else F.short(eng.lab.get(a, a))}, {F.short(eng.lab.get(b, b))})", num(v, 3)])
        r = vc["corr"].get((a, b))
        if r is not None:
            rows.append(["     correlation", nolead(r)])
    return dict(type="table", title="Random effects", columns=["Variance component", "Estimate"], rows=rows)


def _eq(R, key):
    E = R["equations"][key]
    return dict(type="eq", lines=E["lines"], fitted=E["fitted"], variance=E["variance"])


def _metrics(items):
    return dict(type="metrics", items=[dict(label=x[0], value=x[1], help=(x[2] if len(x) > 2 and x[2] else None)) for x in items])


def results() -> str:
    eng, R = S["eng"], S["R"]
    if R is None:
        return _out(None)
    M, T = R["models"], R["text"]
    from .report import Report
    tabs = []
    # ---- overview
    last = list(M)[-1]
    ov = [_metrics([("Cases (N)", f"{R['N']:,}"), ("Groups (J)", f"{R['J']:,}"), ("ICC (null model)", nolead(R["null"]["icc"], 3)),
                    ("Design effect", num(R["null"]["deff"])), (f"Marginal R², Model {last[1:]}", nolead(R["r2_ns"][last]["marginal"])),
                    (f"Conditional R², Model {last[1:]}", nolead(R["r2_ns"][last]["conditional"]))])]
    if len(M) > 1:
        ov.append(_full_model_table(eng, R))
    for w in R["warnings"]:
        ov.append(dict(type="alert", kind="warn", text=w))
    for n_ in R["notes"]:
        ov.append(dict(type="alert", kind="info", text=n_))
    ov.append(dict(type="table", title="Models estimated", columns=["Model", "Description", "Converged", "Optimiser", "Messages"],
                   rows=[[k, m["label"], "yes" if m["converged"] else "NO", m["optimizer"], "; ".join(m["messages"]) or "none"] for k, m in M.items()]))
    ov.append(_md(Report(eng).summary(), title="Key findings"))
    tabs.append(dict(id="overview", title="Overview", blocks=ov))

    # ---- hypotheses and journal write-up
    from . import journal as J
    if R.get("hypotheses"):
        tabs.append(dict(id="hyp", title="Hypotheses", blocks=_hyp_blocks(eng, R, J)))
    tabs.append(dict(id="write", title="Write-up", blocks=_writeup_blocks(eng, J)))

    # ---- data
    db = [_md(T["data"])]
    if R["exclusions"]:
        db.append(dict(type="table", title="Cases excluded (listwise, in order)", columns=["Reason / variable", "Cases excluded"],
                       rows=[[a, b] for a, b in R["exclusions"]]))
    desc = pd.concat([R["desc_l1"], R["desc_l2"]]).rename(columns={"ICC1": "ICC(1)"})
    db.append(_table(desc, title="Descriptive statistics", digits=3, note="Level-2 variables are described across groups (one value per group)."))
    db.append(_table(R["corr_l1"].round(2), title=f"Level-1 correlations (N = {R['n_corr_l1']:,})", index=True, digits=2))
    db.append(_table(R["corr_l2"].round(2), title=f"Level-2 correlations of group means (J = {R['n_corr_l2']})", index=True, digits=2))
    for k, v in R["categorical"].items():
        db.append(dict(type="table", title=f"Frequencies: {k}", columns=["Category", "n"], rows=[[a, b] for a, b in v.items()]))
    tabs.append(dict(id="data", title="Data", blocks=db))

    # ---- step 1
    n = R["null"]
    ci = n["icc_ci"]
    b1 = [dict(type="chip", text="Model 0 · random intercept, no predictors"), dict(type="row", blocks=[_coef_table(M["M0"]), _var_table(M["M0"], eng)]), _eq(R, "M0"),
          _metrics([("γ₀₀ grand mean", num(n["g00"])), ("τ₀₀ between groups", num(n["tau00"])), ("σ² within groups", num(n["sigma2"])),
                    ("ICC", nolead(n["icc"], 3), f"95% bootstrap CI [{nolead(ci[0])}, {nolead(ci[1])}]" if ci[0] is not None and np.isfinite(ci[0]) else ""),
                    ("Design effect", num(n["deff"])), ("LR χ̄²", num(n["LR"]), f"p {fmt_p(n['LR_p'])}")]),
          _md(T["M0"]), dict(type="decision", text=T["M0_decision"]),
          dict(type="figs", items=[dict(src=_png(F.fig_variance(R)), caption="Variance partition of the outcome (null model)"),
                                   dict(src=_png(F.fig_caterpillar(R)), caption="Empirical-Bayes group means with 95% intervals")])]
    eb = n["eb"].copy()
    b1.append(dict(type="details", title="Empirical-Bayes group means (all groups)",
                   blocks=[_table(eb[["group", "n", "obs_mean", "eb", "lambda", "post_sd", "lo", "hi"]].rename(
                       columns={"group": "Group", "obs_mean": "Observed mean", "eb": "EB mean", "lambda": "Reliability λ", "post_sd": "Posterior SD",
                                "lo": "95% low", "hi": "95% high"}), digits=3)]))
    tabs.append(dict(id="m0", title="Step 1 · Null model", blocks=b1))

    # ---- step 2
    if "M1" in M:
        b2 = [dict(type="chip", text="Model 1 · Level-1 predictors (fixed slopes)"), dict(type="row", blocks=[_coef_table(M["M1"]), _var_table(M["M1"], eng)]),
              _eq(R, "M1"), _md(T["M1"], title="Interpretation")]
    else:
        b2 = [dict(type="alert", kind="info", text="No Level-1 predictors were specified, so this step was skipped.")]
    tabs.append(dict(id="m1", title="Step 2 · Level-1", blocks=b2))

    # ---- step 3
    b3 = []
    if R["aggregation"]:
        b3.append(dict(type="chip", text="Before Model 2 · is aggregation to the group level justified?"))
        rows = []
        for a in R["aggregation"]:
            rows.append([a["label"], nolead(a.get("rwg_mean", np.nan)), nolead(a.get("rwg_median", np.nan)),
                         f"{100 * a['rwg_pct70']:.1f}%" if "rwg_pct70" in a else "—", num(a.get("ad_median", np.nan)), nolead(a["icc1"]),
                         f"{num(a['F'])} (p {fmt_p(a['p'])})", nolead(a["icc2"]), a["decision"]])
        b3.append(dict(type="table", title="Aggregation statistics", columns=["Variable", "r_wg mean", "r_wg median", "% groups ≥ .70", "AD median", "ICC(1)", "F", "ICC(2)", "Decision"],
                       rows=rows, note="r_wg(J): James et al. (1984); AD: Burke et al. (1999); ICC(1), ICC(2): Bliese (2000). Criteria: median r_wg ≥ .70, ICC(1) > 0 with significant F, ICC(2) ≥ .70."))
        b3.append(_md(T["aggregation"]))
        figs = [dict(src=_png(F.fig_rwg(a)), caption=f"Distribution of r_wg across groups: {a['label']}") for a in R["aggregation"] if "rwg_table" in a]
        if figs:
            b3.append(dict(type="figs", items=figs))
    if "M2" in M:
        ve = R["variance_explained"]
        b3 += [dict(type="chip", text="Model 2 · Level-2 predictors"), dict(type="row", blocks=[_coef_table(M["M2"]), _var_table(M["M2"], eng)]), _eq(R, "M2")]
        if "icc_cond_M2" in ve:
            b3.append(_metrics([("ICC in the null model", nolead(R["null"]["icc"], 3)), ("Residual ICC after Model 2", nolead(ve["icc_cond_M2"], 3)),
                                ("τ₀₀ explained vs previous model", f"{100 * ve['tau00_M2']:.1f}%"), ("τ₀₀ explained vs null model", f"{100 * ve['tau00_M2_vs_M0']:.1f}%")]))
        b3 += [_md(T["M2"], title="Interpretation of the Level-2 effects"),
               dict(type="details", title="Interpretation of every coefficient in Model 2", blocks=[_md(T["M2_all"])])]
        if R.get("contextual"):
            b3.append(dict(type="table", title="Within, between and contextual effects", columns=["Variable", "Within", "Between", "Contextual", "SE", "z", "p"],
                           rows=[[c["variable"], num(c["within"], 3), num(c["between"], 3), num(c["contextual"], 3), num(c["se"], 3), num(c["z"], 2),
                                  fmt_p(c["p"]).replace("= ", "")] for c in R["contextual"]],
                           note="Contextual effect = between-group effect minus within-group effect (Enders & Tofighi, 2007)."))
    else:
        b3.append(dict(type="alert", kind="info", text="No Level-2 predictors were specified, so Model 2 was not estimated."))
    tabs.append(dict(id="m2", title="Step 3 · Level-2", blocks=b3))

    # ---- step 4
    if "M3" in M:
        b4 = [dict(type="chip", text="Model 3 · random slope(s)"), dict(type="row", blocks=[_coef_table(M["M3"]), _var_table(M["M3"], eng)]),
              _eq(R, "M3"), _md(T["M3"], title="Interpretation"),
              dict(type="figs", items=[dict(src=_png(F.fig_random_slopes(eng, R, t)), caption=f"Group-specific slopes of {F.short(eng.lab[t])}", wide=True)
                                       for t in eng.slope_terms])]
    else:
        b4 = [dict(type="alert", kind="info", text="No random slopes were specified, so this step was skipped.")]
    tabs.append(dict(id="m3", title="Step 4 · Random slope", blocks=b4))

    # ---- step 5
    if "M4" in M:
        b5 = [dict(type="chip", text="Model 4 · cross-level interaction(s)"), dict(type="row", blocks=[_coef_table(M["M4"]), _var_table(M["M4"], eng)]),
              _eq(R, "M4"), _md(T["M4"], title="Interpretation")]
        for pr in R["probing"]:
            if pr.get("cat"):
                b5.append(dict(type="table", title=f"Simple slopes of {pr['x_label']} in each category of {pr['w_label']}",
                               columns=["Category", "Simple slope", "SE", "z", "p", "95% CI"],
                               rows=[[s["level"], num(s["slope"]), num(s["se"]), num(s["z"]), fmt_p(s["p"]).replace("= ", ""),
                                      f"[{num(s['lo'])}, {num(s['hi'])}]"] for s in pr["simple"]],
                               note=f"Slope in the reference category = γ10; in another category = γ10 + its interaction coefficient. The slope is {pr['region']}."))
                cap = f"{pr['x_label']} × {pr['w_label']}: predicted lines and simple slopes by category"
            else:
                b5.append(dict(type="table", title=f"Simple slopes of {pr['x_label']} at levels of {pr['w_label']}",
                               columns=["Moderator level", pr["w_label"], "Simple slope", "SE", "z", "p", "95% CI"],
                               rows=[[s["level"], num(s["w_raw"]), num(s["slope"]), num(s["se"]), num(s["z"]), fmt_p(s["p"]).replace("= ", ""),
                                      f"[{num(s['lo'])}, {num(s['hi'])}]"] for s in pr["simple"]],
                               note=f"Johnson–Neyman: the slope is {pr['region']}."))
                cap = f"{pr['x_label']} × {pr['w_label']}: simple slopes and Johnson–Neyman plot"
            b5.append(dict(type="figs", items=[dict(src=_png(F.fig_cross(eng, R, pr)), caption=cap, wide=True)]))
    else:
        b5 = [dict(type="alert", kind="info", text="No cross-level interactions were specified, so this step was skipped.")]
    tabs.append(dict(id="m4", title="Step 5 · Cross-level", blocks=b5))

    # ---- comparison
    C = R["comparison"]

    def g(row, k, f=lambda v: v):
        v = row.get(k) if hasattr(row, "get") else None
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            return ""
        return f(v)
    crow = []
    for _, r in C.iterrows():
        crow.append([f"{r['model']}: {r['label']}", int(r["k"]), num(r["deviance"]), num(r["AIC"]), num(r["BIC"]), g(r, "vs"), g(r, "test"),
                     g(r, "chi2", lambda v: num(v)), g(r, "df", lambda v: f"{int(v)}"), g(r, "p", lambda v: fmt_p(v).replace("= ", ""))])
    bc = [dict(type="chip", text="Comparison of nested models"),
          dict(type="table", title="Model fit and likelihood-ratio tests", columns=["Model", "Parameters", "Deviance (ML)", "AIC", "BIC", "Compared with", "Test", "χ²", "df", "p"],
               rows=crow, note="Deviance, AIC and BIC from full ML. Tests of random slopes use REML with the boundary-corrected mixture distribution (Stram & Lee, 1994)."),
          _md(T["comparison"], title="Interpretation")]
    ve = R["variance_explained"]
    bc.append(dict(type="table", title="Nakagawa–Schielzeth R²", columns=["Model", "Marginal R² (fixed)", "Conditional R² (fixed + random)"],
                   rows=[[k, nolead(v["marginal"]), nolead(v["conditional"])] for k, v in R["r2_ns"].items()]))
    vr = []
    if "sigma2_M1" in ve:
        vr.append(["σ² (within-group) explained by Level-1 predictors, M0 → M1", f"{100 * ve['sigma2_M1']:.1f}%"])
    if "tau00_M2" in ve:
        vr.append(["τ₀₀ (between-group) explained by Level-2 predictors (vs previous model)", f"{100 * ve['tau00_M2']:.1f}%"])
        vr.append(["τ₀₀ explained by all predictors, M0 → M2", f"{100 * ve['tau00_M2_vs_M0']:.1f}%"])
        vr.append(["Residual (conditional) ICC after Model 2", nolead(ve["icc_cond_M2"], 3)])
    for k_ in ("M1", "M2"):
        if f"sb_R2_{k_}" in ve:
            vr.append([f"Snijders–Bosker Level-1 R², Model {k_[1:]}", nolead(ve[f"sb_R2_{k_}"])])
    for t_, v in ve.get("tau11_M4", {}).items():
        vr.append([f"Slope variance of {F.short(eng.lab[t_])} explained, M3 → M4", f"{100 * v:.1f}%" if v is not None and np.isfinite(v) else "—"])
    if vr:
        bc.append(dict(type="table", title="Proportional reduction in variance components", columns=["Measure", "Value"], rows=vr))
    if len(M) > 1:
        bc.append(_full_model_table(eng, R))
    bc.append(dict(type="figs", items=[dict(src=_png(F.fig_coef(eng, R, last)), caption=f"Fixed effects of Model {last[1:]} with confidence intervals")]))
    tabs.append(dict(id="cmp", title="Model comparison", blocks=bc))

    # ---- assumptions
    A = R["assumptions"]
    ba = [dict(type="chip", text=f"Assumption checks · Model {A['model'][1:]}"), _md(T["assumptions"])]
    figs = [dict(src=_png(F.fig_diagnostics(eng, R)), caption="Residual diagnostics", wide=True)]
    lf = F.fig_linearity(eng, R)
    if lf is not None:
        figs.append(dict(src=_png(lf), caption="Level-1 residuals against each continuous Level-1 predictor (linearity)", wide=True))
    ba.append(dict(type="figs", items=figs))
    row = []
    if A["vif"]:
        row.append(dict(type="table", title="Variance inflation factors", columns=["Predictor", "VIF"],
                        rows=[[F.short(k), num(v, 2)] for k, v in A["vif"].items()], note="VIF > 5 suggests problematic multicollinearity; interaction terms and group means usually have higher values."))
    if "loo_range" in A:
        row.append(dict(type="table", title="Leave-one-group-out influence", columns=["Coefficient", "Estimate", "Min", "Max", "Max |DFBETAS|"],
                        rows=[[F.short(k), num(v[2], 3), num(v[0], 3), num(v[1], 3), num(A["dfbetas_max"][k], 3)] for k, v in A["loo_range"].items()],
                        note=f"Cut-off 2/√J = {num(A['dfbetas_cut'], 3)}. Significance decisions changed by dropping one group: {', '.join(map(F.short, A['flips'])) or 'none'}."))
    if row:
        ba.append(dict(type="row", blocks=row))
    if A["n_outliers"]:
        ba.append(dict(type="details", title=f"Cases with |standardised residual| > 3 ({A['n_outliers']})",
                       blocks=[_table(A["outlier_rows"].round(3), digits=None)]))
    tabs.append(dict(id="asm", title="Assumptions", blocks=ba))

    return _out(dict(N=R["N"], J=R["J"], models=list(M), tabs=tabs, spec=S["spec"]))


def _plain(t):
    """Mini-markup -> text for HTML table cells (the browser renders md blocks itself)."""
    from .report import _cell_markup
    return _cell_markup(str(t))[0]


def _spec_table(spec, label=None):
    df = spec["df"]
    return dict(type="table", title=(f"{label}. " if label else "") + _plain(spec["title"]), note=_plain(spec.get("note") or "") or None,
                columns=[_plain(c) for c in df.columns], rows=[[_plain(v) if not isinstance(v, (int, float)) else v for v in r] for r in df.itertuples(index=False)],
                sections=list(spec.get("sections") or []), full=True)


def _hyp_blocks(eng, R, J):
    H = R["hypotheses"]
    nb = J.numbering(eng)
    sup = sum(1 for h in H if h.get("supported"))
    tested = sum(1 for h in H if h["verdict"] != "Not tested")
    out = [_metrics([("Hypotheses", str(len(H))), ("Supported", str(sup)), ("Not supported", str(tested - sup)), ("Not tested", str(len(H) - tested)),
                     ("Tests", "One-tailed" if eng.cfg.hyp_tails == "one" else "Two-tailed", "One-tailed p is used only for directional hypotheses whose estimate has the predicted sign." if eng.cfg.hyp_tails == "one" else None),
                     ("Tested in", "Final model" if eng.cfg.hyp_model == "final" else "Entry model", None if eng.cfg.hyp_model == "final" else "Each hypothesis is tested in the model where its effect first enters; the final-model estimate is also reported.")])]
    cards = []
    for h in H:
        kind = "ok" if h.get("supported") else ("warn" if h["verdict"] == "Not tested" else "no")
        cards.append(dict(id=h["id"], verdict=h["verdict"], kind=kind, statement=h["text"] or J.auto_statement(eng, h),
                          paragraph=J.hypothesis_paragraph(eng, h, f"Table {nb['models']}", lambda pr: f"Figure {R['probing'].index(pr) + 1}")))
    out.append(dict(type="hyp", items=cards))
    tb = J.hypothesis_table(eng)
    if tb:
        out.append(_spec_table(tb, f"Table {nb.get('hyp', '')}".strip()))
    figs = []
    for h in H:
        pr = h.get("probe")
        if pr is not None:
            figs.append(dict(src=_png(F.fig_cross(eng, R, pr)), caption=f"{h['id']}: simple slopes of {F.short(eng.lab.get(pr['x'], pr['x']))}", wide=True))
    if figs:
        out.append(dict(type="figs", items=figs))
    return out


def _writeup_blocks(eng, J):
    nb = J.numbering(eng)
    out = [dict(type="alert", kind="info", text="Journal-style text generated from your results, in the order used by the Word/PDF report. "
                "Copy it into your manuscript and edit it to your field's conventions; check every number against the tables.")]
    out.append(_md(J.method_strategy(eng), title="Method: Analytic strategy"))
    out.append(_spec_table(J.table_models(eng), f"Table {nb['models']}"))
    for sec, paras in J.writeup(eng):
        out.append(_md(paras, title=f"Results: {sec}"))
    return out


def _full_model_table(eng, R):
    M = R["models"]
    keys = list(M)
    terms = []
    for k in keys:
        for t in M[k]["table"].term:
            if t not in terms:
                terms.append(t)
    rows = []
    for t in terms:
        lab = "Intercept" if t == "Intercept" else F.short(eng.lab.get(t, t))
        r = [lab]
        for k in keys:
            tb = M[k]["table"].set_index("term")
            if t in tb.index:
                b, se, p = tb.loc[t, "b"], tb.loc[t, "se"], tb.loc[t, "p"]
                star = "***" if p < .001 else "**" if p < .01 else "*" if p < .05 else ""
                r.append(f"{num(b)}{star} ({num(se)})")
            else:
                r.append("")
        rows.append(r)
    rows.append(["Random part"] + [""] * len(keys))
    rows.append(["σ²"] + [num(M[k]["vc"]["sigma2"]) for k in keys])
    rows.append(["τ₀₀"] + [num(M[k]["vc"]["tau"]["Intercept"]) for k in keys])
    for t in eng.slope_terms:
        rows.append([f"τ₁₁ ({F.short(eng.lab[t])})"] + [num(M[k]["vc"]["tau"][t]) if t in M[k]["vc"]["tau"] else "" for k in keys])
    rows.append(["Deviance (ML)"] + [num(-2 * R["ml"][k]["llf"]) for k in keys])
    rows.append(["Marginal R²"] + [nolead(R["r2_ns"][k]["marginal"]) for k in keys])
    return dict(type="table", title="All models side by side", columns=["Term"] + [f"Model {k[1:]}" for k in keys], rows=rows,
                note="Unstandardised coefficients (REML) with standard errors in parentheses. * p < .05, ** p < .01, *** p < .001.", align="models")


# ----------------------------------------------------------------------------- downloads
def build_outputs(title, author, affiliation) -> dict:
    from .report import build_excel, build_pdf, build_report
    eng, R = S["eng"], S["R"]
    docx = build_report(eng, title=title, author=author, affiliation=affiliation)
    pdf = build_pdf(eng, title=title, author=author, affiliation=affiliation)
    xlsx = build_excel(eng)
    figs = {"Fig_variance_partition.png": F.fig_variance(R), "Fig_EB_group_means.png": F.fig_caterpillar(R),
            f"Fig_fixed_effects_{list(R['models'])[-1]}.png": F.fig_coef(eng, R, list(R["models"])[-1]), "Fig_residual_diagnostics.png": F.fig_diagnostics(eng, R)}
    for a in R["aggregation"]:
        if "rwg_table" in a:
            figs[f"Fig_rwg_{a['name']}.png"] = F.fig_rwg(a)
    if "M3" in R["models"]:
        for t in eng.slope_terms:
            figs[f"Fig_random_slopes_{t}.png"] = F.fig_random_slopes(eng, R, t)
    for pr in R["probing"]:
        wname = pr["w"][0].rsplit("_", 1)[0] if pr.get("cat") else pr["w"]
        figs[f"Fig_cross_level_{pr['x']}_x_{wname}.png"] = F.fig_cross(eng, R, pr)
    lf = F.fig_linearity(eng, R)
    if lf is not None:
        figs["Fig_linearity.png"] = lf
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        for nm, fg in figs.items():
            z.writestr(nm, F.to_png(fg))
    spec = json.dumps(S["spec"], indent=2, default=str).encode()
    return dict(docx=docx, pdf=pdf, xlsx=xlsx, figs=zb.getvalue(), spec=spec)


def app_info() -> str:
    return _out(dict(app=APP_NAME, developer=DEVELOPER, version=__version__))
