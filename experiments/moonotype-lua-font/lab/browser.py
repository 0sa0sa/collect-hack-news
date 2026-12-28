"""After: the same programs in Playwright's Chromium, with the font loaded the way the README says (woff2, a <pre>
with font-feature-settings "calt", "curs"). Offline: the page and the font are inlined, nothing is fetched.

    python3 lab/browser.py /work/out/results/before/lua.json /work/out/after/results/after/fuel.json \
        --reps 5 --out results/after/browser.json --shots results/after/png --video results/after/video

A browser gives no text back, so output is compared as pixels: the strip under the program line is screenshotted
and compared with the strip drawn by `io.write("<Lua's output>")`, a program that only prints. That reference is
first checked with HarfBuzz 15 (it must read back as Lua's output). For each program:
  first   on a fresh page, the very first line laid out: right / out of fuel / different (saved as PNG)
  again   the same line laid out twice more after something else
  need    the shortest line that draws the right output (bisection on trailing spaces)
  ms      layout time of the line (a new <pre>, getBoundingClientRect), --reps after a warm-up, and the same text in
          Liberation Mono as the control. Each rep uses a slightly different font size so no shaping cache is hit.
"""
import argparse
import base64
import hashlib
import json
import statistics
from pathlib import Path

from playwright.sync_api import sync_playwright

from mt import FONT, Moonotype
from programs import PROGRAMS, sweep_programs

FS, LH, W, H = 20, 26, 1200, 480
TOP = 8000  # longest line tried in Chromium: a line that never finishes burns time in proportion to its length
WOFF2 = FONT.replace(".ttf", ".woff2")


def html(woff: str, extra: str = "", body: str = '<pre id="p"></pre>') -> str:
    return f"""<!doctype html><meta charset="utf-8"><style>
@font-face {{ font-family: Moonotype; src: url(data:font/woff2;base64,{woff}) format("woff2"); }}
body {{ margin: 0; background: #fff; }}
pre {{ font-family: Moonotype; white-space: pre; letter-spacing: 0; font-feature-settings: "calt", "curs";
      font-size: {FS}px; line-height: {LH}px; margin: 0; padding: 0 12px; width: {W - 24}px; height: {H}px; overflow: hidden; }}
pre.t {{ position: absolute; left: 0; top: {H + 40}px; height: auto; }}
{extra}</style>{body}"""


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Page:
    def __init__(self, browser, woff):
        self.pg = browser.new_page(viewport={"width": W, "height": H + 200})
        self.pg.set_content(html(woff))
        self.pg.evaluate(f"document.fonts.load('{FS}px Moonotype')")
        assert self.pg.evaluate(f"document.fonts.check('{FS}px Moonotype')"), "font did not load"

    def strip(self, text: str, path: str | None = None, whole: bool = False) -> str:
        self.pg.evaluate("t => document.getElementById('p').textContent = t", text)
        clip = {"x": 0, "y": 0 if whole else LH, "width": W, "height": H if whole else H - LH}
        return hashlib.sha256(self.pg.screenshot(clip=clip, path=path)).hexdigest()

    def layout_ms(self, text: str, family: str, fs: float) -> float:
        return self.pg.evaluate("""([t, fam, fs]) => { const el = document.createElement('pre'); el.className = 't';
            el.style.fontFamily = fam; el.style.fontSize = fs + 'px'; el.textContent = t;
            const t0 = performance.now(); document.body.appendChild(el); el.getBoundingClientRect(); void el.offsetWidth;
            const dt = performance.now() - t0; el.remove(); return dt; }""", [text, family, fs])

    def close(self):
        self.pg.close()


def stats(ms):
    return {"median": round(statistics.median(ms), 3), "min": round(min(ms), 3), "max": round(max(ms), 3), "n": len(ms)}


