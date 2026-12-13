"""Result charts for the post, from each side's results/check.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/canonical-infohash-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order
TOOL_COLOR = {"pack-go": SERIES[0], "pack-rs": SERIES[0]}  # rows are labeled; color is not identity here
TOOL_NAME = {"pack-go": "Go", "pack-rs": "Rust"}
LAYOUT = {("pack-go", "before"): "v1 のみ", ("pack-go", "after"): "v1+v2", ("pack-rs", "before"): "v1+v2", ("pack-rs", "after"): "v1+v2"}
SIDE_NAME = {"before": "Before（自分流）", "after": "After（標準に従う）"}


def load(out: Path) -> dict:
    return {side: json.loads((out / side / "results/check.json").read_text()) for side in ("before", "after")}


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def agreement(res: dict) -> str:
    """Every run as a dot, colored by the infohash it produced."""
    hashes = []
    for side in ("before", "after"):
        for t in res[side]["tools"]:
            for r in t["runs"]:
                if r["btih"] not in hashes:
                    hashes.append(r["btih"])
    color = {h: SERIES[i % len(SERIES)] for i, h in enumerate(hashes)}
    w, h = 1280, 720
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 70, "同じフォルダを詰めた infohash（1 点 = 1 回の実行）", 34, weight=700),
           text(60, 108, "色は infohash の値。同じ色なら同じ torrent として同じ群れ（スウォーム）に集まれる", 22, INK2)]
    for p, side in enumerate(("before", "after")):
        x0 = 60 + p * 620
        tools = res[side]["tools"]
        n = len({r["btih"] for t in tools for r in t["runs"]})
        out.append(text(x0, 175, SIDE_NAME[side], 28, weight=700))
        out.append(text(x0 + 540, 175, f"infohash {n} 種類", 26, INK, "end", 700))
        y = 230
        for t in tools:
            for copy in res[side]["copies"]:
                runs = [r for r in t["runs"] if r["copy"] == copy]
                out.append(text(x0, y + 8, f"{TOOL_NAME[t['tool']]} / コピー{copy}", 22, INK2))
                for i, r in enumerate(runs):
                    cx = x0 + 190 + i * 35
                    out.append(f'<circle cx="{cx}" cy="{y}" r="13" fill="{color[r["btih"]]}" stroke="#ffffff" stroke-width="2">'
                               f'<title>{TOOL_NAME[t["tool"]]} コピー{copy} {i + 1} 回目: {r["btih"]}</title></circle>')
                y += 52
    # legend: one entry per hash, text in ink
    y = 500
    for hsh in hashes:
        users = sorted({f"{s}/{TOOL_NAME[t['tool']]}" for s in ("before", "after") for t in res[s]["tools"]
                        if any(r["btih"] == hsh for r in t["runs"])})
        out.append(f'<circle cx="72" cy="{y - 7}" r="10" fill="{color[hsh]}"/>')
        out.append(text(92, y, f"btih {hsh[:12]}…  {', '.join(users)}", 21, INK))
        y += 36
    out.append("</svg>")
    return "\n".join(out) + "\n"


def pack_time(res: dict) -> str:
    """Each timed run as a dot on one seconds axis; the bar is the median."""
    rows = [(side, t) for t_name in ("pack-go", "pack-rs") for side in ("before", "after")
            for t in res[side]["tools"] if t["tool"] == t_name]
    vmax = max(r["seconds"] for _, t in rows for r in t["runs"])
    top = 0.05 * (int(vmax / 0.05) + 1)
    w, h = 1280, 720
    x0, x1 = 330, 1200
    sx = lambda v: x0 + (x1 - x0) * v / top
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 70, "1 回詰めるのにかかった時間（65 MiB、20 回ずつ）", 34, weight=700),
           text(60, 108, "点 = 1 回、縦棒 = 中央値。同じマシン・同じ実行の中での比較で、言語の速さ比べではない", 22, INK2)]
    base = 600
    for k in range(int(round(top / 0.05)) + 1):
        v = k * 0.05
        out.append(f'<line x1="{sx(v):.1f}" y1="150" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(sx(v), base + 34, f"{v:.2f}", 20, INK2, "middle"))
    out.append(text((x0 + x1) / 2, base + 72, "秒（壁時計時間、プロセス起動を含む）", 21, INK2, "middle"))
    y = 200
    for side, t in rows:
        c = TOOL_COLOR[t["tool"]]
        out.append(text(60, y + 8, f"{TOOL_NAME[t['tool']]} {side}（{LAYOUT[(t['tool'], side)]}）", 22, INK, weight=700 if side == "after" else 400))
        for i, r in enumerate(t["runs"]):
            jitter = ((i * 7) % 5 - 2) * 5
            out.append(f'<circle cx="{sx(r["seconds"]):.1f}" cy="{y + jitter}" r="7" fill="{c}" fill-opacity=".75" stroke="#ffffff" stroke-width="2">'
                       f'<title>{TOOL_NAME[t["tool"]]} {side} コピー{r["copy"]}: {r["seconds"]:.3f} 秒</title></circle>')
        m = sx(t["median_s"])
        out.append(f'<line x1="{m:.1f}" y1="{y - 24}" x2="{m:.1f}" y2="{y + 24}" stroke="{INK}" stroke-width="3"/>')
        out.append(text(m + 12, y - 28, f"中央値 {t['median_s']:.3f}", 19, INK))
        y += 100
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    res = load(out_dir)
    return {"agreement": agreement(res), "pack-time": pack_time(res)}
