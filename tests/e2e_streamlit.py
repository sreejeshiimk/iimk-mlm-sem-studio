"""End-to-end browser test of the Streamlit studio (run with the app on http://127.0.0.1:8501).

python tests/e2e_streamlit.py [screenshot_dir]
"""
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = "http://127.0.0.1:8501"
SHOTS = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/e2e_shots")
SHOTS.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parents[1]
log = []


def settle(pg, t=1.0):
    time.sleep(t)
    for _ in range(600):
        if pg.locator('[data-testid="stStatusWidget"]').count() == 0:
            break
        time.sleep(0.25)
    time.sleep(0.4)


def no_exception(pg, where):
    n = pg.locator('[data-testid="stException"]').count()
    if n:
        raise AssertionError(f"{where}: exception shown: " + pg.locator('[data-testid="stException"]').first.inner_text()[:800])


def nav(pg, name):
    pg.get_by_role("link", name=name).first.click()
    settle(pg)


def pick(pg, label, option, nth=0, exact=False):
    box = pg.get_by_label(label, exact=exact).filter(visible=True).nth(nth)
    box.click()
    pg.keyboard.type(option)
    time.sleep(0.3)
    pg.keyboard.press("Enter")
    settle(pg, 0.5)
    pg.keyboard.press("Escape")


def multi(pg, label, options, nth=0):
    for o in options:
        pick(pg, label, o, nth)


