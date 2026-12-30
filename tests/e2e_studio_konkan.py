"""Browser test of the Studio (server edition) on the Konkan Fresh case, with real R/lavaan.
Streamlit must be running: streamlit run app.py --server.port 8503"""
import asyncio, sys
from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8503"


async def wait_text(pg, text, timeout_s):
    for _ in range(int(timeout_s / 2)):
        if await pg.get_by_text(text, exact=False).count():
            return True
        await pg.wait_for_timeout(2000)
    return False


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1600, "height": 1200}, accept_downloads=True)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(5000)
        await pg.get_by_role("button", name="Konkan Fresh (analysis-ready)").click()
        assert await wait_text(pg, "Analysis-ready Konkan Fresh data loaded", 30)
        await pg.get_by_role("link", name="Multilevel SEM").first.click(); await pg.wait_for_timeout(4000)
        await pg.get_by_role("button", name="Load the Konkan Fresh case model").click(); await pg.wait_for_timeout(5000)
        main = await pg.locator("[data-testid='stMain']").inner_text()
        assert "index_modmed_b1 := mw1b*b1b" in main, "syntax lacks moderated mediation"
        assert await pg.locator("[data-testid='stException']").count() == 0, "exception on page"
        await pg.get_by_role("button", name="Run the two-level SEM").click()
        assert await wait_text(pg, "Results · msem-", 600), "no results"
        await pg.wait_for_timeout(4000)
        main = await pg.locator("[data-testid='stMain']").inner_text()
        for t in ["Monte Carlo 95% CIs: 20,000 draws", "at low workload pressure (−1 SD)", "Admissible solution", "14 of 14 met"]:
            assert t in main, "results lack: " + t
        assert main.count("Supported") >= 8 and "Not supported" not in main, "hypotheses"
        await pg.screenshot(path="/tmp/studio_konkan_results.png", full_page=True)
        async with pg.expect_download() as dl:
            await pg.get_by_role("button", name="Publication-ready report (Word, APA 7)").click()
        await (await dl.value).save_as("/tmp/studio_konkan_report.docx")
        assert not errs, errs
        print("studio e2e (Konkan Fresh, real R): load, prepare, preset, estimate, MC CIs, hypotheses, Word report — all passed")
        await b.close()

asyncio.run(main())
