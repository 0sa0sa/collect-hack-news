"""Result charts for the post, from sandbox/out/static-git-dumb-http/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/static-git-dumb-http-chart-<name>.svg.
"""
import json
import math
import random
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
SMART, DUMB, CONTROL = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3, fixed order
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


def fmt_s(v: float) -> str:
    return f"{v:.3f} 秒" if v < 10 else f"{v:.1f} 秒"


def clone(out: Path) -> str:
    rows = [("before", "clone-packed-rtt0", "RTT 0・smart", SMART),
            ("after", "clone-packed-rtt0", "RTT 0・dumb（1 パック）", DUMB),
            ("after", "clone-loose-rtt0", "RTT 0・dumb（ばらばら）", DUMB),
            ("before", "clone-packed-rtt20", "RTT 20 ms・smart", SMART),
            ("after", "clone-packed-rtt20", "RTT 20 ms・dumb（1 パック）", DUMB),
            ("after", "clone-loose-rtt20", "RTT 20 ms・dumb（ばらばら）", DUMB)]
    lo, hi = 0.05, 100
    x0, x1 = 400, 1000
    sx = logx(x0, x1, lo, hi)
    o = head("1000 コミットのリポジトリを clone する時間（秒、対数目盛）",
             "点 = 1 回、縦線 = 中央値。右の数字 = 中央値 / リクエスト数 / 受け取ったバイト数")
    top, step = 150, 82
    bottom = top + step * len(rows) - 20
    for v in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100):
        x = sx(v)
        o.append(f'<line x1="{x:.1f}" y1="{top - 20}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>')
        o.append(text(x, bottom + 24, f"{v:g}", 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, bottom + 52, "秒", 17, INK2, "middle"))
    rng = random.Random(1)
    for i, (side, name, label, color) in enumerate(rows):
        d = load(out, side, name)
        y = top + step * i + 18
        o.append(text(x0 - 20, y + 6, label, 18, INK, "end"))
        for r in d["reps"]:
            o.append(f'<circle cx="{sx(r["wall_s"]):.1f}" cy="{y + rng.uniform(-14, 14):.1f}" r="5" fill="{color}" '
                     f'fill-opacity="0.75" stroke="{SURF}" stroke-width="2"/>')
        m = d["wall_s"]["median"]
        o.append(f'<line x1="{sx(m):.1f}" y1="{y - 24}" x2="{sx(m):.1f}" y2="{y + 24}" stroke="{INK}" stroke-width="3"/>')
        o.append(text(1020, y + 6, f"{fmt_s(m)} / {d['requests']['median']:.0f} 回 / {d['bytes_out']['median'] / 1e6:.2f} MB",
                      17, INK, weight=700))
        o.append(text(1020, y + 28, f"n = {d['wall_s']['n']}", 14, INK2))
    o.append(f'<circle cx="60" cy="{H - 34}" r="7" fill="{SMART}"/>' + text(74, H - 28, "smart HTTP（git http-backend）", 17))
    o.append(f'<circle cx="400" cy="{H - 34}" r="7" fill="{DUMB}"/>' + text(414, H - 28, "dumb HTTP（静的ファイル）", 17))
    o.append("</svg>")
    return "\n".join(o)


def fetch(out: Path) -> str:
    rows = [("before", "incr-push", "smart（push のみ）", SMART),
            ("after", "incr-push", "dumb・push のみ（古いまま）", CONTROL),
            ("after", "incr-update-server-info", "dumb・update-server-info", DUMB),
            ("after", "incr-repack-incr", "dumb・repack -d", DUMB),
            ("after", "incr-repack-all", "dumb・repack -a -d", DUMB)]
    lo, hi = 100, 10_000_000
    x0, x1 = 400, 940
    sx = logx(x0, x1, lo, hi)
    o = head("5 コミット push された後の fetch で受け取るバイト数（対数目盛）",
             "棒 = 中央値（各 10 回。dumb は毎回同じ値、smart の揺れは 15 バイト以内）。右 = リクエスト数 / fetch 時間の中央値（RTT 0 ms → 20 ms）")
    top, step, bh = 160, 92, 34
    bottom = top + step * len(rows) - 30
    for v, lab in ((100, "100 B"), (1000, "1 kB"), (10_000, "10 kB"), (100_000, "100 kB"), (1_000_000, "1 MB"), (10_000_000, "10 MB")):
        x = sx(v)
        o.append(f'<line x1="{x:.1f}" y1="{top - 20}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>')
        o.append(text(x, bottom + 24, lab, 16, INK2, "middle"))
    for i, (side, name, label, color) in enumerate(rows):
        d0 = load(out, side, f"{name}-rtt0")
        p20 = out / "results" / side / f"{name}-rtt20.json"
        d20 = json.loads(p20.read_text()) if p20.exists() else None
        y = top + step * i
        b = d0["bytes_out"]["median"]
        o.append(text(x0 - 20, y + bh / 2 + 6, label, 18, INK, "end"))
        o.append(f'<rect x="{x0}" y="{y}" width="{sx(b) - x0:.1f}" height="{bh}" rx="4" fill="{color}"/>')
        o.append(text(sx(b) + 10, y + bh / 2 + 6, f"{b / 1e3:,.1f} kB", 18, INK, weight=700))
        t = f"{d0['requests']['median']:.0f} 回 / {d0['wall_s']['median']:.3f} 秒"
        if d20:
            t += f" → {d20['wall_s']['median']:.3f} 秒"
        o.append(text(1140, y + bh / 2 + 6, t, 16, INK2, "middle"))
        if not d0["client_head_is_new"]:
            o.append(text(x0, y + bh + 22, "サーバーの info/refs が古いので、新しいコミットは届かない", 15, INK2))
    o.append(text(1140, top - 28, "リクエスト / 時間", 16, INK2, "middle"))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir) -> dict:
    out = Path(out_dir)
    return {"clone": clone(out), "fetch": fetch(out)}
