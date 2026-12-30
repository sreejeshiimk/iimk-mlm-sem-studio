"""Isolated R execution.

Each statistical job runs in its own ``Rscript --vanilla`` process with a JSON payload and a CSV of the analysis
data written to a private temporary folder. The R scripts are fixed files shipped with the application; user input
is passed only as data (never pasted into R code). Jobs have a wall-clock timeout and, on POSIX systems, a memory
cap. Any failure is returned as an RJobError with R's own message, never as a substituted result.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

R_DIR = Path(__file__).resolve().parent / "r"
DEFAULT_TIMEOUT = int(os.environ.get("IIMK_R_TIMEOUT", "300"))          # seconds
DEFAULT_MEMORY_MB = int(os.environ.get("IIMK_R_MEMORY_MB", "3072"))     # per job (POSIX only)
ALLOWED_SCRIPTS = {"capabilities", "lmer_inference", "glmm", "cfa", "msem", "omx"}


class RJobError(RuntimeError):
    """An R job failed, timed out or produced no valid output."""

    def __init__(self, message: str, stderr: str = "", kind: str = "error"):
        super().__init__(message)
        self.stderr = stderr
        self.kind = kind


def rscript_path() -> str | None:
    explicit = os.environ.get("IIMK_RSCRIPT")
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("Rscript")
    if found:
        return found
    if sys.platform.startswith("win"):   # standard Windows install location
        base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "R"
        hits = sorted(base.glob("R-*/bin/Rscript.exe"))
        if hits:
            return str(hits[-1])
    return None


def _limit_memory(mb: int):
    def setter():
        try:
            import resource
            b = mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (b, b))
        except Exception:  # noqa: BLE001  (not available on this platform)
            pass
    return setter


def run_r(script: str, payload: dict, data: pd.DataFrame | None = None, timeout: float | None = None,
          memory_mb: int | None = None) -> dict:
    """Run one of the shipped R scripts and return its JSON result."""
    if script not in ALLOWED_SCRIPTS:
        raise RJobError(f"Unknown analysis script '{script}'.", kind="denied")
    rs = rscript_path()
    if rs is None:
        raise RJobError("R is not installed or Rscript was not found. Install R (see README) or set IIMK_RSCRIPT.",
                        kind="unavailable")
    timeout = timeout or DEFAULT_TIMEOUT
    with tempfile.TemporaryDirectory(prefix="iimk_r_") as tmp:
        tmpd = Path(tmp)
        if data is not None:
            data.to_csv(tmpd / "data.csv", index=False, na_rep="NA")
        (tmpd / "input.json").write_text(json.dumps(payload, default=str), encoding="utf-8")
        cmd = [rs, "--vanilla", str(R_DIR / f"{script}.R"), str(tmpd)]
        kw = {}
        if os.name == "posix":
            kw["preexec_fn"] = _limit_memory(memory_mb or DEFAULT_MEMORY_MB)
        t0 = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                                  env={**os.environ, "R_DEFAULT_PACKAGES": "datasets,utils,grDevices,graphics,stats,methods"}, **kw)
        except subprocess.TimeoutExpired:
            raise RJobError(f"The analysis did not finish within {timeout} seconds and was stopped.", kind="timeout")
        out = tmpd / "output.json"
        if not out.exists():
            msg = (proc.stderr or "").strip().splitlines()
            raise RJobError("The R analysis failed: " + (msg[-1] if msg else "no output was produced."), proc.stderr, kind="error")
        res = json.loads(out.read_text(encoding="utf-8"))
        res.setdefault("_meta", {})["seconds"] = round(time.time() - t0, 2)
        if res.get("status") == "error":
            raise RJobError(res.get("message", "The R analysis reported an error."), proc.stderr, kind="error")
        return res


def capabilities(timeout: int = 60) -> dict:
    """Installed R, package versions and which features are available."""
    try:
        return run_r("capabilities", {}, None, timeout=timeout)
    except RJobError as e:
        return {"status": "unavailable", "message": str(e), "packages": {}}
