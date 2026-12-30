"""Advanced multilevel models: three levels, random slopes, cross-level moderation, latent factors (OpenMx)."""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import streamlit as st

from iimk_platform import jobs
from iimk_platform.examples import KONKAN_ITEMS, konkan_advanced_data, konkan_raw, konkan_spec_latent, konkan_spec_observed
from iimk_platform.omx_spec import OmxSpec, check, complexity, equations, interpret, params_frame, r_script
from iimk_platform.rrunner import RJobError, run_r
from iimk_platform.ui import ai_panel
from iimk_platform.ui.common import fmt, fmt_p, json_bytes, need_data, need_r, numeric_cols, project, show_r_error, teach

TIMEOUT = int(os.environ.get("IIMK_OMX_TIMEOUT", "3600"))


def _state() -> dict:
    ss = st.session_state
    if "omx" not in ss:
        ss.omx = OmxSpec().__dict__.copy()
        ss.omx_ver = 0
    return ss.omx


def _load(spec: OmxSpec):
    st.session_state.omx = spec.__dict__.copy()
    st.session_state.omx_ver = st.session_state.get("omx_ver", 0) + 1


def _constant_within(df: pd.DataFrame, cluster: str, cols: list[str]) -> list[str]:
    if not cluster or cluster not in df:
        return []
    g = df.groupby(cluster)
    return [c for c in cols if c != cluster and g[c].nunique(dropna=True).le(1).all()]


def _run(payload: dict, data: pd.DataFrame) -> dict:
    return run_r("omx", payload, data, timeout=TIMEOUT)


