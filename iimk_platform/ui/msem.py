import re

import pandas as pd
import streamlit as st

from iimk_platform import sem_text
from iimk_platform import msem_report
from iimk_platform.examples import KONKAN_HYPOTHESES, KONKAN_ITEMS, konkan_msem_spec
from iimk_platform.lavaan_syntax import (IDENT, Factor, LevelSpec, MSEMSpec, SyntaxProblem, build_msem, check_identification,
                                         defined_descriptions, fmt_num, is_name, measurement_spec, screen_spec, validate_syntax)
from iimk_platform.rrunner import RJobError, run_r
from iimk_platform.ui import ai_panel
from iimk_platform.ui.common import fmt, need_data, need_r, numeric_cols, params_df, project, show_r_error, teach, teaching


def _empty_level():
    return {"factors": [], "regs": [], "covs": [], "zero": []}


def _state():
    ss = st.session_state
    ss.setdefault("msem", {"within": _empty_level(), "between": _empty_level(), "equal": [], "ctx": [], "ind": [], "mod": []})
    ss.msem.setdefault("mod", [])
    return ss.msem


def _from_spec(spec: MSEMSpec) -> dict:
    lv = lambda L: {"factors": [{"name": f.name, "items": list(f.items)} for f in L.factors], "regs": [{"y": y, "xs": list(xs)} for y, xs in L.regressions],
                    "covs": [list(c) for c in L.covariances], "zero": list(L.zero_residuals)}
    return {"within": lv(spec.within), "between": lv(spec.between), "equal": [list(x) for x in spec.equal_loadings],
            "ctx": [list(x) for x in spec.contextual], "ind": [list(x) for x in spec.indirect],
            "mod": [[a, x, xw, mm, y, list(v), []] for a, x, xw, mm, y, v in spec.moderated]}


def _to_spec(m: dict) -> MSEMSpec:
    lv = lambda L: LevelSpec(factors=[Factor(f["name"], f["items"]) for f in L["factors"] if f["items"]],
                             regressions=[(r["y"], r["xs"]) for r in L["regs"] if r["y"] and r["xs"]],
                             covariances=[tuple(c) for c in L["covs"] if c[0] != c[1]], zero_residuals=list(L["zero"]))
    return MSEMSpec(within=lv(m["within"]), between=lv(m["between"]), contextual=[tuple(x) for x in m["ctx"]],
                    indirect=[tuple(x) for x in m["ind"]], equal_loadings=[tuple(x) for x in m["equal"]],
                   moderated=[(e[0], e[1], e[2], e[3], e[4], list(e[5])) for e in m.get("mod", [])])


