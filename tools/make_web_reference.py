"""Regenerate web/selftest_reference.json (reference values for the website's 'Check calculations' page) with server R.

    PYTHONPATH=. python tools/make_web_reference.py
"""
import json
import os
import subprocess
from iimk_platform.examples import sahya_msem_data, sahya_msem_model

os.makedirs("/tmp/ref/sahya", exist_ok=True)
json.dump({"model": sahya_msem_model(), "cluster": "Branch_ID", "estimator": "MLR", "missing": "listwise"}, open("/tmp/ref/sahya/input.json", "w"))
sahya_msem_data().to_csv("/tmp/ref/sahya/data.csv", index=False)
open("/tmp/ref/sahya_model.txt", "w").write(sahya_msem_model() + "\n")
subprocess.run(["Rscript", "tools/make_web_reference.R"], check=True)
