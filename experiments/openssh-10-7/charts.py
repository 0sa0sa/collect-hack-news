"""Result charts for the post, from sandbox/out/openssh-10-7/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/openssh-10-7-chart-<name>.svg.
"""
import json
import math
import random
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER, CONTROL = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3, fixed order
W, H = 1280, 720
TYPES = [("ed25519", "Ed25519"), ("ecdsa384", "ECDSA P-384"), ("mldsa44-ed25519", "ML-DSA-44 + Ed25519"),
         ("mldsa87-p384", "ML-DSA-87 + P-384")]


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(o, x, y, items) -> None:
    for i, (label, color) in enumerate(items):
        o.append(f'<rect x="{x + i * 260}" y="{y - 14}" width="18" height="18" rx="3" fill="{color}"/>')
        o.append(text(x + i * 260 + 28, y + 1, label, 18))


def per_sig(t: dict, n: int) -> list[float]:
    s = t["samples"]
    return [(b - a) / (n - 1) for a, b in zip(s["sign1_q_ms"], s["signN_q_ms"])]


def sign(out: Path) -> str:
    """Cost of one signature (batch slope), per type and version: bar = median, dots = each pair of calls."""
    kb, ka = load(out, "before", "keybench"), load(out, "after", "keybench")
    n = ka["batch_files"]
    vals = [v for d in (kb, ka) for t in d["types"].values() for v in per_sig(t, n)] + [0]
    top = max(1.0, math.ceil(max(vals) * 10 + 1) / 10)
    o = head("署名 1 回にかかる時間（ミリ秒、ssh-keygen -Y sign）",
             f"1 回の呼び出しで {n} 個に署名した時間と 1 個の時間の差 ÷ {n - 1}。棒 = 中央値、点 = 呼び出しの組ごと（各 {ka['batch_reps']} 組）")
    legend(o, 760, 140, [("10.6p2", BEFORE), ("10.7p1", AFTER)])
    x0, x1, y0, rowh = 330, 1180, 190, 115
    sx = lambda v: x0 + (x1 - x0) * v / top
    k = 0.0
    while k <= top + 1e-9:
        o.append(f'<line x1="{sx(k):.1f}" y1="{y0 - 10}" x2="{sx(k):.1f}" y2="{y0 + rowh * 4}" stroke="{GRID}"/>')
        o.append(text(sx(k), y0 + rowh * 4 + 26, f"{k:.1f}", 16, INK2, "middle"))
        k += 0.2
    o.append(text((x0 + x1) / 2, y0 + rowh * 4 + 54, "ミリ秒（1 署名あたり）", 17, INK2, "middle"))
    for i, (t, label) in enumerate(TYPES):
        y = y0 + rowh * i
        o.append(text(x0 - 20, y + 52, label, 20, INK, "end", 700))
        for j, (d, color) in enumerate(((kb, BEFORE), (ka, AFTER))):
            yy = y + 14 + j * 44
            if t not in d["types"]:
                o.append(text(x0 + 10, yy + 24, "10.6p2 にはない方式", 17, INK2))
                continue
            m = d["types"][t]["sign_per_op_ms"]
            o.append(f'<rect x="{x0}" y="{yy}" width="{max(1, sx(m) - x0):.1f}" height="34" fill="{color}" rx="3"/>')
            for v in per_sig(d["types"][t], n):
                o.append(f'<circle cx="{sx(max(v, 0)):.1f}" cy="{yy + 17}" r="4" fill="{INK}" fill-opacity="0.55"/>')
            o.append(text(sx(m) + 12, yy + 25, f"{m:.3f}", 18, INK, weight=700))
    o.append("</svg>")
    return "\n".join(o)


def sizes(out: Path) -> str:
    """Public key and signature size per type (bytes, log scale)."""
    ka = load(out, "after", "keybench")
    o = head("公開鍵と署名の大きさ（バイト、対数目盛）", "鍵の中身（公開鍵のバイナリ）と、署名そのもののバイト数。10.7p1 で作った鍵と署名")
    legend(o, 760, 140, [("公開鍵", BEFORE), ("署名", CONTROL)])
    x0, x1, y0, rowh = 330, 1150, 190, 115
    lo, hi = 10, 10000
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    for v in (10, 30, 100, 300, 1000, 3000, 10000):
        o.append(f'<line x1="{sx(v):.1f}" y1="{y0 - 10}" x2="{sx(v):.1f}" y2="{y0 + rowh * 4}" stroke="{GRID}"/>')
        o.append(text(sx(v), y0 + rowh * 4 + 26, f"{v:,}", 16, INK2, "middle"))
    for i, (t, label) in enumerate(TYPES):
        y = y0 + rowh * i
        d = ka["types"][t]
        o.append(text(x0 - 20, y + 52, label, 20, INK, "end", 700))
        for j, (k, color) in enumerate((("pub_blob_bytes", BEFORE), ("sig_bytes", CONTROL))):
            yy = y + 14 + j * 44
            o.append(f'<rect x="{x0}" y="{yy}" width="{sx(d[k]) - x0:.1f}" height="34" fill="{color}" rx="3"/>')
            o.append(text(sx(d[k]) + 12, yy + 25, f"{d[k]:,}", 18, INK, weight=700))
    o.append("</svg>")
    return "\n".join(o)


