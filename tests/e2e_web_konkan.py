"""Browser test of the website's SEM page on the Konkan Fresh case, with the R engine (webR) stubbed.

Everything except estimation runs for real in Chromium: loading and merging the case data, the preparation steps,
the case preset, the moderated-mediation builder, the generated lavaan syntax (must equal the server builder's),
the job sent to R (Monte Carlo settings), results tables, hypotheses and the publication-style report. Estimation
itself is replaced by the verified lavaan result (docs/benchmarks/konkan_reference_result.json), because webR cannot
be downloaded in the test environment; the live site runs the real webR.

    python tools/build_site.py && python tests/e2e_web_konkan.py
"""
import asyncio
import functools
import http.server
import json
import pathlib
import threading

from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REF = json.loads((ROOT / "docs/benchmarks/konkan_reference_result.json").read_text())
import sys
sys.path.insert(0, str(ROOT))
from iimk_platform.examples import konkan_msem_spec, konkan_raw   # noqa: E402
from iimk_platform.examples import konkan_msem_data             # noqa: E402
from iimk_platform.lavaan_syntax import build_msem, measurement_spec, screen_spec   # noqa: E402

_SP = konkan_msem_spec(float(konkan_raw()[1]["Workload_Pressure"].std()))
PY_MODEL = build_msem(_SP)
PY_MEAS = build_msem(measurement_spec(_SP))
PY_SCREEN = screen_spec(_SP, list(konkan_msem_data().columns))

STUB = """
const files = new Map();
const enc = new TextEncoder(), dec = new TextDecoder();
window.__jobs = [];
export class WebR {
  async init() {}
  async installPackages() {}
  FS = {
    mkdir: async () => {},
    writeFile: async (p, d) => { files.set(p, typeof d === "string" ? d : dec.decode(d)); },
    readFile: async (p) => enc.encode(files.get(p)),
  };
  async evalRVoid(code) {
    const m = code.match(/JOB_DIR <- "([^"]+)".*source\\("\\/iimk\\/(\\w+\\.R)"/s);
    if (!m) return;
    const input = JSON.parse(files.get(m[1] + "/input.json"));
    window.__jobs.push({ script: m[2], input, csvHead: (files.get(m[1] + "/data.csv") || "").split("\\n")[0] });
    files.set(m[1] + "/output.json", JSON.stringify(window.__REF));
  }
  async evalR() { return { toJs: async () => ({ names: ["R", "lavaan", "semTools", "jsonlite"], values: ["R version 4.6.0 (stub)", "0.6-17", "0.5-6", "1.8"] }) }; }
}
"""


def serve():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    h.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


async def main():
    srv = serve(); url = f"http://127.0.0.1:{srv.server_port}/sem.html"
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1500, "height": 1100}, accept_downloads=True)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.route("https://webr.r-wasm.org/**", lambda r: r.fulfill(status=200, content_type="text/javascript", body=STUB))
        await pg.route("https://cdnjs.cloudflare.com/**", lambda r: r.fulfill(status=200, content_type="text/javascript", body=""))
        await pg.add_init_script(f"window.__REF = {json.dumps(REF)};")
        await pg.goto(url); await pg.wait_for_timeout(1500)
        await pg.get_by_role("button", name="Konkan Fresh — analysis-ready, with the case model and hypotheses").click()
        await pg.wait_for_timeout(1200)
        body = await pg.locator("body").inner_text()
        assert "SLxWL = SL_c × WL_c" in body and "PS3r = 8 − PS3" in body, "preparation log missing"
        await pg.get_by_role("button", name="Next: specify the model →").click(); await pg.wait_for_timeout(1200)
        syn = await pg.evaluate("Array.from(document.querySelectorAll('textarea, pre')).map(e => e.value || e.textContent).find(t => t.includes('level: 1')) || ''")
        assert syn.strip() == PY_MODEL.strip(), "browser syntax differs from the server builder:\n" + syn[:4000]
        await pg.screenshot(path="/tmp/web_konkan_model.png", full_page=True)
        await pg.get_by_role("button", name="Estimate the model").click()
        await pg.wait_for_timeout(2500)
        jobs = await pg.evaluate("window.__jobs")
        assert jobs and jobs[-1]["script"] == "msem.R" and jobs[-1]["input"]["mc_reps"] == 20000 and jobs[-1]["input"]["cluster"] == "Store_ID", jobs
        assert jobs[-1]["input"]["measurement_model"].strip() == PY_MEAS.strip() and jobs[-1]["input"]["screen"] == PY_SCREEN
        assert jobs[-1]["input"]["model"].strip() == PY_MODEL.strip()
        body = await pg.locator("body").inner_text()
        for t in ["Index of moderated mediation (SLxWL) for SL_c → SCb → COBb", "at low workload pressure (−1 SD)", "Monte Carlo", "[0.069, 0.266]", "Data screening and assumption checks (14 of 14 met)"]:
            assert t in body, "results page lacks: " + t
        await pg.screenshot(path="/tmp/web_konkan_results.png", full_page=True)
        await pg.get_by_text("Report & export", exact=False).first.click(); await pg.wait_for_timeout(1200)
        body = await pg.locator("body").inner_text()
        assert body.count("Supported") >= 8 and "Not supported" not in body, "hypothesis evaluation wrong"
        await pg.screenshot(path="/tmp/web_konkan_export.png", full_page=True)
        async with pg.expect_download() as dl:
            await pg.get_by_role("button", name="Download").first.click()
        path = "/tmp/web_konkan_report.html"
        await (await dl.value).save_as(path)
        html = pathlib.Path(path).read_text()
        for t in ["Summary of Hypothesis Tests", "8 of 8 hypotheses were supported", "Descriptive Statistics, Distributions and Intraclass Correlations",
                  "Measurement Model: Factor Loadings at Each Level", "Index of Moderated Mediation", "Hayes, A. F. (2015)", "[.069, .266]",
                  "Data Screening and Assumption Checks", "14 of 14 screening and assumption checks were met", "Factor Correlations at Each Level"]:
            assert t in html, "report lacks: " + t
        rp = await b.new_page(viewport={"width": 1000, "height": 1300})
        await rp.goto("file://" + path); await rp.screenshot(path="/tmp/web_konkan_report.png", full_page=True)
        assert not errs, errs
        print("website e2e (Konkan Fresh, stubbed R): data, preparation, preset, syntax parity, job, results, hypotheses, report — all passed")
        await b.close()
    srv.shutdown()


asyncio.run(main())
