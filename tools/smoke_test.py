"""Quick installation check:  python tools/smoke_test.py   (prints PASS/FAIL per component)."""
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ok = True


def step(name, fn):
    global ok
    t = time.time()
    try:
        msg = fn()
        print(f"PASS  {name}  ({time.time() - t:.1f}s) {msg or ''}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"FAIL  {name}: {type(e).__name__}: {e}")


def hlm():
    import matplotlib
    matplotlib.use("Agg")
    import pandas as pd
    from iimk_platform import hlm_bridge
    st = hlm_bridge.new_state()
    hlm_bridge.set_data(st, pd.read_excel(ROOT / "tests" / "fixtures" / "validation" / "classroom_teaching_style.xlsx"), "classroom")
    hlm_bridge.run(st, dict(group="Classroom_ID", outcome="Performance", bootstrap=20, influence=False,
                            l1=[dict(name="Motivation", center="cwc")], random_slopes=["Motivation"]))
    return f"ICC = {st['R']['null']['icc']:.3f} (expected 0.394)"


def r():
    from iimk_platform.rrunner import capabilities
    c = capabilities()
    if c.get("status") != "ok":
        raise RuntimeError(c.get("message"))
    missing = [k for k, v in c["features"].items() if not v]
    if missing:
        raise RuntimeError("missing features: " + ", ".join(missing))
    return c["R"]


def cfa():
    import pandas as pd
    from iimk_platform.rrunner import run_r
    hs = pd.read_csv(ROOT / "tests" / "fixtures" / "holzinger_swineford_1939.csv")
    m = "visual =~ x1 + x2 + x3\ntextual =~ x4 + x5 + x6\nspeed =~ x7 + x8 + x9"
    res = run_r("cfa", dict(model=m, estimator="ML", ordered=[], missing="listwise", std_lv=False, factors={}), hs[[f"x{i}" for i in range(1, 10)]])
    assert round(res["fit"]["chisq"], 3) == 85.306
    return "chi-square 85.306 (lavaan reference)"


def msem():
    from iimk_platform.examples import CC, SE, sahya_msem_data, sahya_msem_model
    from iimk_platform.rrunner import run_r
    d = sahya_msem_data()
    res = run_r("msem", dict(model=sahya_msem_model(), cluster="Branch_ID", estimator="MLR", missing="listwise"), d[["Branch_ID"] + SE + CC + ["Target", "Coaching"]])
    assert res["admissible"]
    return f"two-level SEM admissible, chi-square {res['fit']['chisq']:.3f} (expected 70.725)"


def omx():
    from iimk_platform.examples import kerala_schools_data
    from iimk_platform.omx_spec import OmxSpec
    from iimk_platform.rrunner import run_r
    d = kerala_schools_data()
    s = OmxSpec(cluster2="Class_ID", cluster3="School_ID", regressions=[{"y": "Achievement", "x": ["Hours_cwc", "SES"]}],
                random_intercepts=[{"var": "Achievement", "levels": ["2", "3"]}], level2_predictors=[{"target": "ri:Achievement", "x": ["Support_c"]}],
                level3_predictors=[{"target": "ri:Achievement", "x": ["Resources_c"]}], null_models=False)
    res = run_r("omx", s.payload(), d[["Class_ID", "School_ID", "Achievement", "Hours_cwc", "SES", "Support_c", "Resources_c"]])
    assert res["openmx_status"] == 0 and res["lme4"]["max_abs_diff"] < 1e-3
    return f"three-level model; OpenMx and lme4 agree within {res['lme4']['max_abs_diff']:.1e}"


step("Python statistical engine (HLM)", hlm)
step("R and packages", r)
step("CFA (lavaan)", cfa)
step("Two-level SEM (lavaan)", msem)
step("Three-level model (OpenMx, checked against lme4)", omx)
print("\nRESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
