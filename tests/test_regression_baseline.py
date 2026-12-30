"""Regression gate: the engine must reproduce the v1.3.0 baseline estimates on the two teaching datasets.

A change that alters these numbers changes statistical meaning and needs explicit approval
(update the baseline only in a commit that says why)."""
import json, subprocess, sys, pathlib
HERE = pathlib.Path(__file__).parent
BASE = json.loads((HERE / "baseline" / "engine_estimates_v1.3.0.json").read_text())
# Known, approved deviations from the baseline (none yet). Keys: "dataset/model/quantity/term".
APPROVED_CHANGES: set[str] = set()

def test_engine_matches_baseline():
    subprocess.run([sys.executable, "export_engine.py"], cwd=HERE / "benchmarks", check=True, capture_output=True)
    NEW = json.loads((HERE / "benchmarks" / "engine_estimates.json").read_text())
    bad = []
    for tag in BASE:
        for k, m in BASE[tag].items():
            if not k.startswith("M"): continue
            for t, v in m["fixed"].items():
                for q in ("b", "se"):
                    key = f"{tag}/{k}/{q}/{t}"
                    a, b = NEW[tag][k]["fixed"][t][q], v[q]
                    if abs(a - b) > 1e-6 * max(1, abs(b)) and key not in APPROVED_CHANGES:
                        bad.append((key, b, a))
            for t, v in m["tau"].items():
                if abs(NEW[tag][k]["tau"][t] - v) > 1e-6 * max(1, abs(v)): bad.append((f"{tag}/{k}/tau/{t}", v, NEW[tag][k]["tau"][t]))
    assert not bad, f"{len(bad)} estimates differ from the v1.3.0 baseline: {bad[:5]}"
