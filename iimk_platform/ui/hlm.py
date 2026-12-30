import json

import numpy as np
import pandas as pd
import streamlit as st

from iimk_platform import hlm_bridge, render, sem_text
from iimk_platform.rrunner import RJobError, run_r
from iimk_platform.ui import ai_panel
from iimk_platform.ui.common import (between_only, fmt, fmt_p, json_bytes, need_data, need_r, numeric_cols, project, r_caps,
                                     show_r_error, teach, teaching)

HYP_TYPES = {"l1": "Level-1 effect", "l2": "Level-2 effect", "between": "Between-group effect", "slope_var": "Slope varies across groups",
             "cross": "Cross-level interaction"}


def _is_cat(s: pd.Series) -> bool:
    return (not pd.api.types.is_numeric_dtype(s)) or s.nunique(dropna=True) <= 2


def _linear(df: pd.DataFrame):
    p = project()
    ss = st.session_state
    teach("**The model-building sequence.** Model 0 (null) splits the variance into within- and between-cluster parts (ICC). "
          "Model 1 adds Level-1 predictors, Model 2 Level-2 predictors, Model 3 lets a Level-1 slope vary across clusters, and "
          "Model 4 explains that variation with a cross-level interaction. The engine fits only the models your specification needs, "
          "on one common sample, so models are comparable.")
    with st.expander("Load a saved specification (JSON from this studio or the browser edition)"):
        up = st.file_uploader("Specification file", type=["json"], key="specup")
        if up is not None and st.button("Use this specification"):
            ss.hlm_spec_loaded = json.loads(up.getvalue())
            ss.hlm_ver = ss.get("hlm_ver", 0) + 1     # fresh widgets so the loaded values are shown
            st.success("Specification loaded; review it below and run.")
    loaded = ss.get("hlm_spec_loaded") or {}
    ver = ss.get("hlm_ver", 0)
    cols = list(df.columns)
    cl_default = loaded.get("group") or p.cluster or cols[0]
    c1, c2, c3 = st.columns(3)
    group = c1.selectbox("Cluster identifier (Level 2)", cols, index=cols.index(cl_default) if cl_default in cols else 0, key=f"w{ver}_group")
    nums = [c for c in numeric_cols(df) if c != group]
    out_default = loaded.get("outcome") if loaded.get("outcome") in nums else (nums[0] if nums else None)
    outcome = c2.selectbox("Outcome (continuous)", nums, index=nums.index(out_default) if out_default in nums else 0, key=f"w{ver}_outcome")
    glabel = c3.text_input("Name of one cluster (for reports)", loaded.get("group_label") or (p.cluster or "Group").replace("_ID", "").replace("_", " "))
    l2cols = [c for c in between_only(df, group) if c != outcome]
    l1cols = [c for c in cols if c not in l2cols and c not in (group, outcome)]

    st.markdown("**Level-1 predictors**")
    l1_default = [v["name"] for v in loaded.get("l1", []) if v["name"] in l1cols]
    l1sel = st.multiselect("Predictors that vary within clusters", l1cols, default=l1_default, key=f"w{ver}_l1sel")
    l1 = []
    for v in l1sel:
        prev = next((x for x in loaded.get("l1", []) if x["name"] == v), {})
        cat = _is_cat(df[v])
        with st.container(border=True):
            a, b, c, d = st.columns([2, 2, 2, 2])
            kind = a.selectbox(f"{v}: type", ["continuous", "categorical"], index=1 if prev.get("kind", "categorical" if cat else "continuous") == "categorical" else 0, key=f"k1{ver}_{v}")
            if kind == "continuous":
                cen = b.selectbox("Centring", ["cwc", "gmc", "none"], index=["cwc", "gmc", "none"].index(prev.get("center", "cwc")), key=f"c1{ver}_{v}",
                                  format_func={"cwc": "within cluster (CWC)", "gmc": "grand mean (GMC)", "none": "none (raw)"}.get)
                gm = c.checkbox("Add cluster mean (between effect)", prev.get("add_group_mean", cen == "cwc"), key=f"g1{ver}_{v}")
                l1.append(dict(name=v, kind=kind, center=cen, add_group_mean=gm, label=d.text_input("Label", prev.get("label", v), key=f"l1{ver}_{v}")))
            else:
                levels = sorted(df[v].dropna().astype(str).unique().tolist())
                ref = b.selectbox("Reference category", levels, index=levels.index(str(prev["reference"])) if str(prev.get("reference")) in levels else 0, key=f"r1{ver}_{v}")
                l1.append(dict(name=v, kind=kind, reference=ref, label=d.text_input("Label", prev.get("label", v), key=f"l1{ver}_{v}")))

    st.markdown("**Level-2 predictors**")
    l2_default = [v["column"] for v in loaded.get("l2", []) if v.get("source", "group") == "group" and v.get("column") in l2cols]
    l2sel = st.multiselect("Cluster-level variables (constant within each cluster)", l2cols, default=l2_default, key=f"w{ver}_l2sel")
    l2 = []
    for v in l2sel:
        prev = next((x for x in loaded.get("l2", []) if x.get("column") == v), {})
        cat = _is_cat(df[v])
        with st.container(border=True):
            a, b, c = st.columns(3)
            kind = a.selectbox(f"{v}: type", ["continuous", "categorical"], index=1 if prev.get("kind", "categorical" if cat else "continuous") == "categorical" else 0, key=f"k2{ver}_{v}")
            if kind == "continuous":
                cen = b.selectbox("Centring", ["gmc", "none"], index=0 if prev.get("center", "gmc") == "gmc" else 1, key=f"c2{ver}_{v}")
                l2.append(dict(name=v, source="group", column=v, kind=kind, center=cen, label=c.text_input("Label", prev.get("label", v), key=f"l2{ver}_{v}")))
            else:
                levels = sorted(df[v].dropna().astype(str).unique().tolist())
                ref = b.selectbox("Reference category", levels, index=levels.index(str(prev["reference"])) if str(prev.get("reference")) in levels else 0, key=f"r2{ver}_{v}")
                l2.append(dict(name=v, source="group", column=v, kind=kind, reference=ref, label=c.text_input("Label", prev.get("label", v), key=f"l2{ver}_{v}")))
    aggp = [x for x in loaded.get("l2", []) if x.get("source") == "aggregate"]
    agg_sel = st.multiselect("Cluster means of individual-level variables (aggregated constructs)", [c for c in numeric_cols(df) if c in l1cols],
                             default=[x["column"] for x in aggp if x.get("column") in l1cols], key=f"w{ver}_aggsel")
    for v in agg_sel:
        prev = next((x for x in aggp if x.get("column") == v), {})
        with st.container(border=True):
            a, b, c = st.columns(3)
            nm = a.text_input(f"Name for the cluster mean of {v}", prev.get("name", f"{v}_grp"), key=f"an{ver}_{v}")
            items = b.multiselect("Items for r_wg(J)/AD (optional)", numeric_cols(df), default=[i for i in prev.get("items", []) if i in df.columns], key=f"ai{ver}_{v}")
            A = c.number_input("Response options (A)", 2, 11, int(prev.get("scale_points") or 5), key=f"aa{ver}_{v}")
            l2.append(dict(name=nm, source="aggregate", column=v, kind="continuous", center="gmc", items=items, scale_points=int(A) if items else None,
                           label=prev.get("label", f"{v} (cluster mean)")))

    st.markdown("**Random slopes and cross-level interactions**")
    cont1 = [v["name"] for v in l1 if v["kind"] == "continuous"]
    slopes = st.multiselect("Let these Level-1 slopes vary across clusters", cont1, default=[s for s in loaded.get("random_slopes", []) if s in cont1], key=f"w{ver}_slopes")
    l2names = [v["name"] for v in l2]
    pairs_all = [f"{a} × {b}" for a in slopes for b in l2names]
    pairs_def = [f"{a} × {b}" for a, b in loaded.get("cross_level", []) if f"{a} × {b}" in pairs_all]
    pairs = st.multiselect("Cross-level interactions (Level-1 slope × Level-2 moderator)", pairs_all, default=pairs_def, key=f"w{ver}_pairs")
    cross = [p_.split(" × ") for p_ in pairs]

    with st.expander("Hypotheses (optional)"):
        teach("State hypotheses before looking at the results. Each is tested on the model where its effect first enters.")
        hyps = [dict(h) for h in loaded.get("hypotheses", [])]
        if not teaching():
            txt = st.text_area("Hypotheses as JSON (same format as saved specifications)", json.dumps(hyps, indent=1), height=150)
            try:
                hyps = json.loads(txt or "[]")
            except json.JSONDecodeError as e:
                st.error(f"Not valid JSON: {e}")
        n = st.number_input("Add hypotheses here", 0, 12, 0)
        for k in range(int(n)):
            a, b, c, d = st.columns(4)
            t = a.selectbox(f"H{len(hyps) + 1} type", list(HYP_TYPES), format_func=HYP_TYPES.get, key=f"ht{ver}_{k}")
            cand = [v["name"] for v in l2] if t == "l2" else (slopes if t in ("slope_var", "cross") else [v["name"] for v in l1])
            if not cand:
                st.caption("No predictor of this kind in the model yet.")
                continue
            pr = b.selectbox("Predictor", cand, key=f"hp{ver}_{k}")
            h = dict(id=f"H{len(hyps) + 1}", type=t, predictor=pr)
            if t != "slope_var":
                h["direction"] = c.selectbox("Direction", ["positive", "negative", "nonzero"], key=f"hd{ver}_{k}")
            else:
                h["direction"] = "nonzero"
            src = next((v for v in l1 + l2 if v["name"] == pr), {})
            if t in ("l1", "l2") and src.get("kind") == "categorical":
                lv = [x for x in sorted(df[src.get("column", pr)].dropna().astype(str).unique()) if x != str(src.get("reference"))]
                h["level"] = d.selectbox("Category (vs reference)", lv, key=f"hl{ver}_{k}")
            if t == "cross":
                mods = [b_ for a_, b_ in cross if a_ == pr]
                if not mods:
                    st.caption("Add the cross-level interaction first.")
                    continue
                h["moderator"] = d.selectbox("Moderator", mods, key=f"hm{ver}_{k}")
                msrc = next((v for v in l2 if v["name"] == h["moderator"]), {})
                if msrc.get("kind") == "categorical":
                    h["mod_level"] = st.selectbox("Moderator category (vs reference)", [x for x in sorted(df[msrc["column"]].dropna().astype(str).unique()) if x != str(msrc.get("reference"))], key=f"hml{ver}_{k}")
            hyps.append(h)

    with st.expander("Estimation options", expanded=not teaching()):
        a, b, c, d = st.columns(4)
        alpha = a.selectbox("α", [0.05, 0.01, 0.10], index=0)
        boot = b.number_input("Bootstrap draws (ICC interval)", 0, 5000, int(loaded.get("bootstrap", 1000)), step=100)
        infl = c.checkbox("Leave-one-cluster-out influence", bool(loaded.get("influence", True)))
        recov = d.selectbox("Random-effect covariance", ["unstructured", "diagonal"])
        e, f, g = st.columns(3)
        mingrp = e.number_input("Minimum cluster size", 1, 50, int(loaded.get("min_group_size", 1)))
        seed = f.number_input("Random seed", 0, 10 ** 6, int(loaded.get("seed", 2026)))
        ddf = g.selectbox("Small-sample tests for the final model (R)", ["Satterthwaite", "Kenward-Roger", "None (Wald z only)"])
        st.caption("Estimates: REML. Deviance tests between models with different fixed effects: ML. Variance-component tests: 50:50 χ² mixture (boundary). "
                   "The engine's own p-values are Wald z; with few clusters prefer the Satterthwaite or Kenward–Roger results.")
    spec = dict(group=group, outcome=outcome, outcome_label=loaded.get("outcome_label") or outcome, group_label=glabel, l1=l1, l2=l2,
                random_slopes=slopes, cross_level=cross, re_cov=recov, alpha=alpha, bootstrap=int(boot), seed=int(seed),
                min_group_size=int(mingrp), influence=infl, hypotheses=hyps, hyp_tails=loaded.get("hyp_tails", "two"))
    vstate = hlm_bridge.new_state()          # validation only; the fitted state below is kept between reruns
    hlm_bridge.set_data(vstate, df, p.current.label)
    errs = hlm_bridge.validate(vstate, spec)
    state = ss.hlm_state
    for e in errs:
        st.error(e)
    c1, c2 = st.columns(2)
    c2.download_button("Save specification (JSON)", json.dumps(spec, indent=2).encode(), file_name="mlm_model_spec.json")
    if c1.button("Run the multilevel models", type="primary", disabled=bool(errs)):
        bar = st.progress(0.0, "Starting…")
        hlm_bridge.set_data(state, df, p.current.label)
        ss.pop("hlm_files", None)
        try:
            res = hlm_bridge.run(state, spec, progress=lambda f_, m: bar.progress(min(max(f_, 0.0), 1.0), m))
            bar.empty()
            R = state["R"]
            out = hlm_bridge.verified_summary(R)
            rec = p.add_result("hlm", f"HLM: {outcome} by {group}", spec, "mlm_engine (statsmodels MixedLM)", out, R.get("warnings"), df)
            ss.last["hlm"] = rec.id
            ss.hlm_view = res
            ss.hlm_state_snapshot = rec.id
            if ddf != "None (Wald z only)" and r_caps().get("features", {}).get("lmm_satterthwaite"):
                last = list(R["models"])[-1]
                d_, info = hlm_bridge.design_for_r(state, last)
                try:
                    rr = run_r("lmer_inference", {**info, "ddf": ddf}, d_)
                    rr["model"] = last
                    rec2 = p.add_result("hlm_inference", f"{ddf} tests for {last}", {**info, "ddf": ddf, "model": last},
                                        f"lme4 {rr['versions']['lme4']} + lmerTest {rr['versions']['lmerTest']}", rr, rr.get("warnings"), d_)
                    ss.last["hlm_inf"] = rec2.id
                except RJobError as e:
                    show_r_error(e)
        except Exception as e:  # noqa: BLE001
            bar.empty()
            st.error(f"The analysis failed: {e}")
    rid = ss.last.get("hlm")
    if rid and rid in p.results and ss.get("hlm_view"):
        rec = p.results[rid]
        st.divider()
        st.subheader(f"Results · {rec.id}")
        render.tabs(ss.hlm_view)
        iid = ss.last.get("hlm_inf")
        if iid and iid in p.results:
            r = p.results[iid].output
            st.markdown(f"**Small-sample tests for {r['model']} ({r['ddf']}, lme4/lmerTest)** — use these p-values when clusters are few")
            st.dataframe(pd.DataFrame([{"Term": t["term"], "b": fmt(t["b"]), "SE": fmt(t["se"]), "df": fmt(t["df"], 1), "t": fmt(t["t"], 2),
                                        "p": fmt_p(t["p"]), "95% CI": f"[{fmt(t['lo'], 2)}, {fmt(t['hi'], 2)}]"} for t in r["table"]]), hide_index=True, width="stretch")
            if r.get("singular"):
                st.warning("lme4 reports a singular fit for this model.")
            st.download_button("R script for these tests", sem_text.r_script_lmer(p.results[iid].spec["outcome"], [t["term"] for t in r["table"] if t["term"] != "Intercept"],
                                                                                  p.results[iid].spec["re_terms"], p.results[iid].spec["group"], "design.csv", r["ddf"]).encode(), file_name=f"{iid}.R")
        if state.get("R") is not None:
            with st.expander("Downloads: APA report (Word/PDF), tables (Excel), figures, specification"):
                title = st.text_input("Report title", f"Multilevel analysis of {outcome}")
                author = st.text_input("Author", "")
                aff = st.text_input("Affiliation", "")
                if st.button("Build the report files"):
                    with st.spinner("Building…"):
                        ss.hlm_files = hlm_bridge.outputs(state, title, author, aff)
                files = ss.get("hlm_files")
                if files:
                    a, b, c, d, e = st.columns(5)
                    a.download_button("Word", files["docx"], file_name="MLM_Report_APA.docx")
                    b.download_button("PDF", files["pdf"], file_name="MLM_Report_APA.pdf")
                    c.download_button("Excel", files["xlsx"], file_name="MLM_Tables.xlsx")
                    d.download_button("Figures", files["figs"], file_name="MLM_Figures.zip")
                    e.download_button("Spec", files["spec"], file_name="mlm_model_spec.json")
        ai_panel.panel(rec, f"Two-level linear mixed models (REML) of {outcome}; clusters: {group}.")


