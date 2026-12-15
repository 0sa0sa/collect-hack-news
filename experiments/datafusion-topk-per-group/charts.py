"""Result charts for the post, from the after side's bench/results/after/compare.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/datafusion-topk-per-group-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER = "#257de0", "#f47230"  # categorical slots 1-2, fixed order
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(x: float, y: float) -> list[str]:
    return [f'<circle cx="{x + 8}" cy="{y - 6}" r="7" fill="{BEFORE}"/>', text(x + 24, y, "Before（設定オフ・ソート）", 19),
            f'<rect x="{x + 300}" y="{y - 13}" width="14" height="14" fill="{AFTER}"/>',
            text(x + 322, y, "After（設定オン・PartitionedTopKExec）", 19)]


def logaxis(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


def dot(side: str, cx: float, cy: float, tip: str) -> str:
    """Shape as secondary encoding: circle Before, square After."""
    if side == "before":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7" fill="{BEFORE}" stroke="{SURF}" stroke-width="2"><title>{escape(tip)}</title></circle>'
    return (f'<rect x="{cx - 7:.1f}" y="{cy - 7:.1f}" width="14" height="14" fill="{AFTER}" stroke="{SURF}" stroke-width="2">'
            f'<title>{escape(tip)}</title></rect>')


def times(rows: list[dict], title: str, sub: str, label) -> str:
    vals = [r[s][e] for r in rows for s in ("before", "after") for e in ("min_ms", "max_ms")]
    lo = 10 ** math.floor(math.log10(min(vals)))
    hi = next(d * m for d in (10 ** n for n in range(0, 9)) for m in (1, 2, 5) if d * m >= max(vals))
    x0, x1 = 290, 1030
    sx = logaxis(x0, x1, lo, hi)
    out = head(title, sub) + legend(290, 140)
    top, step = 200, min(90, 440 // max(1, len(rows)))
    bottom = top + step * (len(rows) - 1) + 30
    v = lo
    while v <= hi * 1.001:
        for m in (1, 2, 5):  # gridlines at 1-2-5 steps
            if v * m <= hi * 1.001:
                x = sx(v * m)
                out.append(f'<line x1="{x:.1f}" y1="{top - 30}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>')
                out.append(text(x, bottom + 26, f"{v * m:g} ms" if m == 1 else f"{v * m:g}", 16, INK2, "middle"))
        v *= 10
    out.append(text(1160, top - 40, "Before ÷ After", 16, INK2, "middle"))
    for i, r in enumerate(rows):
        y = top + step * i
        out.append(text(270, y + 6, label(r), 18, INK2, "end"))
        for side, dy in (("before", -9), ("after", 9)):
            q = r[side]
            c = BEFORE if side == "before" else AFTER
            out.append(f'<line x1="{sx(q["min_ms"]):.1f}" y1="{y + dy}" x2="{sx(q["max_ms"]):.1f}" y2="{y + dy}" '
                       f'stroke="{c}" stroke-width="3" opacity="0.5"/>')
            out.append(dot(side, sx(q["median_ms"]), y + dy, f"{label(r)} {side}: {q['median_ms']:.1f} ms"))
        sp = r["speedup"]
        out.append(text(1160, y + 7, f"{sp:.2f}×", 20, INK if sp >= 1 else "#c0392b", "middle", 700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def memory(res: dict) -> str:
    mem = res["memory"]
    hi = max(max(m["before"]["max_mb"], m["after"]["max_mb"]) for m in mem)
    hi = math.ceil(hi / 500) * 500
    x0, x1 = 290, 1030
    sx = lambda v: x0 + (x1 - x0) * v / hi
    out = head("1 回のクエリでのプロセスの最大メモリ（MB、5 回の中央値）",
               "新しいプロセスで 1 回だけ流したときの最大 RSS（Python と DataFusion 本体を含む）。コンテナの上限は 2 GB（2048 MB）")
    out += legend(290, 140)
    top, step = 210, 105
    bottom = top + step * (len(mem) - 1) + 40
    for v in range(0, hi + 1, 500):
        out.append(f'<line x1="{sx(v):.1f}" y1="{top - 35}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 26, f"{v}", 16, INK2, "middle"))
    if hi >= 2048:
        out.append(f'<line x1="{sx(2048):.1f}" y1="{top - 35}" x2="{sx(2048):.1f}" y2="{bottom}" stroke="#c0392b" stroke-dasharray="6 4"/>')
        out.append(text(sx(2048) - 6, top - 42, "2 GB 上限", 16, "#c0392b", "end"))
    for i, m in enumerate(mem):
        y = top + step * i
        lab = "クエリなし（土台）" if m["query"] == "baseline" else f"{m['groups']:,} グループ"
        out.append(text(270, y + 6, lab, 18, INK2, "end"))
        for side, dy in (("before", -14), ("after", 14)):
            q = m[side]
            c = BEFORE if side == "before" else AFTER
            out.append(f'<rect x="{x0}" y="{y + dy - 9}" width="{sx(q["median_mb"]) - x0:.1f}" height="18" fill="{c}" opacity="0.85">'
                       f'<title>{escape(lab)} {side}: {q["median_mb"]} MB</title></rect>')
            out.append(text(sx(q["median_mb"]) + 8, y + dy + 6, f"{q['median_mb']:.0f}", 16, INK))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    res = json.loads((out_dir / "bench/results/after/compare.json").read_text())
    topk = [r for r in res["timing"] if r["kind"] == "topk"]
    by_groups = sorted([r for r in topk if r["k"] == 2], key=lambda r: r["groups"])
    by_k = sorted([r for r in topk if r["groups"] == 10_000], key=lambda r: r["k"])
    return {
        "groups": times(by_groups, "グループ数ごとのクエリ時間（各グループの上位 2 件、ms）",
                        "500 万行。10 回の中央値（印）と最小〜最大（線）、対数目盛。右端は Before ÷ After（1 より小さいと After が遅い）",
                        lambda r: f"{r['groups']:,} グループ"),
        "k": times(by_k, "K を変えたときのクエリ時間（1 万グループ、ms）",
                   "各グループの上位 K 件。10 回の中央値（印）と最小〜最大（線）、対数目盛。右端は Before ÷ After",
                   lambda r: f"K = {r['k']}"),
        "memory": memory(res),
    }