def _value_labels(m: dict) -> dict:
    return {i: list(e[6]) for i, e in enumerate(m.get("mod", []), 1) if len(e) > 6 and len(e[6]) == len(e[5]) and all(e[6])}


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
    a, b, c, e5 = st.columns(4)
    cl = a.selectbox("Cluster identifier", cols, index=cols.index(p.cluster) if p.cluster in cols else 0)
    est = b.selectbox("Estimator", ["MLR", "ML"], help="lavaan supports ML and robust MLR for two-level models with continuous indicators.")
    miss = c.selectbox("Missing data", ["listwise", "fiml"])
    kneed = set(sum(KONKAN_ITEMS.values(), [])) | {"SL_c", "WL_c", "SLxWL", "Workload_Pressure"}
    if e5.button("Load the Konkan Fresh case model", disabled=not kneed <= set(cols),
                 help="Moderated two-level mediation (two mediators, one Level-2 moderator). Needs the 'Konkan Fresh (MSEM-ready)' example data from Home."):
        sd = float(df.groupby(cl)["Workload_Pressure"].first().std()) if cl in cols else None
        st.session_state.msem = _from_spec(konkan_msem_spec(sd))
        for e in st.session_state.msem["mod"]:
            e[6] = ["low workload pressure (−1 SD)", "high workload pressure (+1 SD)"]
        st.session_state.msem_hyp = [dict(h) for h in KONKAN_HYPOTHESES]
        st.session_state.msem_ver = st.session_state.get("msem_ver", 0) + 1
        st.rerun()
    mc_reps = st.number_input("Monte Carlo draws for confidence intervals of indirect and conditional effects (0 = delta method only)",
                              0, 100000, 20000, 5000, help="Draws use a fixed seed (20261230) and are identical in the Studio and on the website, so the intervals are reproducible.")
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
        st.caption("Two or more indirect effects with the same x and y at one level also get their total and pairwise contrasts.")
        st.markdown("**Moderated mediation** (first stage: the moderator changes the x → m path; give the x × moderator product term "
                    "as a predictor of m, then the moderator values at which to report conditional indirect effects)")
        teach("The **index of moderated mediation** is (x × w → m) × (m → y): how much the indirect effect changes per unit of the moderator. "
              "If its confidence interval excludes zero, the indirect effect depends on the moderator. Create the product term on the Data page "
              "(centre x and w first; for a Level-2 moderator, centre over clusters).")
        for i, me in enumerate(m["mod"]):
            while len(me) < 7:
                me.append([])
            q = st.columns([1, 2, 2, 2, 2, 3, 3, 1])
            me[0] = q[0].selectbox("Level", ["1", "2"], index=0 if me[0] == "1" else 1, key=f"mo0{ver}_{i}")
            L = m["within"] if me[0] == "1" else m["between"]
            nm = [f["name"] for f in L["factors"]] + nums
            for k, lab in ((1, "x"), (2, "x × w"), (3, "m"), (4, "y")):
                me[k] = q[k].selectbox(lab, nm, index=nm.index(me[k]) if me[k] in nm else 0, key=f"mo{k}{ver}_{i}")
            txt = q[5].text_input("Moderator values (centred)", ", ".join(fmt_num(v) for v in me[5]), key=f"mo5{ver}_{i}",
                                  help="Comma-separated, on the centred moderator's scale, e.g. −1 SD and +1 SD.")
            try:
                me[5] = [float(t) for t in txt.replace("−", "-").split(",") if t.strip()]
            except ValueError:
                st.error("Moderator values must be numbers separated by commas.")
            lt = q[6].text_input("Value labels (optional)", ", ".join(me[6]), key=f"mo6{ver}_{i}", help="One label per value, comma-separated, e.g. low workload (−1 SD), high workload (+1 SD). Used in tables and the report.")
            me[6] = [t.strip() for t in lt.split(",") if t.strip()]
            if q[7].button("✕", key=f"mox{ver}_{i}"):
                m["mod"].pop(i); st.rerun()
        if st.button("➕ Moderated mediation"):
            m["mod"].append(["2", "", "", "", "", [-1.0, 1.0], []]); st.rerun()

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
    for lvl, x, xw, mm, y, vals in spec.moderated:
        L = spec.within if lvl == "1" else spec.between
        paths = {(yy, xx) for yy, xs in L.regressions for xx in xs}
        need = [(mm, x), (mm, xw), (y, mm)]
        if not all(n in paths for n in need):
            probs.append(f"Moderated mediation {x} → {mm} → {y} needs the paths {mm} ← {x}, {mm} ← {xw} and {y} ← {mm} at level {lvl}.")
        if not vals:
            probs.append(f"Give at least one moderator value for {x} → {mm} → {y}.")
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
        payload = dict(model=model, cluster=cl, estimator=est, missing=miss, mc_reps=int(mc_reps), mc_seed=20261230)
        ms = measurement_spec(spec)
        if ms is not None and model.strip() == build_msem(spec).strip():   # hand-edited syntax: no automatic measurement model
            payload["measurement_model"] = build_msem(ms)
        payload["screen"] = screen_spec(spec, list(df.columns))
        try:
            with st.spinner("Estimating the two-level model with lavaan (this can take a minute)…"):
                r = run_r("msem", payload, df[used])
            meta = {"defined_labels": defined_descriptions(spec, _value_labels(m)), "data_summary": msem_report.data_summary(df[used], cl, model)}
            rec = p.add_result("msem", "Two-level SEM", {**payload, "builder": m, **meta}, f"lavaan {r['lavaan_version']}", r, r.get("warnings"), df[used])
            rec.hypotheses = [dict(h) for h in st.session_state.get("msem_hyp", [])]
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
        chk = sem_text.screening_checks(r)
        if chk:
            n_ok = sum(c["status"] == "ok" for c in chk)
            st.markdown(f"**Data screening and assumption checks** — {n_ok} of {len(chk)} met")
            icon = {"ok": "✅ met", "warn": "⚠️ check", "fail": "❌ not met"}
            st.table(pd.DataFrame([{"Check": c["check"], "Result": c["result"], "Criterion": c["criterion"], "Status": icon[c["status"]]} for c in chk]))
        for s in sem_text.msem_text(r, rec.spec.get("defined_labels")):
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
        de = sem_text.defined_table(r, rec.spec.get("defined_labels"))
        if de:
            st.markdown("**Contextual, indirect, conditional indirect effects and index of moderated mediation**")
            st.dataframe(pd.DataFrame(de)[[c for c in de[0] if not c.startswith("_")]], hide_index=True, width="stretch")
            if r.get("mc_ci"):
                st.caption(f"Monte Carlo 95% CIs: {r['mc_ci']['reps']:,} draws, seed {r['mc_ci']['seed']}. "
                           "Delta-method CIs are shown for comparison; prefer the Monte Carlo interval for products of coefficients.")
        if r.get("icc"):
            st.markdown("**Intraclass correlations of the observed variables**")
            st.dataframe(pd.DataFrame([{"Variable": k, "ICC": fmt(v)} for k, v in r["icc"].items()]), hide_index=True)
        _hypotheses(rec)
        st.download_button("Publication-ready report (Word, APA 7)", msem_report.build_docx(rec, p, {"lavaan": r.get("lavaan_version"), "R engine": rec.engine}),
                           file_name=f"{rec.id}_report.docx", type="primary",
                           help="Method, results write-up, hypothesis tests and APA tables (descriptives and ICCs, fit, loadings by level, paths, indirect and conditional effects with Monte Carlo CIs).")
        st.download_button("Download reproducible R script", sem_text.r_script_lavaan(rec.spec["model"], "data.csv",
                           {"cluster": rec.spec["cluster"], "estimator": rec.spec["estimator"], "missing": "ml" if rec.spec["missing"] == "fiml" else "listwise"}, True).encode(),
                           file_name=f"{rec.id}.R")
        ai_panel.panel(rec, "Two-level structural equation model (lavaan). Model:\n" + rec.spec["model"])


