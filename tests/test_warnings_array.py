"""A single lavaan warning must reach the apps as a JSON array, not as a bare string (it crashed the website's Results page)."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="R not installed")
@pytest.mark.parametrize("common", ["iimk_platform/r/common.R", "web/r/common_web.R"])
@pytest.mark.parametrize("n_warn", [0, 1, 2])
def test_warnings_always_array(common, n_warn):
    d = Path(tempfile.mkdtemp())
    (d / "input.json").write_text("{}")
    warns = ", ".join(f'"w{i}"' for i in range(n_warn))
    code = (f'JOB_DIR <- "{d}"; commandArgs <- function(...) "{d}"; source("{ROOT / common}"); '
            f'WARN <- c({warns}); write_out(list(status = "ok"))')
    subprocess.run(["Rscript", "-e", code], check=True, capture_output=True)
    out = json.loads((d / "output.json").read_text())
    assert isinstance(out["warnings"], list) and len(out["warnings"]) == n_warn
