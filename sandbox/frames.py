"""Screenshot every /work/frames/*.html to a 1280x720 PNG next to it.

Files named *.overlay.html get a transparent background. Used by
`digest video render`; needs no network.
"""
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

FRAMES = Path("/work/frames")


async def main() -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        for html in sorted(FRAMES.glob("*.html")):
            await page.goto(html.as_uri())
            await page.evaluate("document.fonts.ready")
            await page.screenshot(path=html.with_suffix(".png"), omit_background=html.name.endswith(".overlay.html"))
        await browser.close()


asyncio.run(main())
