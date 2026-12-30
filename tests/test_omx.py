"""Advanced multilevel engine (OpenMx): agreement with lme4 and lavaan, recovery of known values, and input checks."""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from iimk_platform.examples import kerala_schools_data, kerala_spec_observed, sahya_msem_data
from iimk_platform.omx_spec import OmxSpec, check, equations, interpret, params_frame, r_script
from iimk_platform.rrunner import RJobError, capabilities, run_r

HAVE = shutil.which("Rscript") is not None and capabilities().get("features", {}).get("openmx", False)
need_r = pytest.mark.skipif(not HAVE, reason="R with OpenMx not available")


def sim3(seed=7):
    rng = np.random.default_rng(seed); rows = []
    for s in range(40):
        us, w = rng.normal(), rng.normal()
        for c in range(5):
            uc, z, slope = rng.normal(0, .7), rng.normal(), rng.normal(0, .3)
            for i in range(12):
                x = rng.normal()
                rows.append((f"S{s}", f"S{s}C{c}", x, z, w, 2 + (.5 + slope + .25 * w) * x + .4 * z + .3 * w + us + uc + rng.normal(0, 1.5)))
    return pd.DataFrame(rows, columns=["school", "cls", "x", "z", "w", "y"])


def est(r):
    return {p["label"]: p["est"] for p in r["params"]}


@need_r
def test_three_level_random_intercepts_equal_lme4():
    d = sim3()
    s = OmxSpec(cluster2="cls", cluster3="school", regressions=[{"y": "y", "x": ["x"]}], random_intercepts=[{"var": "y", "levels": ["2", "3"]}],
                level2_predictors=[{"target": "ri:y", "x": ["z"]}], level3_predictors=[{"target": "ri:y", "x": ["w"]}])
    assert check(s, d) == []
    r = run_r("omx", s.payload(), d, timeout=600)
    assert r["openmx_status"] == 0 and r["n1"] == 2400 and r["n2"] == 200 and r["n3"] == 40
    L = r["lme4"]; assert L["status"] == "ok"
    assert L["max_abs_diff"] < 1e-4, L["rows"]
    ll = [x for x in L["rows"] if x["param"] == "-2 log-likelihood"][0]
    assert abs(ll["omx"] - ll["lme4"]) < 1e-3          # identical (conditional) likelihood
    dec = r["decomposition"][0]
    assert 0 < dec["icc2"] < 1 and 0 < dec["icc3"] < 1


@need_r
def test_random_slope_with_cross_level_moderation_equals_lme4():
    d = sim3(11)
    s = OmxSpec(cluster2="cls", cluster3="school", regressions=[{"y": "y", "x": ["x"]}], random_intercepts=[{"var": "y", "levels": ["2", "3"]}],
                random_slopes=[{"y": "y", "x": "x", "levels": ["2"]}],
                level2_predictors=[{"target": "ri:y", "x": ["z"]}], level3_predictors=[{"target": "ri:y", "x": ["w"]}, {"target": "rs:y:x", "x": ["w"]}])
    r = run_r("omx", s.payload(), d, timeout=900)
    L = r["lme4"]; assert L["status"] == "ok", L
    assert "x:w" in L["formula"] or "w:x" in L["formula"]
    assert L["max_abs_diff"] < 2e-3, L["rows"]
    ll = [x for x in L["rows"] if x["param"] == "-2 log-likelihood"][0]
    assert abs(ll["omx"] - ll["lme4"]) < 0.02
    e = est(r)
    assert abs(e["g_3_rs3_y__x_w"] - 0.25) < 3 * [p["se"] for p in r["params"] if p["label"] == "g_3_rs3_y__x_w"][0]