def page():
    st.title("Advanced multilevel models")
    st.caption("Three-level models · random slopes · cross-level moderation · latent factors with random intercepts — OpenMx (maximum likelihood)")
    teach("Use this page when a model needs **three levels** (e.g. associates in stores in regions), **random slopes** (an effect that "
          "differs between stores), **cross-level moderation** (a store variable such as workload that changes that effect), or a "
          "**latent factor** measured by several items inside such a model. Observed predictors are conditioned on, as in lme4; for "
          "models without factors the page refits the model in lme4 and shows that both programs agree. For within/between "
          "decomposition of latent variables in two levels, use **Multilevel SEM**.")
    if not need_r("openmx"):
        return
    p = project()
    m = _state()
    v = st.session_state.omx_ver
    have = p.data is not None
    c1, c2, c3 = st.columns(3)
    if c1.button("Load the Konkan Fresh example", help="2,870 associates in 150 stores (fictional, simulated), with scale means and their within-store parts"):
        a_, s_ = konkan_raw()
        p.set_original(a_, "Example: konkan_associates.csv")
        p.source_names = ["konkan_associates.csv", "konkan_stores.csv"]
        p.derive(konkan_advanced_data(), "prepare (example)",
                 "merge store records; PS3r = 8 − PS3; SL_c, WL_c centred over stores; scale means SC_m, PS_m, COB_m; within-store parts SC_cwc, PS_cwc, COB_cwc",
                 "PS3r = 8 - PS3; SL_c = Service_Leadership - mean over stores; WL_c = Workload_Pressure - mean over stores; X_m = mean(items); X_cwc = X_m - mean(X_m | Store_ID)")
        p.cluster = "Store_ID"
        _load(konkan_spec_observed()); st.rerun()
    if c2.button("Random slope + cross-level moderation (Konkan)", disabled=not (have and "PS_cwc" in p.data)):
        _load(konkan_spec_observed()); st.rerun()
    if c3.button("Latent factor with a random intercept (Konkan)", disabled=not (have and "COB1" in p.data and "PS_cwc" in p.data)):
        _load(konkan_spec_latent()); st.rerun()
    df = need_data()
    if df is None:
        return
    cols = list(df.columns)
    num = numeric_cols(df)
    st.subheader("1 · Levels")
    a, b = st.columns(2)
    m["cluster2"] = a.selectbox("Level-2 identifier (e.g. store)", cols, index=cols.index(m["cluster2"]) if m["cluster2"] in cols else (cols.index(p.cluster) if p.cluster in cols else 0), key=f"o{v}_c2")
    opts3 = ["— two levels only —"] + [c for c in cols if c != m["cluster2"]]
    sel3 = b.selectbox("Level-3 identifier (optional, e.g. region)", opts3, index=opts3.index(m["cluster3"]) if m["cluster3"] in opts3 else 0, key=f"o{v}_c3")
    m["cluster3"] = "" if sel3.startswith("—") else sel3
    n2 = df[m["cluster2"]].nunique()
    info = f"{len(df):,} rows · {n2:,} Level-2 units"
    if m["cluster3"]:
        info += f" · {df[m['cluster3']].nunique():,} Level-3 units"
    st.caption(info)
    l2c = _constant_within(df, m["cluster2"], num)
    l3c = _constant_within(df, m["cluster3"], num) if m["cluster3"] else []
    l1c = [c for c in num if c not in l2c]

    st.subheader("2 · Level-1 model")
    teach("Factors are measured by three or more items. Regressions give the **fixed effects** (average effects). Centre Level-1 "
          "predictors within clusters (Data page) when you want purely within-cluster effects and interpretable random slopes.")
    st.markdown("**Factors** (optional)")
    for i, f in enumerate(m["factors"]):
        x, y, z = st.columns([2, 7, 1])
        f["name"] = x.text_input("Name", f["name"], key=f"o{v}_fn{i}")
        f["items"] = y.multiselect("Indicators", l1c, default=[c for c in f["items"] if c in l1c], key=f"o{v}_fi{i}")
        if z.button("✕", key=f"o{v}_fx{i}"):
            m["factors"].pop(i); st.rerun()
    if st.button("➕ Factor", key=f"o{v}_fa"):
        m["factors"].append({"name": f"F{len(m['factors']) + 1}", "items": []}); st.rerun()
    facs = [f["name"] for f in m["factors"] if f["name"]]
    nodes = facs + l1c
    st.markdown("**Regressions** (outcome ← predictors)")
    for i, r in enumerate(m["regressions"]):
        x, y, z = st.columns([2, 7, 1])
        r["y"] = x.selectbox("Outcome", nodes, index=nodes.index(r["y"]) if r["y"] in nodes else 0, key=f"o{v}_ry{i}")
        r["x"] = y.multiselect("Predictors", [n for n in nodes if n != r["y"]], default=[c for c in r["x"] if c in nodes and c != r["y"]], key=f"o{v}_rx{i}")
        if z.button("✕", key=f"o{v}_rr{i}"):
            m["regressions"].pop(i); st.rerun()
    if st.button("➕ Regression", key=f"o{v}_ra"):
        m["regressions"].append({"y": nodes[0] if nodes else "", "x": []}); st.rerun()

    st.subheader("3 · Random effects")
    outcomes = sorted({r["y"] for r in m["regressions"] if r["y"]} | set(facs))
    ri2 = [r["var"] for r in m["random_intercepts"] if "2" in r["levels"]]
    ri3 = [r["var"] for r in m["random_intercepts"] if "3" in r["levels"]]
    a, b = st.columns(2)
    ri2 = a.multiselect("Random intercepts at Level 2", outcomes, default=[c for c in ri2 if c in outcomes], key=f"o{v}_ri2")
    ri3 = b.multiselect("Random intercepts at Level 3", outcomes, default=[c for c in ri3 if c in outcomes], key=f"o{v}_ri3", disabled=not m["cluster3"])
    m["random_intercepts"] = [{"var": o, "levels": [lv for lv, s in (("2", ri2), ("3", ri3)) if o in s]} for o in outcomes if o in ri2 or o in ri3]
    st.markdown("**Random slopes** (an observed predictor whose effect varies across units)")
    for i, s in enumerate(m["random_slopes"]):
        x, y, z, w = st.columns([3, 3, 3, 1])
        s["y"] = x.selectbox("Outcome", [r["y"] for r in m["regressions"]] or [""], index=0 if s["y"] not in [r["y"] for r in m["regressions"]] else [r["y"] for r in m["regressions"]].index(s["y"]), key=f"o{v}_sy{i}")
        preds = [q for r in m["regressions"] if r["y"] == s["y"] for q in r["x"] if q not in facs]
        s["x"] = y.selectbox("Predictor", preds or [""], index=preds.index(s["x"]) if s["x"] in preds else 0, key=f"o{v}_sx{i}")
        s["levels"] = z.multiselect("Varies across", ["2", "3"] if m["cluster3"] else ["2"], default=[lv for lv in s["levels"] if lv in (["2", "3"] if m["cluster3"] else ["2"])],
                                    format_func=lambda lv: f"Level {lv}", key=f"o{v}_sl{i}")
        if w.button("✕", key=f"o{v}_sr{i}"):
            m["random_slopes"].pop(i); st.rerun()
    if st.button("➕ Random slope", key=f"o{v}_sa"):
        m["random_slopes"].append({"y": m["regressions"][0]["y"] if m["regressions"] else "", "x": "", "levels": ["2"]}); st.rerun()
    m["random_cov"] = st.checkbox("Random effects at the same level may covary (recommended)", m["random_cov"], key=f"o{v}_rc")

    st.subheader("4 · Higher-level predictors and cross-level moderation")
    teach("A Level-2 (or Level-3) variable that predicts a **random intercept** explains differences in the outcome between units. "
          "One that predicts a **slope** is a **cross-level moderator**: it changes how strongly the Level-1 predictor works.")
    spec_now = OmxSpec(**m)
    tg = spec_now.targets()
    tg += [(f"rs:{r['y']}:{x}", f"Slope of {x} on {r['y']} (fixed — interaction without random slope)") for r in m["regressions"] for x in r["x"]
           if x not in facs and f"rs:{r['y']}:{x}" not in dict(tg)]
    tg_keys = [k for k, _ in tg]; tg_lab = dict(tg)
    for lv, key, pool in (("2", "level2_predictors", l2c), ("3", "level3_predictors", l3c)):
        if lv == "3" and not m["cluster3"]:
            continue
        st.markdown(f"**Level-{lv} predictors** (variables constant within each Level-{lv} unit)")
        for i, q in enumerate(m[key]):
            x, y, z = st.columns([4, 5, 1])
            q["target"] = x.selectbox("Predicts", tg_keys or [""], index=tg_keys.index(q["target"]) if q["target"] in tg_keys else 0,
                                      format_func=lambda k: tg_lab.get(k, k), key=f"o{v}_{lv}t{i}")
            q["x"] = y.multiselect(f"Level-{lv} variables", pool, default=[c for c in q["x"] if c in pool], key=f"o{v}_{lv}x{i}")
            if z.button("✕", key=f"o{v}_{lv}r{i}"):
                m[key].pop(i); st.rerun()
        if st.button(f"➕ Level-{lv} predictor", key=f"o{v}_{lv}a"):
            m[key].append({"target": tg_keys[0] if tg_keys else "", "x": []}); st.rerun()

    st.subheader("5 · Check and run")
    o1, o2 = st.columns(2)
    m["null_models"] = o1.checkbox("Variance decomposition (ICCs) from intercept-only models", m["null_models"], key=f"o{v}_nm")
    m["lme4_check"] = o2.checkbox("Independent check with lme4 (models without factors)", m["lme4_check"], key=f"o{v}_lc")
    spec = OmxSpec(**m)
    with st.expander("Model equations", expanded=True):
        for e in equations(spec):
            st.latex(e)
    probs = check(spec, df)
    if probs:
        st.error("Fix before running:\n\n" + "\n".join(f"- {x}" for x in probs))
    else:
        used = sorted(set([spec.cluster2] + ([spec.cluster3] if spec.three else []) + spec.l1_vars() + spec.l2_vars() + spec.l3_vars()))
        n_cc = int(df[used].dropna().shape[0])
        lvl, msg = complexity(spec, n_cc)
        (st.info if lvl == "fast" else st.warning)(f"Expected run time: {msg}")
        job = st.session_state.get("omx_job")
        if st.button("Estimate the model", type="primary", disabled=bool(job)):
            st.session_state.omx_job = {"id": jobs.submit(_run, spec.payload(), df[used].copy(), label="OpenMx"), "spec": spec.payload(), "used": used}
            st.rerun()
    _job_panel()
    _results()


