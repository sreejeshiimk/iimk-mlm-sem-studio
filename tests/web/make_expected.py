"""Writes tests/web/expected.json from the Python reference implementations (lavaan_syntax, pandas)."""
import json, pathlib, numpy as np, pandas as pd
from iimk_platform import lavaan_syntax as L
from iimk_platform.examples import sahya_msem_model, sahya_msem_data, SE, CC, konkan_msem_spec, konkan_msem_data, konkan_raw
OUT = pathlib.Path(__file__).with_name("expected.json")
d = sahya_msem_data()
cases = {
  "ok_cfa": ("F1 =~ a + b + c\nF2 =~ d + e + f\nF1 ~~ F2", list("abcdef"), False),
  "bad_call": ("F1 =~ a + b + c\nx := system(1)", list("abc"), False),
  "bad_string": ("F1 =~ a + 'b' + c", list("abc"), False),
  "unknown_var": ("F1 =~ a + b + zz", list("abc"), False),
  "label_def": ("y ~ p1*x\nm ~ p2*y\nind := p1*p2", ["x", "y", "m"], False),
  "bad_def": ("y ~ p1*x\nind := p1*exp(p9)", ["x", "y"], False),
  "assign": ("F1 =~ a + b\nk <- 3", list("ab"), False),
  "missing_level": ("level: 1\n F =~ a + b + c", list("abc"), True),
  "level_in_cfa": ("level: 1\n F =~ a + b + c\nlevel: 2\n G =~ a + b + c", list("abc"), False),
  "sahya": (sahya_msem_model(), list(d.columns), True),
  "konkan": (L.build_msem(konkan_msem_spec(4.2713)), list(konkan_msem_data().columns), True),
}
val = {k: L.validate_syntax(m, set(o), t) for k, (m, o, t) in cases.items()}
g = d["Branch_ID"]
def icc1(y):
    x = pd.DataFrame({"y": d[y], "g": g}).dropna(); N=len(x); J=x.g.nunique(); gm=x.y.mean()
    grp=x.groupby("g").y; n=grp.size(); m=grp.mean()
    ssb=(n*(m-gm)**2).sum(); ssw=((x.y-grp.transform("mean"))**2).sum()
    msb=ssb/(J-1); msw=ssw/(N-J); n0=(N-(n**2).sum()/N)/(J-1)
    return (msb-msw)/(msb+(n0-1)*msw)
json.dump({"cases": {k: [m, o, t] for k, (m, o, t) in cases.items()}, "valid": val, "sahya_model": sahya_msem_model(),
           "icc": {v: icc1(v) for v in ["SE1", "CC2", "Target", "Market_Potential"]},
           "sahya_cols": list(d.columns), "sahya_n": len(d),
           "sahya_sum": {c: float(d[c].sum()) for c in ["SE4r", "CC3r", "Coaching", "Target", "Market_Potential"]},
           "konkan_model": L.build_msem(konkan_msem_spec(4.2713)), "konkan_desc": L.defined_descriptions(konkan_msem_spec(4.2713)),
           "konkan_wl_sd": float(konkan_raw()[1]["Workload_Pressure"].std()),
           "konkan_sum": {c: float(konkan_msem_data()[c].sum()) for c in ["PS3r", "SL_c", "WL_c", "SLxWL"]},
           "konkan_measurement_model": L.build_msem(L.measurement_spec(konkan_msem_spec(4.2713))),
           "konkan_screen": L.screen_spec(konkan_msem_spec(4.2713), list(konkan_msem_data().columns)),
           "konkan_checks": __import__("iimk_platform.sem_text", fromlist=["x"]).screening_checks(json.load(open(pathlib.Path(__file__).parents[2] / "docs/benchmarks/konkan_reference_result.json"))),
           "fmt_num": {str(v): L.fmt_num(v) for v in [4.2713, -4.2713, 10.0, 0.5, -0.0, 1e-05, -4.27134, 123456.789]}}, OUT.open("w"), indent=1)
print("written", OUT)
