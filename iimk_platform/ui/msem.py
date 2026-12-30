import re

import pandas as pd
import streamlit as st

from iimk_platform import sem_text
from iimk_platform.examples import sahya_msem_spec
from iimk_platform.lavaan_syntax import (IDENT, Factor, LevelSpec, MSEMSpec, SyntaxProblem, build_msem, check_identification,
                                         is_name, validate_syntax)
from iimk_platform.rrunner import RJobError, run_r
from iimk_platform.ui import ai_panel
from iimk_platform.ui.common import fmt, need_data, need_r, numeric_cols, params_df, project, show_r_error, teach, teaching


def _empty_level():
    return {"factors": [], "regs": [], "covs": [], "zero": []}


def _state():
    ss = st.session_state
    ss.setdefault("msem", {"within": _empty_level(), "between": _empty_level(), "equal": [], "ctx": [], "ind": []})
    return ss.msem


def _from_spec(spec: MSEMSpec) -> dict:
    lv = lambda L: {"factors": [{"name": f.name, "items": list(f.items)} for f in L.factors], "regs": [{"y": y, "xs": list(xs)} for y, xs in L.regressions],
                    "covs": [list(c) for c in L.covariances], "zero": list(L.zero_residuals)}
    return {"within": lv(spec.within), "between": lv(spec.between), "equal": [list(x) for x in spec.equal_loadings],
            "ctx": [list(x) for x in spec.contextual], "ind": [list(x) for x in spec.indirect]}


def _to_spec(m: dict) -> MSEMSpec:
    lv = lambda L: LevelSpec(factors=[Factor(f["name"], f["items"]) for f in L["factors"] if f["items"]],
                             regressions=[(r["y"], r["xs"]) for r in L["regs"] if r["y"] and r["xs"]],
                             covariances=[tuple(c) for c in L["covs"] if c[0] != c[1]], zero_residuals=list(L["zero"]))
    return MSEMSpec(within=lv(m["within"]), between=lv(m["between"]), contextual=[tuple(x) for x in m["ctx"]],
                    indirect=[tuple(x) for x in m["ind"]], equal_loadings=[tuple(x) for x in m["equal"]])


def _level_editor(L: dict, key: str, cols: list[str]):
    st.markdown("**Factors**")
    for i, f in enumerate(L["factors"]):
        a, b, c = st.columns([2, 7, 1])
        f["name"] = a.text_input("Name", f["name"], key=f"{key}fn{i}")
        f["items"] = b.multiselect("Indicators", cols, default=[x for x in f["items"] if x in cols], key=f"{key}fi{i}")
        if c.button("✕", key=f"{key}fx{i}"):
            L["factors"].pop(i); st.rerun()
    if st.button("➕ Factor", key=f"{key}fa"):
        L["factors"].append({"name": f"{'F' if key.startswith('w') else 'B'}{len(L['factors']) + 1}{key[0]}", "items": []}); st.rerun()
    names = [f["name"] for f in L["factors"]] + cols
    st.markdown("**Regressions** (outcome ← predictors)")
    for i, r in enumerate(L["regs"]):
        a, b, c = st.columns([2, 7, 1])
        r["y"] = a.selectbox("Outcome", names, index=names.index(r["y"]) if r["y"] in names else 0, key=f"{key}ry{i}")
        r["xs"] = b.multiselect("Predictors", [n for n in names if n != r["y"]], default=[x for x in r["xs"] if x in names], key=f"{key}rx{i}")
        if c.button("✕", key=f"{key}rr{i}"):
            L["regs"].pop(i); st.rerun()
    if st.button("➕ Regression", key=f"{key}ra"):
        L["regs"].append({"y": names[0] if names else "", "xs": []}); st.rerun()
    st.markdown("**Covariances**")
    for i, cv in enumerate(L["covs"]):
        a, b, c = st.columns([4, 4, 1])
        cv[0] = a.selectbox("Variable", names, index=names.index(cv[0]) if cv[0] in names else 0, key=f"{key}ca{i}")
        cv[1] = b.selectbox("with", names, index=names.index(cv[1]) if cv[1] in names else 0, key=f"{key}cb{i}")
        if c.button("✕", key=f"{key}cx{i}"):
            L["covs"].pop(i); st.rerun()
    if st.button("➕ Covariance", key=f"{key}cadd"):
        L["covs"].append([names[0], names[0]] if names else ["", ""]); st.rerun()
    if key.startswith("b"):
        ind = sorted({x for f in L["factors"] for x in f["items"]})
        L["zero"] = st.multiselect("Fix between-level residual variances at zero (only with a reason, e.g. a near-zero or negative estimate)",
                                   ind, default=[x for x in L["zero"] if x in ind], key=f"{key}zero")