@need_r
def test_latent_model_equals_equivalent_lavaan_two_level_model():
    """Factor with a random intercept (OpenMx) = two-level SEM with equal loadings, equal slope and zero between residuals (lavaan)."""
    d = sahya_msem_data()
    items = ["SE1", "SE2", "SE3", "SE4r"]
    s = OmxSpec(cluster2="Branch_ID", factors=[{"name": "SE", "items": items}], regressions=[{"y": "Target", "x": ["SE"]}],
                random_intercepts=[{"var": "Target", "levels": ["2"]}, {"var": "SE", "levels": ["2"]}], random_cov=False, null_models=False, lme4_check=False)
    used = ["Branch_ID", "Target"] + items
    dd = d[used].dropna()
    r = run_r("omx", s.payload(), dd, timeout=900)
    model = """level: 1
  Fw =~ SE1 + l2*SE2 + l3*SE3 + l4*SE4r
  Target ~ b*Fw
level: 2
  Fb =~ SE1 + l2*SE2 + l3*SE3 + l4*SE4r
  Target ~ b*Fb
  SE1 ~~ 0*SE1
  SE2 ~~ 0*SE2
  SE3 ~~ 0*SE3
  SE4r ~~ 0*SE4r"""
    lv = run_r("msem", {"model": model, "cluster": "Branch_ID", "estimator": "ML", "missing": "listwise"}, dd, timeout=900)
    ll_lavaan = lv["fit"]["logl"]
    assert abs(-2 * ll_lavaan - r["minus2LL"]) < 0.01, (ll_lavaan, r["minus2LL"])
    e = est(r)
    pe = {(p["lhs"], p["op"], p["rhs"], p.get("level")): p["est"] for p in lv["params"]}
    assert abs(e["b_Target_SE"] - pe[("Target", "~", "Fw", 1)]) < 2e-3
    assert abs(e["load_SE_SE2"] - pe[("Fw", "=~", "SE2", 1)]) < 2e-3
    assert abs(e["var_ri2_SE"] - pe[("Fb", "~~", "Fb", 2)]) < 2e-3
    assert abs(e["resvar_SE"] - pe[("Fw", "~~", "Fw", 1)]) < 2e-3


@need_r
def test_kerala_teaching_model_recovers_generating_values():
    d = kerala_schools_data()
    s = kerala_spec_observed(); s.null_models = False
    used = sorted(set([s.cluster2, s.cluster3] + s.l1_vars() + s.l2_vars() + s.l3_vars()))
    r = run_r("omx", s.payload(), d[used], timeout=1200)
    truth = json.load(open("tests/fixtures/validation/kerala_schools_truth.json"))
    pr = {p["label"]: p for p in r["params"]}
    for lab, true in [("b_Achievement_Hours_cwc", truth["b_hours"]), ("g_2_rs2_Achievement__Hours_cwc_Support_c", truth["g_hours_support"])]:
        assert abs(pr[lab]["est"] - true) < 3 * pr[lab]["se"], (lab, pr[lab]["est"], true)
    assert r["lme4"]["status"] == "ok" and r["lme4"]["max_abs_diff"] < 5e-3


def test_checks_refuse_invalid_models():
    d = sim3()
    base = dict(cluster2="cls", cluster3="school", regressions=[{"y": "y", "x": ["x"]}], random_intercepts=[{"var": "y", "levels": ["2"]}])
    assert check(OmxSpec(**base), d) == []
    bad_nest = d.copy(); bad_nest.loc[0, "school"] = "S39"
    assert any("nested" in p for p in check(OmxSpec(**base), bad_nest))
    assert any("varies within" in p for p in check(OmxSpec(**base, level2_predictors=[{"target": "ri:y", "x": ["x"]}]), d))
    assert any("fixed effect" in p for p in check(OmxSpec(**{**base, "random_slopes": [{"y": "y", "x": "z", "levels": ["2"]}]}), d))
    lat = dict(base, factors=[{"name": "F", "items": ["x", "z", "w"]}], regressions=[{"y": "y", "x": ["F"]}], random_slopes=[{"y": "y", "x": "F", "levels": ["2"]}])
    assert any("numerical integration" in p for p in check(OmxSpec(**lat), d))
    d2 = d.rename(columns={"x": "x.1"})
    assert any("characters OpenMx" in p for p in check(OmxSpec(**{**base, "regressions": [{"y": "y", "x": ["x.1"]}]}), d2))
    assert any("not multilevel" in p for p in check(OmxSpec(**{**base, "random_intercepts": []}), d))


def test_equations_interpretation_and_script():
    s = kerala_spec_observed()
    eq = equations(s)
    assert any("Level 3" in e for e in eq) and any(r"\pi_{1jk}" in e for e in eq)
    scr = r_script(s)
    assert "omx_build" in scr and "OpenMx" in scr and '"Class_ID"' in scr
    fake = {"n1": 10, "n2": 2, "n3": 1, "dropped": 0, "OpenMx_version": "x", "openmx_status": 0,
            "params": [{"label": "b_y_x", "level": 1, "type": "Level-1 regression (fixed effect)", "lhs": "y", "op": "~", "rhs": "x", "est": .5, "se": .1, "z": 5, "pvalue": 1e-6, "ci.lower": .3, "ci.upper": .7}]}
    txt = interpret(fake, s)
    assert any("x → y" in t for t in txt)
    assert params_frame(fake).iloc[0]["Parameter"] == "y ← x"
