"""Browser test of the 'Advanced: 3 levels & random slopes' page on the Konkan Fresh example (Streamlit must be running: streamlit run app.py --server.port 8502)."""
import asyncio
import sys

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8502"


async def wait_text(pg, text, timeout_s):
    for _ in range(int(timeout_s / 2)):
        if await pg.get_by_text(text, exact=False).count():
            return True
        await pg.wait_for_timeout(2000)
    return False


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1500, "height": 1100})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL + "/advanced"); await pg.wait_for_timeout(4000)
        await pg.get_by_role("button", name="Load the Konkan Fresh example").click()
        assert await wait_text(pg, "Model equations", 60), "builder did not appear"
        await pg.wait_for_timeout(2000)
        assert await pg.locator("[data-testid='stException']").count() == 0, "exception on page"
        assert not await pg.get_by_text("Fix before running", exact=False).count(), "spec reported problems"
        await pg.get_by_role("button", name="Estimate the model").click()
        assert await wait_text(pg, "Results · omx-001", 600), "observed model results did not appear"
        await pg.wait_for_timeout(3000)
        ok = await pg.get_by_text("largest difference", exact=False).count()
        main = await pg.locator("[data-testid='stMain']").inner_text()
        assert "e\nx\nc\nl" not in main, "warning text split into characters"
        print("observed model: results shown; lme4 agreement line:", bool(ok))
        await pg.screenshot(path="/tmp/adv_observed.png", full_page=True)
        await pg.get_by_role("button", name="Latent factor with a random intercept (Konkan)").click(); await pg.wait_for_timeout(3000)
        assert not await pg.get_by_text("Fix before running", exact=False).count(), "latent spec reported problems"
        await pg.get_by_role("button", name="Estimate the model").click()
        assert await wait_text(pg, "Results · omx-002", 900), "latent model results did not appear"
        await pg.wait_for_timeout(1500)
        print("latent model: results shown; factor loading table:", bool(await pg.get_by_text("Factor loading", exact=False).count()))
        await pg.screenshot(path="/tmp/adv_latent.png", full_page=True)
        assert await pg.locator("[data-testid='stException']").count() == 0, "exception on page"
        await pg.get_by_role("link", name="Results & export").click(); await pg.wait_for_timeout(4000)
        await pg.get_by_role("button", name="Build Word report (all analyses)").click(); await pg.wait_for_timeout(5000)
        print("Word report download offered:", bool(await pg.get_by_role("button", name="Download Word report").count()))
        print("page errors:", errs)
        await b.close()

asyncio.run(main())