@st.fragment(run_every=3)
def _job_panel():
    job = st.session_state.get("omx_job")
    if not job:
        return
    s = jobs.status(job["id"])
    if s["state"] in ("running", "queued"):
        st.info(f"⏳ Estimating with OpenMx… {s['elapsed']:.0f} s elapsed (limit {TIMEOUT // 60} min). You can keep working on other pages; the result is kept here.")
        return
    p = project()
    st.session_state.omx_job = None
    jobs.forget(job["id"])
    if s["state"] == "done":
        r = s["result"]
        rec = p.add_result("omx", "Advanced multilevel model (OpenMx)", job["spec"], f"OpenMx {r['OpenMx_version']}", r, r.get("warnings"), p.data[job["used"]])
        st.session_state.omx_last = rec.id
        st.rerun()
    else:
        e = s.get("error")
        if isinstance(e, RJobError):
            show_r_error(e)
        else:
            st.error(f"The analysis failed: {e}")


def _results():
    p = project()
    rid = st.session_state.get("omx_last")
    if not rid or rid not in p.results:
        return
    rec = p.results[rid]
    r = rec.output
    spec = OmxSpec(**{k: rec.spec[k] for k in OmxSpec().__dict__ if k in rec.spec})
    st.divider()
    st.subheader(f"Results · {rec.id}")
    k = st.columns(5)
    k[0].metric("Level-1 cases", f"{r['n1']:,}")
    k[1].metric("Level-2 units", f"{r['n2']:,}")
    k[2].metric("Level-3 units", f"{r['n3']:,}" if r.get("n3") else "—")
    k[3].metric("−2 log-likelihood", fmt(r["minus2LL"], 2))
    k[4].metric("Status", "converged" if r.get("openmx_status") == 0 else f"code {r.get('openmx_status')}")
    st.caption(f"AIC {fmt(r['AIC'], 2)} · BIC {fmt(r['BIC'], 2)} · {r['npar']} free parameters · {r['seconds']:.1f} s · OpenMx {r['OpenMx_version']}")
    for w in rec.warnings:
        st.warning(w)
    st.markdown("**Interpretation**")
    for s in interpret(r, spec):
        st.markdown("- " + s)
    if r.get("decomposition"):
        st.markdown("**Variance decomposition** (intercept-only models on the same cases)")
        st.dataframe(pd.DataFrame([{"Outcome": d["var"], "σ² (Level 1)": fmt(d["sigma2"]), "τ (Level 2)": fmt(d["tau2"]), "τ (Level 3)": fmt(d["tau3"]) if spec.three else "—",
                                    "ICC Level 2": fmt(d["icc2"]), "ICC Level 3": fmt(d["icc3"]) if spec.three else "—",
                                    "Explained L1": fmt(d["prv1"]), "Explained L2": fmt(d["prv2"]), "Explained L3": fmt(d["prv3"]) if spec.three else "—"}
                                   for d in r["decomposition"]]), hide_index=True, width="stretch")
    pf = params_frame(r)
    if not pf.empty:
        show = pf.copy()
        for c in ["Estimate", "SE", "CI lower", "CI upper"]:
            show[c] = show[c].map(lambda x: fmt(x, 4))
        show["z"] = show["z"].map(lambda x: fmt(x, 2)); show["p"] = show["p"].map(fmt_p)
        for t, g in show.groupby("Type", sort=False):
            st.markdown(f"**{t}**")
            st.dataframe(g.drop(columns=["Type", "label"]), hide_index=True, width="stretch")
        st.caption("Wald z, p and confidence intervals are not given for variances: a variance cannot be negative, so these normal-theory results are invalid near zero. Compare models with and without the random effect (likelihood-ratio test) instead.")
    if r.get("lme4"):
        L = r["lme4"]
        st.markdown("**Independent check with lme4**")
        if L.get("status") == "ok":
            st.success(f"lme4 {L['lme4_version']} (maximum likelihood) on the same cases: largest difference {L['max_abs_diff']:.2e}. Formula: `{L['formula']}`")
            st.dataframe(pd.DataFrame([{"Parameter": x["param"], "OpenMx": fmt(x["omx"], 5), "lme4": fmt(x["lme4"], 5), "Difference": f"{abs(x['omx'] - x['lme4']):.1e}",
                                        "SE OpenMx": fmt(x.get("omx_se"), 5), "SE lme4": fmt(x.get("lme4_se"), 5)} for x in L["rows"]]), hide_index=True, width="stretch")
        else:
            st.warning("lme4 could not fit the same model: " + L.get("message", ""))
    c1, c2, c3 = st.columns(3)
    c1.download_button("Parameters (CSV)", pf.to_csv(index=False).encode(), file_name=f"{rec.id}_parameters.csv")
    c2.download_button("Reproducible R script (OpenMx)", r_script(spec).encode(), file_name=f"{rec.id}_openmx.R")
    c3.download_button("Full result (JSON)", json_bytes({"spec": rec.spec, "output": r, "provenance": rec.provenance({})}), file_name=f"{rec.id}.json")
    ai_panel.panel(rec, "Multilevel model estimated with OpenMx. Specification:\n" + json.dumps(rec.spec, indent=1))
