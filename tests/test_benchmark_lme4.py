"""Benchmark gate: engine estimates vs lme4/lmerTest on identical design matrices (needs Rscript with lme4, lmerTest, jsonlite)."""
import subprocess, sys, pathlib, shutil, pytest
B = pathlib.Path(__file__).parent / "benchmarks"

@pytest.mark.skipif(shutil.which("Rscript") is None, reason="R not installed")
def test_engine_agrees_with_lme4():
    subprocess.run([sys.executable, "export_engine.py"], cwd=B, check=True, capture_output=True)
    subprocess.run(["Rscript", "lme4_reference.R"], cwd=B, check=True, capture_output=True)
    r = subprocess.run([sys.executable, "compare.py"], cwd=B, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
