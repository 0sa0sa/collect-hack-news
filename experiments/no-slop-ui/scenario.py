"""Before/after walkthrough of the release queue, desktop then phone.

Task in every pass: find the blocked release and who owns it, starting from
the top of a freshly loaded page. Metrics come from the rendered DOM and land
in /work/out/metrics.json.
"""
import json
from pathlib import Path

BASE = "http://127.0.0.1:8000"
SIZE = {"width": 1280, "height": 800}

# Both pages mark each release with [data-release][data-status] and its
# status/owner with [data-role]. Measured at scrollY = 0.
MEASURE = """() => {
  const vh = innerHeight, vw = innerWidth;
  const full = r => r.height > 0 && r.top >= 0 && r.bottom <= vh && r.left >= 0 && r.right <= vw;
  const rows = [...document.querySelectorAll('[data-release]')];
  const b = document.querySelector('[data-release][data-status=blocked]');
  const st = b.querySelector('[data-role=status]').getBoundingClientRect();
  const ow = b.querySelector('[data-role=owner]').getBoundingClientRect();
  return {
    viewport: `${vw}x${vh}`,
    releases_total: rows.length,
    releases_fully_visible: rows.filter(r => full(r.getBoundingClientRect())).length,
    blocked_position: rows.indexOf(b) + 1,
    blocked_label: b.querySelector('[data-role=status]').textContent.trim(),
    blocked_status_and_owner_in_first_view: full(st) && full(ow),
    scroll_needed_px: Math.max(0, Math.ceil(Math.max(st.bottom, ow.bottom) - vh)),
    status_owner_gap_px: Math.round(Math.abs((ow.top + ow.bottom) / 2 - (st.top + st.bottom) / 2)),
  };
}"""

BOTH_VISIBLE = """() => {
  const b = document.querySelector('[data-release][data-status=blocked]');
  return ['status', 'owner'].every(k => {
    const r = b.querySelector(`[data-role=${k}]`).getBoundingClientRect();
    return r.top >= 0 && r.bottom <= innerHeight;
  });
}"""

CAPTION = """text => {
  let c = document.getElementById('__caption');
  if (!c) {
    c = document.createElement('div');
    c.id = '__caption';
    c.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;padding:10px 14px;'
      + 'background:rgba(0,0,0,.82);color:#fff;font:600 16px/1.35 system-ui,sans-serif;pointer-events:none';
    document.body.appendChild(c);
  }
  c.textContent = text;
  c.style.display = text ? 'block' : 'none';
}"""

HIGHLIGHT = """() => {
  const b = document.querySelector('[data-release][data-status=blocked]');
  for (const k of ['status', 'owner']) b.querySelector(`[data-role=${k}]`).style.outline = '3px solid #f59e0b';
}"""


async def run(page, shot):
    metrics = {"task": "find the blocked release and its owner from a fresh page load"}

    async def caption(text, hold=0.0):
        await page.evaluate(CAPTION, text)
        await page.wait_for_timeout(int(hold * 1000))

    async def snap(name):
        await page.evaluate(CAPTION, "")
        await shot(name)

    async def measure(target, label):
        m = await target.evaluate(MEASURE)
        m["data"] = await target.evaluate("JSON.stringify(RELEASES)")
        metrics[label] = m

    async def hunt(target, label):
        """Scroll like a reader, one wheel notch at a time over the target, until
        the blocked release's status and owner are both on screen."""
        steps = 0
        while not await target.evaluate(BOTH_VISIBLE) and steps < 30:
            await page.mouse.wheel(0, 200)
            await page.wait_for_timeout(450)
            steps += 1
        metrics[label]["wheel_steps_to_find"] = steps
        await target.evaluate(HIGHLIGHT)
        return steps

    # Desktop 1280x800: before, then after, each from the top of a fresh load.
    await page.goto(f"{BASE}/before.html")
    await measure(page, "before_desktop")
    await caption("Before (1280x800): which release is blocked, and who owns it?", 3)
    await snap("before-desktop")
    await page.mouse.move(640, 400)
    steps = await hunt(page, "before_desktop")
    await caption(f"Found after {steps} scroll steps. The label says 'Needs attention', not 'Blocked'.", 3.5)
    await snap("before-desktop-found")

    await page.goto(f"{BASE}/after.html")
    await measure(page, "after_desktop")
    await caption("After (same data): the blocked release is the first row, owner beside it", 1.5)
    await hunt(page, "after_desktop")
    await page.wait_for_timeout(2500)
    await snap("after-desktop")

    # Phone: stage.html holds before and after as two real 390x820 iframes.
    await page.goto(f"{BASE}/stage.html")
    await page.wait_for_load_state("load")
    phone = {"before": page.locator("#before"), "after": page.locator("#after")}
    before = await (await phone["before"].element_handle()).content_frame()
    after = await (await phone["after"].element_handle()).content_frame()
    stage_caption = "t => { document.getElementById('caption').textContent = t; }"

    async def say(text, hold):
        await page.evaluate(stage_caption, text)
        await page.wait_for_timeout(int(hold * 1000))

    async def phone_shot(side, name):
        await phone[side].screenshot(path=f"/work/out/{name}.png")

    await measure(before, "before_phone")
    await measure(after, "after_phone")
    await say("Same task on a phone. Before: hero and metric cards fill the first screen.", 3)
    await phone_shot("before", "before-phone")
    await phone_shot("after", "after-phone")
    box = await phone["before"].bounding_box()
    await page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    steps = await hunt(before, "before_phone")
    await say(f"Before: {steps} scroll steps. Status sits at the top of the card, owner below the button.", 3)
    await phone_shot("before", "before-phone-found")
    await before.click("[data-release][data-status=blocked]")
    await say("Before: tapping the card slides a sheet up from the bottom.", 3)
    await phone_shot("before", "before-phone-detail")

    await hunt(after, "after_phone")
    await say("After: the blocked row is first. Status and owner share one row.", 3)
    await after.click("[data-release][data-status=blocked] button")
    await say("After: tapping the row opens the details in place.", 3.5)
    await phone_shot("after", "after-phone-detail")

    # Control: the after layout in the original data order (blocked 5th), so
    # the sort and the layout can be told apart. Phone first, then desktop.
    await page.evaluate("document.getElementById('after').src = 'after.html?order=source'")
    await page.wait_for_timeout(500)
    after = await (await phone["after"].element_handle()).content_frame()
    await after.wait_for_load_state("load")
    await measure(after, "after_source_order_phone")
    await say("Control: the after layout in the original order. Blocked is 5th here too.", 3.5)
    await phone_shot("after", "after-source-order-phone")

    await page.goto(f"{BASE}/after.html?order=source")
    await measure(page, "after_source_order_desktop")
    await caption("Control at 1280x800: after layout, original order", 3)
    await snap("after-source-order-desktop")

    datas = {metrics[k].pop("data") for k in list(metrics) if k != "task"}
    metrics["same_data_in_both_pages"] = len(datas) == 1
    Path("/work/out/metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n")
