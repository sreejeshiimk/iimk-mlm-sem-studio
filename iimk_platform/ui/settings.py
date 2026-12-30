import os

import streamlit as st

from iimk_platform import ai
from iimk_platform.ui.common import r_caps


def page():
    st.title("Settings")
    cfg = st.session_state.ai
    st.caption("Switch between Teaching and Research mode in the sidebar.")
    st.subheader("Optional AI explanations")
    st.caption("AI is off by default. All statistics, plots and reports work without it. When on, only aggregated, verified results "
               "(no raw data rows) are sent to the provider you choose, after you preview them. Check the provider's own terms for "
               "retention and training use; this application cannot verify them for your account.")
    prov = st.selectbox("Provider", ["None"] + list(ai.PROVIDERS), index=(["None"] + list(ai.PROVIDERS)).index(cfg.get("provider", "None")))
    cfg["provider"] = prov
    if prov != "None":
        info = ai.PROVIDERS[prov]
        cfg["model"] = st.text_input("Model name (as listed in the provider's documentation)", cfg.get("model") or info["default_model"],
                                     help="Model names change over time; enter a current one from the provider's documentation.")
        has_server = bool(os.environ.get(info["env"])) or _secret(info["env"])
        if has_server:
            st.success(f"A server-side key ({info['env']}) is configured by the administrator.")
        key = st.text_input("Your API key for this session (not stored, not logged, not exported)", type="password", value="")
        if key:
            cfg["key"] = key
        if cfg.get("key"):
            st.caption(f"Session key set: …{cfg['key'][-4:]}")
            if st.button("Forget my key"):
                cfg["key"] = ""
        cfg["consent"] = st.checkbox("I agree that summaries of verified results may be sent to this provider when I press 'Generate'.", cfg.get("consent", False))
        if st.button("Test connection"):
            try:
                k = cfg.get("key") or os.environ.get(info["env"], "") or (_secret(info["env"]) or "")
                txt = ai.generate(prov, cfg["model"], k, "Reply with the single word OK.", "Connection test.", max_tokens=16)
                st.success(f"Connected. Reply: {txt[:60]}")
            except ai.AIError as e:
                st.error(str(e))
    st.subheader("Model Context Protocol (MCP)")
    st.markdown("An optional MCP server (`mcp_server.py`) lets an AI client read **approved** results exported from this studio. "
                "It is read-only by default, exposes only narrowly typed tools, and never accesses raw data or the file system beyond "
                "its configured results folder. See `docs/MCP.md` for setup, tools and permissions.")
    st.subheader("Statistical engines")
    st.json(r_caps())
    st.subheader("Privacy")
    st.markdown("• Data stay in this session's memory on the server running the studio; nothing is written to disk except temporary files for "
                "an R job, deleted when it finishes.  \n• Closing the browser tab ends the session.  \n• For confidential research data, run the "
                "studio on your own computer or an institutional server (README) and keep AI off.")


def _secret(name):
    try:
        return st.secrets.get(name)
    except Exception:  # noqa: BLE001
        return None
