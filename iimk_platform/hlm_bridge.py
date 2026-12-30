"""Bridge to the existing IIMK MLM engine (mlm_engine), with per-session state.

mlm_engine.web keeps its state in a module-level dict (designed for one browser tab). In a multi-user server each
call swaps in the caller's own state under a lock, so sessions never see each other's data or results.
"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager

import pandas as pd

import mlm_engine.web as web

_LOCK = threading.RLock()


def new_state() -> dict:
    return dict(df=None, l2df=None, l2key=None, name=None, l2name=None, scales={}, eng=None, R=None, spec=None, sheets=None, raw=None)


@contextmanager
def engine(state: dict):
    with _LOCK:
        saved = web.S
        web.S = state
        try:
            yield web
        finally:
            web.S = saved


def set_data(state: dict, df: pd.DataFrame, name: str):
    state.update(new_state())
    state.update(df=df.copy(), name=name)


def validate(state: dict, spec: dict) -> list[str]:
    with engine(state) as w:
        return w.validate(spec)


def run(state: dict, spec: dict, progress=None) -> dict:
    with engine(state) as w:
        return json.loads(w.run(json.dumps(spec), progress))


def outputs(state: dict, title: str, author: str, affiliation: str) -> dict:
    with engine(state) as w:
        return w.build_outputs(title, author, affiliation)


def group_info(state: dict, group: str) -> dict:
    with engine(state) as w:
        return json.loads(w.group_info(group))


def design_for_r(state: dict, model_key: str) -> tuple[pd.DataFrame, dict]:
    """Prepared design data and the term lists of one fitted model, for a refit in lme4/lmerTest."""
    eng, R = state["eng"], state["R"]
    m = R["models"][model_key]
    terms = [t.strip() for t in m["formula"].split("~", 1)[1].split("+") if t.strip() not in ("1", "")]
    cols = [eng.ycol, eng.gcol] + terms
    return eng.D[cols].copy(), dict(outcome=eng.ycol, terms=terms, re_terms=list(m["re_terms"]), group=eng.gcol)


def verified_summary(R: dict) -> dict:
    """Numbers from the engine's result object that may be quoted (by the report or an AI explanation)."""
    out = {"N": R["N"], "J": R["J"], "icc": R["null"]["icc"], "tau00_null": R["null"]["tau00"], "sigma2_null": R["null"]["sigma2"],
           "models": {}}
    for k, m in R["models"].items():
        if not m.get("ok", True):
            continue
        out["models"][k] = {"label": m["label"], "fixed": {r.term: {"b": r.b, "se": r.se, "z": r.z, "p": r.p, "lo": r.lo, "hi": r.hi}
                                                         for r in m["table"].itertuples()},
                            "tau": dict(m["vc"]["tau"]), "sigma2": m["vc"]["sigma2"], "converged": m["converged"]}
    out["comparison"] = [{k: v for k, v in row.items()} for row in R["comparison"].to_dict("records")]
    out["r2"] = R.get("r2_ns", {})
    out["warnings"] = list(R.get("warnings", []))
    return out