def record_demo(browser, woff, video_dir: str, fizz: str, loop: str, loop_need: int):
    """A short screen recording: FizzBuzz typed in, then a loop that runs out of fuel until spaces are added."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=video_dir,
                              record_video_size={"width": 1280, "height": 720})
    pg = ctx.new_page()
    extra = """body { padding: 36px 40px; background: #fafafa; } #cap { font: 22px "Noto Sans CJK JP", sans-serif; color: #333; margin-bottom: 18px; }
pre#p { font-size: 22px; line-height: 29px; width: 1180px; height: 560px; padding: 16px; background: #fff; border: 1px solid #ddd; border-radius: 8px; }
#n { font: 18px "Noto Sans CJK JP", sans-serif; color: #666; margin-top: 10px; }"""
    pg.set_content(html(woff, extra, '<div id="cap"></div><pre id="p"></pre><div id="n"></div>'))
    pg.evaluate("document.fonts.load('22px Moonotype')")
    pg.evaluate("t => document.getElementById('p').textContent = t", "print(1)")  # first layout, off the record
    pg.evaluate("t => document.getElementById('p').textContent = t", "")
    set_ = "([t, c, n]) => { document.getElementById('p').textContent = t; document.getElementById('cap').textContent = c; document.getElementById('n').textContent = n; }"
    cap = "Chromium 145 + Moonotype: 1 行の Lua を打つと、フォントが下に出力を描く"
    pg.wait_for_timeout(600)
    for i in range(1, len(fizz) + 1, 2):
        pg.evaluate(set_, [fizz[:i], cap, f"行の長さ {i} 文字"])
        pg.wait_for_timeout(28)
    pg.evaluate(set_, [fizz, cap, f"行の長さ {len(fizz)} 文字"])
    pg.wait_for_timeout(2500)
    cap = "1 から 1000 まで足すループ: 行が短いと燃料切れ (out of fuel)"
    for i in range(1, len(loop) + 1, 2):
        pg.evaluate(set_, [loop[:i], cap, f"行の長さ {i} 文字"])
        pg.wait_for_timeout(28)
    pg.evaluate(set_, [loop, cap, f"行の長さ {len(loop)} 文字（行末の空白 0 個）"])
    pg.wait_for_timeout(2000)
    cap = "行末に空白（燃料）を足していくと、どこかで答えが出る"
    for L in range(len(loop), loop_need + 9, 2):
        pg.evaluate(set_, [loop.ljust(L), cap, f"行の長さ {L} 文字（行末の空白 {L - len(loop)} 個）"])
        pg.wait_for_timeout(90)
    pg.wait_for_timeout(2500)
    path = pg.video.path()
    ctx.close()
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lua_json")
    ap.add_argument("fuel_json")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shots", required=True)
    ap.add_argument("--video", required=True)
    a = ap.parse_args()
    lua = json.loads(Path(a.lua_json).read_text())
    wheel_need = {r["id"]: r["need"]["wheel"] for r in json.loads(Path(a.fuel_json).read_text())["rows"]}
    m = Moonotype()
    woff = base64.b64encode(Path(WOFF2).read_bytes()).decode()
    shots = Path(a.shots)
    shots.mkdir(parents=True, exist_ok=True)
    work = [(pid, "readme", prog, lua["programs"][pid]["output"].replace("\t", " ")) for pid, _, prog, _, _ in PROGRAMS]
    work += [(sid, tier, prog, lua["sweeps"][sid]["output"]) for sid, tier, n, prog, _ in sweep_programs()]
    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        print("Chromium", browser.version)
        page = Page(browser, woff)
        page.strip("print(1)")  # this page's first layout, not measured
        oof = page.strip("local s=0 for i=1,1000 do s=s+i end print(s)")  # drawn "error: out of fuel"
        print(f"{'program':14} {'chars':>5} {'HB15 need':>9} {'Chromium need':>13} {'drawn':>12} {'fresh page':>12} {'again':>7} "
              f"{'layout ms median (min-max)':>27} {'mono ms':>8}")
        for pid, group, prog, want in work:
            ref_prog = f'io.write("{esc(want)}")'
            ref_check = m.run(ref_prog, 400)
            assert ref_check.output == want and ref_check.error is None, f"reference for {pid} does not read back: {ref_check}"
            ref = page.strip(ref_prog.ljust(400))
            assert ref == page.strip(ref_prog.ljust(401)) and ref != oof, f"reference for {pid} is not stable"
            ample = min(TOP, max(1000, 2 * (wheel_need.get(pid) or TOP)))
            cls = lambda h: "right" if h == ref else "out of fuel" if h == oof else "different"  # noqa: E731
            # the first line laid out with the font on a fresh page, then the same line twice more after another one
            fresh = Page(browser, woff)
            first_cls = cls(fresh.strip(prog.ljust(ample)))
            if first_cls != "right":  # keep a picture of it (a screenshot does not lay the line out again)
                fresh.pg.screenshot(clip={"x": 0, "y": 0, "width": W, "height": H}, path=str(shots / f"first-{pid}.png"))
            fresh.strip("print(1)")
            again_cls = [cls(fresh.strip(prog.ljust(ample))) for _ in range(2)]
            fresh.close()
            # on the long-lived page: what it draws with ample fuel, then the shortest line that draws the right output
            drawn = cls(page.strip(prog.ljust(ample)))
            if drawn != "right":
                page.strip(prog.ljust(ample), str(shots / f"wrong-{pid}.png"), whole=True)
            ok = lambda n: page.strip(prog.ljust(n)) == ref  # noqa: E731
            need, hi = None, None
            if ok(len(prog)):
                need = len(prog)
            elif drawn == "right":
                hi = ample
            elif ample < TOP and ok(TOP):
                hi = TOP
            if hi:
                lo = len(prog)
                while hi - lo > 1:
                    mid = (lo + hi) // 2
                    lo, hi = (lo, mid) if ok(mid) else (mid, hi)
                need = hi
                assert ok(hi + 1) and ok(hi + 9), f"not monotone at {hi}: {pid}"
            L = need or ample
            # layout time: every rep a different number of trailing spaces, so Chromium cannot reuse a shaped line
            page.layout_ms(prog.ljust(L + 50), "Moonotype", FS)
            page.layout_ms(prog.ljust(L + 50), "Liberation Mono", FS)
            ms = [page.layout_ms(prog.ljust(L + i), "Moonotype", FS) for i in range(a.reps)]
            cms = [page.layout_ms(prog.ljust(L + i), "Liberation Mono", FS) for i in range(a.reps)]
            again_ok = all(c == drawn for c in again_cls)
            rows.append({"id": pid, "group": group, "chars": len(prog), "need": need, "wheel_need": wheel_need.get(pid),
                         "drawn": drawn, "first": first_cls, "again": again_cls, "line": L, "ms": stats(ms), "control_ms": stats(cms)})
            t = rows[-1]["ms"]
            print(f"{pid:14} {len(prog):5d} {str(wheel_need.get(pid)):>9} {str(need):>13} {drawn:>12} {first_cls:>12} {'same' if again_ok else 'differs':>7} "
                  f"{t['median']:10.1f} ({t['min']:.1f}-{t['max']:.1f}) {rows[-1]['control_ms']['median']:8.2f}")
        # pictures for the post: the whole <pre> at the shortest line, and the loop with and without fuel
        for pid in ("fizzbuzz", "bubblesort", "collatz"):
            prog = dict((p[0], p[2]) for p in PROGRAMS)[pid]
            page.strip(prog.ljust(400), str(shots / f"{pid}.png"), whole=True)
        loop = next(p for s, _, _, p, _ in sweep_programs() if s == "fast-1000")
        need1000 = next(r["need"] for r in rows if r["id"] == "fast-1000")
        page.strip(loop, str(shots / "fast-1000-bare.png"), whole=True)
        page.strip(loop.ljust(need1000), str(shots / "fast-1000-fuelled.png"), whole=True)
        page.close()
        fizz = dict((p[0], p[2]) for p in PROGRAMS)["fizzbuzz"]
        video = record_demo(browser, woff, a.video, fizz, loop, need1000)
        browser.close()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"chromium": "145", "font_size_px": FS, "reps": a.reps, "rows": rows, "video": Path(video).name},
                                      ensure_ascii=False, indent=1))
    right = [r["id"] for r in rows if r["drawn"] == "right"]
    first_bad = [r["id"] for r in rows if r["first"] != r["drawn"]]
    print(f"Chromium 145 draws Lua's answer for {len(right)}/{len(rows)} programs (line up to {TOP} characters); "
          f"not: {', '.join(r['id'] + ' (' + r['drawn'] + ')' for r in rows if r['drawn'] != 'right') or '-'}")
    print(f"first layout on a fresh page differs from later ones for {len(first_bad)}/{len(rows)}"
          f"{': ' + ', '.join(first_bad) if first_bad else ''} -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