def strip(title: str, sub: str, rows: list[tuple[str, list[float], str]]) -> str:
    vals = [v for _, xs, _ in rows for v in xs]
    lo = math.floor(min(vals) / 5) * 5
    hi = min(math.ceil(max(vals) / 10) * 10, lo + 80)
    o = head(title, sub)
    x0, x1, top = 470, 1130, 150
    step = min(68, (H - top - 90) / len(rows))
    sx = lambda v: x0 + (x1 - x0) * (min(v, hi) - lo) / (hi - lo)
    v = lo
    while v <= hi:
        o.append(f'<line x1="{sx(v):.1f}" y1="{top - 10}" x2="{sx(v):.1f}" y2="{top + step * len(rows)}" stroke="{GRID}"/>')
        o.append(text(sx(v), top + step * len(rows) + 24, f"{v:g}", 16, INK2, "middle"))
        v += 10
    o.append(text((x0 + x1) / 2, top + step * len(rows) + 50, f"ミリ秒（{hi:g} 超えは右端に置いた）", 17, INK2, "middle"))
    rng = random.Random(1)
    for i, (label, xs, color) in enumerate(rows):
        y = top + step * i + step / 2
        o.append(text(x0 - 16, y + 6, label, 17, INK, "end"))
        for v in xs:
            o.append(f'<circle cx="{sx(v):.1f}" cy="{y + rng.uniform(-step * 0.3, step * 0.3):.1f}" r="2.8" '
                     f'fill="{color}" fill-opacity="0.45"/>')
        m = sorted(xs)[len(xs) // 2] if len(xs) % 2 else sum(sorted(xs)[len(xs) // 2 - 1:len(xs) // 2 + 1]) / 2
        o.append(f'<line x1="{sx(m):.1f}" y1="{y - step * 0.4:.1f}" x2="{sx(m):.1f}" y2="{y + step * 0.4:.1f}" '
                 f'stroke="{INK}" stroke-width="3"/>')
        o.append(text(x1 + 14, y + 6, f"{m:.1f}", 17, INK, weight=700))
    o.append("</svg>")
    return "\n".join(o)


def handshake(out: Path) -> str:
    hb, ha = load(out, "before", "handshake"), load(out, "after", "handshake")
    names = {"default": "既定のまま", "ed25519": "Ed25519 に固定", "ecdsa384": "ECDSA P-384 に固定",
             "mldsa44-ed25519": "ML-DSA-44+Ed25519 に固定", "mldsa87-p384": "ML-DSA-87+P-384 に固定", "nonpq-kex": "PQ 鍵交換を外す"}
    rows = []
    for c in ha["conditions"]:
        b = next((x for x in hb["conditions"] if x["name"] == c["name"]), None)
        if b:
            rows.append((f"10.6p2・{names[c['name']]}", b["samples_ms"], BEFORE))
        rows.append((f"10.7p1・{names[c['name']]}", c["samples_ms"], AFTER))
    return strip("ssh で接続して echo が返るまで（ミリ秒）",
                 f"点 = 1 回（各 {ha['n']} 回、ウォームアップ {ha['warmup']} 回を除く）。縦線と右の数字 = 中央値。同じ版どうし（クライアントとサーバー）",
                 rows)


def cross(out: Path) -> str:
    cr = load(out, "after", "cross")
    color = {"before": BEFORE, "after": AFTER}
    rows = [(p["name"].replace("->", " → ").replace("(3 host keys)", "（ホスト鍵 3 種）"), p["samples_ms"],
             CONTROL if p["name"] == "10.6p2->10.6p2" else color[p["client"]]) for p in cr["pairs"]]
    return strip("新旧を組み合わせたときの接続時間（クライアント → サーバー、ミリ秒）",
                 f"既定の設定、鍵はクライアントの版の既定の種類。各 {cr['n']} 回を交互に。青 = 10.6p2 から、橙 = 10.7p1 から、緑 = 対照（Before の段の再測定）", rows)


def charts(run, out_dir: Path) -> dict[str, str]:
    out_dir = Path(out_dir)
    return {"sign": sign(out_dir), "sizes": sizes(out_dir), "handshake": handshake(out_dir), "cross": cross(out_dir)}