def page():
    st.title("Multilevel structural equation model (two-level SEM)")
    teach("A **two-level SEM** splits every observed variable into a within-cluster part and a between-cluster part and fits a "
          "separate model to each (latent decomposition). Within-level factors describe differences between individuals in the same "
          "cluster; between-level factors describe differences between clusters. Unlike HLM with observed composites, measurement "
          "error is modelled at both levels. Indicators need between-cluster variance (see their ICCs), and between-level results rest "
          "on the number of clusters (often 50+ recommended).")
    df = need_data()
    if df is None or not need_r("msem_two_level"):
        return
    p = project()
    m = _state()
    cols = list(df.columns)
    a, b, c, d = st.columns(4)
    cl = a.selectbox("Cluster identifier", cols, index=cols.index(p.cluster) if p.cluster in cols else 0)
    est = b.selectbox("Estimator", ["MLR", "ML"], help="lavaan supports ML and robust MLR for two-level models with continuous indicators.")
    miss = c.selectbox("Missing data", ["listwise", "fiml"])
    need = set(["SE1", "SE2", "SE3", "SE4r", "CC1", "CC2", "CC3r", "CC4", "Target", "Coaching"])
    if d.button("Load the Sahya teaching model", disabled=not need <= set(cols),
                help="Needs the 'Sahya FinServ (MSEM-ready)' example data from Home."):
        st.session_state.msem = _from_spec(sahya_msem_spec())
        st.session_state.msem_ver = st.session_state.get("msem_ver", 0) + 1   # fresh widgets that show the loaded model
        st.rerun()
    nums = [x for x in numeric_cols(df) if x != cl]
    tw, tb, tx = st.tabs(["Level 1 · within clusters", "Level 2 · between clusters", "Cross-level: equal loadings, contextual and indirect effects"])
    ver = st.session_state.get("msem_ver", 0)
    with tw:
        _level_editor(m["within"], f"w{ver}_", nums)
    with tb:
        _level_editor(m["between"], f"b{ver}_", nums)
    with tx:
        wf = [f["name"] for f in m["within"]["factors"]]
        bf = [f["name"] for f in m["between"]["factors"]]
        teach("**Equal loadings across levels** (cross-level invariance) give the within and between factors the same metric. "
              "This is needed before a contextual effect (between − within) can be interpreted.")
        for i, e in enumerate(m["equal"]):
            x, y, z = st.columns([4, 4, 1])
            e[0] = x.selectbox("Within factor", wf, index=wf.index(e[0]) if e[0] in wf else 0, key=f"eq0{ver}_{i}")
            e[1] = y.selectbox("Between factor", bf, index=bf.index(e[1]) if e[1] in bf else 0, key=f"eq1{ver}_{i}")
            if z.button("✕", key=f"eqx{ver}_{i}"):
                m["equal"].pop(i); st.rerun()
        if wf and bf and st.button("➕ Equal loadings"):
            m["equal"].append([wf[0], bf[0]]); st.rerun()
        regw = [f"{r['y']} ← {x}" for r in m["within"]["regs"] for x in r["xs"]]
        regb = [f"{r['y']} ← {x}" for r in m["between"]["regs"] for x in r["xs"]]
        st.markdown("**Contextual effects** (between-level path minus the matching within-level path)")
        for i, cx in enumerate(m["ctx"]):
            x, y, z = st.columns([4, 4, 1])
            w = x.selectbox("Within path", regw, index=regw.index(f"{cx[0]} ← {cx[1]}") if f"{cx[0]} ← {cx[1]}" in regw else 0, key=f"cx0{ver}_{i}")
            bb = y.selectbox("Between path", regb, index=regb.index(f"{cx[2]} ← {cx[3]}") if f"{cx[2]} ← {cx[3]}" in regb else 0, key=f"cx1{ver}_{i}")
            if w and bb:
                m["ctx"][i] = w.split(" ← ") + bb.split(" ← ")
            if z.button("✕", key=f"cxx{ver}_{i}"):
                m["ctx"].pop(i); st.rerun()
        if regw and regb and st.button("➕ Contextual effect"):
            m["ctx"].append(regw[0].split(" ← ") + regb[0].split(" ← ")); st.rerun()
        st.markdown("**Indirect effects** (x → m → y at one level; delta-method standard errors)")
        for i, ie in enumerate(m["ind"]):
            q = st.columns([1, 3, 3, 3, 1])
            ie[0] = q[0].selectbox("Level", ["1", "2"], index=0 if ie[0] == "1" else 1, key=f"in0{ver}_{i}")
            L = m["within"] if ie[0] == "1" else m["between"]
            nm = [f["name"] for f in L["factors"]] + nums
            ie[1] = q[1].selectbox("x", nm, index=nm.index(ie[1]) if ie[1] in nm else 0, key=f"in1{ver}_{i}")
            ie[2] = q[2].selectbox("m", nm, index=nm.index(ie[2]) if ie[2] in nm else 0, key=f"in2{ver}_{i}")
            ie[3] = q[3].selectbox("y", nm, index=nm.index(ie[3]) if ie[3] in nm else 0, key=f"in3{ver}_{i}")
            if q[4].button("✕", key=f"inx{ver}_{i}"):
                m["ind"].pop(i); st.rerun()
        if st.button("➕ Indirect effect"):
            m["ind"].append(["2", "", "", ""]); st.rerun()

    spec = _to_spec(m)
    probs = []
    for f in spec.within.factors + spec.between.factors:
        if not is_name(f.name):
            probs.append(f"Factor name '{f.name}' is not valid (letters, digits, _ and . only; start with a letter).")
    for n in check_identification(spec.within.factors + spec.between.factors):
        st.warning(n)
    try:
        model = build_msem(spec) if (spec.within.factors or spec.within.regressions) else ""
    except SyntaxProblem as e:
        model, probs = "", probs + [str(e)]
    for i in spec.indirect:
        L = spec.within if i[0] == "1" else spec.between
        paths = {(y, x) for y, xs in L.regressions for x in xs}
        if (i[2], i[1]) not in paths or (i[3], i[2]) not in paths:
            probs.append(f"Indirect effect {i[1]} → {i[2]} → {i[3]} needs both paths ({i[2]} ← {i[1]} and {i[3]} ← {i[2]}) at level {i[0]}.")
    st.subheader("Model syntax")
    if not teaching():
        model = st.text_area("lavaan two-level syntax (editable in research mode; validated before it runs)", model, height=260)
    else:
        st.code(model or "# build the model above", language="text")
    if model:
        probs += validate_syntax(model, set(df.columns), two_level=True)
    else:
        probs.append("Build at least a within-level model.")
    for pr in probs:
        st.error(pr)
    if st.button("Run the two-level SEM", type="primary", disabled=bool(probs)):
        used = sorted({t for t in re.findall(IDENT, model) if t in df.columns} | {cl})
        payload = dict(model=model, cluster=cl, estimator=est, missing=miss)
        try:
            with st.spinner("Estimating the two-level model with lavaan (this can take a minute)…"):
                r = run_r("msem", payload, df[used])
            rec = p.add_result("msem", "Two-level SEM", {**payload, "builder": m}, f"lavaan {r['lavaan_version']}", r, r.get("warnings"), df[used])
            st.session_state.last["msem"] = rec.id
        except RJobError as e:
            show_r_error(e)
    rid = st.session_state.last.get("msem")
    if rid and rid in p.results:
        rec = p.results[rid]
        r = rec.output
        st.divider()
        st.subheader(f"Results · {rec.id}")
        (st.success if r["admissible"] else st.error)("Admissible solution." if r["admissible"] else "Not admissible: a variance is negative or a correlation exceeds 1. Resolve before interpreting.")
        for w in r.get("warnings", []):
            st.warning(w)
        for s in sem_text.msem_text(r):
            st.markdown("• " + s)
        mm = st.columns(5)
        mm[0].metric("Individuals", r["nobs"]); mm[1].metric("Clusters", r["nclusters"])
        cs = r.get("cluster_size") or {}
        mm[2].metric("Cluster size", f"{cs.get('min', '—')}–{cs.get('max', '—')}")
        mm[3].metric("SRMR within", fmt(r["fit"].get("srmr_within"))); mm[4].metric("SRMR between", fmt(r["fit"].get("srmr_between")))
        st.markdown("**Fit indices**")
        st.dataframe(pd.DataFrame([(k, fmt(v)) for k, v in r["fit"].items()], columns=["Index", "Value"]), hide_index=True, width="stretch")
        for lvl, lab in ((1, "Level 1 · within clusters"), (2, "Level 2 · between clusters")):
            st.markdown(f"**{lab}: loadings and structural paths**")
            st.dataframe(params_df(r["params"], ("=~", "~"), lvl), hide_index=True, width="stretch")
            with st.expander(f"{lab}: variances, covariances and intercepts"):
                st.dataframe(params_df(r["params"], ("~~", "~1"), lvl), hide_index=True, width="stretch")
        dp = params_df(r["params"], (":=",))
        if not dp.empty:
            st.markdown("**Contextual and indirect effects** (defined parameters; delta-method standard errors)")
            st.dataframe(dp, hide_index=True, width="stretch")
        if r.get("icc"):
            st.markdown("**Intraclass correlations of the observed variables**")
            st.dataframe(pd.DataFrame([{"Variable": k, "ICC": fmt(v)} for k, v in r["icc"].items()]), hide_index=True)
        st.download_button("Download reproducible R script", sem_text.r_script_lavaan(rec.spec["model"], "data.csv",
                           {"cluster": rec.spec["cluster"], "estimator": rec.spec["estimator"], "missing": "ml" if rec.spec["missing"] == "fiml" else "listwise"}, True).encode(),
                           file_name=f"{rec.id}.R")
        ai_panel.panel(rec, "Two-level structural equation model (lavaan). Model:\n" + rec.spec["model"])
