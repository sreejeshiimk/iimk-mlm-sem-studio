"""Browser core (web/js/sem_core.js) gives the same syntax, validation messages, merges and ICCs as the Python reference."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_expected_file_is_current(tmp_path):
    out = subprocess.run([sys.executable, str(ROOT / "tests/web/make_expected.py")], cwd=ROOT, capture_output=True, text=True,
                         env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_sem_core_matches_python():
    out = subprocess.run(["node", str(ROOT / "tests/web/test_sem_core.js")], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "checks passed" in out.stdout


def test_site_r_scripts_are_the_server_scripts():
    """The website must run exactly the R code of the server edition (after tools/build_site.py)."""
    for f in ("cfa.R", "msem.R"):
        site = ROOT / "site" / "r" / f
        if site.exists():
            assert site.read_bytes() == (ROOT / "iimk_platform" / "r" / f).read_bytes()


def test_browser_wrapper_runs_server_scripts(tmp_path):
    """common_web.R + unchanged msem.R give the same Sahya result as the server runner."""
    if shutil.which("Rscript") is None:
        pytest.skip("R not installed")
    import json
    from iimk_platform.examples import sahya_msem_data, sahya_msem_model
    d = tmp_path / "job"; d.mkdir()
    json.dump({"model": sahya_msem_model(), "cluster": "Branch_ID", "estimator": "MLR", "missing": "listwise"}, open(d / "input.json", "w"))
    sahya_msem_data().to_csv(d / "data.csv", index=False)
    code = f'local({{ JOB_DIR <- "{d}"; source("{ROOT}/web/r/common_web.R", local = TRUE); eval(parse(text = readLines("{ROOT}/iimk_platform/r/msem.R")[-1]), envir = environment()) }})'
    r = subprocess.run(["Rscript", "-e", code], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    o = json.load(open(d / "output.json"))
    assert o["status"] == "ok" and o["admissible"] and abs(o["fit"]["chisq"] - 70.725) < 1e-3
    ref = json.load(open(ROOT / "web" / "selftest_reference.json"))
    assert abs(o["fit"]["chisq"] - ref["sahya"]["fit"]["chisq"]) < 1e-9
