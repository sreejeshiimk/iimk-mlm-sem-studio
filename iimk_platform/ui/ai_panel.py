import json
import os

import streamlit as st

from iimk_platform import ai
from iimk_platform.project import ResultRecord


def _key(provider: str) -> str:
    cfg = st.session_state.ai
    if cfg.get("key"):
        return cfg["key"]
    env = ai.PROVIDERS.get(provider, {}).get("env")
    try:   # administrator-owned server-side secret
        if env and env in st.secrets:
            return st.secrets[env]
    except Exception:  # noqa: BLE001 (no secrets file)
        pass
    return os.environ.get(env or "", "")


def panel(rec: ResultRecord, context: str):
    """Optional AI explanation of one verified result. Off unless configured and consented on the Settings page."""
    cfg = st.session_state.ai
    with st.expander("🤖 Optional AI explanation (grounded on these verified results)"):
        if cfg.get("provider", "None") == "None":
            st.caption("AI is off. Turn it on under Settings (provider, model, key and consent). Everything else works without it.")
            return
        if not cfg.get("consent"):
            st.warning("You have not consented to sending result summaries to an external AI provider (Settings).")
            return
        facts = ai.facts_from_output(rec.output)
        tmpl = st.selectbox("Prompt", list(ai.PROMPTS), key=f"tmpl_{rec.id}")
        lib = st.session_state.setdefault("prompts", dict(ai.PROMPTS))
        task = st.text_area("Instruction (editable)", lib.get(tmpl, ai.PROMPTS[tmpl]), key=f"task_{rec.id}_{tmpl}")
        c1, c2 = st.columns(2)
        if c1.button("Restore default prompt", key=f"rst_{rec.id}"):
            lib[tmpl] = ai.PROMPTS[tmpl]
            st.rerun()
        lib[tmpl] = task
        system, user = ai.build_messages(facts, context, task)
        with st.popover(f"What will be sent to {cfg['provider']} ({len(facts)} facts, no raw data rows)"):
            st.text(user[:6000] + ("…" if len(user) > 6000 else ""))
        if c2.button("Generate explanation", key=f"gen_{rec.id}", type="primary"):
            try:
                with st.spinner("Asking the AI provider…"):
                    txt = ai.generate(cfg["provider"], cfg["model"] or ai.PROVIDERS[cfg["provider"]]["default_model"], _key(cfg["provider"]), system, user)
                st.session_state[f"ai_txt_{rec.id}"] = txt
            except ai.AIError as e:
                st.error(str(e))
        txt = st.session_state.get(f"ai_txt_{rec.id}")
        if txt:
            bad = ai.verify_numbers(txt, facts)
            if bad:
                st.error(f"Numbers in this text that do not match the verified results: {', '.join(sorted(set(bad))[:20])}. "
                         "Edit or discard them — the tables are authoritative.")
            else:
                st.success("Every number in the text matches a verified result.")
            edited = st.text_area("AI-assisted text (review and edit before keeping it)", txt, height=260, key=f"edit_{rec.id}")
            k1, k2 = st.columns(2)
            if k1.button("Keep in report (labelled AI-assisted)", key=f"keep_{rec.id}"):
                rec.interpretation_ai = edited
                st.success("Saved with the result; it will be labelled as AI-assisted in exports.")
            if k2.button("Remove from report", key=f"rm_{rec.id}"):
                rec.interpretation_ai = None
                st.session_state.pop(f"ai_txt_{rec.id}", None)
