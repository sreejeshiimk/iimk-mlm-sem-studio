import streamlit as st

from iimk_platform.project import APP_VERSION, Project
from iimk_platform.ui.common import project, r_caps, teach, versions

import pandas as pd


def _konkan(ready: bool):
    """Load the Konkan Fresh case; with ready=True, apply the case's preparation steps as separate logged dataset versions."""
    from iimk_platform.examples import konkan_raw
    a, st_ = konkan_raw()
    p = project(); p.set_original(a, "Example: konkan_associates.csv"); p.source_names = ["konkan_associates.csv", "konkan_stores.csv"]
    d = a.merge(st_, on="Store_ID", how="left", validate="many_to_one")
    p.derive(d, "merge", "Level-2 file konkan_stores.csv merged on Store_ID (many-to-one); 0 unmatched rows")
    p.cluster = "Store_ID"
    if not ready:
        return
    d = d.copy(); d["PS3r"] = 8 - d["PS3"]
    p.derive(d, "reverse code", "PS3r", "PS3r = 8 − PS3")
    for v, nm in (("Service_Leadership", "SL_c"), ("Workload_Pressure", "WL_c")):
        cm = st_[v].mean(); d = d.copy(); d[nm] = d[v] - cm
        p.derive(d, "centre", nm, f"{nm} = {v} − {cm:.4g} (mean over {len(st_)} stores)")
    d = d.copy(); d["SLxWL"] = d["SL_c"] * d["WL_c"]
    p.derive(d, "product term", "SLxWL", "SLxWL = SL_c × WL_c")


def page():
    st.title("IIM Kozhikode MLM & SEM Studio")
    st.caption(f"Version {APP_VERSION} · Hierarchical linear models, CFA, SEM and multilevel SEM · Developed by Prof. Sreejesh S.")
    teach("**How to use this studio.** Work through the pages in the sidebar in order: load data, check the hierarchy and "
          "prepare variables, check measurement (CFA), then fit multilevel regression (HLM) or multilevel SEM. "
          "Every number comes from an established statistical engine (statsmodels, lme4, lavaan, OpenMx). Optional AI explanations can "
          "only describe those numbers.")
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Start")
        name = st.text_input("Project name", value=project().name)
        project().name = name
        st.markdown("**Example case: Konkan Fresh** (fictional, simulated; 2,870 store associates in 150 supermarkets). "
                    "Read the case on the website's Cases page.")
        k1, k2 = st.columns(2)
        if k1.button("Konkan Fresh (raw, merged)", help="2,870 associates in 150 stores; associate survey + supervisor ratings merged with store records. Prepare it yourself (case tasks)."):
            _konkan(ready=False)
            st.success("Konkan Fresh loaded (associates + store records). Follow the case tasks on the Data page.")
        if k2.button("Konkan Fresh (analysis-ready)", help="Same data with PS3 reverse-coded, leadership and workload centred over stores, and their product term — each step logged"):
            _konkan(ready=True)
            st.success("Analysis-ready Konkan Fresh data loaded. Go to Multilevel SEM and press 'Load the Konkan Fresh case model'.")
    with c2:
        st.subheader("System status")
        caps = r_caps()
        if caps.get("status") == "ok":
            st.success(f"R available: {caps['R']}")
            f = caps["features"]
            for k, lab in [("lmm_satterthwaite", "Small-sample tests (lmerTest)"), ("glmm", "Binary/count models (lme4)"), ("cfa", "CFA/SEM (lavaan)"),
                           ("cfa_reliability", "ω, AVE, HTMT (semTools)"), ("msem_two_level", "Two-level SEM (lavaan)"), ("openmx", "3 levels, random slopes in SEM (OpenMx)")]:
                st.write(("✅ " if f.get(k) else "❌ ") + lab)
        else:
            st.warning("R was not found: HLM (linear) works; CFA, multilevel SEM, GLMM and small-sample tests need R. See README.")
        with st.expander("Software versions"):
            st.json(versions())
    p = project()
    if p.data is not None:
        st.divider()
        st.markdown(f"**Current dataset:** {p.current.label} · {len(p.data):,} rows × {p.data.shape[1]} columns · "
                    f"SHA-256 `{p.current.fingerprint[:16]}…` · cluster ID: `{p.cluster or 'not set'}`")
