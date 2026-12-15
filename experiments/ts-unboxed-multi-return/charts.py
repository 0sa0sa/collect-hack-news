"""Result charts for the post, from before/results/bench.json and after/results/bench.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/ts-unboxed-multi-return-chart-<name>.svg.
"""
import json
import statistics as st
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
# categorical slots in fixed order (validated: dataviz validate_palette.js, light)
COLOR = {"unboxed": "#257de0", "boxed": "#f47230", "boxed-control": "#f47230", "tuple": "#00b894"}
ROWS = [("before", "boxed", "Before 箱あり（オブジェクト）"), ("before", "tuple", "Before 箱あり（タプル）"),
        ("after", "unboxed", "After 箱なし（step / end）"), ("after", "boxed-control", "対照: 箱ありをもう一度")]
WL = {"article": "記事の入力 1,000 件 × 10 周", "1000": "1,000 要素 × 2,000 回",
      "100000": "10 万要素 × 20 回", "10000000": "1,000 万要素 × 1 回"}


def load(out: Path) -> list[dict]:
    rows = []
    for side in ("before", "after"):
        for r in json.loads((out / side / "results/bench.json").read_text())["rows"]:
            rows.append({**r, "side": side})
    return rows


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def proc_ms(rows, impl, w):
    return [st.median(t["ms"] for t in r["timings"]) for r in rows
            if r["impl"] == impl and r["workload"] == w and r["mode"] == "time"]


def nice_top(v):
    for step in (1, 2, 5, 10, 20, 50, 100):
        if v / step <= 6:
            return step * (int(v / step) + 1), step
    return 200 * (int(v / 200) + 1), 200


def time_chart(rows) -> str:
    w, h = 1280, 900
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(50, 62, "1 回の計測にかかった時間（ミリ秒、短いほど速い）", 32, weight=700),
           text(50, 98, "点 = 1 プロセスの中央値（10 プロセス）、縦棒 = その中央値。軸は図ごとに 0 から", 21, INK2)]
    for k, wl in enumerate(("article", "1000", "100000", "10000000")):
        px, py = 50 + (k % 2) * 615, 140 + (k // 2) * 375
        x0, x1 = px + 250, px + 585
        allv = [v for _, impl, _ in ROWS for v in proc_ms(rows, impl, wl)]
        top, step = nice_top(max(allv))
        sx = lambda v: x0 + (x1 - x0) * v / top
        mb = st.median(proc_ms(rows, "boxed-control", wl))  # same run as unboxed
        mu = st.median(proc_ms(rows, "unboxed", wl))
        out.append(text(px, py + 10, WL[wl], 23, weight=700))
        out.append(text(px, py + 38, f"同じ時間帯の箱あり ÷ 箱なし = {mb / mu:.2f} 倍", 19, INK2))
        base = py + 300
        v = 0
        while v <= top + 1e-9:
            out.append(f'<line x1="{sx(v):.1f}" y1="{py + 50}" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}"/>')
            out.append(text(sx(v), base + 26, f"{v:g}", 17, INK2, "middle"))
            v += step
        y = py + 85
        for side, impl, label in ROWS:
            vals = proc_ms(rows, impl, wl)
            c = COLOR[impl]
            hollow = impl == "boxed-control"
            out.append(text(px, y + 7, label, 18, INK))
            for i, val in enumerate(vals):
                j = ((i * 7) % 5 - 2) * 4
                fill = "#ffffff" if hollow else c
                out.append(f'<circle cx="{sx(val):.1f}" cy="{y + j}" r="7" fill="{fill}" stroke="{c if hollow else "#ffffff"}" '
                           f'stroke-width="2"><title>{escape(label)} プロセス {i + 1}: {val:.2f} ms</title></circle>')
            m = st.median(vals)
            out.append(f'<line x1="{sx(m):.1f}" y1="{y - 20}" x2="{sx(m):.1f}" y2="{y + 20}" stroke="{INK}" stroke-width="3"/>')
            out.append(text(sx(m) + 8, y - 15, f"{m:.1f}", 16, INK))
            y += 58
    out.append("</svg>")
    return "\n".join(out) + "\n"


def alloc_chart(rows) -> str:
    def per(impl, wl, key):
        gr = [r for r in rows if r["impl"] == impl and r["workload"] == wl and r["mode"] == "gc"]
        if key == "bpe":
            return st.median(st.median(t["alloc_bytes"] / r["elements"] for t in r["timings"]) for r in gr)
        return st.median(st.median(t[key] for t in r["timings"]) for r in gr)
    w, h = 1280, 740
    x0, x1 = 420, 1000
    allv = [per(impl, wl, "bpe") for _, impl, _ in ROWS for wl in WL]
    top = 20 * (int(max(allv) / 20) + 1)
    sx = lambda v: x0 + (x1 - x0) * v / top
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(50, 62, "1 要素あたりに割り当てたメモリ（バイト、見積もり）と GC の回数", 32, weight=700),
           text(50, 98, "V8 の GCProfiler で、ヒープの増加 + GC が回収した量 を要素数で割った値。10 プロセスの中央値", 21, INK2)]
    base = 640
    for v in range(0, top + 1, 20):
        out.append(f'<line x1="{sx(v):.1f}" y1="130" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}"/>')
        out.append(text(sx(v), base + 28, str(v), 18, INK2, "middle"))
    out.append(text((x0 + x1) / 2, base + 60, "バイト / 要素", 19, INK2, "middle"))
    y = 150
    for wl in WL:
        out.append(text(50, y + 12, WL[wl], 21, weight=700))
        y += 26
        for side, impl, label in ROWS:
            if impl == "boxed-control":
                continue
            v = per(impl, wl, "bpe")
            g = per(impl, wl, "gcs")
            out.append(text(70, y + 13, label, 17, INK))
            out.append(f'<rect x="{x0}" y="{y}" width="{max(sx(v) - x0, 2):.1f}" height="18" rx="4" fill="{COLOR[impl]}">'
                       f'<title>{escape(label)}: {v:.1f} B/要素、GC {g:g} 回</title></rect>')
            out.append(text(sx(v) + 8, y + 15, f"{v:.1f} B ・ GC {g:g} 回/計測", 16, INK))
            y += 26
        y += 14
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    rows = load(out_dir)
    return {"time": time_chart(rows), "alloc": alloc_chart(rows)}
