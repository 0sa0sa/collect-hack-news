"""Run an experiment's scenario in headless Chromium and record it.

The experiment folder (mounted at /work/exp) provides scenario.py with
`async def run(page, shot)`. `shot(name)` saves a screenshot. The video and
screenshots land in /work/out.
"""
import asyncio
import importlib.util
import shutil
from pathlib import Path

from playwright.async_api import async_playwright

EXP = Path("/work/exp")
OUT = Path("/work/out")
SIZE = {"width": 1280, "height": 720}


async def main() -> None:
    spec = importlib.util.spec_from_file_location("scenario", EXP / "scenario.py")
    scenario = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scenario)
    tmp = OUT / "raw"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport=SIZE, record_video_dir=tmp, record_video_size=SIZE, locale="en-US", timezone_id="UTC")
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
