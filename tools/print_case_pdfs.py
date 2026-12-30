"""Print a case page (web/case-*.html) to colour and black-and-white PDFs with Chromium.
    python tools/print_case_pdfs.py web/case-konkan.html web/Konkan_Fresh_Case"""
import asyncio, pathlib, sys
from playwright.async_api import async_playwright

src, stem = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2]
FOOT = ('<div style="font-size:7.5pt;color:#666;width:100%;padding:0 14mm;display:flex;justify-content:space-between">'
        '<span>Konkan Fresh · IIM Kozhikode MLM &amp; SEM Studio · Fictional case</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>')


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for suffix, bw in (("", False), ("_BW", True)):
            pg = await b.new_page()
            await pg.goto(src.as_uri()); await pg.wait_for_timeout(500)
            if bw:
                await pg.evaluate("document.body.classList.add('bw')")
            await pg.pdf(path=f"{stem}{suffix}.pdf", format="A4", print_background=True, display_header_footer=True,
                         header_template="<div></div>", footer_template=FOOT, margin={"top": "16mm", "bottom": "16mm", "left": "16mm", "right": "16mm"})
            print("written", f"{stem}{suffix}.pdf")
        await b.close()

asyncio.run(main())
