"""Result charts for the post, from the after side's results/after/summary.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/dither-interp-vs-compiled-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
DITHER, HAND = "#257de0", "#f47230"  # categorical slots 1-2: written in Dither / written by hand
W, H = 1280, 720
IMPLS = [("vm", "Dither VM（インタプリタ）", DITHER), ("dither-js", "Dither → JS（Node）", DITHER),
         ("dither-c", "Dither → C（gcc -O3）", DITHER), ("js", "手書き JS（Node）", HAND), ("c", "手書き C（gcc -O3）", HAND)]
PROGS = [("mandel", "マンデルブロ集合"), ("particles", "粒子 160 個の重力"), ("life", "ライフゲーム")]


def load(out: Path) -> dict:
    return json.loads((out / "results/after/summary.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(x: float, y: float) -> list[str]:
    out = []
    for name, c in (("Dither で書いたもの", DITHER), ("同じ処理を手で書いたもの", HAND)):
        out.append(f'<circle cx="{x + 8}" cy="{y - 6}" r="7" fill="{c}"/>')
        out.append(text(x + 24, y, name, 18))
        x += 60 + 18 * len(name)
    return out


def logaxis(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


def ms(v: float) -> str:
    return f"{v:,.0f} ms" if v >= 100 else f"{v:.1f} ms"


def times(res: dict) -> str:
    """Median wall time per run (dot) and min-max of 10 runs (line), log scale."""
    lo, hi = 1, 10000
    x0, x1 = 370, 1100
    sx = logaxis(x0, x1, lo, hi)
    out = head("1 回の実行にかかった時間（ミリ秒、10 回の中央値、対数目盛）",
               "左ほど速い。線 = 10 回の最小〜最大。プロセスの起動から終了まで（何もしないプログラムで C 約 1 ms、Node 約 12 ms）")
    out += legend(370, 132)
    y = 175
    for p, pname in PROGS:
        out.append(text(50, y + 8, pname, 21, weight=700))
        y += 14
        for key, name, c in IMPLS:
            r = res["programs"][p][key]
            y += 27
            out.append(text(350, y + 6, name, 16, INK2, "end"))
            out.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" stroke="{GRID}"/>')
            a, b = sx(max(lo, r["min_s"] * 1000)), sx(min(hi, r["max_s"] * 1000))
            out.append(f'<line x1="{a:.1f}" y1="{y}" x2="{b:.1f}" y2="{y}" stroke="{c}" stroke-width="3" opacity="0.5"/>')
            out.append(f'<circle cx="{sx(r["median_s"] * 1000):.1f}" cy="{y}" r="7" fill="{c}" stroke="{SURF}" stroke-width="2">'
                       f'<title>{escape(name)} {escape(pname)}: {r["median_s"] * 1000:.1f} ms</title></circle>')
            out.append(text(x1 + 20, y + 6, ms(r["median_s"] * 1000), 16))
        y += 22
    for v in (1, 10, 100, 1000, 10000):
        out.append(text(sx(v), y + 18, {1: "1 ms", 10: "10 ms", 100: "100 ms", 1000: "1 秒", 10000: "10 秒"}[v], 16, INK2, "middle"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def speedup(res: dict) -> str:
    """How many times faster than the VM each compiled form is, log scale bars."""
    lo, hi = 1, 3000
    x0, x1 = 370, 1100
    sx = logaxis(x0, x1, lo, hi)
    out = head("Dither VM に比べて何倍速いか（中央値どうしの比、対数目盛）",
               "同じ Dither のソースを、VM で解釈するか、C や JS に変換するか。手書き版は参考")
    out += legend(370, 132)
    y = 175
    rows = [("dither-js", "Dither → JS", DITHER), ("dither-c", "Dither → C", DITHER), ("js", "手書き JS", HAND), ("c", "手書き C", HAND)]
    for p, pname in PROGS:
        out.append(text(50, y + 8, pname, 21, weight=700))
        y += 12
        vm = res["programs"][p]["vm"]["median_s"]
        for key, name, c in rows:
            y += 30
            f = vm / res["programs"][p][key]["median_s"]
            out.append(text(350, y + 6, name, 16, INK2, "end"))
            out.append(f'<rect x="{x0}" y="{y - 9}" width="{max(2, sx(f) - x0):.1f}" height="18" rx="4" fill="{c}">'
                       f'<title>{escape(pname)} {escape(name)}: {f:.1f}×</title></rect>')
            out.append(text(sx(f) + 10, y + 6, f"{f:,.1f}×" if f < 100 else f"{f:,.0f}×", 16))
        y += 26
    for v in (1, 10, 100, 1000):
        x = sx(v)
        out.append(f'<line x1="{x}" y1="160" x2="{x}" y2="{y - 10}" stroke="{GRID}"/>')
        out.append(text(x, y + 14, f"{v:,}×", 16, INK2, "middle"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def build(res: dict) -> str:
    """Build time (median of 3, whole command) and output size per backend, for mandel and life."""
    comp = res["compile"]
    rows = [("vm", "Dither → VM 用の中間コード", DITHER), ("dj", "Dither → JS", DITHER), ("dc", "Dither → C → gcc", DITHER),
            ("c", "手書き C → gcc", HAND)]
    out = head("ビルドにかかる時間と、できるものの大きさ（3 回の中央値）",
               "左: コマンド全体の時間（Node の起動を含む）。右: できたファイル（C は実行ファイル、他はテキスト）")
    out += legend(370, 132)
    bx0, bx1, sx0, sx1 = 370, 700, 860, 1160
    tmax = max(comp[k][p]["total_median_s"] for k, _, _ in rows for p in ("mandel", "life")) * 1000
    smax = max(comp[k][p]["bytes"] for k, _, _ in rows for p in ("mandel", "life")) / 1024
    out.append(text(bx0, 175, "ビルド時間", 18, INK2))
    out.append(text(sx0, 175, "生成物の大きさ", 18, INK2))
    y = 200
    for p, pname in [PROGS[0], PROGS[2]]:
        out.append(text(50, y + 8, pname, 21, weight=700))
        y += 12
        for key, name, c in rows:
            y += 32
            r = comp[key][p]
            t, kb = r["total_median_s"] * 1000, r["bytes"] / 1024
            out.append(text(350, y + 6, name, 16, INK2, "end"))
            out.append(f'<rect x="{bx0}" y="{y - 9}" width="{max(2, (bx1 - bx0) * t / tmax):.1f}" height="18" rx="4" fill="{c}"/>')
            out.append(text(bx0 + (bx1 - bx0) * t / tmax + 10, y + 6, f"{t:.0f} ms", 16))
            out.append(f'<rect x="{sx0}" y="{y - 9}" width="{max(2, (sx1 - sx0) * kb / smax):.1f}" height="18" rx="4" fill="{c}"/>')
            out.append(text(sx0 + (sx1 - sx0) * kb / smax + 10, y + 6, f"{kb:.1f} KB", 16))
        y += 34
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    res = load(out_dir)
    return {"times": times(res), "speedup": speedup(res), "build": build(res)}