def shot(pg, name):
    pg.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL)
    settle(pg, 3)
    expect(pg.get_by_text("IIM Kozhikode MLM & SEM Studio").first).to_be_visible(timeout=60000)
    shot(pg, "01_home")

    # ---------------------------------------------------------------- two-level SEM on the example case (Konkan Fresh)
    pg.get_by_role("button", name="Konkan Fresh (analysis-ready)").click(); settle(pg)
    expect(pg.get_by_text("Analysis-ready Konkan Fresh data loaded").first).to_be_visible()
    nav(pg, "Multilevel SEM")
    pg.get_by_role("button", name="Load the Konkan Fresh case model").click(); settle(pg)
    no_exception(pg, "MSEM builder")
    expect(pg.get_by_text("level: 2").first).to_be_visible()
    pg.get_by_role("button", name="Run the two-level SEM").click(); settle(pg, 3)
    expect(pg.get_by_text(re.compile(r"Results · msem-\d+"))).to_be_visible(timeout=600000)
    expect(pg.get_by_text("Admissible solution.").first).to_be_visible()
    no_exception(pg, "MSEM results"); shot(pg, "02_msem"); log.append("MSEM ok")

    # ---------------------------------------------------------------- CFA with two factors
    nav(pg, "Measurement (CFA)")
    pg.get_by_label("Factor name").first.fill("SC"); pg.keyboard.press("Tab"); settle(pg, 0.5)
    multi(pg, "Indicators", ["SC1", "SC2", "SC3", "SC4"])
    pg.get_by_role("button", name="➕ Add factor").click(); settle(pg)
    pg.get_by_label("Factor name").nth(1).fill("PS"); pg.keyboard.press("Tab"); settle(pg, 0.5)
    multi(pg, "Indicators", ["PS1", "PS2", "PS3r", "PS4"], nth=1)
    no_exception(pg, "CFA builder")
    pg.get_by_role("button", name="Run CFA").click(); settle(pg, 3)
    expect(pg.get_by_text(re.compile(r"Results · cfa-\d+"))).to_be_visible(timeout=120000)
    expect(pg.get_by_text("Composite reliability").first).to_be_visible()
    no_exception(pg, "CFA results"); shot(pg, "03_cfa"); log.append("CFA ok")

    # ---------------------------------------------------------------- composite + recode on the Data page
    nav(pg, "Data")
    pg.get_by_role("tab", name="3 · Transform").click(); settle(pg)
    pg.get_by_text("Composite score (mean of items)").click(); settle(pg)
    for nm, its in (("Psych_Safety", ["PS1", "PS2", "PS3r", "PS4"]), ("Cust_Orientation", ["COB1", "COB2", "COB3", "COB4"])):
        pg.get_by_label("Name of the composite").first.fill(nm); pg.keyboard.press("Tab"); settle(pg, 0.5)
        multi(pg, "Items (reverse-code first", its)
        pg.get_by_label("Minimum items answered").first.fill("3"); pg.keyboard.press("Tab"); settle(pg)
        pg.get_by_role("button", name="Create composite").click(); settle(pg)
        expect(pg.get_by_text("New dataset version created").first).to_be_visible()
    pg.get_by_text("Recode to a binary indicator").click(); settle(pg)
    pick(pg, "Variable", "Cust_Orientation")
    pg.get_by_label("Threshold").first.fill("6"); pg.keyboard.press("Tab"); settle(pg, 0.5)
    pg.get_by_label("New variable name").first.fill("Top_Service"); pg.keyboard.press("Tab"); settle(pg, 0.5)
    pg.get_by_role("button", name="Create indicator").click(); settle(pg)
    expect(pg.get_by_text("Top_Service = 1 if Cust_Orientation").first).to_be_visible()
    no_exception(pg, "Data transforms"); shot(pg, "04_data"); log.append("Data transforms ok")

    # ---------------------------------------------------------------- HLM from the saved Part C specification
    nav(pg, "Multilevel regression (HLM)")
    pg.get_by_text("Load a saved specification").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(str(ROOT / "sample_data" / "konkan_hlm_spec.json")); settle(pg, 2)
    pg.get_by_role("button", name="Use this specification").click(); settle(pg, 2)
    no_exception(pg, "HLM spec load")
    btn = pg.get_by_role("button", name="Run the multilevel models")
    expect(btn).to_be_enabled(timeout=30000)
    btn.click(); settle(pg, 5)
    expect(pg.get_by_text(re.compile(r"Results · hlm-\d+"))).to_be_visible(timeout=600000)
    expect(pg.get_by_text(re.compile(r"Small-sample tests for M4 \(Satterthwaite")).first).to_be_visible(timeout=120000)
    no_exception(pg, "HLM results"); shot(pg, "05_hlm"); log.append("HLM + Satterthwaite ok")
    body = pg.locator("body").inner_text()
    m = re.search(r"Cases \(N\)\s*([\d,]+)", body)
    log.append(f"HLM N shown: {m.group(1) if m else 'not found'}")

    # ---------------------------------------------------------------- GLMM (binary)
    pg.get_by_role("tab", name="Binary or count outcome (generalized)").click(); settle(pg)
    pick(pg, "Outcome", "Top_Service", exact=True)
    multi(pg, "Predictors (numeric", ["Psych_Safety"])
    pg.get_by_role("button", name="Fit the generalized mixed model").click(); settle(pg, 3)
    expect(pg.get_by_text(re.compile(r"Results · glmm-\d+"))).to_be_visible(timeout=180000)
    expect(pg.get_by_text("Odds ratio").first).to_be_visible()
    no_exception(pg, "GLMM"); shot(pg, "06_glmm"); log.append("GLMM ok")

    # ---------------------------------------------------------------- results and export
    nav(pg, "Results & export")
    pg.get_by_role("button", name="Build Word report (all analyses)").click(); settle(pg, 2)
    with pg.expect_download() as d:
        pg.get_by_role("button", name="Download Word report").click()
    d.value.save_as(str(SHOTS / "report.docx"))
    with pg.expect_download() as d2:
        pg.get_by_role("button", name="Project JSON (all results + provenance)").click()
    d2.value.save_as(str(SHOTS / "project.json"))
    no_exception(pg, "Results page"); shot(pg, "07_results"); log.append("Exports ok")

    nav(pg, "Settings")
    no_exception(pg, "Settings"); shot(pg, "08_settings")
    b.close()
print("\n".join(log))
print("page errors:", errs)
