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
    """common_web.R + the unchanged msem.R give the website's reference result for the Konkan Fresh case job
    (structural model, measurement model, screening and identical Monte Carlo intervals)."""
    if shutil.which("Rscript") is None:
        pytest.skip("R not installed")
    import json, re
    from iimk_platform.examples import konkan_msem_data
    from iimk_platform.lavaan_syntax import IDENT
    ref = json.load(open(ROOT / "web" / "selftest_reference.json"))["konkan"]
    d = tmp_path / "job"; d.mkdir()
    inp = {"model": ref["model"], "cluster": "Store_ID", "estimator": "MLR", "missing": "listwise", "mc_reps": ref["mc_reps"], "mc_seed": ref["mc_seed"],
           "measurement_model": ref["measurement_model"], "screen": ref["screen"]}
    json.dump(inp, open(d / "input.json", "w"))
    data = konkan_msem_data()
    used = [c for c in data.columns if c in set(re.findall(IDENT, ref["model"]))] + ["Store_ID"]
    data[used].to_csv(d / "data.csv", index=False, na_rep="NA")
    code = f'local({{ JOB_DIR <- "{d}"; source("{ROOT}/web/r/common_web.R", local = TRUE); eval(parse(text = readLines("{ROOT}/iimk_platform/r/msem.R")[-1]), envir = environment()) }})'
    r = subprocess.run(["Rscript", "-e", code], capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr
    o = json.load(open(d / "output.json"))
    assert o["status"] == "ok" and o["admissible"] and o["nobs"] == ref["nobs"]
    assert abs(o["fit"]["logl"] - ref["logl"]) < 1e-6
    got = {m["name"]: m for m in o["mc_ci"]["rows"]}
    for m in ref["mc"]:
        for k in ("est", "ci.lower", "ci.upper"):
            assert abs(got[m["name"]][k] - m[k]) < 1e-9, (m["name"], k)
    assert abs(o["measurement"]["fit"]["chisq"] - ref["measurement_fit"]["chisq"]) < 1e-6
