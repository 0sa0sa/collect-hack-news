"""Result charts for the post, from sandbox/out/dav1d-1-6-scheduler/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/dav1d-1-6-scheduler-chart-<name>.svg. Numbers come from the
interleaved runs (bench-pair-*.json): median bars, min-max whiskers.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = {"1.5.5": "#257de0", "1.6.0": "#f47230"}  # categorical slots 1-2, fixed order
THREADS = ["1", "2", "4", "8"]


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def nice_max(v):
    for mag in (1, 10, 100, 1000, 10000, 100000):
        for step in (1, 2, 2.5, 3, 4, 5, 6, 8):
            m = step * mag
            if m * 5 >= v * 1.08:
                return m * 5, m
    return v, v / 5


def panel(x0, y0, w, h, title, data, key, fmt, label_fn):
    """Grouped bars: per thread count, 1.5.5 then 1.6.0. data[label][t] is a bench summary."""
    out = [text(x0, y0 - 18, title, 22, weight=700)]
    top = max(data[l][t][key]["max"] for l in data for t in THREADS)
    vmax, step = nice_max(top)
    ybase = y0 + h
    v = 0
    while v <= vmax + 1e-9:
        y = ybase - h * v / vmax
        out.append(f'<line x1="{x0 + 70}" y1="{y:.1f}" x2="{x0 + w}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(text(x0 + 60, y + 6, fmt(v), 16, INK2, "end"))
        v += step
    gw = (w - 90) / len(THREADS)
    bw = gw * 0.32
    for i, t in enumerate(THREADS):
        gx = x0 + 80 + i * gw
        for k, lab in enumerate(("1.5.5", "1.6.0")):
            s = data[lab][t][key]
            bx = gx + gw * 0.12 + k * (bw + 6)
            bh = h * s["median"] / vmax
            out.append(f'<rect x="{bx:.1f}" y="{ybase - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{SERIES[lab]}"/>')
            cx = bx + bw / 2
            y1, y2 = ybase - h * s["min"] / vmax, ybase - h * s["max"] / vmax
            out.append(f'<line x1="{cx:.1f}" y1="{y1:.1f}" x2="{cx:.1f}" y2="{y2:.1f}" stroke="{INK}" stroke-width="1.5"/>')
            out.append(text(cx, y2 - 8, fmt(s["median"]), 14, INK, "middle"))
        lab = label_fn(t)
        out.append(text(gx + gw * 0.12 + bw + 3, ybase + 26, f"{t} スレッド", 17, INK, "middle"))
        if lab:
            out.append(text(gx + gw * 0.12 + bw + 3, ybase + 50, lab, 17, INK, "middle", 700))
    return out


def figure(title, sub, pairs, key, fmt, label_fn, note):
    w, h = 1280, 760
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]
    for i, (name, data) in enumerate(pairs):
        out += panel(40 + i * 620, 170, 580, 430, name, data, key, fmt, lambda t, d=data: label_fn(d, t))
    lx = 60
    for lab, c in SERIES.items():
        out.append(f'<rect x="{lx}" y="{h - 52}" width="18" height="18" rx="4" fill="{c}"/>')
        out.append(text(lx + 26, h - 36, f"dav1d {lab}", 18))
        lx += 170
    out.append(text(lx + 20, h - 36, note, 16, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def pct(d, t, key):
    a, b = d["1.5.5"][t][key]["median"], d["1.6.0"][t][key]["median"]
    return f"{(b / a - 1) * 100:+.1f}%"


def runs_chart(hist: list[tuple[str, dict]]) -> str:
    """Speedup of 1.6.0 over 1.5.5 per thread count, one dot per whole experiment run,
    next to the A/A control (a copy of 1.5.5 vs 1.5.5, same method) where the run has one."""
    w, h = 1280, 720
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
           text(60, 58, f"1.6.0 は 1.5.5 より何 % 速いか（実験を {len(hist)} 回通した結果）", 30, weight=700),
           text(60, 92, "点 = 1 回の実験の中央値どうしの差（15 回ずつ交互）。灰色 = 対照（1.5.5 とそのコピー、同じ測り方）", 18, INK2)]
    lo, hi = -6, 20
    for i, bd in enumerate(("8bit", "10bit")):
        x0, y0, pw, ph = 60 + i * 620, 160, 560, 440
        out.append(text(x0, y0 - 20, f"{bd[:-3]} ビット 1080p", 22, weight=700))
        for v in range(lo, hi + 1, 2):
            y = y0 + ph * (hi - v) / (hi - lo)
            out.append(f'<line x1="{x0 + 60}" y1="{y:.1f}" x2="{x0 + pw}" y2="{y:.1f}" stroke="{INK if v == 0 else GRID}"/>')
            if v % 4 == 0:
                out.append(text(x0 + 50, y + 6, f"{v:+d}%" if v else "0", 16, INK2, "end"))
        gw = (pw - 70) / len(THREADS)
        for j, t in enumerate(THREADS):
            gx = x0 + 70 + j * gw + gw / 2
            out.append(text(gx, y0 + ph + 30, f"{t} スレッド", 17, INK, "middle"))
            for k, (name, summ) in enumerate(hist):
                row = next(r for r in summ["rows"] if r["clip"] == bd and r["threads"] == int(t))
                y = y0 + ph * (hi - row["speedup_pct"]) / (hi - lo)
                out.append(f'<circle cx="{gx + 10 + k * 9:.1f}" cy="{y:.1f}" r="6" fill="{SERIES["1.6.0"]}"/>')
                if "control_aa_pct" in row:
                    y = y0 + ph * (hi - row["control_aa_pct"]) / (hi - lo)
                    out.append(f'<circle cx="{gx - 14 - k * 9:.1f}" cy="{y:.1f}" r="6" fill="#9a9a9a"/>')
    out.append(f'<circle cx="69" cy="{h - 42}" r="7" fill="{SERIES["1.6.0"]}"/>')
    out.append(text(84, h - 36, "1.6.0 ÷ 1.5.5 − 1", 18))
    out.append(f'<circle cx="309" cy="{h - 42}" r="7" fill="#9a9a9a"/>')
    out.append(text(324, h - 36, "対照: 1.5.5 のコピー ÷ 1.5.5 − 1（何も変えていない）", 18))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    r = out_dir / "results"
    pairs = [(f"{bd} ビット 1080p（240 フレーム）", json.loads((r / f"bench-pair-{bd}bit.json").read_text())["builds"])
             for bd in ("8", "10")]
    note = "棒 = 中央値、線 = 最小〜最大（15 回、交互に実行）。CPU 割り当ては 2 コア分"
    hist = [(p.parent.name, json.loads(p.read_text())) for p in sorted((out_dir / "history").glob("run-*/summary.json"))]
    extra = {"runs": runs_chart(hist)} if hist else {}
    return {
        **extra,
        "speed": figure("デコード速度（fps、高いほど速い）", "下の太字 = 1.6.0 の 1.5.5 に対する中央値の差。4・8 スレッドは 2 コア分の枠に詰め込んだ状態",
                        pairs, "fps", lambda v: f"{v:.0f}", lambda d, t: pct(d, t, "fps"), note),
        "csw": figure("1 回のデコードで起きたコンテキストスイッチの回数（少ないほどよい）",
                      "自発的 + 非自発的の合計（wait4 の rusage）。下の太字 = 1.5.5 ÷ 1.6.0",
                      pairs, "csw", lambda v: f"{v:,.0f}",
                      lambda d, t: f"{d['1.5.5'][t]['csw']['median'] / max(d['1.6.0'][t]['csw']['median'], 1):.1f} 倍", note),
        "rss": figure("ピークメモリ（最大 RSS、MB、少ないほどよい）", "プロセス全体の最大常駐メモリ。下の太字 = 1.6.0 の 1.5.5 に対する差",
                      pairs, "maxrss_mb", lambda v: f"{v:.0f}", lambda d, t: pct(d, t, "maxrss_mb"), note),
    }
