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

HIGHLIGHT = """() => {
  const b = document.querySelector('[data-release][data-status=blocked]');
  for (const k of ['status', 'owner']) b.querySelector(`[data-role=${k}]`).style.outline = '3px solid #f59e0b';
}"""


async def run(page, demo):
    metrics = {"task": "find the blocked release and its owner from a fresh page load"}

    async def measure(target, label):
        m = await target.evaluate(MEASURE)
        m["data"] = await target.evaluate("JSON.stringify(RELEASES)")
        metrics[label] = m

    async def hunt(target, over, label):
        """Scroll like a reader, one 200px wheel step at a time over `over`,
        until the blocked release's status and owner are both on screen."""
        steps = 0
        while not await target.evaluate(BOTH_VISIBLE) and steps < 30:
            await demo.scroll(200, over=over if steps == 0 else None)
            await demo.wait(0.3)
            steps += 1
        metrics[label]["wheel_steps_to_find"] = steps
        await target.evaluate(HIGHLIGHT)
        return steps

    # Desktop 1280x800: before, then after, each from the top of a fresh load.
    await page.goto(f"{BASE}/before.html")
    await measure(page, "before_desktop")
    demo.mark("before-desktop", "before, desktop, fresh load")
    await demo.toast("Before · 1280x800: which release is blocked, and who owns it?")
    await demo.wait(3)
    await demo.shot("before-desktop")
    steps = await hunt(page, page.locator("main"), "before_desktop")
    demo.mark("before-desktop-found", f"before, desktop: found after {steps} wheel steps")
    await demo.toast(f"Found after {steps} scroll steps · label says 'Needs attention'")
    await demo.wait(3.5)
    await demo.shot("before-desktop-found")

    await page.goto(f"{BASE}/after.html")
    await measure(page, "after_desktop")
    demo.mark("after-desktop", "after, desktop, fresh load: blocked row first")
    await demo.toast("After · same data: blocked release first, owner beside it")
    await hunt(page, page.locator("main"), "after_desktop")
    await demo.wait(1.5)
    await demo.shot("after-desktop")
    await demo.move_click(page.locator("[data-release][data-status=blocked] button"))
    demo.mark("after-desktop-detail", "after, desktop: details open in place")
    await demo.wait(2.5)

    # Phone: stage.html holds before and after as two real 390x820 iframes.
    await page.goto(f"{BASE}/stage.html")
    await page.wait_for_load_state("load")
    phone = {"before": page.locator("#before"), "after": page.locator("#after")}
    before = await (await phone["before"].element_handle()).content_frame()
    after = await (await phone["after"].element_handle()).content_frame()
    stage_caption = "t => { document.getElementById('caption').textContent = t; }"

    async def say(text, hold):
        await page.evaluate(stage_caption, text)
        await demo.wait(hold)

    await measure(before, "before_phone")
    await measure(after, "after_phone")
    demo.mark("phone", "phone 390x820 side by side: before left, after right")
    await say("Same task on a phone. Before: hero and metric cards fill the first screen.", 3)
    await demo.shot("before-phone", of=phone["before"])
    await demo.shot("after-phone", of=phone["after"])
    steps = await hunt(before, phone["before"], "before_phone")
    demo.mark("before-phone-found", f"before, phone: found after {steps} wheel steps")
    await say(f"Before: {steps} scroll steps. Status sits at the top of the card, owner below the button.", 3)
    await demo.shot("before-phone-found", of=phone["before"])
    await demo.move_click(before.locator("[data-release][data-status=blocked]"))
    demo.mark("before-phone-detail", "before, phone: tap opens a bottom sheet")
    await say("Before: tapping the card slides a sheet up from the bottom.", 3)
    await demo.shot("before-phone-detail", of=phone["before"])

    await hunt(after, phone["after"], "after_phone")
    demo.mark("after-phone", "after, phone: blocked row first, status and owner together")
    await say("After: the blocked row is first. Status and owner share one row.", 3)
    await demo.move_click(after.locator("[data-release][data-status=blocked] button"))
    demo.mark("after-phone-detail", "after, phone: tap opens details in place")
    await say("After: tapping the row opens the details in place.", 3.5)
    await demo.shot("after-phone-detail", of=phone["after"])

    # Control: the after layout in the original data order (blocked 5th), so
    # the sort and the layout can be told apart. Phone first, then desktop.
    await page.evaluate("document.getElementById('after').src = 'after.html?order=source'")
    await demo.wait(0.5)
    after = await (await phone["after"].element_handle()).content_frame()
    await after.wait_for_load_state("load")
    await measure(after, "after_source_order_phone")
    demo.mark("control-phone", "control, phone: after layout in original order")
    await say("Control: the after layout in the original order. Blocked is 5th here too.", 3.5)
    await demo.shot("after-source-order-phone", of=phone["after"])

    await page.goto(f"{BASE}/after.html?order=source")
    await measure(page, "after_source_order_desktop")
    demo.mark("control-desktop", "control, desktop: after layout in original order")
    await demo.toast("Control at 1280x800: after layout, original order")
    await demo.wait(3)
    await demo.toast("")
    await demo.shot("after-source-order-desktop")

    datas = {metrics[k].pop("data") for k in list(metrics) if k != "task"}
    metrics["same_data_in_both_pages"] = len(datas) == 1
    Path("/work/out/metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n")
