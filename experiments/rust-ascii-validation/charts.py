"""Result charts for the post, from each side's results/{sweep,early}.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/rust-ascii-validation-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
# categorical slots 1-5 in fixed order; color follows the function, on every chart
COLOR = {"from_utf8": "#257de0", "naive": "#f47230", "branchless": "#00b894", "neon": "#f2a600", "std_is_ascii": "#ee7fac"}
LABEL = {"from_utf8": "from_utf8", "naive": "1 バイトずつ", "branchless": "OR でまとめる",
         "neon": "NEON で明示", "std_is_ascii": "標準の is_ascii()"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def human(n: int) -> str:
    return f"{n >> 20} MiB" if n >= 1 << 20 else f"{n >> 10} KiB" if n >= 1 << 10 else f"{n} B"


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def end_labels(items: list[tuple[float, str, str]], x: float, lo: float, hi: float, gap: float = 26) -> list[str]:
    """Direct labels at line ends, nudged apart vertically. items: (y, fn, text)."""
    items = sorted(items)
    ys = [y for y, _, _ in items]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + gap)
    over = ys[-1] - hi if ys and ys[-1] > hi else 0
    ys = [max(lo, y - over) for y in ys]
    out = []
    for (y0, fn, s), y in zip(items, ys):
        out.append(f'<circle cx="{x + 8}" cy="{y - 6}" r="6" fill="{COLOR[fn]}"/>')
        out.append(text(x + 20, y, s, 19, INK))
    return out


def throughput(out: Path) -> str:
    """GiB/s against input size, one line per function; whiskers are min-max of 21 runs."""
    series = [("after", f) for f in ("std_is_ascii", "neon", "branchless", "from_utf8")] + [("before", "from_utf8"), ("before", "naive")]
    rows = {"before": load(out, "before", "sweep")["rows"], "after": load(out, "after", "sweep")["rows"]}
    sizes = sorted({r["bytes"] for r in rows["after"]})
    top = max(r["gib_s"]["max"] for s in rows.values() for r in s)
    top = 20 * math.ceil(top / 20)
    x0, x1, y0, y1 = 110, 840, 640, 140
    sx = lambda b: x0 + (x1 - x0) * (math.log2(b) - math.log2(sizes[0])) / (math.log2(sizes[-1]) - math.log2(sizes[0]))
    sy = lambda v: y0 - (y0 - y1) * v / top
    o = head("入力の大きさと処理量（GiB/s、大きいほど速い）",
             "全部 ASCII の入力。線は 21 回の中央値、縦のひげは最小〜最大。点線の from_utf8 は Before 側で測った同じ関数（対照）")
    for v in range(0, top + 1, 20):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(v)}" y2="{sy(v)}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(v) + 7, str(v), 18, INK2, "end"))
    for b in sizes:
        if b not in (32, 128):
            o.append(text(sx(b), y0 + 30, human(b), 16, INK2, "middle"))
    o.append(text(x0 - 12, y1 - 22, "GiB/s", 18, INK2, "end"))
    o.append(text((x0 + x1) / 2, y0 + 62, "入力の大きさ（対数目盛）", 18, INK2, "middle"))
    labels = []
    for side, fn in series:
        pts = sorted((r["bytes"], r["gib_s"]) for r in rows[side] if r["fn"] == fn)
        dash = ' stroke-dasharray="6 6"' if side == "before" and fn == "from_utf8" else ""
        for b, g in pts:
            o.append(f'<line x1="{sx(b)}" x2="{sx(b)}" y1="{sy(g["min"])}" y2="{sy(g["max"])}" stroke="{COLOR[fn]}" stroke-width="2" opacity="0.5"/>')
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(b):.1f},{sy(g['median']):.1f}" for i, (b, g) in enumerate(pts))
        o.append(f'<path d="{path}" fill="none" stroke="{COLOR[fn]}" stroke-width="2.5"{dash}/>')
        for b, g in pts:
            o.append(f'<circle cx="{sx(b):.1f}" cy="{sy(g["median"]):.1f}" r="5" fill="{COLOR[fn]}" stroke="#ffffff" stroke-width="2">'
                     f'<title>{escape(fn)} ({side}) {human(b)}: {g["median"]:.1f} GiB/s ({g["min"]:.1f}-{g["max"]:.1f})</title></circle>')
        peak = max(pts, key=lambda p: p[1]["median"])
        name = LABEL[fn] + (" Before 側（点線）" if side == "before" and fn == "from_utf8" else "")
        labels.append((sy(pts[-1][1]["median"]), fn, f"{name}  最高 {peak[1]['median']:.0f}（{human(peak[0])}）"))
    o += end_labels(labels, x1 + 10, y1, y0)
    o.append("</svg>")
    return "\n".join(o) + "\n"


def short(out: Path) -> str:
    """ns per call on short inputs: dot = median, bar = min-max."""
    rows = load(out, "before", "sweep")["rows"] + load(out, "after", "sweep")["rows"]
    pick = [("before", "naive"), ("after", "from_utf8"), ("after", "branchless"), ("after", "neon"), ("after", "std_is_ascii")]
    before_naive = {r["bytes"]: r for r in load(out, "before", "sweep")["rows"] if r["fn"] == "naive"}
    after = {(r["fn"], r["bytes"]): r for r in load(out, "after", "sweep")["rows"]}
    sizes = [16, 32, 64]
    get = lambda side, fn, b: before_naive[b] if fn == "naive" else after[(fn, b)]
    top = max(get(s, f, b)["ns"]["max"] for s, f in pick for b in sizes)
    top = 4 * math.ceil(top / 4)
    o = head("短い入力での 1 回あたりの時間（ns、小さいほど速い）",
             "JSON のキーや 1 行のテキストくらいの長さ。点は 21 回の中央値、横棒は最小〜最大（関数呼び出しの手間も含む）")
    panel_w = 280
    for p, b in enumerate(sizes):
        px = 300 + p * (panel_w + 40)
        sx = lambda v: px + (panel_w - 30) * v / top
        o.append(text(px, 160, f"{b} バイト", 24, weight=700))
        for v in range(0, top + 1, 4):
            o.append(f'<line x1="{sx(v)}" x2="{sx(v)}" y1="185" y2="600" stroke="{GRID}"/>')
            o.append(text(sx(v), 630, str(v), 16, INK2, "middle"))
        for i, (side, fn) in enumerate(pick):
            y = 230 + i * 80
            if p == 0:
                o.append(text(60, y + 7, LABEL[fn], 20))
            r = get(side, fn, b)["ns"]
            o.append(f'<line x1="{sx(r["min"])}" x2="{sx(r["max"])}" y1="{y}" y2="{y}" stroke="{COLOR[fn]}" stroke-width="4" stroke-linecap="round" opacity="0.5"/>')
            o.append(f'<circle cx="{sx(r["median"]):.1f}" cy="{y}" r="9" fill="{COLOR[fn]}" stroke="#ffffff" stroke-width="2">'
                     f'<title>{escape(fn)} {b} B: {r["median"]:.2f} ns ({r["min"]:.2f}-{r["max"]:.2f})</title></circle>')
            o.append(text(sx(r["max"]) + 12, y + 6, f'{r["median"]:.1f}', 17, INK))
    o.append(text(300 + (3 * panel_w + 80) / 2, 665, "ns / 回", 18, INK2, "middle"))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def early(out: Path) -> str:
    """µs per call on 64 KiB with one non-ASCII byte, by its position (After run, 4 functions)."""
    rows = load(out, "after", "early")["rows"]
    labels = []
    for r in rows:
        if r["label"] not in labels:
            labels.append(r["label"])
    fns = ["naive", "from_utf8", "branchless", "neon"]
    lo_v, hi_v = 0.001, 20.0
    x0, x1, y0, y1 = 110, 900, 620, 140
    sx = lambda i: x0 + (x1 - x0) * i / (len(labels) - 1)
    sy = lambda v: y0 - (y0 - y1) * (math.log10(max(v, lo_v)) - math.log10(lo_v)) / (math.log10(hi_v) - math.log10(lo_v))
    o = head("64 KiB のどこかに非 ASCII が 1 バイトあるときの時間（µs、対数目盛）",
             "途中で抜ける版は早く見つかるほど速い。OR でまとめる版は位置によらず全部読む。21 回の中央値、ひげは最小〜最大")
    for v in (0.001, 0.01, 0.1, 1, 10):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(v)}" y2="{sy(v)}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(v) + 7, f"{v:g}", 18, INK2, "end"))
    names = {"none": "なし", "end": "最後"}
    for i, lab in enumerate(labels):
        o.append(text(sx(i), y0 + 30, names.get(lab, lab), 17, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 62, "非 ASCII の位置（入力の先頭からの割合）", 18, INK2, "middle"))
    ends = []
    for fn in fns:
        pts = [next(r["ns"] for r in rows if r["fn"] == fn and r["label"] == lab) for lab in labels]
        for i, t in enumerate(pts):
            o.append(f'<line x1="{sx(i)}" x2="{sx(i)}" y1="{sy(t["min"] / 1e3)}" y2="{sy(t["max"] / 1e3)}" stroke="{COLOR[fn]}" stroke-width="2" opacity="0.5"/>')
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(t['median'] / 1e3):.1f}" for i, t in enumerate(pts))
        o.append(f'<path d="{path}" fill="none" stroke="{COLOR[fn]}" stroke-width="2.5"/>')
        for i, t in enumerate(pts):
            o.append(f'<circle cx="{sx(i):.1f}" cy="{sy(t["median"] / 1e3):.1f}" r="5" fill="{COLOR[fn]}" stroke="#ffffff" stroke-width="2">'
                     f'<title>{escape(fn)} {labels[i]}: {t["median"] / 1e3:.3f} µs</title></circle>')
        ends.append((sy(pts[-1]["median"] / 1e3), fn, f'{LABEL[fn]}  {pts[-1]["median"] / 1e3:.2f} µs'))
    o += end_labels(ends, x1 + 10, y1, y0)
    o.append("</svg>")
    return "\n".join(o) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    return {"throughput": throughput(out_dir), "short": short(out_dir), "early": early(out_dir)}
