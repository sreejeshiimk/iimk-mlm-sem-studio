import re

import pandas as pd
import streamlit as st

from iimk_platform import sem_text
from iimk_platform.lavaan_syntax import IDENT, CFASpec, Factor, build_cfa, check_identification, is_name, validate_syntax
from iimk_platform.rrunner import RJobError, run_r
from iimk_platform.ui import ai_panel
from iimk_platform.ui.common import fmt, need_data, need_r, numeric_cols, params_df, project, show_r_error, teach, teaching


def _matrix(names, M, title):
    st.markdown(f"**{title}**")
    st.dataframe(pd.DataFrame(M, index=names, columns=names).round(3), width="stretch")


def page():
    st.title("Measurement model (CFA)")
    teach("**Confirmatory factor analysis** checks whether survey items measure the constructs you intend. Each factor needs "
          "at least three items (or constraints). Read fit, loadings, reliability (ω), convergent validity (AVE) and "
          "discriminant validity (HTMT) together. A pooled CFA ignores clustering; for level-specific measurement use the "
          "two-level CFA on the Multilevel SEM page.")
    df = need_data()
    if df is None or not need_r("cfa"):
        return
    p = project()
    nums = numeric_cols(df)
    ss = st.session_state
    ss.setdefault("cfa_factors", [{"name": "F1", "items": []}])
    st.subheader("1 · Define the factors")
    for i, f in enumerate(ss.cfa_factors):
        c1, c2, c3 = st.columns([2, 6, 1])
        f["name"] = c1.text_input("Factor name", f["name"], key=f"fn{i}")
        f["items"] = c2.multiselect("Indicators (reverse-code negatively worded items on the Data page first)", nums,
                                    default=[x for x in f["items"] if x in nums], key=f"fi{i}")
        if c3.button("✕", key=f"fx{i}", help="Remove factor") and len(ss.cfa_factors) > 1:
            ss.cfa_factors.pop(i); st.rerun()
    if st.button("➕ Add factor"):
        ss.cfa_factors.append({"name": f"F{len(ss.cfa_factors) + 1}", "items": []}); st.rerun()
    facs = [Factor(f["name"], f["items"]) for f in ss.cfa_factors if f["items"]]
    for n in check_identification(facs):
        st.warning(n)
    bad = [f.name for f in facs if not is_name(f.name)]
    if bad:
        st.error(f"Factor names must start with a letter and use letters, digits, _ or . only: {', '.join(bad)}")
    covs, reasons = [], []
    with st.expander("Residual covariances (only with a theoretical reason)", expanded=False):
        teach("Correlated residuals should be specified from theory (e.g. shared wording or method), never just to improve fit.")
        allitems = sorted({x for f in facs for x in f.items})
        n = st.number_input("Number of residual covariances", 0, 10, 0)
        for k in range(int(n)):
            a, b, r = st.columns([2, 2, 4])
            x = a.selectbox("Item", allitems, key=f"ca{k}")
            y = b.selectbox("with", allitems, key=f"cb{k}")
            why = r.text_input("Reason (recorded with the result)", key=f"cr{k}")
            if x != y:
                covs.append((x, y)); reasons.append(f"{x} ~~ {y}: {why or 'no reason given'}")
    st.subheader("2 · Estimation")
    c1, c2, c3, c4 = st.columns(4)
    est = c1.selectbox("Estimator", ["MLR", "ML", "WLSMV"], help="MLR: robust ML (non-normal data). WLSMV: ordinal items. ML: textbook ML.")
    ordered = []
    if est == "WLSMV":
        ordered = c2.multiselect("Ordinal items", sorted({x for f in facs for x in f.items}), default=sorted({x for f in facs for x in f.items}))
    miss = c3.selectbox("Missing data", ["listwise", "fiml"] if est != "WLSMV" else ["listwise", "pairwise (WLSMV)"],
                        help="FIML (full-information ML) uses all available responses under a missing-at-random assumption.")
    ident = c4.selectbox("Scaling", ["Marker indicator (first loading = 1)", "Factor variance = 1"])
    grp = st.selectbox("Measurement invariance across groups (optional)", ["(none)"] + [c for c in df.columns if 1 < df[c].nunique() <= 10])
    model = build_cfa(CFASpec(facs, residual_covs=covs)) if facs else ""
    if not teaching():
        model = st.text_area("lavaan syntax (editable in research mode; validated before it runs)", model, height=160)
    else:
        st.code(model or "# choose indicators above", language="text")
    probs = validate_syntax(model, set(df.columns)) if model else ["Define at least one factor."]
    for pr in probs:
        st.error(pr)
    if st.button("Run CFA", type="primary", disabled=bool(probs or bad)):
        cols = sorted({t for t in re.findall(IDENT, model) if t in df.columns} | ({grp} if grp != "(none)" else set()))
        payload = dict(model=model, estimator=est, ordered=ordered, missing="fiml" if miss == "fiml" else "listwise",
                       std_lv=ident.startswith("Factor"), group=None if grp == "(none)" else grp, invariance=grp != "(none)",
                       factors={f.name: f.items for f in facs})
        try:
            with st.spinner("Estimating with lavaan…"):
                r = run_r("cfa", payload, df[cols])
            rec = p.add_result("cfa", f"CFA ({', '.join(f.name for f in facs)})", {**payload, "residual_cov_reasons": reasons}, f"lavaan {r['lavaan_version']}",
                               r, r.get("warnings"), df[cols])
            st.session_state.last["cfa"] = rec.id
        except RJobError as e:
            show_r_error(e)
    rid = st.session_state.last.get("cfa")
    if rid and rid in p.results:
        rec = p.results[rid]
        r = rec.output
        st.divider()
        st.subheader(f"Results · {rec.id}")
        if r.get("warnings"):
            for w in r["warnings"]:
                st.warning(w)
        for s in sem_text.cfa_text(r):
            st.markdown("• " + s)
        f = r["fit"]
        st.markdown("**Fit indices**")
        rows = [(k, fmt(v, 3)) for k, v in f.items()]
        st.dataframe(pd.DataFrame(rows, columns=["Index", "Value"]), hide_index=True, width="stretch")
        st.caption("Robust (scaled) indices apply to MLR and WLSMV; ordinary indices to ML. Cut-offs are contextual heuristics, not pass/fail rules.")
        st.markdown("**Loadings**")
        st.dataframe(params_df(r["params"], ("=~",)), hide_index=True, width="stretch")
        st.markdown("**Variances and covariances** (negative variances indicate an improper solution)")
        st.dataframe(params_df(r["params"], ("~~",)), hide_index=True, width="stretch")
        if r.get("omega"):
            rel = pd.DataFrame({"Factor": list(r["omega"]), "ω (composite reliability)": [fmt(v, 3) for v in r["omega"].values()],
                                "α (tau-equivalent)": [fmt((r.get("alpha") or {}).get(k), 3) for k in r["omega"]],
                                "AVE": [fmt((r.get("ave") or {}).get(k), 3) for k in r["omega"]],
                                "√AVE": [fmt(((r.get("ave") or {}).get(k) or float("nan")) ** .5, 3) for k in r["omega"]]})
            st.markdown("**Reliability and convergent validity** (model-based, from the latent solution; reverse-coded items must already be reversed)")
            st.dataframe(rel, hide_index=True, width="stretch")
        if r.get("factor_cor"):
            _matrix(r["factor_cor"]["names"], r["factor_cor"]["matrix"], "Factor correlations (compare with √AVE: Fornell–Larcker)")
        if r.get("htmt"):
            _matrix(r["htmt"]["names"], r["htmt"]["matrix"], "HTMT ratios (values above .85–.90 question discriminant validity)")
        if r.get("invariance"):
            st.markdown("**Measurement invariance**")
            st.dataframe(pd.DataFrame(r["invariance"]["models"]).round(3), hide_index=True, width="stretch")
            t = r["invariance"].get("tests", {})
            if t:
                st.dataframe(pd.DataFrame([{"Model": k, "vs": v["vs"], "Δχ²": fmt(v["chisq_diff"], 3), "Δdf": v["df_diff"], "p": fmt(v["p"], 4)} for k, v in t.items()]), hide_index=True)
            st.caption("Judge invariance from the difference tests and the change in CFI/RMSEA together. Partial invariance requires a theoretical reason for each released parameter.")
        with st.expander("Diagnostics: modification indices and residual correlations (evidence, not instructions)"):
            st.caption("Never add a path or correlate errors only because a modification index is large; any change needs a theoretical reason and should be reported as a re-specified model.")
            if r.get("modindices"):
                st.dataframe(pd.DataFrame(r["modindices"]).round(3), hide_index=True, width="stretch")
            if r.get("residuals"):
                st.dataframe(pd.DataFrame(r["residuals"]).round(3).head(20), hide_index=True, width="stretch")
        args = {"estimator": rec.spec["estimator"], "missing": "ml" if rec.spec["missing"] == "fiml" else "listwise", "std.lv": rec.spec["std_lv"]}
        st.download_button("Download reproducible R script", sem_text.r_script_lavaan(rec.spec["model"], "data.csv", args, False).encode(), file_name=f"{rec.id}.R")
        ai_panel.panel(rec, "Confirmatory factor analysis (lavaan). Model:\n" + rec.spec["model"])
