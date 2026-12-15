"""Result charts for the post, from the per-condition results/<variant>_<items>[#part].json.

Both sides copy their artifacts into the same sandbox/out/<slug>/results/, so
each side's summary.json overwrites the other's; the charts pool the raw
per-condition files themselves (parts of one condition are pooled, as in summary.py).

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/gta-json-quadratic-chart-<name>.svg.
"""
import json
import math
import statistics
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230"]  # categorical slots 1-2, fixed order: Before, After
FULL = 63000
ROWS = [  # (side, variant, label, color slot)
    ("before", "before", "Before（どちらも直さない）", 0),
    ("after", "dedupfix", "重複チェックだけ直す", 0),
    ("after", "parsefix", "sscanf の入力だけ直す", 1),
    ("after", "control", "対照: 逆順に探すだけ", 1),
    ("after", "after", "After（両方直す）", 1),
]


def load(out: Path) -> dict:
    """{variant: {items: {"walls": [...], "median_s": ...}}} from every condition file."""
    res: dict = {}
    for f in sorted((out / "results").glob("*_*.json")):
        r = json.loads(f.read_text())
        variant = r["name"].split("@")[0]
        cond = res.setdefault(variant, {}).setdefault(r["items"], {"walls": []})
        cond["walls"] += [x["wall_s"] for x in r["runs"]]
    for conds in res.values():
        for c in conds.values():
            c["median_s"] = statistics.median(c["walls"])
    return res


def row(res: dict, side: str, variant: str, n: int) -> dict:
    return res[variant][n]


def slope(conds: dict) -> float:
    pts = [(math.log(n), math.log(c["median_s"])) for n, c in conds.items()]
    mx = statistics.mean(p[0] for p in pts)
    my = statistics.mean(p[1] for p in pts)
    return sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def secs(v: float) -> str:
    return f"{v:.1f} 秒" if v >= 10 else f"{v:.2f} 秒" if v >= 0.1 else f"{v:.3f} 秒"


def log_axis(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(v) - lo) / (hi - lo)


def fourway(res: dict) -> str:
    """Each run as a dot on a log seconds axis; the bar is the median."""
    w, h = 1280, 720
    x0, x1 = 400, 1130
    lo, hi = -2, 3  # 0.01 s .. 1000 s
    sx = log_axis(x0, x1, lo, hi)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 70, "6 万 3 千件（10.7 MB）を読み込む時間、10 回ずつ", 34, weight=700),
           text(60, 108, "点 = 1 回、縦棒 = 中央値。横軸は対数（目盛り 1 つで 10 倍）", 22, INK2)]
    for k, lab in enumerate(("sscanf に残り全部を渡す", "sscanf に短い写しを渡す")):
        lx = 60 + k * 330
        out.append(f'<circle cx="{lx + 8}" cy="138" r="8" fill="{SERIES[k]}"/>')
        out.append(text(lx + 24, 145, lab, 20, INK))
    top, bottom = 170, 640
    for e in range(lo, hi + 1):
        x = sx(10 ** e)
        out.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x, bottom + 32, f"{10 ** e:g} 秒", 20, INK2, "middle"))
    step = (bottom - top) / len(ROWS)
    for i, (side, variant, label, slot) in enumerate(ROWS):
        r = row(res, side, variant, FULL)
        y = top + step * (i + 0.5)
        out.append(text(60, y + 8, label, 22))
        for k, v in enumerate(r["walls"]):
            out.append(f'<circle cx="{sx(v):.1f}" cy="{y:.1f}" r="8" fill="{SERIES[slot]}" fill-opacity="0.75" stroke="#ffffff" stroke-width="2">'
                       f'<title>{escape(label)} {k + 1} 回目: {v:.3f} 秒</title></circle>')
        xm = sx(r["median_s"])
        out.append(f'<line x1="{xm:.1f}" y1="{y - 22:.1f}" x2="{xm:.1f}" y2="{y + 22:.1f}" stroke="{INK}" stroke-width="3" stroke-linecap="round"/>')
        out.append(text(x1 + 20, y + 8, secs(r["median_s"]), 22, INK, weight=700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def scaling(res: dict) -> str:
    """Median time against item count, both axes log; slope written at the line end."""
    w, h = 1280, 720
    x0, x1, y0, y1 = 170, 1000, 620, 160
    sx = log_axis(x0, x1, 4, math.log10(80000))
    ylo, yhi = -3, 3
    sy = lambda v: y0 + (y1 - y0) * (math.log10(v) - ylo) / (yhi - ylo)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 70, "件数を増やしたときの読み込み時間（中央値、10 回ずつ）", 34, weight=700),
           text(60, 108, "両軸とも対数。傾き 1 = 件数に比例、傾き 2 = 件数の 2 乗に比例", 22, INK2)]
    for e in range(ylo, yhi + 1):
        y = sy(10 ** e)
        out.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x0 - 14, y + 7, f"{10 ** e:g} 秒", 20, INK2, "end"))
    for n in (10000, 20000, 40000, 63000):
        x = sx(n)
        out.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y1}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x, y0 + 32, f"{n:,} 件", 20, INK2, "middle"))
    for side, variant, label, slot in (("before", "before", "Before", 0), ("after", "after", "After", 1)):
        pts = sorted((n, c["median_s"]) for n, c in res[variant].items())
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(n):.1f},{sy(v):.1f}" for i, (n, v) in enumerate(pts))
        out.append(f'<path d="{path}" fill="none" stroke="{SERIES[slot]}" stroke-width="2"/>')
        for n, v in pts:
            out.append(f'<circle cx="{sx(n):.1f}" cy="{sy(v):.1f}" r="8" fill="{SERIES[slot]}" stroke="#ffffff" stroke-width="2">'
                       f'<title>{label} {n:,} 件: 中央値 {v:.3f} 秒</title></circle>')
        n, v = pts[-1]
        k = slope(res[variant])
        out.append(text(sx(n) + 22, sy(v) - 4, f"{label}  {secs(v)}", 22, INK, weight=700))
        out.append(text(sx(n) + 22, sy(v) + 26, f"傾き {k:.2f}", 22, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir) -> dict:
    res = load(Path(out_dir))
    return {"fourway": fourway(res), "scaling": scaling(res)}