def _glmm(df: pd.DataFrame):
    p = project()
    teach("Use a **generalized** mixed model when the outcome is binary (0/1) or a count. Coefficients are on the link scale "
          "(log-odds or log-rate); the exponentiated values are odds ratios or rate ratios. They are cluster-specific effects.")
    if not need_r("glmm"):
        return
    cols = list(df.columns)
    a, b, c = st.columns(3)
    group = a.selectbox("Cluster identifier", cols, index=cols.index(p.cluster) if p.cluster in cols else 0, key="gg")
    fam = b.selectbox("Outcome type", ["binomial", "poisson"], format_func={"binomial": "Binary 0/1 (logistic)", "poisson": "Count (Poisson)"}.get)
    cands = [x for x in numeric_cols(df) if x != group and ((set(df[x].dropna().unique()) <= {0, 1}) if fam == "binomial" else (df[x].dropna() >= 0).all() and (df[x].dropna() % 1 == 0).all())]
    if not cands:
        st.warning("No suitable outcome: binary models need a 0/1 column, count models a non-negative whole-number column.")
        return
    y = c.selectbox("Outcome", cands)
    preds = st.multiselect("Predictors (numeric; centre or dummy-code on the Data page as needed)", [x for x in numeric_cols(df) if x not in (y, group)])
    if preds:
        st.caption("Centring (computed here and recorded):")
        cc = st.columns(min(4, len(preds)))
        for i, x in enumerate(preds):
            cc[i % len(cc)].selectbox(x, ["none", "grand mean", "within cluster"], key=f"gcen_{x}")
    slopes = st.multiselect("Random slopes", preds)
    nagq = st.selectbox("Estimation", [1, 5, 10, 25], format_func=lambda k: "Laplace (nAGQ = 1)" if k == 1 else f"Adaptive quadrature, {k} points (random intercept only)")
    if st.button("Fit the generalized mixed model", type="primary", disabled=not y):
        d = df[[y, group] + preds].copy()
        terms, recipe = [], []
        for x in preds:
            how = st.session_state.get(f"gcen_{x}", "none")
            if how == "grand mean":
                d[f"{x}_gmc"] = d[x] - d[x].mean(); terms.append(f"{x}_gmc"); recipe.append(f"{x}_gmc = {x} − {df[x].mean():.4g}")
            elif how == "within cluster":
                d[f"{x}_cwc"] = d[x] - d.groupby(group)[x].transform("mean"); terms.append(f"{x}_cwc"); recipe.append(f"{x}_cwc = {x} − cluster mean")
            else:
                terms.append(x)
        re_t = [t for t in terms if t.split("_gmc")[0].split("_cwc")[0] in slopes]
        payload = dict(outcome=y, family=fam, terms=terms, re_terms=re_t, group=group, nAGQ=int(nagq), null=True)
        try:
            with st.spinner("Estimating with lme4::glmer…"):
                r = run_r("glmm", payload, d)
            rec = p.add_result("glmm", f"GLMM ({fam}): {y}", {**payload, "centring": recipe}, f"lme4 {r['versions']['lme4']}", r, r.get("warnings"), d)
            st.session_state.last["glmm"] = rec.id
        except RJobError as e:
            show_r_error(e)
    rid = st.session_state.last.get("glmm")
    if rid and rid in p.results:
        rec = p.results[rid]
        r = rec.output
        st.divider()
        st.subheader(f"Results · {rec.id}")
        for w in r.get("warnings", []):
            st.warning(w)
        for s in sem_text.glmm_text(r):
            st.markdown("• " + s)
        eff = "Odds ratio" if r["family"] == "binomial" else "Rate ratio"
        st.dataframe(pd.DataFrame([{"Term": t["term"], "b (link scale)": fmt(t["b"]), "SE": fmt(t["se"]), "z": fmt(t["z"], 2), "p": fmt_p(t["p"]),
                                    eff: fmt(t["exp_b"], 3), "95% CI": f"[{fmt(t['exp_lo'], 3)}, {fmt(t['exp_hi'], 3)}]"} for t in r["table"]]),
                     hide_index=True, width="stretch")
        m = st.columns(4)
        m[0].metric("Log-likelihood", fmt(r["logLik"], 2)); m[1].metric("AIC", fmt(r["AIC"], 1)); m[2].metric("BIC", fmt(r["BIC"], 1))
        if r.get("icc_latent") is not None:
            m[3].metric("ICC (latent scale)", fmt(r["icc_latent"], 3))
        elif r.get("dispersion") is not None:
            m[3].metric("Pearson dispersion", fmt(r["dispersion"], 2))
        if r.get("null"):
            st.caption(f"Null model: random-intercept variance {fmt(r['null']['tau00'])}" + (f", latent ICC {fmt(r['null']['icc_latent'])}" if r["null"].get("icc_latent") is not None else "")
                       + (f"; likelihood-ratio test of the predictors χ²({r['lr_vs_null']['df']}) = {fmt(r['lr_vs_null']['chisq'], 2)}, p {fmt_p(r['lr_vs_null']['p'])}" if r.get("lr_vs_null") else ""))
        st.download_button("Reproducible R script", sem_text.r_script_glmm(rec.spec["outcome"], rec.spec["terms"], rec.spec["re_terms"], rec.spec["group"], rec.spec["family"], rec.spec["nAGQ"], "data.csv").encode(), file_name=f"{rec.id}.R")
        ai_panel.panel(rec, f"Generalized linear mixed model ({r['family']}).")


def page():
    st.title("Multilevel regression (HLM)")
    df = need_data()
    if df is None:
        return
    t1, t2 = st.tabs(["Continuous outcome (linear mixed model)", "Binary or count outcome (generalized)"])
    with t1:
        _linear(df)
    with t2:
        _glmm(df)
