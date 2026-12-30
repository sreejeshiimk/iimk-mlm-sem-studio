"""Konkan Fresh case: moderated two-level mediation (two mediators, one Level-2 moderator)."""
import json, re
from pathlib import Path
import pytest
from iimk_platform.examples import konkan_msem_data, konkan_msem_spec, konkan_msem_model, KONKAN_HYPOTHESES, konkan_raw
from iimk_platform.lavaan_syntax import validate_syntax, defined_descriptions, build_msem, IDENT
from iimk_platform import msem_report, sem_text
from iimk_platform.rrunner import rscript_path, run_r

REF = json.loads((Path(__file__).parents[1] / "docs/benchmarks/konkan_reference_result.json").read_text())


def test_data_shape_and_preparation():
    a, s = konkan_raw()
    assert (len(a), len(s)) == (2870, 150)
    d = konkan_msem_data()
    assert abs(d.groupby("Store_ID")["SL_c"].first().mean()) < 1e-12 and abs(d.groupby("Store_ID")["WL_c"].first().mean()) < 1e-12
    assert ((d["PS3r"] + d["PS3"]).dropna() == 8).all()


def test_syntax_has_all_defined_effects_and_validates():
    m = konkan_msem_model()
    assert validate_syntax(m, set(konkan_msem_data().columns), True) == []
    for name in ["indirect_b1", "indirect_b2", "total_indirect_b1", "contrast_b1_2", "index_modmed_b1", "index_modmed_b2",
                 "cond_indirect_b1_1", "cond_indirect_b1_2", "cond_indirect_b2_1", "cond_indirect_b2_2"]:
        assert f"\n{name} := " in m
    d = defined_descriptions(konkan_msem_spec(4.27), {1: ["low", "high"]})
    assert d["cond_indirect_b1_1"].endswith("at low") and "SL_c → PSb → COBb" in d["cond_indirect_b2_2"]


def test_hypotheses_and_report_from_reference_output():
    for h in KONKAN_HYPOTHESES:
        e = msem_report.hyp_eval(REF, h)
        assert e is not None and e["ok"], h["code"]
    contrast = next(d for d in sem_text.defined_table(REF) if d["Parameter"] == "contrast_b1_2")
    assert contrast["_excl_zero"] is False          # the two mediators cannot be distinguished in size
    direct = next(p for p in REF["params"] if p["op"] == "~" and p["lhs"] == "COBb" and p["rhs"] == "SL_c")
    assert direct["pvalue"] > .05                   # no direct effect beyond the mediators


def test_screening_and_measurement_step():
    checks = sem_text.screening_checks(REF)
    assert len(checks) == 14 and all(c["status"] == "ok" for c in checks), [c for c in checks if c["status"] != "ok"]
    M = REF["measurement"]
    assert M["converged"] and M["admissible"] and len(M["ave"]) == 6


def test_publication_report_builds(tmp_path):
    import subprocess, sys
    out = tmp_path / "r.docx"
    subprocess.run([sys.executable, "tools/make_konkan_sample_report.py", str(out), "docs/benchmarks/konkan_reference_result.json"], check=True,
                   cwd=Path(__file__).parents[1], capture_output=True)
    from docx import Document
    txt = "\n".join(p.text for p in Document(out).paragraphs)
    assert "8 of 8 hypotheses were supported" in txt and "Monte Carlo" in txt and "Hayes, 2015" in txt
    assert len(Document(out).tables) == 8
    assert "14 of 14 screening and assumption checks were met" in txt and "Fornell & Larcker, 1981" in txt


@pytest.mark.skipif(rscript_path() is None, reason="R not installed")
def test_r_reproduces_reference():
    m = konkan_msem_model(); d = konkan_msem_data()
    used = sorted({t for t in re.findall(IDENT, m) if t in d.columns} | {"Store_ID"})
    r = run_r("msem", dict(model=m, cluster="Store_ID", estimator="MLR", missing="listwise", mc_reps=2000, mc_seed=1), d[used], timeout=900)
    assert r["admissible"] and abs(r["fit"]["chisq.scaled"] - REF["fit"]["chisq.scaled"]) < 1e-3
    ref = {(p["lhs"], p["op"], p["rhs"], p.get("level")): p["est"] for p in REF["params"]}
    for p in r["params"]:
        assert abs(p["est"] - ref[(p["lhs"], p["op"], p["rhs"], p.get("level"))]) < 1e-5
    assert len(r["mc_ci"]["rows"]) == 10
