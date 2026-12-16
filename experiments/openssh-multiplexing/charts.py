"""Result charts for the post, from sandbox/out/openssh-multiplexing/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/openssh-multiplexing-chart-<name>.svg.
"""
import json
import math
import random
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER, CONTROL = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3, fixed order
OK_FILL, NO_FILL = "#d8ecff", "#f3f3f3"
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def logx(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(max(v, lo)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


def latency(out: Path) -> str:
    """200 samples per condition as a jittered strip (log scale), median tick and p95 label."""
    rows = [("before", "latency-rtt0", "RTT 0 ms・Before（毎回接続）", BEFORE),
            ("after", "latency-rtt0", "RTT 0 ms・After（使い回し）", AFTER),
            ("after", "control-before-rtt0", "RTT 0 ms・対照（Before をもう一度）", CONTROL),
            ("before", "latency-rtt20", "RTT 20 ms・Before（毎回接続）", BEFORE),
            ("after", "latency-rtt20", "RTT 20 ms・After（使い回し）", AFTER)]
    lo, hi = 0.5, 500
    x0, x1 = 420, 1180
    sx = logx(x0, x1, lo, hi)
    o = head("ssh で短いコマンド 1 回にかかる時間（ミリ秒、対数目盛）",
             "点 = 1 回（各 200 回、ウォームアップ 10 回を除く）。縦線 = 中央値。右の数字 = 中央値 / p95")
    top, step = 150, 100
    for v in (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500):
        x = sx(v)
        o.append(f'<line x1="{x:.1f}" y1="{top - 20}" x2="{x:.1f}" y2="{top + step * len(rows) - 40}" stroke="{GRID}"/>')
        o.append(text(x, top + step * len(rows) - 15, f"{v:g}", 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, top + step * len(rows) + 12, "ミリ秒", 17, INK2, "middle"))
    rng = random.Random(1)
    for i, (side, name, label, color) in enumerate(rows):
        d = load(out, side, name)
        y = top + step * i + 20
        o.append(text(x0 - 20, y + 6, label, 18, INK, "end"))
        for v in d["samples_ms"]:
            o.append(f'<circle cx="{sx(v):.1f}" cy="{y + rng.uniform(-22, 22):.1f}" r="2.6" fill="{color}" fill-opacity="0.45"/>')
        m = d["summary"]["median"]
        o.append(f'<line x1="{sx(m):.1f}" y1="{y - 32}" x2="{sx(m):.1f}" y2="{y + 32}" stroke="{INK}" stroke-width="3"/>')
        o.append(text(sx(m) + 8, y - 30, f"{m:.1f} / {d['summary']['p95']:.1f}", 17, INK, weight=700))
    o.append("</svg>")
    return "\n".join(o)


def scp(out: Path) -> str:
    """Seconds per batch of 100 scp calls, before vs after, one panel per RTT."""
    o = head("4 KB のファイル 100 個を 1 個ずつ scp したときの合計時間（秒）",
             "棒 = 中央値、点 = 1 回ごと（RTT 0 ms は各 10 回、RTT 20 ms は各 3 回）。軸はパネルごとに別")
    panels = [(0, 80, 600), (20, 680, 1200)]
    base, height = 600, 400
    for rtt, px0, px1 in panels:
        b, a = load(out, "before", f"scp-rtt{rtt}"), load(out, "after", f"scp-rtt{rtt}")
        top = max(b["summary_s"]["max"], a["summary_s"]["max"]) * 1.15
        nice = 10 ** math.floor(math.log10(top))
        top = math.ceil(top / nice) * nice
        sy = lambda v: base - height * v / top
        o.append(text((px0 + px1) / 2, 140, f"RTT {rtt} ms", 24, anchor="middle", weight=700))
        for k in range(6):
            v = top * k / 5
            o.append(f'<line x1="{px0 + 60}" y1="{sy(v):.1f}" x2="{px1}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
            o.append(text(px0 + 50, sy(v) + 5, f"{v:g}", 16, INK2, "end"))
        for j, (d, color, label) in enumerate(((b, BEFORE, "Before（毎回接続）"), (a, AFTER, "After（使い回し）"))):
            cx = px0 + 60 + (px1 - px0 - 60) * (0.3 + 0.4 * j)
            m = d["summary_s"]["median"]
            o.append(f'<rect x="{cx - 70:.1f}" y="{sy(m):.1f}" width="140" height="{base - sy(m):.1f}" fill="{color}" rx="3"/>')
            for t in d["reps_s"]:
                o.append(f'<circle cx="{cx + 90:.1f}" cy="{sy(t):.1f}" r="4" fill="{INK}" fill-opacity="0.6"/>')
            o.append(text(cx, sy(m) - 10, f"{m:.2f} 秒", 20, INK, "middle", 700))
            o.append(text(cx, base + 28, label, 18, INK, "middle"))
            o.append(text(cx, base + 52, f"1 個あたり {m * 1000 / d['files']:.1f} ms", 16, INK2, "middle"))
        o.append(text((px0 + px1) / 2, base + 90, f"Before ÷ After = {b['summary_s']['median'] / a['summary_s']['median']:.1f} 倍",
                      20, INK, "middle", 700))
    o.append("</svg>")
    return "\n".join(o)


def restrict(out: Path) -> str:
    """10 operations x 3 keys: done or refused (same answer in all 3 tries)."""
    keys = [("before", "restrict-plain", "制限なしの鍵"), ("after", "restrict-restricted", "restrict,command= の鍵"),
            ("after", "restrict-wrongfrom", "from= が合わない鍵")]
    data = [load(out, s, n) for s, n, _ in keys]
    o = head("鍵ごとに、10 種の操作が実際にできたか", "各操作 3 回、3 回とも同じ結果。「できた」は相手側で結果を確かめたもの")
    x0, colw, top, rowh = 440, 260, 175, 46
    for j, (_, _, label) in enumerate(keys):
        o.append(text(x0 + colw * j + colw / 2, top - 20, label, 19, anchor="middle", weight=700))
    for i, row in enumerate(data[0]["rows"]):
        y = top + rowh * i
        o.append(text(x0 - 20, y + rowh / 2 + 7, row["label"], 18, INK, "end"))
        for j, d in enumerate(data):
            ok = d["rows"][i]["allowed"]
            o.append(f'<rect x="{x0 + colw * j + 8}" y="{y + 4}" width="{colw - 16}" height="{rowh - 8}" rx="6" '
                     f'fill="{OK_FILL if ok else NO_FILL}" stroke="{BEFORE if ok else GRID}"/>')
            o.append(text(x0 + colw * j + colw / 2, y + rowh / 2 + 7, "○ できた" if ok else "× 拒否", 18,
                          BEFORE if ok else INK2, "middle", 700 if ok else 400))
    y = top + rowh * len(data[0]["rows"]) + 34
    o.append(text(x0 - 20, y, "拒否された数", 19, INK, "end", 700))
    for j, d in enumerate(data):
        o.append(text(x0 + colw * j + colw / 2, y, f"{d['denied']} / {d['ops']}", 22, INK, "middle", 700))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir: Path) -> dict[str, str]:
    out_dir = Path(out_dir)
    return {"latency": latency(out_dir), "scp": scp(out_dir), "restrict": restrict(out_dir)}
