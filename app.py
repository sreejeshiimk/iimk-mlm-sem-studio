"""IIM Kozhikode MLM & SEM Studio — entry point.  Run:  streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="IIMK MLM & SEM Studio", page_icon="📊", layout="wide")

from iimk_platform.project import APP_VERSION  # noqa: E402
from iimk_platform.ui import advanced, data, home, hlm, measurement, msem, results, settings  # noqa: E402
from iimk_platform.ui.common import init_session, project  # noqa: E402

init_session()

with st.sidebar:
    st.markdown("### IIMK MLM & SEM Studio")
    st.caption(f"v{APP_VERSION} · Prof. Sreejesh S., IIM Kozhikode")
    st.session_state.mode = st.segmented_control("Mode", ["Teaching", "Research"], default=st.session_state.mode, key="mode_ctl") or st.session_state.mode
    status = st.empty()

pages = [
    st.Page(home.page, title="Home", icon="🏠", url_path="home", default=True),
    st.Page(data.page, title="Data", icon="🗂️", url_path="data"),
    st.Page(measurement.page, title="Measurement (CFA)", icon="📐", url_path="measurement"),
    st.Page(hlm.page, title="Multilevel regression (HLM)", icon="📈", url_path="hlm"),
    st.Page(msem.page, title="Multilevel SEM", icon="🧩", url_path="msem"),
    st.Page(advanced.page, title="Advanced: 3 levels & random slopes", icon="🏫", url_path="advanced"),
    st.Page(results.page, title="Results & export", icon="📄", url_path="results"),
    st.Page(settings.page, title="Settings", icon="⚙️", url_path="settings"),
]
st.navigation(pages).run()

p = project()   # drawn after the page has run, so it includes results produced on this run
if p.data is not None:
    status.caption(f"Data: {p.current.label}  \n{len(p.data):,} rows · v{p.current.id} · cluster `{p.cluster or '—'}`  \nResults: {len(p.results)}")
