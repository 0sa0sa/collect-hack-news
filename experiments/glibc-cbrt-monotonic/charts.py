"""Result charts for the post, from each side's results/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/glibc-cbrt-monotonic-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
# color follows the implementation on every chart
COLOR = {"before": "#f47230", "after": "#257de0", "exact": "#191919", "control": "#9a9a9a"}
LABEL = {"before": "glibc 2.39", "after": "CORE-MATH"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def trace(out: Path) -> str:
    """Outputs on the 41 doubles around the article's d1, in ulps of cbrt(d1) relative to glibc's cbrt(d1)."""
    b, a = load(out, "before", "trace"), load(out, "after", "trace")
    # common baseline: glibc's y0. after's points are shifted onto it.
    from_hex = float.fromhex
    shift = (from_hex(a["y0"]) - from_hex(b["y0"])) / from_hex(b["ulp"])
    pb = b["points"]
    pa = [{**p, "y_ulp": p["y_ulp"] + shift} for p in a["points"]]
    vals = [p["y_ulp"] for p in pb] + [p["y_ulp"] for p in pa] + [p["exact_ulp"] for p in pb]
    lo, hi = int(min(vals)) - 1, int(max(vals)) + 1
    n = len(pb)
    x0, x1, y0, y1 = 120, 880, 640, 150
    sx = lambda i: x0 + (x1 - x0) * (i - pb[0]["i"]) / (n - 1)
    sy = lambda v: y0 - (y0 - y1) * (v - lo) / (hi - lo)
    o = head("記事の数 d1 の前後 41 個の double と、その cbrt",
             "横軸は d1 から何個隣か、縦軸は出力（glibc の cbrt(d1) からの差、出力の ulp 単位）。黒線は MPFR で求めた本当の値")
    for v in range(lo, hi + 1):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(v) + 7, f"{v:+d}" if v else "0", 18, INK2, "end"))
    for i in range(pb[0]["i"], pb[-1]["i"] + 1, 5):
        o.append(text(sx(i), y0 + 30, f"{i:+d}" if i else "d1", 17, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 62, "d1 から数えた隣の double（0 が d1、+1 が記事の d2）", 18, INK2, "middle"))
    o.append(text(x0 - 12, y1 - 22, "ulp", 18, INK2, "end"))
    ex = " ".join(f"{'M' if k == 0 else 'L'}{sx(p['i']):.1f},{sy(p['exact_ulp']):.1f}" for k, p in enumerate(pb))
    o.append(f'<path d="{ex}" fill="none" stroke="{COLOR["exact"]}" stroke-width="2"/>')
    for side, pts, off in (("after", pa, 0), ("before", pb, 0)):
        prev = None
        path = []
        for p in pts:
            x, y = sx(p["i"]), sy(p["y_ulp"])
            if prev is not None:
                path.append(f"L{x:.1f},{prev:.1f} L{x:.1f},{y:.1f}")
            else:
                path.append(f"M{x:.1f},{y:.1f}")
            prev = y
        o.append(f'<path d="{" ".join(path)}" fill="none" stroke="{COLOR[side]}" stroke-width="3" opacity="0.85"/>')
        for k, p in enumerate(pts):
            down = k > 0 and p["y_ulp"] < pts[k - 1]["y_ulp"]
            r = 7 if down else 4
            o.append(f'<circle cx="{sx(p["i"]):.1f}" cy="{sy(p["y_ulp"]):.1f}" r="{r}" fill="{COLOR[side]}" '
                     f'stroke="#ffffff" stroke-width="1.5"><title>{LABEL[side]} i={p["i"]}: {p["y_ulp"]:+.0f} ulp</title></circle>')
    lx = x1 + 40
    o.append(f'<line x1="{lx}" x2="{lx + 30}" y1="200" y2="200" stroke="{COLOR["before"]}" stroke-width="3"/>')
    o.append(text(lx + 40, 207, f"glibc 2.39  下がった回数 {b['decreases']}", 19))
    o.append(f'<line x1="{lx}" x2="{lx + 30}" y1="245" y2="245" stroke="{COLOR["after"]}" stroke-width="3"/>')
    o.append(text(lx + 40, 252, f"CORE-MATH  下がった回数 {a['decreases']}", 19))
    o.append(f'<line x1="{lx}" x2="{lx + 30}" y1="290" y2="290" stroke="{COLOR["exact"]}" stroke-width="2"/>')
    o.append(text(lx + 40, 297, "本当の値（MPFR）", 19))
    o.append(text(lx, 350, "大きい点 = 1 つ左より", 17, INK2))
    o.append(text(lx, 374, "出力が下がった所", 17, INK2))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def violations(out: Path) -> str:
    """Reversed adjacent pairs per million, three scans, glibc vs CORE-MATH (absolute counts printed)."""
    rows = []
    for key, label in (("mono-core", "double [1, 8) 約 10.7 億組"), ("mono-wide", "double 全指数範囲 約 6700 万組"),
                       ("f32", "float 全部 約 21.4 億個")):
        b, a = load(out, "before", key), load(out, "after", key)
        nb = b["pairs"] if "pairs" in b else b["floats"]
        na = a["pairs"] if "pairs" in a else a["floats"]
        rows.append((label, b["violations"], nb, a["violations"], na))
    top = max(r[1] / r[2] * 1e6 for r in rows) * 1.15
    o = head("隣り合う入力で出力が逆転した組（100 万組あたり）",
             "x < 次の x なのに cbrt(x) > cbrt(次の x) になった組の割合。横の数字は実際の件数 / 調べた組数")
    x0, x1 = 200, 820
    sx = lambda v: x0 + (x1 - x0) * v / top
    for k, (label, vb, nb, va, na) in enumerate(rows):
        y = 190 + k * 170
        o.append(text(60, y - 14, label, 21, weight=700))
        for j, (side, v, n) in enumerate((("before", vb, nb), ("after", va, na))):
            yy = y + j * 52
            pm = v / n * 1e6
            o.append(f'<rect x="{x0}" y="{yy}" width="{max(sx(pm) - x0, 2):.1f}" height="38" fill="{COLOR[side]}" rx="3">'
                     f'<title>{LABEL[side]}: {v} / {n}</title></rect>')
            o.append(text(x0 - 12, yy + 27, LABEL[side], 19, INK2, "end"))
            o.append(text(max(sx(pm), x0) + 12, yy + 27, f"{pm:,.0f}（{v:,} 件 / {n:,}）", 18))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def ulp(out: Path) -> str:
    """Error histogram against MPFR, core set (4M points in [1, 8))."""
    b = next(s for s in load(out, "before", "ulp")["sets"] if s["set"] == "core")
    a = next(s for s in load(out, "after", "ulp")["sets"] if s["set"] == "core")
    bins = ["≤0.5", "0.5–0.6", "0.6–0.7", "0.7–0.8", "0.8–0.9", "0.9–1", ">1"]
    o = head("MPFR（200 ビット）と比べた誤差の分布（ulp）",
             f"[1, 8) から {b['n']:,} 点。0.5 ulp 以下なら正しく丸めた値。glibc の最大 {b['max_ulp']:.2f} ulp、"
             f"CORE-MATH の最大 {a['max_ulp']:.3f} ulp")
    x0, x1, y0, y1 = 140, 1180, 600, 150
    sy = lambda pct: y0 - (y0 - y1) * pct / 100
    for v in range(0, 101, 20):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(v) + 7, f"{v}%", 18, INK2, "end"))
    gw = (x1 - x0) / len(bins)
    for k, lab in enumerate(bins):
        gx = x0 + k * gw
        for j, (side, s) in enumerate((("before", b), ("after", a))):
            pct = s["hist"][k] / s["n"] * 100
            bx = gx + 18 + j * (gw - 36) / 2
            bw = (gw - 36) / 2 - 4
            o.append(f'<rect x="{bx:.1f}" y="{sy(pct):.1f}" width="{bw:.1f}" height="{max(y0 - sy(pct), 1):.1f}" fill="{COLOR[side]}">'
                     f'<title>{LABEL[side]} {lab}: {s["hist"][k]} ({pct:.2f}%)</title></rect>')
            o.append(text(bx + bw / 2, sy(pct) - 8, f"{pct:.1f}", 15, INK, "middle"))
        o.append(text(gx + gw / 2, y0 + 30, lab, 18, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 62, "誤差（ulp）の区間", 18, INK2, "middle"))
    o.append(f'<rect x="{x1 - 300}" y="170" width="18" height="18" fill="{COLOR["before"]}"/>')
    o.append(text(x1 - 272, 186, f"glibc 2.39（正しく丸めていない {b['not_cr_pct']:.1f}%）", 18))
    o.append(f'<rect x="{x1 - 300}" y="205" width="18" height="18" fill="{COLOR["after"]}"/>')
    o.append(text(x1 - 272, 221, f"CORE-MATH（同 {a['not_cr_pct']:.1f}%）", 18))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def bench(out: Path) -> str:
    """ns per call. Big dot = median of 7 whole-process runs (each the median of 21 x 10M calls),
    small dots = those 7 runs; identity function as the loop-cost control (one run, 21 x 10M calls)."""
    b, a = load(out, "before", "bench"), load(out, "after", "bench")
    rep = load(out, "after", "repeat")
    rows = [("glibc 2.39 cbrt", COLOR["before"], rep["summary"]["glibc"]["round_medians"]),
            ("CORE-MATH cbrt", COLOR["after"], rep["summary"]["core-math"]["round_medians"]),
            ("対照: 何もしない関数（Before 側）", COLOR["control"], b["identity"]["runs"]),
            ("対照: 何もしない関数（After 側）", COLOR["control"], a["identity"]["runs"])]
    top = max(max(r[2]) for r in rows) * 1.25
    ratio = rep["summary"]["ratio_glibc_over_core_math"]
    o = head("1 回の呼び出しにかかる時間（ns、小さいほど速い）",
             f"小さい点はプロセスを分けた {rep['rounds']} 回の計測（各回は 1000 万回 × 21 回の中央値）、大きい点はその中央値。"
             f"対照は 21 回")
    x0, x1 = 480, 1100
    sx = lambda v: x0 + (x1 - x0) * v / top
    v = 0
    while v <= top:
        o.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="170" y2="590" stroke="{GRID}"/>')
        o.append(text(sx(v), 620, str(v), 16, INK2, "middle"))
        v += 1
    o.append(text((x0 + x1) / 2, 652, "ns / 回", 18, INK2, "middle"))
    for k, (label, color, vals) in enumerate(rows):
        y = 220 + k * 100
        med = sorted(vals)[len(vals) // 2]
        o.append(text(60, y + 7, label, 20))
        for v in vals:
            o.append(f'<circle cx="{sx(v):.1f}" cy="{y}" r="5" fill="{color}" opacity="0.45"/>')
        o.append(f'<circle cx="{sx(med):.1f}" cy="{y}" r="11" fill="{color}" stroke="#ffffff" stroke-width="2">'
                 f'<title>{escape(label)}: {med:.3f} ns ({min(vals):.3f}-{max(vals):.3f})</title></circle>')
        o.append(text(sx(max(vals)) + 18, y + 7, f"{med:.2f}（{min(vals):.2f}–{max(vals):.2f}）", 18))
    o.append(text(60, 690, f"同じ回どうしの比 glibc / CORE-MATH: 中央値 {ratio['median']:.2f} 倍"
                           f"（{ratio['min']:.2f}〜{ratio['max']:.2f} 倍）", 20, INK, weight=700))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    return {"trace": trace(out_dir), "violations": violations(out_dir), "ulp": ulp(out_dir), "bench": bench(out_dir)}
