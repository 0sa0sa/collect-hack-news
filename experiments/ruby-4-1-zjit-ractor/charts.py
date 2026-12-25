"""Result charts for the post, from each side's results/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/ruby-4-1-zjit-ractor-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, BG = "#191919", "#666666", "#e5e5e5", "#ffffff"
SERIES = ["#94a3b8", "#2563eb"]  # 4.0.10 = context gray (the baseline), 4.1.0 = blue; same as the explainer figures
SIDES = {"before": ("Ruby 4.0.10", SERIES[0]), "after": ("Ruby 4.1.0", SERIES[1])}


def load(out: Path, name: str) -> dict:
    return {side: json.loads((out / side / "results" / f"{name}.json").read_text()) for side in SIDES}


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w, h, title, sub) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="{BG}"/>',
            text(60, 66, title, 32, weight=700), text(60, 104, sub, 21, INK2)]


def legend(x, y) -> list[str]:
    out = []
    for i, side in enumerate(SIDES):
        label, color = SIDES[side]
        out.append(f'<rect x="{x + i * 230}" y="{y - 16}" width="20" height="20" rx="4" fill="{color}"/>')
        out.append(text(x + i * 230 + 30, y + 1, label, 21))
    return out


def ractor(out: Path) -> str:
    """Seconds vs N, one panel per (gen, mode): dots are runs, a line joins medians."""
    res = load(out, "ractor")
    w, h = 1280, 820
    s = head(w, h, "JSON を N 並列で解析した時間（短いほど良い）",
             "1 ワーカーあたり 2 万件。点は 1 回の実行、線は 10 回の中央値。CPU は 2 個に制限")
    s += legend(60, 150)
    panels = [("inline", "ractor", "Ractor（生成しながら渡す）"), ("inline", "fork", "fork（生成しながら渡す）"),
              ("pre", "ractor", "Ractor（先に生成）"), ("pre", "fork", "fork（先に生成）")]
    top = max(max(r["max"] for r in res[side]["results"]) for side in SIDES)
    ymax = math.ceil(top / 0.25) * 0.25
    pw, ph = 520, 210
    for k, (gen, mode, title) in enumerate(panels):
        x0, y0 = 120 + (k % 2) * 600, 215 + (k // 2) * 310
        s.append(text(x0, y0 - 12, title, 22, weight=700))
        for t in [i * 0.25 for i in range(int(round(ymax / 0.25)) + 1)]:
            y = y0 + ph - t / ymax * ph
            s.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0 + pw}" y2="{y:.1f}" stroke="{GRID}"/>')
            s.append(text(x0 - 10, y + 7, f"{t:.2f} s", 17, INK2, "end"))
        xs = {1: x0 + 60, 2: x0 + pw / 2, 4: x0 + pw - 60}
        for n, x in xs.items():
            s.append(text(x, y0 + ph + 28, f"N={n}", 18, INK2, "middle"))
        for j, side in enumerate(SIDES):
            label, color = SIDES[side]
            rows = sorted((r for r in res[side]["results"] if r["gen"] == gen and r["mode"] == mode), key=lambda r: r["workers"])
            pts = []
            for r in rows:
                x = xs[r["workers"]] + (j - 0.5) * 22
                for v in r["runs"]:
                    s.append(f'<circle cx="{x:.1f}" cy="{y0 + ph - v / ymax * ph:.1f}" r="4" fill="{color}" opacity="0.45"/>')
                ym = y0 + ph - r["median"] / ymax * ph
                pts.append(f"{x:.1f},{ym:.1f}")
                s.append(f'<circle cx="{x:.1f}" cy="{ym:.1f}" r="7" fill="{color}" stroke="{BG}" stroke-width="2">'
                         f'<title>{label} {title} N={r["workers"]}: 中央値 {r["median"]} s（{r["min"]}〜{r["max"]}）</title></circle>')
            s.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2"/>')
            last = rows[-1]
            s.append(text(xs[4] + 26, y0 + ph - last["median"] / ymax * ph + 7 + (j * 2 - 1) * 12,
                          f'{last["median"]:.2f}', 17, INK))
    s.append("</svg>")
    return "\n".join(s)


def jit(out: Path) -> str:
    """ZJIT time / YJIT time per benchmark, 4.0 vs 4.1. Left of 1.0 = ZJIT faster."""
    res = load(out, "jit")
    w, h = 1280, 720
    s = head(w, h, "ZJIT の時間 ÷ YJIT の時間（1.0 より左なら ZJIT が速い）",
             "ruby-bench の 6 本、ウォームアップ 5 回の後の 10 回の中央値どうしの比")
    s += legend(60, 150)
    lo, hi = 0.5, 1.6
    x0, x1 = 300, 1180
    X = lambda v: x0 + (min(max(v, lo), hi) - lo) / (hi - lo) * (x1 - x0)
    benches = [r["bench"] for r in res["after"]["results"]]
    top = 200
    for v in (0.5, 0.75, 1.0, 1.25, 1.5):
        s.append(f'<line x1="{X(v):.1f}" y1="{top - 10}" x2="{X(v):.1f}" y2="{top + len(benches) * 78}" '
                 f'stroke="{INK2 if v == 1.0 else GRID}" stroke-width="{2 if v == 1.0 else 1}"/>')
        s.append(text(X(v), top + len(benches) * 78 + 30, f"{v:.2f}", 18, INK2, "middle"))
    for i, b in enumerate(benches):
        y = top + i * 78 + 24
        s.append(text(x0 - 20, y + 14, b, 22, INK, "end"))
        for j, side in enumerate(SIDES):
            label, color = SIDES[side]
            r = next(r for r in res[side]["results"] if r["bench"] == b)
            v = r["zjit_over_yjit"]
            yy = y + j * 26
            a, z = sorted((X(1.0), X(v)))
            s.append(f'<rect x="{a:.1f}" y="{yy - 9:.1f}" width="{max(z - a, 2):.1f}" height="18" rx="4" fill="{color}">'
                     f'<title>{label} {b}: ZJIT {r["zjit"]["median"]} ms / YJIT {r["yjit"]["median"]} ms = {v}</title></rect>')
            tx = z + 10 if v >= 1 else a - 10
            s.append(text(tx, yy + 7, f"{v:.2f}" + (" →" if v > hi else ""), 17, INK, "start" if v >= 1 else "end"))
    s.append("</svg>")
    return "\n".join(s)


def boot(out: Path) -> str:
    res = load(out, "boot")
    cases = list(res["after"]["cases"])
    w, h = 1280, 560
    s = head(w, h, "起動にかかった時間（ミリ秒、短いほど良い）",
             "各 20 回の中央値。細い線は最小〜最大。NameError は did_you_mean の候補表示まで")
    s += legend(60, 150)
    vmax = max(res[side]["cases"][c]["max"] for side in SIDES for c in cases) * 1.15
    x0, x1 = 420, 1180
    X = lambda v: x0 + v / vmax * (x1 - x0)
    for i, c in enumerate(cases):
        y = 210 + i * 110
        s.append(text(x0 - 20, y + 26, c, 21, INK, "end"))
        for j, side in enumerate(SIDES):
            label, color = SIDES[side]
            r = res[side]["cases"][c]
            yy = y + j * 34
            s.append(f'<rect x="{x0}" y="{yy}" width="{X(r["median"]) - x0:.1f}" height="26" rx="4" fill="{color}">'
                     f'<title>{label} {c}: 中央値 {r["median"]} ms（{r["min"]}〜{r["max"]}）</title></rect>')
            s.append(f'<line x1="{X(r["min"]):.1f}" y1="{yy + 13}" x2="{X(r["max"]):.1f}" y2="{yy + 13}" stroke="{INK}" stroke-width="2"/>')
            s.append(text(X(r["max"]) + 10, yy + 21, f'{r["median"]:.1f} ms', 18))
    s.append(f'<line x1="{x0}" y1="200" x2="{x0}" y2="{210 + len(cases) * 110 - 30}" stroke="{INK2}"/>')
    s.append("</svg>")
    return "\n".join(s)


def charts(run, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"ractor": ractor(out), "jit": jit(out), "boot": boot(out)}
