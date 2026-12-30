"""Render the engine's structured result blocks (the same blocks the browser edition shows) in Streamlit."""
from __future__ import annotations

import base64
import html
import re

import pandas as pd
import streamlit as st


def md_text(s: str) -> str:
    """Engine mini-markdown (**bold**, *italic*, _{sub}, ^{sup}) to safe HTML."""
    t = html.escape(str(s or ""))
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(^|[^*\w])\*([^*\n]+?)\*(?!\w)", r"\1<em>\2</em>", t)
    t = re.sub(r"_\{([^}]*)\}", r"<sub>\1</sub>", t)
    t = re.sub(r"\^\{([^}]*)\}", r"<sup>\1</sup>", t)
    return t


def _html(s: str):
    st.markdown(md_text(s), unsafe_allow_html=True)


def table(b: dict):
    if b.get("title"):
        st.markdown(f"**{md_text(b['title'])}**", unsafe_allow_html=True)
    cols = [str(c) if str(c) else " " for c in b["columns"]]
    seen = {}
    uniq = []
    for c in cols:   # duplicate/blank headers are not allowed in a DataFrame
        seen[c] = seen.get(c, 0) + 1
        uniq.append(c if seen[c] == 1 else c + " " * (seen[c] - 1))
    df = pd.DataFrame([[("" if v is None else str(v)) for v in r] for r in b["rows"]], columns=uniq)
    st.dataframe(df, hide_index=True, width="stretch")
    if b.get("note"):
        st.caption(md_text(b["note"]), unsafe_allow_html=True)


def block(b: dict):
    t = b.get("type")
    if t == "table":
        table(b)
    elif t == "md":
        if b.get("title"):
            st.markdown(f"**{md_text(b['title'])}**", unsafe_allow_html=True)
        for it in b.get("items", []):
            _html(it)
    elif t == "metrics":
        items = b["items"]
        for i in range(0, len(items), 4):
            cols = st.columns(min(4, len(items) - i))
            for c, it in zip(cols, items[i:i + 4]):
                c.metric(it["label"], it["value"], help=it.get("help"))
    elif t == "alert":
        fn = {"info": st.info, "ok": st.success, "warn": st.warning, "err": st.error}.get(b.get("kind"), st.info)
        fn(md_text(b["text"]).replace("<strong>", "**").replace("</strong>", "**").replace("<em>", "*").replace("</em>", "*"))
    elif t == "chip":
        st.caption(b["text"])
    elif t == "decision":
        st.success(b["text"])
    elif t == "eq":
        for ln in b.get("lines", []):
            st.latex(ln)
        if b.get("fitted"):
            st.latex(b["fitted"])
        if b.get("variance"):
            st.latex(b["variance"])
    elif t == "figs":
        items = b["items"]
        wide = any(it.get("wide") for it in items)
        cols = [st.container()] * len(items) if wide or len(items) == 1 else st.columns(len(items))
        for c, it in zip(cols, items):
            src = it["src"]
            data = base64.b64decode(src.split(",", 1)[1]) if src.startswith("data:") else src
            c.image(data, caption=it.get("caption"), width="stretch")
    elif t == "details":
        with st.expander(b.get("title") or "Details"):
            for x in b.get("blocks", []):
                block(x)
    elif t == "row":
        bl = b.get("blocks", [])
        cols = st.columns(len(bl)) if bl else []
        for c, x in zip(cols, bl):
            with c:
                block(x)
    elif t == "hyp":
        for it in b.get("items", []):
            icon = {"ok": "✅", "warn": "⚠️", "err": "❌", "info": "ℹ️"}.get(it.get("kind"), "•")
            st.markdown(f"{icon} **{html.escape(it['id'])} · {html.escape(it.get('verdict', ''))}** — {md_text(it.get('statement', ''))}",
                        unsafe_allow_html=True)
            if it.get("paragraph"):
                st.caption(md_text(it["paragraph"]), unsafe_allow_html=True)
    else:
        st.write(b)


def tabs(result: dict):
    ts = result.get("tabs", [])
    if not ts:
        return
    containers = st.tabs([t["title"] for t in ts])
    for c, t in zip(containers, ts):
        with c:
            for b in t["blocks"]:
                block(b)
