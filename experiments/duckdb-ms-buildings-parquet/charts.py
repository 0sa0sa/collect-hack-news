"""Result charts for the post, from the after side's bench/results/after/compare.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/duckdb-ms-buildings-parquet-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER = "#257de0", "#f47230"  # categorical slots 1-2, fixed order
W, H = 1280, 720
LABEL = {"count": "件数 count(*)", "has_values": "高さ・信頼度がある件数", "confidence_bins": "信頼度の分布（0.1 刻み）",
         "geometry_bytes": "形の WKB バイト数の合計"}


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(x: float, y: float, a: str, b: str) -> list[str]:
    return [f'<circle cx="{x + 8}" cy="{y - 6}" r="7" fill="{BEFORE}"/>', text(x + 24, y, a, 19),
            f'<rect x="{x + 330}" y="{y - 13}" width="14" height="14" fill="{AFTER}"/>', text(x + 352, y, b, 19)]


def bars(rows, title, sub, unit, hi, step_v, x0=470, x1=940):
    """rows: (label, value, color, note[, note2]). Horizontal bars from zero, value printed at the end,
    an optional second note under it."""
    sx = lambda v: x0 + (x1 - x0) * v / hi
    out = head(title, sub)
    top, step = 200, 150
    bottom = top + step * (len(rows) - 1) + 70
    v = 0
    while v <= hi + 1e-9:
        out.append(f'<line x1="{sx(v):.1f}" y1="{top - 40}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 26, f"{v:g}", 16, INK2, "middle"))
        v += step_v
    out.append(text(x1, bottom + 52, unit, 16, INK2, "end"))
    for i, (lab, val, color, note, *rest) in enumerate(rows):
        y = top + step * i
        out.append(text(x0 - 16, y + 7, lab, 19, INK, "end"))
        out.append(f'<rect x="{x0}" y="{y - 16}" width="{max(1.0, sx(val) - x0):.1f}" height="32" fill="{color}">'
                   f'<title>{escape(lab)}: {val:g} {escape(unit)}</title></rect>')
        out.append(text(sx(val) + 10, y + 7, note, 18, INK))
        if rest:
            out.append(text(x0, y + 46, rest[0], 17, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def size(res: dict) -> str:
    s = res["size"]
    mb = lambda b: b / 1e6
    rows = [(f"圧縮 CSV（{s['gz_files']} ファイル）", mb(s["gz_bytes"]), BEFORE, f"{mb(s['gz_bytes']):.1f} MB", "gzip 圧縮の GeoJSON 行"),
            ("Parquet ZSTD レベル 22", mb(s["parquet22_bytes"]), AFTER,
             f"{mb(s['parquet22_bytes']):.1f} MB（{s['parquet22_vs_gz']:.2f} 倍）", "1 ファイル。記事の設定"),
            ("Parquet ZSTD レベル 3", mb(s["parquet3_bytes"]), "#f7a56f",
             f"{mb(s['parquet3_bytes']):.1f} MB（{s['parquet3_vs_gz']:.2f} 倍）", "1 ファイル。対照")]
    hi = math.ceil(max(r[1] for r in rows) / 100) * 100
    return bars(rows, "ディスク上のサイズ（MB）",
                f"同じ {res['rows']:,} 棟。展開すると {mb(s['raw_bytes']):,.0f} MB の GeoJSON。Parquet の {s['geometry_share22']:.1%} は形（geometry）の列",
                "MB", hi, 100)


def queries(res: dict) -> str:
    qs = res["queries"]
    vals = [q[s][k] * 1000 for q in qs for s in ("before", "after") for k in ("min_s", "max_s")]
    lo = 10 ** math.floor(math.log10(min(vals)))
    hi = 10 ** math.ceil(math.log10(max(vals)))
    x0, x1 = 360, 1040
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    out = head("同じ 4 つの集計にかかった時間（ms、対数目盛）",
               "1 回の空打ちのあと 10 回。印は中央値、線は最小〜最大。右端は Before ÷ After（中央値の比）")
    out += legend(360, 140, "Before（圧縮 CSV を直接）", "After（Parquet 1 ファイル）")
    top, step = 230, 130
    bottom = top + step * (len(qs) - 1) + 40
    v = lo
    while v <= hi * 1.001:
        x = sx(v)
        out.append(f'<line x1="{x:.1f}" y1="{top - 40}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(x, bottom + 26, f"{v:g} ms", 16, INK2, "middle"))
        v *= 10
    out.append(text(1160, top - 50, "Before ÷ After", 16, INK2, "middle"))
    for i, q in enumerate(qs):
        y = top + step * i
        out.append(text(x0 - 16, y + 6, LABEL.get(q["name"], q["name"]), 19, INK, "end"))
        for side, dy in (("before", -14), ("after", 14)):
            t = q[side]
            c = BEFORE if side == "before" else AFTER
            out.append(f'<line x1="{sx(t["min_s"] * 1000):.1f}" y1="{y + dy}" x2="{sx(t["max_s"] * 1000):.1f}" y2="{y + dy}" '
                       f'stroke="{c}" stroke-width="3" opacity="0.5"/>')
            cx, cy = sx(t["median_s"] * 1000), y + dy
            tip = f"{q['name']} {side}: {t['median_s'] * 1000:.1f} ms"
            out.append(f'<circle cx="{cx:.1f}" cy="{cy}" r="7" fill="{c}" stroke="{SURF}" stroke-width="2"><title>{escape(tip)}</title></circle>'
                       if side == "before" else
                       f'<rect x="{cx - 7:.1f}" y="{cy - 7}" width="14" height="14" fill="{c}" stroke="{SURF}" stroke-width="2"><title>{escape(tip)}</title></rect>')
            out.append(text(cx + (14 if side == "before" else 14), cy + 6, f"{t['median_s'] * 1000:,.1f}", 15, INK2))
        out.append(text(1160, y + 7, f"{q['ratio']:,.0f}×", 22, INK, "middle", 700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def convert(res: dict) -> str:
    c, be = res["convert"], res["break_even_queries"]
    rows = [("ZSTD レベル 22（記事の設定）", c["22"]["median_s"], AFTER,
             f"{c['22']['median_s']:.1f} 秒", f"3 回 {c['22']['min_s']:.1f}〜{c['22']['max_s']:.1f} 秒、最大メモリ（中央値）{c['22']['peak_rss_mb_median']:.0f} MB"),
            ("ZSTD レベル 3（対照）", c["3"]["median_s"], "#f7a56f",
             f"{c['3']['median_s']:.1f} 秒", f"3 回 {c['3']['min_s']:.1f}〜{c['3']['max_s']:.1f} 秒、最大メモリ（中央値）{c['3']['peak_rss_mb_median']:.0f} MB"),
            ("参考: Before の集計 1 回", sum(q["before"]["median_s"] for q in res["queries"]) / len(res["queries"]),
             BEFORE, "")]
    rows[2] = (rows[2][0], rows[2][1], BEFORE, f"{rows[2][1]:.2f} 秒", "4 つの集計の中央値の平均")
    hi = math.ceil(max(r[1] for r in rows) / 5) * 5
    return bars(rows, "Parquet への変換にかかった時間（秒、3 回の中央値）",
                f"毎回新しいプロセスで COPY。元が取れるのは集計 {be['22']:.1f} 回目（レベル 22）、{be['3']:.1f} 回目（レベル 3）",
                "秒", hi, 5)


def charts(run, out_dir: Path) -> dict[str, str]:
    res = json.loads((out_dir / "bench/results/after/compare.json").read_text())
    return {"size": size(res), "queries": queries(res), "convert": convert(res)}


if __name__ == "__main__":  # redraw without rerunning: python3 charts.py <repo root>
    import sys
    root = Path(sys.argv[1])
    for name, svg in charts(None, root / "sandbox/out/duckdb-ms-buildings-parquet").items():
        (root / f"content/media/duckdb-ms-buildings-parquet-chart-{name}.svg").write_text(svg)