def _hypotheses(rec):
    """Hypotheses linked to estimates; support is judged from the intervals, never set by hand."""
    st.markdown("**Hypotheses** (link each to the parameter that tests it; supported = 95% interval excludes zero in the expected direction)")
    opts = msem_report.hyp_options(rec.output, rec.spec.get("defined_labels") or {})
    keys = list(opts)
    rows = pd.DataFrame(rec.hypotheses or [], columns=["code", "text", "param", "dir"])
    ed = st.data_editor(rows, num_rows="dynamic", hide_index=True, width="stretch", key=f"hyp_{rec.id}",
                        column_config={"code": st.column_config.TextColumn("Label", width="small"),
                                       "text": st.column_config.TextColumn("Statement", width="large"),
                                       "param": st.column_config.SelectboxColumn("Tested by", options=keys, width="medium",
                                                                                 help="Path ('~|level|outcome|predictor') or defined effect (':=|name')"),
                                       "dir": st.column_config.SelectboxColumn("Sign", options=["+", "-", "0"], width="small")})
    rec.hypotheses = [{k: ("" if v is None or v != v else v) for k, v in h.items()} for h in ed.to_dict("records")]
    ev = [(h, msem_report.hyp_eval(rec.output, h)) for h in rec.hypotheses]
    shown = [{"Hypothesis": h["code"], "Tested by": opts.get(h["param"], h["param"]), "Estimate and interval": e["evidence"],
              "Result": "✅ Supported" if e["ok"] else "❌ Not supported"} for h, e in ev if e]
    if shown:
        st.table(pd.DataFrame(shown))
