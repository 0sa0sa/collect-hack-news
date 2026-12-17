"""Result charts for the post, from sandbox/out/postgres-live-query-kyber/results/."""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
P100, KYBER, P10, GREY = "#257de0", "#f47230", "#00b894", "#8a8a8a"
W, H = 1280, 720


def load(out, side, name):
    return json.loads((out / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 31, weight=700), text(50, 94, sub, 19, INK2)]


def latency(out):
    """Cumulative share of 5,000 updates seen within x ms (log x)."""
    arms = [("before", "stream-100", "100 ms 間隔のポーリング", P100), ("before", "stream-10", "10 ms 間隔のポーリング", P10),
            ("after", "stream", "Kyber のライブクエリ", KYBER)]
    o = head("UPDATE を送ってから、読み手に届くまでの時間", "各 5,000 回（1,000 回 × 5 セット）の累積分布。横軸は対数目盛")
    x0, x1, y0, y1, lo, hi = 110, 1200, 560, 140, 0.3, 300
    sx = lambda v: x0 + (x1 - x0) * (math.log10(min(max(v, lo), hi) / lo) / math.log10(hi / lo))
    sy = lambda p: y0 - (y0 - y1) * p
    for p in (0, .25, .5, .75, 1):
        o.append(f'<line x1="{x0}" y1="{sy(p)}" x2="{x1}" y2="{sy(p)}" stroke="{GRID}"/>')
        o.append(text(x0 - 12, sy(p) + 6, f"{p * 100:.0f}%", 17, INK2, "end"))
    for v in (0.3, 1, 3, 10, 30, 100, 300):
        o.append(f'<line x1="{sx(v):.1f}" y1="{y0}" x2="{sx(v):.1f}" y2="{y0 + 6}" stroke="{INK2}"/>')
        o.append(text(sx(v), y0 + 28, f"{v:g} ms", 17, INK2, "middle"))
    for j, (side, name, label, color) in enumerate(arms):
        d = load(out, side, name)
        xs = sorted(v for s in d["sets"] for v in s["send_ms"])
        pts = [(sx(xs[min(len(xs) - 1, int(q / 400 * len(xs)))]), sy(q / 400)) for q in range(401)]
        o.append('<path d="M' + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + f'" fill="none" stroke="{color}" stroke-width="4"/>')
        s, lx = d["pooled_send"], x0 + j * 375
        o.append(f'<rect x="{lx}" y="622" width="26" height="8" fill="{color}"/>')
        o.append(text(lx + 36, 633, label, 20, weight=700))
        o.append(text(lx + 36, 664, f"中央値 {s['median']:.2f} ms / p99 {s['p99']:.2f} ms", 19))
    return "\n".join(o + ["</svg>"])


def work(out):
    """Two panels: KB per matching update, and full runs of the list query during 1,000 unrelated updates."""
    s = load(out, "after", "summary")
    med = lambda v: sorted(v)[len(v) // 2]
    runs = [x["reruns"] + x["delta_checks"] for x in s["kyber"]["server_unrelated"]]
    panels = [("一覧の行が 1 行変わるたびに受け取る量（KB）", [
                  ("全件を取り直す", s["bytes"]["poll"]["median"], P100, ".2f"), ("Kyber の差分", s["bytes"]["kyber"]["median"], KYBER, ".3f")]),
              ("無関係な更新 1,000 回の間に、一覧のクエリを丸ごと実行した回数", [
                  ("100 ms 間隔", med(s["poll100"]["reads_unrelated"]), P100, ".0f"),
                  ("10 ms 間隔", med(s["poll10"]["reads_unrelated"]), P10, ".0f"), ("Kyber", med(runs), KYBER, ".0f")])]
    o = head("送る量と、無駄なクエリの実行", "棒 = 5 セットの中央値。一覧は 1,000 行、表全体は 10 万行")
    y = 160
    for title, rows in panels:
        o.append(text(50, y, title, 23, weight=700))
        top = max(r[1] for r in rows)
        for i, (label, v, color, f) in enumerate(rows):
            yy, w = y + 26 + i * 66, 760 * v / top
            o.append(text(270, yy + 32, label, 20, anchor="end"))
            o.append(f'<line x1="290" y1="{yy}" x2="290" y2="{yy + 48}" stroke="{INK2}"/>')
            if w:
                o.append(f'<rect x="290" y="{yy + 2}" width="{max(w, 2):.1f}" height="44" rx="3" fill="{color}"/>')
            o.append(text(290 + w + 14, yy + 33, format(v, f), 23, weight=700))
        y += 26 + 66 * len(rows) + 70
    return "\n".join(o + ["</svg>"])


def pgbench(out):
    labels = {"plain": "素の Postgres", "plain-again": "素の Postgres（対照）", "logical": "wal_level = logical だけ",
              "kyber-idle": "Kyber あり・購読なし", "kyber-live": "Kyber あり・購読 1 つ"}
    o = head("pgbench の書き込み性能（TPS、大きいほど速い）", "点 = 8 秒の 1 回（各 5 回）、縦線と数字 = 中央値。軸は 0 から、左右で別")
    for px, name, title in ((330, "pgbench", "既定（fsync = on）"), (840, "pgbench-nofsync", "fsync = off")):
        arms = load(out, "after", name)["arms"]
        raw = max(r["tps"] for v in arms.values() for r in v) * 1.08
        step = next(s * 10 ** k for k in range(6) for s in (1, 2, 5) if raw / (s * 10 ** k) <= 4)
        top, w = step * math.ceil(raw / step), 380
        sx = lambda v: px + w * v / top
        o.append(text(px + w / 2, 150, title, 23, anchor="middle", weight=700))
        for k in range(round(top / step) + 1):
            o.append(f'<line x1="{sx(k * step):.1f}" y1="170" x2="{sx(k * step):.1f}" y2="620" stroke="{GRID}"/>')
            o.append(text(sx(k * step), 645, f"{k * step:,}", 16, INK2, "middle"))
        for i, (arm, label) in enumerate(labels.items()):
            y, color = 225 + i * 88, KYBER if "kyber" in arm else P10 if arm == "logical" else P100 if arm == "plain" else GREY
            if px == 330:
                o.append(text(px - 18, y + 6, label, 19, anchor="end"))
            v = sorted(r["tps"] for r in arms[arm])
            for t in v:
                o.append(f'<circle cx="{sx(t):.1f}" cy="{y}" r="7" fill="{color}" fill-opacity="0.55"/>')
            m = v[len(v) // 2]
            o.append(f'<line x1="{sx(m):.1f}" y1="{y - 20}" x2="{sx(m):.1f}" y2="{y + 20}" stroke="{INK}" stroke-width="3"/>')
            o.append(text(sx(m), y - 27, f"{m:,.0f}", 19, anchor="middle", weight=700))
    return "\n".join(o + ["</svg>"])


def charts(run, out_dir):
    out = Path(out_dir)
    return {"latency": latency(out), "work": work(out), "pgbench": pgbench(out)}
