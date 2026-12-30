import pandas as pd
import streamlit as st

from iimk_platform.reports import build_docx
from iimk_platform.ui.common import json_bytes, project, versions


def page():
    st.title("Results, provenance and export")
    p = project()
    if not p.results:
        st.info("No analyses yet. Results appear here with their provenance once you run a model.")
        return
    rows = [{"ID": r.id, "Analysis": r.title, "Engine": r.engine, "Created": r.created, "Data version": r.data_version,
             "Data SHA-256": r.data_fingerprint[:16] + "…", "Warnings": len(r.warnings), "AI text": "yes" if r.interpretation_ai else ""}
            for r in p.results.values()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    rid = st.selectbox("Inspect a result", list(p.results))
    rec = p.results[rid]
    rec.notes = st.text_area("Researcher notes and decisions (kept with the result and exported)", rec.notes)
    with st.expander("Provenance"):
        st.json(rec.provenance(versions()))
    with st.expander("Specification"):
        st.json(rec.spec)
    with st.expander("Verified output (machine-readable)"):
        st.json(rec.output, expanded=False)
    st.divider()
    st.subheader("Export")
    c1, c2, c3 = st.columns(3)
    c1.download_button("Project JSON (all results + provenance)", p.export_json(versions()), file_name=f"{p.name.replace(' ', '_')}_project.json")
    if c2.button("Build Word report (all analyses)"):
        st.session_state.report_docx = build_docx(p, versions())
    if st.session_state.get("report_docx"):
        c2.download_button("Download Word report", st.session_state.report_docx, file_name=f"{p.name.replace(' ', '_')}_report.docx")
    c3.download_button("Preprocessing log", p.preprocessing_log_text().encode(), file_name="preprocessing_log.txt")
    st.caption("Exports contain aggregated results, specifications and provenance, not your raw data (download the dataset separately on the Data page). "
               "AI-assisted text, if any, is labelled as such and can be removed on the analysis page.")
