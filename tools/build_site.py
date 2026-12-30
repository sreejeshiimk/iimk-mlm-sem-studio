"""Assemble the static website (site/) for Cloudflare Pages from its sources.

    python tools/build_site.py

Sources: web/ (portal, SEM page, case pages, styles), legacy_web/ (HLM page, built from mlm_engine/),
iimk_platform/r/ (the same R scripts the server edition runs), sample_data/ (datasets).
"""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
if SITE.exists():
    shutil.rmtree(SITE)
shutil.copytree(ROOT / "web", SITE)
(SITE / "data").mkdir(exist_ok=True)
for f in sorted((ROOT / "sample_data").iterdir()):
    if f.is_file() and not f.name.endswith("_truth.json"):   # generator truth files are for instructors, not the public site
        shutil.copy2(f, SITE / "data" / f.name)
for f in ("cfa.R", "msem.R"):
    shutil.copy2(ROOT / "iimk_platform" / "r" / f, SITE / "r" / f)
subprocess.run([sys.executable, str(ROOT / "legacy_web" / "build.py"), str(SITE / "hlm.html")], check=True)
files = sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*") if p.is_file())
print(f"site/ assembled: {len(files)} files")
for f in files:
    print("  ", f)
