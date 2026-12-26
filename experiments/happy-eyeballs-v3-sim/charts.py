"""Result charts for the post, from sandbox/out/happy-eyeballs-v3-sim/results/{before,after}/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/happy-eyeballs-v3-sim-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, BG = "#191919", "#666666", "#e5e5e5", "#ffffff"
# categorical slots in fixed order; the color follows the algorithm on every chart
COLOR = {"seq": "#257de0", "v2": "#f47230", "v3": "#00b894", "v3-noh3": "#f2a600"}
LABEL = {"seq": "逐次（1 つずつ）", "v2": "v2（RFC 8305）", "v3": "v3（Mozilla）", "v3-noh3": "v3・HTTP/3 なし"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{BG}"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 19, INK2)]


def legend(keys, x, y) -> list[str]:
    out = []
    for k in keys:
        out.append(f'<circle cx="{x + 7}" cy="{y - 6}" r="7" fill="{COLOR[k]}"/>')
        out.append(text(x + 22, y, LABEL[k], 18))
        x += 40 + 17 * len(LABEL[k])
    return out


def ms_label(v: float) -> str:
    return f"{v / 1000:g} 秒" if v >= 1000 else f"{v:g} ms"


class LogX:
    def __init__(self, lo, hi, x0, x1):
        self.lo, self.hi, self.x0, self.x1 = math.log10(lo), math.log10(hi), x0, x1

    def __call__(self, v):
        return self.x0 + (math.log10(max(v, 10 ** self.lo)) - self.lo) / (self.hi - self.lo) * (self.x1 - self.x0)


def scenarios(out: Path) -> str:
    """Dot plot: time to first connection per scenario, log scale, one dot per algorithm."""
    before = load(out, "before", "scenarios")["rows"]
    after = {r["id"]: r for r in load(out, "after", "scenarios")["rows"]}
    algos = ["seq", "v2", "v3"]
    x = LogX(30, 20000, 330, 1200)
    top, row = 150, 44
    s = head("最初の接続までの仮想時間（11 の場面）", "DNS 20 ms・往復 25 ms の模擬ネットワーク。横軸は対数。値はすべて決定的（同じ入力なら毎回同じ）")
    s += legend(algos, 330, 128)
    y1 = top + row * len(before)
    for v in [30, 100, 300, 1000, 3000, 10000]:
        xx = x(v)
        s.append(f'<line x1="{xx:.1f}" y1="{top - 8}" x2="{xx:.1f}" y2="{y1}" stroke="{GRID}" stroke-width="1"/>')
        s.append(text(xx, y1 + 26, ms_label(v), 16, INK2, "middle"))
    for i, r in enumerate(before):
        y = top + row * i + row / 2
        res = {**r["results"], **after[r["id"]]["results"]}
        s.append(text(318, y + 6, r["id"], 18, INK, "end"))
        s.append(f'<line x1="{x.x0}" y1="{y:.1f}" x2="{x.x1}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1" stroke-dasharray="2 4"/>')
        pts = sorted(((res[a]["t_ms"], a) for a in algos), key=lambda p: (p[0], algos.index(p[1])))
        seen = {}
        for t, a in pts:
            k = round(t)
            off = seen.get(k, 0)
            seen[k] = off + 1
            s.append(f'<circle cx="{x(t):.1f}" cy="{y - 9 + 9 * off:.1f}" r="7" fill="{COLOR[a]}" stroke="{BG}" stroke-width="2"/>')
        v2, v3 = res["v2"]["t_ms"], res["v3"]["t_ms"]
        if v2 != v3:
            sign = "+" if v3 > v2 else "−"
            s.append(text(x.x1 + 6, y + 6, f"v3 {sign}{abs(v3 - v2):g}", 16, INK2, "start"))
    s.append(text(60, H - 18, "同じ点に重なるときは縦にずらした。右端は v3 と v2 の差（ms）。", 16, INK2))
    s.append("</svg>")
    return "\n".join(s)


def cdf(out: Path) -> str:
    """Cumulative share of connections done by time t, Monte Carlo, log scale."""
    b, a = load(out, "before", "mc"), load(out, "after", "mc")
    series = {"seq": b["algos"]["seq"], "v2": b["algos"]["v2"], "v3": a["algos"]["v3"], "v3-noh3": a["algos"]["v3-noh3"]}
    x = LogX(10, 20000, 120, 1000)
    y0, y1 = 640, 150

    def yy(p):
        return y0 - p * (y0 - y1)

    s = head(f"1 万回の試行で、何割の接続が t までに済んだか", "接続時間は資料の数字（中央値 73 ms・p99 1.7 秒）に合わせた対数正規。IPv6 故障 3%・UDP 遮断 5%・h3 広告 40% は仮定")
    s += legend(list(series), 120, 128)
    for v in [10, 30, 100, 300, 1000, 3000, 10000]:
        xx = x(v)
        s.append(f'<line x1="{xx:.1f}" y1="{y1}" x2="{xx:.1f}" y2="{y0}" stroke="{GRID}"/>')
        s.append(text(xx, y0 + 26, ms_label(v), 16, INK2, "middle"))
    for p in [0, 0.25, 0.5, 0.75, 0.9, 1.0]:
        s.append(f'<line x1="{x.x0}" y1="{yy(p):.1f}" x2="{x.x1}" y2="{yy(p):.1f}" stroke="{GRID}"/>')
        s.append(text(x.x0 - 10, yy(p) + 6, f"{p * 100:g}%", 16, INK2, "end"))
    ends = []
    for k, d in series.items():
        q = d["cdf_permille"]
        pts = " ".join(f"{x(v):.1f},{yy(i / 1000):.1f}" for i, v in enumerate(q))
        s.append(f'<polyline points="{pts}" fill="none" stroke="{COLOR[k]}" stroke-width="2.5" stroke-linejoin="round"/>')
        ends.append((k, d))
    # direct labels: percentiles table at the right
    tx = 1020
    s.append(text(tx, 175, "p50 / p99 / p99.9", 17, INK2))
    for i, (k, d) in enumerate(ends):
        y = 212 + 62 * i
        s.append(f'<circle cx="{tx + 7}" cy="{y - 6}" r="7" fill="{COLOR[k]}"/>')
        s.append(text(tx + 22, y, LABEL[k], 17))
        s.append(text(tx + 22, y + 24, f"{d['p50']:g} / {d['p99']:g} / {d['p99_9']:g} ms", 16, INK2))
    s.append("</svg>")
    return "\n".join(s)


def sweep(out: Path) -> str:
    """Two panels: tail latency vs Connection Attempt Delay, and attempts per connection."""
    rows = load(out, "after", "sweep")["rows"]
    cads = [r["cad_ms"] for r in rows]
    s = head("v3 の接続試行の間隔を変えると（同じ 1 万回の試行）", "既定は 250 ms（草案の推奨値）。短くすると遅い側は速くなるが、1 接続あたりの試行が増える")
    panels = [(80, 640, "最初の接続までの時間（ms）", [("p99", "p99", "#257de0"), ("p90", "p90", "#f47230")]),
              (720, 1220, "1 接続あたりの試行回数（平均）", [("mean_attempts", "試行回数", "#00b894")])]
    y0, y1 = 620, 190
    for x0, x1, title, keys in panels:
        vals = [r[k] for r in rows for k, _, _ in keys]
        top = max(vals)
        lo = 0 if keys[0][0] != "mean_attempts" else 1.0
        step = 200 if top > 300 else 0.1
        top = math.ceil(top / step) * step

        def X(c):
            return x0 + 60 + (c - cads[0]) / (cads[-1] - cads[0]) * (x1 - x0 - 120)

        def Y(v):
            return y0 - (v - lo) / (top - lo) * (y0 - y1)

        s.append(text(x0, 160, title, 20, weight=700))
        n = int(round((top - lo) / step))
        for i in range(n + 1):
            v = lo + i * step
            s.append(f'<line x1="{x0 + 60}" y1="{Y(v):.1f}" x2="{x1 - 60}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
            s.append(text(x0 + 50, Y(v) + 6, f"{v:g}" if step >= 1 else f"{v:.1f}", 15, INK2, "end"))
        for c in cads:
            s.append(text(X(c), y0 + 26, f"{c}", 15, INK2, "middle"))
        s.append(text((x0 + x1) / 2, y0 + 54, "接続試行の間隔（ms）", 16, INK2, "middle"))
        xd = X(250)
        s.append(f'<line x1="{xd:.1f}" y1="{y1 - 10}" x2="{xd:.1f}" y2="{y0}" stroke="{INK2}" stroke-dasharray="4 4"/>')
        s.append(text(xd + 6, y1 - 14, "既定 250", 15, INK2))
        for k, lab, col in keys:
            pts = " ".join(f"{X(r['cad_ms']):.1f},{Y(r[k]):.1f}" for r in rows)
            s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2.5"/>')
            for r in rows:
                s.append(f'<circle cx="{X(r["cad_ms"]):.1f}" cy="{Y(r[k]):.1f}" r="5" fill="{col}" stroke="{BG}" stroke-width="2"/>')
            first, last = rows[0], rows[-1]
            s.append(text(X(last["cad_ms"]) + 10, Y(last[k]) + 6, lab, 16, INK))
            fmt = (lambda v: f"{v:g}") if k != "mean_attempts" else (lambda v: f"{v:.2f}")
            s.append(text(X(first["cad_ms"]), Y(first[k]) - 12, fmt(first[k]), 15, INK2, "middle"))
            s.append(text(X(250), Y(next(r[k] for r in rows if r["cad_ms"] == 250)) - 12, fmt(next(r[k] for r in rows if r["cad_ms"] == 250)), 15, INK2, "middle"))
            s.append(text(X(last["cad_ms"]), Y(last[k]) - 12, fmt(last[k]), 15, INK2, "middle"))
    s.append("</svg>")
    return "\n".join(s)


def charts(run, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"scenarios": scenarios(out), "cdf": cdf(out), "sweep": sweep(out)}
