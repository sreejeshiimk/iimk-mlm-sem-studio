"""Background jobs for long analyses (shared by all sessions of one Studio server process).

A job runs in a worker thread; the R work itself runs in its own subprocess with a time limit (rrunner.run_r).
Sessions keep only the job id; the page polls `status()` and collects the result when it is finished.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor

MAX_WORKERS = int(os.environ.get("IIMK_JOB_WORKERS", "2"))
_pool = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="iimk-job")
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def submit(fn, *args, label: str = "", **kwargs) -> str:
    jid = uuid.uuid4().hex[:12]
    fut: Future = _pool.submit(fn, *args, **kwargs)
    with _lock:
        _jobs[jid] = {"future": fut, "label": label, "started": time.time()}
    return jid


def status(jid: str) -> dict:
    with _lock:
        j = _jobs.get(jid)
    if j is None:
        return {"state": "unknown"}
    f: Future = j["future"]
    out = {"label": j["label"], "elapsed": time.time() - j["started"]}
    if not f.done():
        out["state"] = "running" if f.running() else "queued"
        return out
    exc = f.exception()
    if exc is not None:
        out.update(state="error", error=exc)
    else:
        out.update(state="done", result=f.result())
    return out


def forget(jid: str):
    with _lock:
        _jobs.pop(jid, None)
