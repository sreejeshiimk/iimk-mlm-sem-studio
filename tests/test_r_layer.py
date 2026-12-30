"""Benchmarks for the R engine layer and security tests for model syntax.

References: published lavaan tutorial values (Holzinger & Swineford CFA and invariance), direct lavaan/lme4 runs
that do not go through the platform, and lme4/lmerTest on identical design data."""
import json
import pathlib
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from iimk_platform.examples import CC, SE, sahya_msem_data, sahya_msem_model
from iimk_platform.lavaan_syntax import CFASpec, Factor, LevelSpec, MSEMSpec, build_cfa, build_msem, validate_syntax
from iimk_platform.rrunner import RJobError, run_r

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
needs_r = pytest.mark.skipif(shutil.which("Rscript") is None, reason="R not installed")
HS_MODEL = build_cfa(CFASpec([Factor("visual", ["x1", "x2", "x3"]), Factor("textual", ["x4", "x5", "x6"]), Factor("speed", ["x7", "x8", "x9"])]))


def rscript(code: str) -> str:
    return subprocess.run(["Rscript", "-e", code], capture_output=True, text=True, check=True, cwd=ROOT).stdout


# --------------------------------------------------------------------------------------------- security
@pytest.mark.parametrize("bad", [
    'f =~ x1 + x2 + x3\nd := system("whoami")',
    "f =~ x1 + x2 + x3\nd := a*b; q()",
    'f =~ x1 + x2 + "x3"',
    "f =~ x1 + x2 + x3\nx <- 1",
    "f =~ x1 + x2 + x3\nd := exp(a)",
    "f =~ x1 + x2 + `x3`",
    "f =~ x1 + x2 + x3\nf ~ notacolumn",
])
def test_validator_rejects_unsafe_or_invalid(bad):
    assert validate_syntax(bad, {"x1", "x2", "x3"}), bad


def test_validator_accepts_lavaan_models():
    cols = {f"x{i}" for i in range(1, 10)}
    assert validate_syntax(HS_MODEL, cols) == []
    m = "f1 =~ x1 + a*x2 + x3\nf2 =~ x4 + b*x5 + x6\nf2 ~ c*f1\nx1 ~~ x4\nd := a*c - b/2"
    assert validate_syntax(m, cols) == []
    assert validate_syntax(sahya_msem_model(), set(sahya_msem_data().columns), two_level=True) == []


def test_unknown_script_denied():
    with pytest.raises(RJobError) as e:
        run_r("../../etc/passwd", {})
    assert e.value.kind == "denied"


# --------------------------------------------------------------------------------------------- CFA
@needs_r
def test_cfa_matches_published_lavaan_values():
    hs = pd.read_csv(FIX / "holzinger_swineford_1939.csv")
    r = run_r("cfa", dict(model=HS_MODEL, estimator="ML", ordered=[], missing="listwise", std_lv=False,
                          factors={"visual": 1, "textual": 1, "speed": 1}), hs[[f"x{i}" for i in range(1, 10)]])
    f = r["fit"]   # lavaan tutorial: chisq 85.306, df 24, CFI .931, TLI .896, RMSEA .092, SRMR .065
    assert round(f["chisq"], 3) == 85.306 and f["df"] == 24
    assert (round(f["cfi"], 3), round(f["tli"], 3), round(f["rmsea"], 3), round(f["srmr"], 3)) == (0.931, 0.896, 0.092, 0.065)
    assert r["admissible"] and set(r["omega"]) == {"visual", "textual", "speed"} and r["htmt"]["matrix"][0][0] == 1


@needs_r
def test_invariance_sequence_matches_lavaan():
    hs = pd.read_csv(FIX / "holzinger_swineford_1939.csv")
    r = run_r("cfa", dict(model=HS_MODEL, estimator="ML", ordered=[], missing="listwise", std_lv=False, group="school",
                          invariance=True, factors={"visual": 1, "textual": 1, "speed": 1}), hs[[f"x{i}" for i in range(1, 10)] + ["school"]])
    chis = {m["model"]: round(m["chisq"], 3) for m in r["invariance"]["models"]}
    assert chis["configural"] == 115.851 and chis["metric"] == 124.044 and chis["scalar"] == 164.103


