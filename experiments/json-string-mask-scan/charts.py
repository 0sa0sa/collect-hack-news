"""Result charts for the post, from each side's results/{speed,verify,workdepth}.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/json-string-mask-scan-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
# categorical slots in fixed order; color follows the method on every chart
COLOR = {"fsm": "#257de0", "naive": "#f47230", "bk": "#00b894", "blocked": "#f2a600", "copy": "#ee7fac"}
LABEL = {"fsm": "状態機械（1 バイトずつ）", "naive": "引用符を数える", "bk": "Brent–Kung（全バイト）",
         "blocked": "ブロック分けスキャン", "copy": "コピー（帯域の対照）"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 19, INK2)]


def speed(out: Path) -> str:
    """GB/s by thread count, one panel per input size; fsm from the After run, naive from Before."""
    rows = [r | {"side": "before"} for r in load(out, "before", "speed")["rows"] if r["method"] == "naive"]
    rows += [r | {"side": "after"} for r in load(out, "after", "speed")["rows"] if r["method"] in ("fsm", "bk", "blocked")]
    methods = ["naive", "bk", "blocked", "fsm"]
    sizes = sorted({r["mb"] for r in rows})
    threads = [1, 2, 4]
    top = max(r["gbps"]["max"] for r in rows if r["method"] != "naive")
    top = math.ceil(top * 2) / 2
    o = head("文字列マスクの処理速度（GB/s、大きいほど速い）",
             "点は 11 回の中央値、縦のひげは最小〜最大。CPU の割り当ては 2 コア分なので、4 スレッドは割り当てを超える")
    pw, gap, x_left, y0, y1 = 310, 60, 130, 590, 225
    for p, mb in enumerate(sizes):
        px = x_left + p * (pw + gap)
        sx = lambda t: px + pw * (math.log2(t)) / 2
        sy = lambda v: y0 - (y0 - y1) * min(v, top) / top
        o.append(text(px + pw / 2, 148, f"{mb} MB", 24, anchor="middle", weight=700))
        for v in [x / 2 for x in range(0, int(top * 2) + 1)]:
            o.append(f'<line x1="{px}" x2="{px + pw}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
            if p == 0:
                o.append(text(px - 12, sy(v) + 6, f"{v:g}", 17, INK2, "end"))
        for t in threads:
            o.append(text(sx(t), y0 + 28, f"{t}", 17, INK2, "middle"))
        for m in methods:
            pts = sorted((r["threads"], r["gbps"]) for r in rows if r["method"] == m and r["mb"] == mb)
            if m == "fsm":  # sequential: one value, drawn as a reference line across the panel
                g = pts[0][1]
                o.append(f'<line x1="{px}" x2="{px + pw}" y1="{sy(g["median"]):.1f}" y2="{sy(g["median"]):.1f}" '
                         f'stroke="{COLOR[m]}" stroke-width="2.5" stroke-dasharray="7 5"/>')
                o.append(text(px + 4, sy(g["median"]) - 8, f'{g["median"]:.2f}', 16, COLOR[m]))
                continue
            if m == "naive":  # off the scale (2-7 GB/s): numbers in a row above the panel
                o.append(text(px + pw / 2, 182, "引用符を数える（枠外）", 15, COLOR[m], "middle"))
                for t, g in pts:
                    o.append(text(sx(t), 204, f'{g["median"]:.1f}', 17, COLOR[m], "middle", 700))
                continue
            for t, g in pts:
                o.append(f'<line x1="{sx(t)}" x2="{sx(t)}" y1="{sy(g["min"]):.1f}" y2="{sy(g["max"]):.1f}" stroke="{COLOR[m]}" stroke-width="2" opacity="0.5"/>')
            path = " ".join(f"{'M' if i == 0 else 'L'}{sx(t):.1f},{sy(g['median']):.1f}" for i, (t, g) in enumerate(pts))
            o.append(f'<path d="{path}" fill="none" stroke="{COLOR[m]}" stroke-width="2.5"/>')
            for t, g in pts:
                o.append(f'<circle cx="{sx(t):.1f}" cy="{sy(g["median"]):.1f}" r="5" fill="{COLOR[m]}" stroke="#ffffff" stroke-width="2">'
                         f'<title>{escape(m)} {mb} MB {t} threads: {g["median"]:.3f} GB/s ({g["min"]:.3f}-{g["max"]:.3f})</title></circle>')
        o.append(text(px + pw / 2, y0 + 56, "スレッド数", 17, INK2, "middle"))
    o.append(text(40, y1 + 6, "GB/s", 17, INK2))
    # legend, one row
    lx = 130
    for m in ["fsm", "bk", "blocked"]:
        dash = ' stroke-dasharray="7 5"' if m == "fsm" else ""
        o.append(f'<line x1="{lx}" x2="{lx + 30}" y1="{H - 36}" y2="{H - 36}" stroke="{COLOR[m]}" stroke-width="3"{dash}/>')
        label = LABEL[m] + ("、1 スレッドのみ" if m == "fsm" else "")
        o.append(text(lx + 38, H - 30, label, 18))
        lx += 38 + 18 * len(label) + 40
    o.append("</svg>")
    return "\n".join(o) + "\n"


def errors(out: Path) -> str:
    """Share of bytes misjudged by quote counting, per input; the scans are 0 everywhere."""
    inputs = load(out, "after", "verify")["inputs"]
    o = head("引用符を数える方法が「文字列の中か外か」を間違えたバイトの割合",
             "各 10 MB の合成 JSON 10 種類。正解は 1 バイトずつの状態機械。2 つのスキャンは全入力で誤り 0 バイト")
    x0, x1, y = 430, 1120, 150
    sx = lambda v: x0 + (x1 - x0) * v / 100
    for v in range(0, 101, 25):
        o.append(f'<line x1="{sx(v)}" x2="{sx(v)}" y1="{y - 10}" y2="{y + 10 * 48}" stroke="{GRID}"/>')
        o.append(text(sx(v), y + 10 * 48 + 26, f"{v}%", 17, INK2, "middle"))
    for i, r in enumerate(inputs):
        yy = y + i * 48 + 20
        nv = r["methods"]["naive"]
        scans = sum(r["methods"][m]["wrong"] for m in ("bk", "blocked") if m in r["methods"])
        o.append(text(60, yy + 7, r["input"], 19))
        o.append(text(410, yy + 7, f'エスケープした引用符 {r["escaped_quotes"]:,} 個', 16, INK2, "end"))
        w = sx(nv["pct"]) - x0
        o.append(f'<rect x="{x0}" y="{yy - 13}" width="{max(w, 0):.1f}" height="26" fill="{COLOR["naive"]}">'
                 f'<title>{escape(r["input"])}: {nv["wrong"]} bytes ({nv["pct"]:.2f}%)</title></rect>')
        o.append(text(x0 + max(w, 0) + 10, yy + 7, f'{nv["pct"]:.2f}%' + ("" if scans == 0 else f"  scan {scans}"), 18))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def workdepth(out: Path) -> str:
    """Brent–Kung combines per element and rounds against log2 n, counted in the real scan."""
    rows = [r for r in load(out, "after", "workdepth")["rows"] if r["what"] == "bytes"]
    rows.sort(key=lambda r: r["n"])
    o = head("Brent–Kung スキャンの仕事量と段数（実際に動いた合成を数えた）",
             "左: 合成の回数 ÷ 要素数（2 に張り付く = O(n)）。右: 段数と log₂n（傾き 2 の直線 = O(log n)）")
    # left: ops / n
    x0, x1, y0, y1 = 120, 560, 600, 170
    lg = [math.log2(r["n"]) for r in rows]
    lo, hi = math.floor(min(lg)), math.ceil(max(lg))
    sx = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo)
    sy = lambda v: y0 - (y0 - y1) * v / 3
    for v in (0, 1, 2, 3):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(v)}" y2="{sy(v)}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(v) + 6, str(v), 17, INK2, "end"))
    for r, v in zip(rows, lg):
        ratio = r["ops"] / r["n"]
        o.append(f'<circle cx="{sx(v):.1f}" cy="{sy(ratio):.1f}" r="7" fill="{COLOR["bk"]}"><title>n={r["n"]}: {r["ops"]} combines ({ratio:.3f} n)</title></circle>')
    for v in range(lo, hi + 1, 4):
        o.append(text(sx(v), y0 + 28, f"2^{v}", 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 58, "要素数 n（対数目盛）", 17, INK2, "middle"))
    o.append(text(x0, y1 - 20, "合成の回数 / n", 18, INK2))
    # right: rounds vs log2 n
    X0, X1 = 720, 1180
    rmax = 4 * math.ceil(max(r["rounds"] for r in rows) / 4 + 1)
    SX = lambda v: X0 + (X1 - X0) * (v - lo) / (hi - lo)
    SY = lambda v: y0 - (y0 - y1) * v / rmax
    for v in range(0, rmax + 1, 8):
        o.append(f'<line x1="{X0}" x2="{X1}" y1="{SY(v)}" y2="{SY(v)}" stroke="{GRID}"/>')
        o.append(text(X0 - 12, SY(v) + 6, str(v), 17, INK2, "end"))
    o.append(f'<line x1="{SX(lo)}" y1="{SY(2 * lo - 1)}" x2="{SX(hi)}" y2="{SY(2 * hi - 1)}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="6 6"/>')
    o.append(text(SX(hi) - 6, SY(2 * hi - 1) - 12, "2·log₂n − 1", 17, INK2, "end"))
    for r, v in zip(rows, lg):
        o.append(f'<circle cx="{SX(v):.1f}" cy="{SY(r["rounds"]):.1f}" r="7" fill="{COLOR["bk"]}"><title>n={r["n"]}: {r["rounds"]} rounds</title></circle>')
    last = rows[-1]
    lx_, ly_ = SX(math.log2(last["n"])), SY(last["rounds"])
    o.append(f'<line x1="{lx_:.1f}" y1="{ly_ + 9:.1f}" x2="{lx_:.1f}" y2="{SY(30) - 22:.1f}" stroke="{INK2}" stroke-width="1"/>')
    o.append(text(lx_, SY(30), f'1 億要素で {last["rounds"]} 段', 18, INK, "end"))
    for v in range(lo, hi + 1, 4):
        o.append(text(SX(v), y0 + 28, f"2^{v}", 16, INK2, "middle"))
    o.append(text((X0 + X1) / 2, y0 + 58, "要素数 n（対数目盛）", 17, INK2, "middle"))
    o.append(text(X0, y1 - 20, "段数（並列に回すラウンドの数）", 18, INK2))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    return {"speed": speed(out_dir), "errors": errors(out_dir), "workdepth": workdepth(out_dir)}
