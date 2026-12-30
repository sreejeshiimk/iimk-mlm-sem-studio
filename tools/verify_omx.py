"""Writes docs/benchmarks/omx_verification.md: the OpenMx engine compared with lme4, lavaan and known generating values.

    PYTHONPATH=. python tools/verify_omx.py
"""
import json
import pathlib
import time

from iimk_platform.examples import kerala_schools_data, kerala_spec_latent, kerala_spec_observed, sahya_msem_data
from iimk_platform.omx_spec import OmxSpec
from iimk_platform.rrunner import capabilities, run_r
from tests.test_omx import sim3

ROOT = pathlib.Path(__file__).resolve().parents[1]
out = ["# OpenMx engine: verification", "", f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `tools/verify_omx.py`. "
       f"Software: {capabilities()['R']}; OpenMx {capabilities()['packages']['OpenMx']}; lme4 {capabilities()['packages']['lme4']}; lavaan {capabilities()['packages']['lavaan']}.", ""]


def lme4_table(title, spec, d):
    t = time.time(); r = run_r("omx", spec.payload(), d, timeout=1200); secs = time.time() - t
    L = r["lme4"]
    out.extend([f"## {title}", "", f"N = {r['n1']:,} / {r['n2']:,}" + (f" / {r['n3']:,}" if r.get("n3") else "") + f"; {secs:.0f} s. lme4 formula: `{L['formula']}`", "",
                "| Parameter | OpenMx | lme4 | Difference |", "|---|---:|---:|---:|"])
    for x in L["rows"]:
        out.append(f"| {x['param']} | {x['omx']:.6f} | {x['lme4']:.6f} | {abs(x['omx'] - x['lme4']):.1e} |")
    out.extend(["", f"Largest difference: **{L['max_abs_diff']:.1e}**.", ""])
    return r


d = sim3()
lme4_table("1. Three levels, random intercepts, Level-2 and Level-3 predictors (simulated)",
           OmxSpec(cluster2="cls", cluster3="school", regressions=[{"y": "y", "x": ["x"]}], random_intercepts=[{"var": "y", "levels": ["2", "3"]}],
                   level2_predictors=[{"target": "ri:y", "x": ["z"]}], level3_predictors=[{"target": "ri:y", "x": ["w"]}], null_models=False), d)
k = kerala_schools_data(); s = kerala_spec_observed(); s.null_models = False
used = sorted(set([s.cluster2, s.cluster3] + s.l1_vars() + s.l2_vars() + s.l3_vars()))
r = lme4_table("2. Kerala Schools: three levels, random slope, cross-level moderation", s, k[used])
truth = json.load(open(ROOT / "tests/fixtures/validation/kerala_schools_truth.json"))
pr = {p["label"]: p for p in r["params"]}
out.extend(["### Recovery of the generating values (model 2)", "", "| Effect | True | Estimate (SE) |", "|---|---:|---:|"])
for lab, nm, tv in [("b_Achievement_Hours_cwc", "Study hours (within classroom)", truth["b_hours"]), ("b_Achievement_SES", "SES", truth["b_ses"]),
                    ("g_2_rs2_Achievement__Hours_cwc_Support_c", "Teacher support × study hours (cross-level)", truth["g_hours_support"]),
                    ("g_3_ri3_Achievement_Resources_c", "School resources", truth["g_ach_resources"])]:
    out.append(f"| {nm} | {tv} | {pr[lab]['est']:.3f} ({pr[lab]['se']:.3f}) |")
out.extend(["", "Model 2 omits engagement, so the teacher-support effect on the intercept also carries its indirect effect through engagement; "
            "the SES estimate absorbs the small SES–resources correlation. Random effects are single draws, so sample values differ from population values.", ""])
# 3. latent model vs equivalent lavaan model
sd = sahya_msem_data(); items = ["SE1", "SE2", "SE3", "SE4r"]; dd = sd[["Branch_ID", "Target"] + items].dropna()
sp = OmxSpec(cluster2="Branch_ID", factors=[{"name": "SE", "items": items}], regressions=[{"y": "Target", "x": ["SE"]}],
             random_intercepts=[{"var": "Target", "levels": ["2"]}, {"var": "SE", "levels": ["2"]}], random_cov=False, null_models=False, lme4_check=False)
ro = run_r("omx", sp.payload(), dd, timeout=900)
model = "level: 1\n  Fw =~ SE1 + l2*SE2 + l3*SE3 + l4*SE4r\n  Target ~ b*Fw\nlevel: 2\n  Fb =~ SE1 + l2*SE2 + l3*SE3 + l4*SE4r\n  Target ~ b*Fb\n  SE1 ~~ 0*SE1\n  SE2 ~~ 0*SE2\n  SE3 ~~ 0*SE3\n  SE4r ~~ 0*SE4r"
lv = run_r("msem", {"model": model, "cluster": "Branch_ID", "estimator": "ML", "missing": "listwise"}, dd, timeout=900)
e = {p["label"]: p["est"] for p in ro["params"]}; pe = {(p["lhs"], p["op"], p["rhs"], p.get("level")): p["est"] for p in lv["params"]}
out.extend(["## 3. Latent factor with random intercepts (OpenMx) = equivalent two-level SEM (lavaan)", "",
            "Sahya FinServ: self-efficacy factor (4 items) with a branch-level random intercept, predicting target achievement (with its own random intercept). "
            "The lavaan model has equal loadings and slopes at both levels and zero between-level item residuals, which is the same model.", "",
            "| Quantity | OpenMx | lavaan | Difference |", "|---|---:|---:|---:|"])
for nm, a, b in [("−2 log-likelihood", ro["minus2LL"], -2 * lv["fit"]["logl"]), ("Slope Target ← SE", e["b_Target_SE"], pe[("Target", "~", "Fw", 1)]),
                 ("Loading SE2", e["load_SE_SE2"], pe[("Fw", "=~", "SE2", 1)]), ("Loading SE4r", e["load_SE_SE4r"], pe[("Fw", "=~", "SE4r", 1)]),
                 ("Within factor variance", e["resvar_SE"], pe[("Fw", "~~", "Fw", 1)]), ("Between factor variance", e["var_ri2_SE"], pe[("Fb", "~~", "Fb", 2)])]:
    out.append(f"| {nm} | {a:.5f} | {b:.5f} | {abs(a - b):.1e} |")
out.extend(["", "## 4. Run times observed (2 CPU cores)", "",
            "| Model (Kerala Schools, ≈ 7,000 students) | Time |", "|---|---|",
            "| Three levels, random intercepts only | 2–5 s |", "| Three levels, random slope + cross-level moderation | ≈ 40 s |",
            "| Three-level SEM, engagement factor with random intercepts at Levels 2 and 3 | ≈ 50 s |",
            "| Two levels, engagement factor + random slope | ≈ 12 min (measured while sharing the CPUs with another job) |", "| Three levels, engagement factor + random slope | not finished after 13 min (stopped) |", ""])
(ROOT / "docs/benchmarks").mkdir(parents=True, exist_ok=True)
(ROOT / "docs/benchmarks/omx_verification.md").write_text("\n".join(out))
print("\n".join(out))
