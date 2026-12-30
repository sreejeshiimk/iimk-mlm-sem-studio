"""Shared state and widgets for the Streamlit pages."""
from __future__ import annotations

import io
import json

import pandas as pd
import streamlit as st

from iimk_platform import hlm_bridge
from iimk_platform.project import Project, software_versions
from iimk_platform.rrunner import RJobError, capabilities


def init_session():
    ss = st.session_state
    if "project" not in ss:
        ss.project = Project()
        ss.hlm_state = hlm_bridge.new_state()
        ss.mode = "Teaching"
        ss.ai = {"provider": "None", "model": "", "key": "", "consent": False}
        ss.last = {}


def project() -> Project:
    return st.session_state.project


def teaching() -> bool:
    return st.session_state.get("mode", "Teaching") == "Teaching"


@st.cache_data(ttl=600, show_spinner=False)
def r_caps() -> dict:
    return capabilities()


def versions() -> dict:
    return software_versions(r_caps())


def need_data() -> pd.DataFrame | None:
    p = project()
    if p.data is None:
        st.info("Load a dataset on the **Data** page first (or load an example dataset from **Home**).")
        return None
    return p.data


def need_r(feature: str) -> bool:
    caps = r_caps()
    if caps.get("status") != "ok" or not caps.get("features", {}).get(feature):
        st.error("This analysis needs R with the required packages, which were not found. "
                 f"Status: {caps.get('message', 'feature not available')}. See README → Installing R.")
        return False
    return True


def teach(text: str):
    """Conceptual help shown in teaching mode only."""
    if teaching():
        st.info(text, icon="🎓")


def numeric_cols(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]


def between_only(df: pd.DataFrame, cluster: str) -> list[str]:
    """Columns that are constant within every cluster (candidate Level-2 variables)."""
    out = []
    g = df.groupby(cluster, dropna=True)
    for c in df.columns:
        if c == cluster:
            continue
        try:
            if (g[c].nunique(dropna=True) <= 1).all():
                out.append(c)
        except Exception:  # noqa: BLE001
            pass
    return out


def show_r_error(e: RJobError):
    msg = str(e)
    hints = {
        "non-zero variance at the": "Every indicator that varies within clusters must also appear in the level-1 (within) model, e.g. as an indicator of a within factor.",
        "did not converge": "Try a simpler between-level model, equal loadings across levels, or check the ICCs of the indicators.",
        "infinite or missing values": "Two-level estimation with FIML failed for these data in the installed lavaan version. Use listwise deletion (and report it) or impute first.",
        "not R is not installed": "",
    }
    st.error(f"The analysis could not be completed. {msg}")
    for k, h in hints.items():
        if k in msg and h:
            st.caption("What to do: " + h)
    if e.stderr and not teaching():
        with st.expander("Technical details (R output)"):
            st.code(e.stderr[-4000:])


def download_df(df: pd.DataFrame, name: str, label: str = "Download CSV"):
    st.download_button(label, df.to_csv(index=False).encode(), file_name=name, mime="text/csv")


def fmt(x, d=3) -> str:
    try:
        if x is None or pd.isna(x):
            return "—"
        return f"{float(x):.{d}f}"
    except (TypeError, ValueError):
        return str(x)


def fmt_p(p) -> str:
    if p is None or pd.isna(p):
        return "—"
    return "< .001" if p < .001 else f"{p:.3f}".lstrip("0")


def params_df(params: list[dict], ops: tuple[str, ...], level: int | None = None) -> pd.DataFrame:
    rows = [p for p in params if p.get("op") in ops and (level is None or p.get("level") == level)]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    keep = [c for c in ["level", "lhs", "op", "rhs", "label", "est", "se", "z", "pvalue", "ci.lower", "ci.upper", "std.all"] if c in df]
    df = df[keep].copy()
    for c in ["est", "se", "z", "ci.lower", "ci.upper", "std.all"]:
        if c in df:
            df[c] = df[c].map(lambda v: fmt(v, 3))
    if "pvalue" in df:
        df["pvalue"] = df["pvalue"].map(fmt_p)
    return df.rename(columns={"est": "Estimate", "se": "SE", "pvalue": "p", "ci.lower": "95% CI low", "ci.upper": "95% CI high",
                              "std.all": "Std. (all)", "lhs": "Left", "op": "Op", "rhs": "Right", "level": "Level", "label": "Label"})


def json_bytes(obj) -> bytes:
    from iimk_platform.project import _json_default
    return json.dumps(obj, indent=2, default=_json_default).encode()