# --------------------------------------------------------------------------------------------- MSEM
@needs_r
def test_two_level_sem_matches_direct_lavaan():
    d = pd.read_csv(FIX / "lavaan_demo_twolevel.csv")
    m = build_msem(MSEMSpec(within=LevelSpec(factors=[Factor("fw", ["y1", "y2", "y3"])], regressions=[("fw", ["x1", "x2", "x3"])]),
                            between=LevelSpec(factors=[Factor("fb", ["y1", "y2", "y3"])], regressions=[("fb", ["w1", "w2"])])))
    r = run_r("msem", dict(model=m, cluster="cluster", estimator="ML", missing="listwise"), d)
    ref = json.loads(rscript('suppressMessages(library(lavaan)); f<-sem("level: 1\\n fw =~ y1 + y2 + y3\\n fw ~ x1 + x2 + x3\\nlevel: 2\\n fb =~ y1 + y2 + y3\\n fb ~ w1 + w2", data=Demo.twolevel, cluster="cluster"); '
                             'cat(jsonlite::toJSON(list(fm=as.list(fitMeasures(f,c("chisq","df","srmr_within","srmr_between"))), est=parameterEstimates(f)$est), digits=NA, auto_unbox=TRUE))'))
    for k, v in ref["fm"].items():
        assert abs(r["fit"][k] - v) < 1e-6, k
    assert np.allclose([p["est"] for p in r["params"]], ref["est"], atol=1e-6)


@needs_r
def test_sahya_teaching_msem_is_admissible_and_stable():
    d = sahya_msem_data()
    r = run_r("msem", dict(model=sahya_msem_model(), cluster="Branch_ID", estimator="MLR", missing="listwise"),
              d[["Branch_ID"] + SE + CC + ["Target", "Coaching"]])
    assert r["admissible"] and r["nclusters"] == 120
    est = {(p["lhs"], p["op"], p["rhs"]): p["est"] for p in r["params"]}
    assert abs(est[("Target", "~", "SEw")] - 0.562) < 0.001
    assert abs(est[("indirect_b1", ":=", "a1b*b1b")] - 0.598) < 0.001
    assert abs(r["fit"]["chisq"] - 70.725) < 0.01 and r["fit"]["df"] == 74


# --------------------------------------------------------------------------------------------- lme4
@needs_r
def test_satterthwaite_matches_lmertest_reference():
    d = pd.read_csv(ROOT / "tests" / "benchmarks" / "sahya_design.csv")
    ref = json.loads((ROOT / "tests" / "benchmarks" / "lme4_reference.json").read_text())["sahya"]["M4"]["fixed"]
    terms = [c for c in d.columns if c not in ("group_id", "Target_Achievement")]
    r = run_r("lmer_inference", dict(outcome="Target_Achievement", terms=terms, re_terms=["Self_Efficacy_cwc"], group="group_id", ddf="Satterthwaite"), d)
    for row in r["table"]:
        k = "(Intercept)" if row["term"] == "Intercept" else row["term"]
        assert abs(row["df"] - ref[k]["df_satt"]) < 0.5 and abs(row["b"] - ref[k]["b"]) < 1e-4 * max(1, abs(ref[k]["b"]))


@needs_r
def test_glmm_binary_matches_direct_glmer():
    c = pd.read_excel(ROOT / "tests" / "fixtures" / "validation" / "classroom_teaching_style.xlsx")
    c["Pass"] = (c.Performance >= 75).astype(int)
    c["Mot_cwc"] = c.Motivation - c.groupby("Classroom_ID").Motivation.transform("mean")
    c["Lecture"] = (c.Teaching_Style == "Lecture").astype(int)
    r = run_r("glmm", dict(outcome="Pass", family="binomial", terms=["Mot_cwc", "Lecture"], re_terms=[], group="Classroom_ID", nAGQ=1),
              c[["Pass", "Mot_cwc", "Lecture", "Classroom_ID"]])
    b = {x["term"]: x["b"] for x in r["table"]}
    assert abs(b["Mot_cwc"] - 0.65708) < 1e-4 and abs(b["Lecture"] + 2.53221) < 1e-4 and abs(r["icc_latent"] - 0.3364) < 1e-3


@needs_r
def test_glmm_rejects_non_binary_outcome():
    d = pd.DataFrame({"y": [0, 1, 2, 1], "g": [1, 1, 2, 2]})
    with pytest.raises(RJobError):
        run_r("glmm", dict(outcome="y", family="binomial", terms=[], re_terms=[], group="g"), d)


@needs_r
def test_timeout_is_enforced():
    hs = pd.read_csv(FIX / "holzinger_swineford_1939.csv")
    with pytest.raises(RJobError) as e:
        run_r("cfa", dict(model=HS_MODEL, estimator="ML", ordered=[], missing="listwise", std_lv=False, factors={}), hs, timeout=0.05)
    assert e.value.kind == "timeout"
