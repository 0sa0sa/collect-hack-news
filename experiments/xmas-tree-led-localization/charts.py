"""Result charts for the post, from before/results/{club,detections}.json and after/results/pinhole.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/xmas-tree-led-localization-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#9a9a9a"   # Before = blue circle, After = orange diamond


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w, h, title, sub) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]


def marker(kind, x, y, r=8, ring=True) -> str:
    st = ' stroke="#ffffff" stroke-width="2"' if ring else ""
    if kind == "b":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{BLUE}"{st}/>'
    if kind == "g":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r}" height="{2 * r}" fill="{GRAY}"{st}/>'
    return (f'<path d="M{x:.1f},{y - r - 2:.1f} L{x + r + 2:.1f},{y:.1f} L{x:.1f},{y + r + 2:.1f} L{x - r - 2:.1f},{y:.1f} Z" '
            f'fill="{ORANGE}"{st}/>')


def logx(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(max(v, lo)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


def ticks_log(o, sx, y0, y1, vals, unit="%"):
    for v in vals:
        x = sx(v)
        o.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y1}" stroke="{GRID}" stroke-width="1"/>')
        lab = f"{v:g}{unit}" if v < 1 else f"{v:g}{unit}"
        o.append(text(x, y1 + 26, lab, 16, INK2, "middle"))


def legend(o, x, y, items):
    for kind, label in items:
        o.append(marker(kind, x, y - 6, 7, ring=False))
        o.append(text(x + 16, y, label, 17))
        x += 30 + 17 * len(label) * 0.95


def views(out: Path) -> str:
    """Median error per view count, mid noise: dot = median over 10 trees, whisker = min-max."""
    c = load(out, "before", "club")["summary"]
    p = load(out, "after", "pinhole")["variants"]["after"]["summary"]
    W, H = 1280, 560
    x0, x1 = 300, 1200
    sx = logx(x0, x1, 0.03, 30)
    o = head(W, H, "視点の数と、位置の誤差（中央値、ツリーの高さ 200 cm に対する %）",
             "ノイズ中、10 本の木。点 = 10 本の中央値、横線 = 最小〜最大。横軸は対数")
    rows = [("mid-2", "2 方向（0°・90°）"), ("mid-4", "4 方向（90° おき）"), ("mid-8", "8 方向（45° おき）")]
    y0, step = 170, 110
    ticks_log(o, sx, 130, y0 + step * 2 + 50, [0.03, 0.1, 0.3, 1, 3, 10, 30])
    for i, (key, label) in enumerate(rows):
        y = y0 + step * i
        o.append(text(60, y + 6, label, 19))
        for kind, s, dy in (("b", c[key], -14), ("a", p[key], 14)):
            m = s["median"]
            o.append(f'<line x1="{sx(m["min"]):.1f}" y1="{y + dy}" x2="{sx(m["max"]):.1f}" y2="{y + dy}" '
                     f'stroke="{BLUE if kind == "b" else ORANGE}" stroke-width="2"/>')
            o.append(marker(kind, sx(m["median"]), y + dy))
            o.append(text(sx(m["max"]) + 14, y + dy + 6, f'{m["median"]:.2f}%', 16, INK))
    legend(o, 300, H - 40, [("b", "Before: クラブの計算（正射影）"), ("a", "After: ピンホールの光線")])
    o.append("</svg>")
    return "\n".join(o)


def scatter(out: Path) -> str:
    """Per-light error vs distance from the trunk, one tree (seed 0), mid noise, 8 views."""
    rb = next(r for r in load(out, "before", "club")["rows"] if "lights" in r)
    ra = next(r for r in load(out, "after", "pinhole")["variants"]["after"]["rows"] if "lights" in r)
    truth = rb["lights"]["truth"]
    rad = [math.hypot(t[0], t[1]) for t in truth]
    W, H = 1280, 640
    x0, x1, yt, yb = 140, 1220, 130, 540
    sx = lambda v: x0 + (x1 - x0) * v / 70
    sy = logx(yb, yt, 0.01, 30)
    o = head(W, H, "LED ごとの誤差と、幹からの距離（木 1 本・1000 個、8 方向、ノイズ中）",
             "縦軸は誤差（高さ 200 cm に対する %、対数）。正射影の誤差は幹から離れるほど大きい")
    for v in [0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30]:
        y = sy(v)
        o.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
        o.append(text(x0 - 12, y + 6, f"{v:g}%", 16, INK2, "end"))
    for v in range(0, 71, 10):
        o.append(text(sx(v), yb + 28, f"{v} cm", 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, yb + 56, "幹からの水平距離", 17, INK2, "middle"))
    for kind, errs in (("b", rb["lights"]["err"]), ("a", ra["lights"]["err"])):
        col = BLUE if kind == "b" else ORANGE
        for r, e in zip(rad, errs):
            o.append(f'<circle cx="{sx(r):.1f}" cy="{sy(e):.1f}" r="2.6" fill="{col}" fill-opacity="0.55"/>')
    legend(o, 760, 128, [("b", "Before"), ("a", "After")])
    o.append("</svg>")
    return "\n".join(o)


def decomp(out: Path) -> str:
    """Median and p95 at mid noise, 8 views: the club, each cumulative change, and two controls."""
    c = load(out, "before", "club")["summary"]
    pv = load(out, "after", "pinhole")["variants"]
    rows = [("b", "クラブの計算そのまま（Before）", c["mid-8"]),
            ("a", "① 光線をピンホールに", pv["pinhole"]["summary"]["mid-8"]),
            ("a", "② ＋ 1 方向だけの LED は補間へ", pv["pinhole+2views"]["summary"]["mid-8"]),
            ("a", "③ ＋ 3 cm 超の外れ光線を捨てる", pv["pinhole+2views+reject"]["summary"]["mid-8"]),
            ("a", "④ ＋ 補間の重みを直す（After）", pv["after"]["summary"]["mid-8"]),
            ("g", "対照: 回転角が最大 2.5° ずれ → Before", c["wrongcam-8"]),
            ("g", "対照: 回転角 2.5° ＋ 焦点距離 5% ずれ → After", pv["after"]["summary"]["wrongcam-8"]),
            ("g", "対照: 10 倍遠くから望遠で撮る → Before", c["tele-8"]),
            ("g", "対照: 10 倍遠くから望遠で撮る → After", pv["after"]["summary"]["tele-8"])]
    W, H = 1280, 830
    x0, x1 = 620, 1150
    sx = logx(x0, x1, 0.03, 10)
    o = head(W, H, "どの変更が効いたか（8 方向・ノイズ中、10 本の中央値）",
             "● / ◆ = 誤差の中央値、細い印 = 95 パーセンタイル。高さ 200 cm に対する %、横軸は対数")
    y0, step = 160, 66
    ticks_log(o, sx, 125, y0 + step * (len(rows) - 1) + 30, [0.03, 0.1, 0.3, 1, 3, 10])
    for i, (kind, label, s) in enumerate(rows):
        y = y0 + step * i
        o.append(text(60, y + 6, label, 18))
        med, p95 = s["median"]["median"], s["p95"]["median"]
        col = {"b": BLUE, "a": ORANGE, "g": GRAY}[kind]
        o.append(f'<line x1="{sx(med):.1f}" y1="{y}" x2="{sx(p95):.1f}" y2="{y}" stroke="{col}" stroke-width="2"/>')
        o.append(f'<line x1="{sx(p95):.1f}" y1="{y - 9}" x2="{sx(p95):.1f}" y2="{y + 9}" stroke="{col}" stroke-width="2"/>')
        o.append(marker(kind, sx(med), y))
        o.append(text(sx(p95) + 12, y + 6, f"{med:.2f}% / {p95:.2f}%", 15, INK2))
    o.append("</svg>")
    return "\n".join(o)


def decode(out: Path) -> str:
    """Share of light-views lost by the blob decoder, per noise level (10 trees each)."""
    docs = load(out, "before", "detections")["configs"]
    W, H = 1280, 480
    x0, x1 = 300, 1180
    sx = lambda v: x0 + (x1 - x0) * v / 100
    o = head(W, H, "画面に写っているのに ID を読めなかった LED の割合",
             "8 方向 × 10 本。点 = 中央値、横線 = 最小〜最大。重なり（2 個が数画素以内）と明るさのゆらぎで落ちる")
    labels = {"low": "ノイズ小", "mid": "ノイズ中", "high": "ノイズ大"}
    y0, step = 180, 90
    for v in range(0, 101, 20):
        x = sx(v)
        o.append(f'<line x1="{x:.1f}" y1="140" x2="{x:.1f}" y2="{y0 + step * 2 + 30}" stroke="{GRID}" stroke-width="1"/>')
        o.append(text(x, y0 + step * 2 + 56, f"{v}%", 16, INK2, "middle"))
    for i, n in enumerate(["low", "mid", "high"]):
        y = y0 + step * i
        lost = sorted(100 * (1 - d["decode"]["decoded"] / d["decode"]["shown"]) for d in docs if d["noise"] == n and d["kind"] == "main")
        med = (lost[len(lost) // 2 - 1] + lost[len(lost) // 2]) / 2
        o.append(text(60, y + 6, labels[n], 19))
        o.append(f'<line x1="{sx(lost[0]):.1f}" y1="{y}" x2="{sx(lost[-1]):.1f}" y2="{y}" stroke="{INK2}" stroke-width="2"/>')
        o.append(f'<circle cx="{sx(med):.1f}" cy="{y}" r="8" fill="{INK}" stroke="#ffffff" stroke-width="2"/>')
        o.append(text(sx(lost[-1]) + 14, y + 6, f"{med:.1f}%", 16))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir: Path) -> dict:
    out = Path(out_dir)
    return {"views": views(out), "scatter": scatter(out), "decomp": decomp(out), "decode": decode(out)}
