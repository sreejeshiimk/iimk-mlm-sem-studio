"""Rebuild the single-file browser edition (Lite) from the repository's mlm_engine sources.

python legacy_web/build.py [output.html]
"""
import base64
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
orig = (HERE / "IIMK_MLM_Engine_v1.2.0_original.html").read_text(encoding="utf-8").split("\n")
files = json.loads(orig[320][len("const ENGINE_FILES = "):].rstrip().rstrip(";"))
new = {}
for p, t in files.items():
    src = ROOT / p.replace("/app/", "", 1)
    new[p] = ("b64:" + base64.b64encode(src.read_bytes()).decode()) if t.startswith("b64:") else src.read_text(encoding="utf-8")
head = (HERE / "head.html").read_text(encoding="utf-8")
tail = (HERE / "tail.js").read_text(encoding="utf-8")
out = head + "\n" + "const ENGINE_FILES = " + json.dumps(new, ensure_ascii=False) + ";\n" + orig[321] + "\n" + tail
dest = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "IIMK_MLM_Engine_v1.3.0.html"
dest.write_text(out, encoding="utf-8")
print("written", dest, len(out))
