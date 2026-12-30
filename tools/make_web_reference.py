"""Regenerate web/selftest_reference.json (reference values for the website's 'Check calculations' page) with server R.

    PYTHONPATH=. python tools/make_web_reference.py

The Konkan Fresh job is exactly what the software sends for the example case: the structural model, the measurement
model, data screening and 20,000 Monte Carlo draws, on the analysis-ready data (the columns the model uses).
"""
import json
import os
import re
import subprocess
from iimk_platform.examples import konkan_msem_data, konkan_msem_spec, konkan_raw
from iimk_platform.lavaan_syntax import IDENT, build_msem, measurement_spec, screen_spec

sd = float(konkan_raw()[1]["Workload_Pressure"].std())
sp = konkan_msem_spec(sd)
model = build_msem(sp)
d = konkan_msem_data()
used = [c for c in d.columns if c in set(re.findall(IDENT, model))] + ["Store_ID"]
inp = {"model": model, "cluster": "Store_ID", "estimator": "MLR", "missing": "listwise", "mc_reps": 20000, "mc_seed": 20261230,
       "measurement_model": build_msem(measurement_spec(sp)), "screen": screen_spec(sp, list(d.columns))}
os.makedirs("/tmp/ref/konkan", exist_ok=True)
json.dump(inp, open("/tmp/ref/konkan/input.json", "w"))
d[used].to_csv("/tmp/ref/konkan/data.csv", index=False, na_rep="NA")
subprocess.run(["Rscript", "tools/make_web_reference.R"], check=True)
