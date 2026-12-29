"""Result charts for the post, from each side's results/*.json (sandbox/out/<slug>/lab/results/).

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/weak-rsa-fermat-gcd-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BEFORE, AFTER = "#f47230", "#257de0"
W, H = 1280, 720
GROUPS = [("close", "素数が近い（240 鍵）"), ("shared", "素数を共有（100 鍵）"), ("normal", "正常・対照（1,000 鍵）")]


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "lab" / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def legend(x, y, items) -> list[str]:
    o = []
    for label, col in items:
        o.append(f'<rect x="{x}" y="{y - 16}" width="20" height="20" rx="3" fill="{col}"/>')
        o.append(text(x + 30, y, label, 20))
        x += 30 + 21 * len(label) + 40
    return o


def fmt_s(s: float) -> str:
    if s >= 1:
        return f"{s:.2f} 秒"
    if s >= 1e-3:
        return f"{s * 1e3:.1f} ms"
    return f"{s * 1e6:.1f} µs"


def detect(out: Path) -> str:
    """Detection rate per group: badkeys alone vs. badkeys told the primes batch GCD found."""
    b = load(out, "after", "batch")
    rows = {"before": b["badkeys_before"]["groups"], "after": b["badkeys_with_found_primes"]["groups"]}
    o = head("badkeys 0.0.24 が「弱い鍵」と判定した割合",
             "Before: 1 鍵ずつ検査（同梱の既知素数表のまま）。After: batch GCD で見つけた素数を表に足して、もう一度検査")
    o += legend(60, 145, [("Before: badkeys だけ", BEFORE), ("After: batch GCD の結果を足す", AFTER)])
    x0, x1 = 400, 1040
    y = 210
    for g, label in GROUPS:
        o.append(text(x0 - 20, y + 52, label, 22, INK, "end", 700))
        for side, col in (("before", BEFORE), ("after", AFTER)):
            r = rows[side][g]
            pct = 100 * r["detected"] / r["total"]
            w = (x1 - x0) * pct / 100
            o.append(f'<rect x="{x0}" y="{y}" width="{max(w, 2):.1f}" height="40" rx="4" fill="{col}"/>')
            o.append(text(x0 + max(w, 2) + 12, y + 28, f"{pct:.0f}%（{r['detected']}/{r['total']}）", 20))
            y += 46
        y += 46
    o.append(f'<line x1="{x0}" x2="{x0}" y1="200" y2="{y - 40}" stroke="{INK2}"/>')
    byk = load(out, "before", "badkeys")["close_by_k"]
    hit = [c["k"] for c in byk if c["detected"] == c["total"]]
    miss = [c["k"] for c in byk if c["detected"] == 0]
    if hit and miss and len(hit) + len(miss) == len(byk) and max(hit) < min(miss):
        note = (f"素数が近い群で検出されたのは、差が 2^{max(hit)} 以下の {len(hit)} 段階（全鍵）。"
                f"2^{min(miss)} 以上の {len(miss)} 段階は 1 鍵も検出されない")
    else:
        note = "段階ごとの検出数は次の図の下段を参照"
    o.append(text(60, 690, note, 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def fermat_rounds(out: Path) -> str:
    """Rounds Fermat needed vs. log2 of the prime gap; badkeys' 100-round limit; detected per level."""
    f = load(out, "before", "fermat")
    bk = {c["k"]: c for c in load(out, "before", "badkeys")["close_by_k"]}
    levels = f["levels"]
    o = head("フェルマー法が分解までに回した回数（素数の差 q − p ≈ 2^k）",
             "各段階 5 鍵（点）。縦軸は対数。差が 1 ビット増えると回数は約 4 倍。badkeys は 100 回で打ち切る")
    x0, x1, y0, y1 = 150, 1220, 600, 150
    top = math.ceil(math.log10(max(k["rounds"] for lv in levels for k in lv["keys"])))
    sy = lambda v: y0 - (y0 - y1) * math.log10(max(v, 1)) / top
    for e in range(0, top + 1):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(10 ** e):.1f}" y2="{sy(10 ** e):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(10 ** e) + 7, f"{10 ** e:,}", 16, INK2, "end"))
    ly = sy(f["badkeys_round_limit"])
    o.append(f'<line x1="{x0}" x2="{x1}" y1="{ly:.1f}" y2="{ly:.1f}" stroke="{BEFORE}" stroke-width="2" stroke-dasharray="8 6"/>')
    o.append(text(x0 + 10, ly - 10, "badkeys の打ち切り（100 回）", 18, INK))
    gw = (x1 - x0) / len(levels)
    for i, lv in enumerate(levels):
        cx = x0 + gw * (i + 0.5)
        for j, k in enumerate(lv["keys"]):
            o.append(f'<circle cx="{cx + (j - 2) * 6:.1f}" cy="{sy(k["rounds"]):.1f}" r="5" fill="{AFTER}" stroke="#fff" stroke-width="2"/>')
        o.append(text(cx, y0 + 30, f"2^{lv['k']}", 17, INK2, "middle"))
        d = bk[lv["k"]]
        o.append(text(cx, y0 + 58, f"{d['detected']}/{d['total']}", 17, INK if d["detected"] else INK2, "middle", 700 if d["detected"] else 400))
        if lv["k"] in (518, 522, 526):
            o.append(text(cx, sy(lv["rounds_median"]) - 16, f"{int(lv['rounds_median']):,}", 16, INK, "middle"))
    o.append(text(60, y0 + 58, "badkeys 検出", 17, INK2))
    c = f["control"]
    o.append(text(60, 690, f"対照の正常な鍵 {len(c)} 個（素数の差 ≈ 2^{min(x['gap_log2'] for x in c):.0f}〜2^{max(x['gap_log2'] for x in c):.0f}）は "
                  f"{c[0]['rounds_tried']:,} 回で見つからず。式の見積もりでは 2^{min(x['predicted_log2'] for x in c):.0f} 回以上", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def fermat_time(out: Path) -> str:
    """Median wall time of one full Fermat factoring per level (median over 5 keys, each the median of its runs)."""
    f = load(out, "before", "fermat")
    levels = [lv for lv in f["levels"]]
    o = head("フェルマー法 1 回の時間（Python + gmpy2、2 CPU のコンテナ）",
             "各段階 5 鍵 × 10 回（2^526 だけ 3 回）。点は鍵ごとの中央値。縦軸は対数")
    x0, x1, y0, y1 = 150, 1220, 610, 150
    vals = [k["seconds"]["median"] for lv in levels for k in lv["keys"]]
    lo, hi = math.floor(math.log10(min(vals))), math.ceil(math.log10(max(vals)))
    sy = lambda v: y0 - (y0 - y1) * (math.log10(v) - lo) / (hi - lo)
    for e in range(lo, hi + 1):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(10 ** e):.1f}" y2="{sy(10 ** e):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(10 ** e) + 7, fmt_s(10 ** e), 16, INK2, "end"))
    gw = (x1 - x0) / len(levels)
    for i, lv in enumerate(levels):
        cx = x0 + gw * (i + 0.5)
        for j, k in enumerate(lv["keys"]):
            o.append(f'<circle cx="{cx + (j - 2) * 6:.1f}" cy="{sy(k["seconds"]["median"]):.1f}" r="5" fill="{AFTER}" stroke="#fff" stroke-width="2"/>')
        o.append(text(cx, y0 + 30, f"2^{lv['k']}", 17, INK2, "middle"))
        if lv["k"] in (516, 520, 524, 526):
            o.append(text(cx, sy(lv["seconds_median"]) - 16, fmt_s(lv["seconds_median"]), 16, INK, "middle"))
    o.append(text(60, 690, "差が 2 ビット増えるごとに、回数と同じく時間も約 16 倍になる", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def scale(out: Path) -> str:
    """Batch GCD vs. pairwise GCD wall time vs. number of keys (log-log)."""
    rows = load(out, "after", "scale")["rows"]
    o = head("共有素数を探す時間: batch GCD と総当たり GCD（鍵の数を変えて）",
             "各点は中央値、縦線は最小〜最大。両軸とも対数。どの大きさにも素数を共有する鍵の組を約 1% 混ぜた（100 鍵は 1 組で 2%）")
    o += legend(60, 145, [("batch GCD（積の木と剰余の木）", AFTER), ("総当たり（全ペアの gcd）", BEFORE)])
    x0, x1, y0, y1 = 170, 1080, 610, 190
    xs = sorted({r["keys"] for r in rows})
    lx0, lx1 = math.log10(xs[0]) - 0.1, math.log10(xs[-1]) + 0.1
    ys = [r["seconds"][m] for r in rows for m in ("min", "max")]
    lo, hi = math.floor(math.log10(min(ys))), math.ceil(math.log10(max(ys)))
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - lx0) / (lx1 - lx0)
    sy = lambda v: y0 - (y0 - y1) * (math.log10(v) - lo) / (hi - lo)
    for e in range(lo, hi + 1):
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{sy(10 ** e):.1f}" y2="{sy(10 ** e):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(10 ** e) + 7, fmt_s(10 ** e), 16, INK2, "end"))
    for v in xs:
        o.append(text(sx(v), y0 + 30, f"{v:,} 鍵", 17, INK2, "middle"))
    for method, col in (("batch", AFTER), ("pairwise", BEFORE)):
        pts = sorted((r for r in rows if r["method"] == method), key=lambda r: r["keys"])
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(r['keys']):.1f},{sy(r['seconds']['median']):.1f}" for i, r in enumerate(pts))
        o.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2"/>')
        for r in pts:
            cx = sx(r["keys"])
            o.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{sy(r["seconds"]["min"]):.1f}" y2="{sy(r["seconds"]["max"]):.1f}" stroke="{col}" stroke-width="2"/>')
            o.append(f'<circle cx="{cx:.1f}" cy="{sy(r["seconds"]["median"]):.1f}" r="6" fill="{col}" stroke="#fff" stroke-width="2"/>')
            o.append(text(cx + 12, sy(r["seconds"]["median"]) + (22 if method == "batch" else -12),
                          f"{fmt_s(r['seconds']['median'])}（{r['seconds']['runs']} 回）", 16, INK))
    o.append(text(60, 690, "総当たりは 3,000 鍵（約 450 万ペア）までしか測っていない。10,000 鍵の総当たりは未計測", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"detect": detect(out), "fermat-rounds": fermat_rounds(out), "fermat-time": fermat_time(out), "scale": scale(out)}
