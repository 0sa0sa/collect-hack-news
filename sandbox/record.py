"""Run an experiment's scenario in headless Chromium and record it.

The experiment folder (mounted at /work/exp) provides scenario.py with
`async def run(page, shot)`. `shot(name)` saves a screenshot. The video and
screenshots land in /work/out. A scenario may export SIZE
(viewport and video size); the default is 1280x800.
"""
import asyncio
import importlib.util
import shutil
from pathlib import Path

from playwright.async_api import async_playwright

EXP = Path("/work/exp")
OUT = Path("/work/out")
DEFAULT_SIZE = {"width": 1280, "height": 800}


async def main() -> None:
    spec = importlib.util.spec_from_file_location("scenario", EXP / "scenario.py")
    scenario = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scenario)
    size = getattr(scenario, "SIZE", DEFAULT_SIZE)
    tmp = OUT / "raw"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport=size, record_video_dir=tmp, record_video_size=size, locale="en-US", timezone_id="UTC")
        page = await ctx.new_page()

        async def shot(name: str) -> None:
            await page.screenshot(path=OUT / f"{name}.png")

        await scenario.run(page, shot)
        video = page.video
        await ctx.close()
        await browser.close()
    shutil.move(await video.path(), OUT / "recording.webm")
    shutil.rmtree(tmp, ignore_errors=True)


asyncio.run(main())
