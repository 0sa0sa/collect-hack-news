"""Run an experiment's scenario in headless Chromium and record it.

The experiment folder (mounted at /work/exp) provides scenario.py with
`async def run(page, demo)`; see Demo below. The video, screenshots and
timeline.json land in /work/out. A scenario may export SIZE (viewport and
video size); the default is 1280x800.
"""
import asyncio
import importlib.util
import json
import shutil
import time
from pathlib import Path

from playwright.async_api import async_playwright

EXP = Path("/work/exp")
OUT = Path("/work/out")
DEFAULT_SIZE = {"width": 1280, "height": 800}

# Drawn in the top frame only and driven from Python, so the cursor also
# shows while the mouse is over an iframe (whose events the top frame never
# sees). The last position survives navigation through sessionStorage.
OVERLAY = """(() => {
  if (window !== window.top) return;
  const css = `
    #__cur { position: fixed; left: 0; top: 0; z-index: 2147483647; pointer-events: none;
             width: 36px; height: 36px; margin: -4px 0 0 -6px; filter: drop-shadow(0 2px 3px rgba(0,0,0,.45)); }
    .__ripple { position: fixed; z-index: 2147483646; pointer-events: none; width: 80px; height: 80px;
                margin: -40px 0 0 -40px; border-radius: 50%; border: 5px solid #f59e0b;
                background: rgba(245,158,11,.25); animation: __rip .7s ease-out forwards; }
    @keyframes __rip { from { transform: scale(.25); opacity: 1 } to { transform: scale(1.3); opacity: 0 } }
    #__toast { position: fixed; top: 14px; right: 18px; max-width: 46%; z-index: 2147483645;
               pointer-events: none; padding: 10px 22px; border-radius: 10px; background: rgba(17,24,39,.9);
               color: #fff; font: 600 22px/1.3 Inter, "Noto Sans CJK JP", sans-serif; display: none; }`;
  const svg = `<svg viewBox="0 0 24 24" width="36" height="36"><path d="M3 2 L3 20 L8 15.5 L11.5 23 L14.5 21.6 L11 14.3 L18 14 Z"
    fill="#111827" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
  const mount = () => {
    const style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);
    const cur = document.createElement('div');
    cur.id = '__cur';
    cur.innerHTML = svg;
    const toast = document.createElement('div');
    toast.id = '__toast';
    document.body.append(cur, toast);
    const [x, y] = JSON.parse(sessionStorage.getItem('__cur') || '[640,400]');
    window.__demo.move(x, y);
  };
  window.__demo = {
    move(x, y) {
      sessionStorage.setItem('__cur', JSON.stringify([x, y]));
      const c = document.getElementById('__cur');
      if (c) c.style.transform = `translate(${x}px, ${y}px)`;
    },
    ripple(x, y) {
      const r = document.createElement('div');
      r.className = '__ripple';
      r.style.left = x + 'px';
      r.style.top = y + 'px';
      document.body.appendChild(r);
      setTimeout(() => r.remove(), 800);
    },
    toast(text) {
      const t = document.getElementById('__toast');
      if (!t) return;
      t.textContent = text;
      t.style.display = text ? 'block' : 'none';
    },
  };
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
})()"""


class Demo:
    """What a scenario uses to act on the page visibly and leave a timeline.

    move_click(locator): glide the cursor to the element's center, ripple, click.
    scroll(dy, over=None): wheel in visible 100px notches, optionally over a locator.
    toast(text): short label at the top of the screen ("" hides it).
    mark(id, label): append {id, label, t} to timeline.json; t is seconds since
        recording start. The video renderer cuts clips between these marks.
    shot(name, of=None): screenshot to /work/out/<name>.png, overlay hidden.
    wait(seconds).
    """

    def __init__(self, page):
        self.page = page
        self.t0 = time.monotonic()
        self.pos = (640.0, 400.0)
        self.timeline = []

    async def move_to(self, x: float, y: float, steps: int = 24) -> None:
        x0, y0 = self.pos
        for i in range(1, steps + 1):
            k = i / steps
            k = k * k * (3 - 2 * k)  # ease in-out
            px, py = x0 + (x - x0) * k, y0 + (y - y0) * k
            await self.page.mouse.move(px, py)
            await self.page.evaluate("([x, y]) => window.__demo && window.__demo.move(x, y)", [px, py])
            await self.page.wait_for_timeout(16)
        self.pos = (x, y)

    async def move_click(self, locator, pause: float = 0.35) -> None:
        await locator.scroll_into_view_if_needed()
        box = await locator.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        await self.move_to(x, y)
        await self.wait(pause)
        await self.page.evaluate("([x, y]) => window.__demo && window.__demo.ripple(x, y)", [x, y])
        await self.page.mouse.click(x, y)
        await self.wait(0.4)

    async def scroll(self, dy: int, over=None, notch: int = 100, delay: float = 0.12) -> None:
        if over is not None:
            box = await over.bounding_box()
            vp = self.page.viewport_size
            top, bottom = max(box["y"], 0), min(box["y"] + box["height"], vp["height"])
            await self.move_to(box["x"] + box["width"] / 2, (top + bottom) / 2)
        sign = 1 if dy >= 0 else -1
        left = abs(dy)
        while left > 0:
            step = min(notch, left)
            await self.page.mouse.wheel(0, sign * step)
            await self.wait(delay)
            left -= step

    async def toast(self, text: str) -> None:
        await self.page.evaluate("t => window.__demo && window.__demo.toast(t)", text)

    def mark(self, id: str, label: str) -> None:
        """Call before the action that starts a step: a clip from one mark to the next must end before the next state appears."""
        self.timeline.append({"id": id, "label": label, "t": round(time.monotonic() - self.t0, 2)})
        (OUT / "timeline.json").write_text(json.dumps(self.timeline, indent=2, ensure_ascii=False) + "\n")

    async def shot(self, name: str, of=None) -> None:
        """Without the cursor and toast; `of` limits it to one locator."""
        hide = "v => ['__cur', '__toast'].forEach(i => { const e = document.getElementById(i); if (e) e.style.visibility = v; })"
        await self.page.evaluate(hide, "hidden")
        await (of or self.page).screenshot(path=OUT / f"{name}.png")
        await self.page.evaluate(hide, "visible")

    async def wait(self, seconds: float) -> None:
        await self.page.wait_for_timeout(int(seconds * 1000))


async def main() -> None:
    spec = importlib.util.spec_from_file_location("scenario", EXP / "scenario.py")
    scenario = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scenario)
    size = getattr(scenario, "SIZE", DEFAULT_SIZE)
    tmp = OUT / "raw"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport=size, record_video_dir=tmp, record_video_size=size, locale="en-US", timezone_id="UTC")
        await ctx.add_init_script(OVERLAY)
        page = await ctx.new_page()
        demo = Demo(page)
        demo.mark("start", "recording starts")
        await scenario.run(page, demo)
        demo.mark("end", "recording ends")
        video = page.video
        await ctx.close()
        await browser.close()
    shutil.move(await video.path(), OUT / "recording.webm")
    shutil.rmtree(tmp, ignore_errors=True)


asyncio.run(main())
