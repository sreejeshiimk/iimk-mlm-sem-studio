"""Run the Konkan Fresh case through the Studio's server path (R/lavaan) and write the publication-ready Word report.

Usage: python tools/make_konkan_sample_report.py OUT.docx [cached_result.json]
Every step is the same one the Studio's Home → Konkan Fresh (analysis-ready) and Multilevel SEM pages perform.
"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from iimk_platform.project import Project
from iimk_platform.examples import konkan_raw, konkan_msem_spec, KONKAN_HYPOTHESES
from iimk_platform.lavaan_syntax import defined_descriptions, build_msem, measurement_spec, screen_spec, IDENT
from iimk_platform import msem_report
from iimk_platform.rrunner import run_r

out = Path(sys.argv[1])
a, s = konkan_raw()
p = Project(); p.name = "Konkan Fresh"
p.set_original(a, "konkan_associates.csv"); p.source_names = ["konkan_associates.csv", "konkan_stores.csv"]
d = a.merge(s, on="Store_ID", how="left", validate="many_to_one"); p.derive(d, "merge", "Level-2 file konkan_stores.csv merged on Store_ID (many-to-one)")
d = d.copy(); d["PS3r"] = 8 - d["PS3"]; p.derive(d, "reverse code", "PS3r", "PS3r = 8 − PS3")
for v, nm in (("Service_Leadership", "SL_c"), ("Workload_Pressure", "WL_c")):
    cm = s[v].mean(); d = d.copy(); d[nm] = d[v] - cm; p.derive(d, "centre", nm, f"{nm} = {v} − {cm:.4g} (mean over {len(s)} stores)")
d = d.copy(); d["SLxWL"] = d.SL_c * d.WL_c; p.derive(d, "product term", "SLxWL", "SLxWL = SL_c × WL_c")
spec = konkan_msem_spec(float(s["Workload_Pressure"].std())); m = build_msem(spec)
used = sorted({t for t in re.findall(IDENT, m) if t in d.columns} | {"Store_ID"})
payload = dict(model=m, cluster="Store_ID", estimator="MLR", missing="listwise", mc_reps=20000, mc_seed=20261230,
               measurement_model=build_msem(measurement_spec(spec)), screen=screen_spec(spec, list(d.columns)))
r = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else run_r("msem", payload, d[used], timeout=900)
rec = p.add_result("msem", "Two-level SEM", {**payload, "defined_labels": defined_descriptions(spec, {i: ["low workload pressure (−1 SD)", "high workload pressure (+1 SD)"] for i in (1, 2)}), "data_summary": msem_report.data_summary(d[used], "Store_ID", m)},
                   f"lavaan {r['lavaan_version']}", r, r.get("warnings"), d[used])
rec.hypotheses = [dict(h) for h in KONKAN_HYPOTHESES]
out.write_bytes(msem_report.build_docx(rec, p, {"lavaan": r["lavaan_version"]}))
json.dump(r, open(out.with_suffix(".json"), "w"))
for h in rec.hypotheses:
    e = msem_report.hyp_eval(r, h); print(h["code"], "supported" if e["ok"] else "NOT supported", e["evidence"])
