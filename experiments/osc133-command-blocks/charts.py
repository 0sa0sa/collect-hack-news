"""Charts for the post, from sandbox/out/osc133-command-blocks/results/. Called by `digest term`."""
import json
import random
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BEFORE, AFTER, CONTROL = "#257de0", "#f47230", "#00b894"
W, H = 1280, 720
KINDS = [("plain", "ふつうの出力", 50), ("fail", "失敗する", 20), ("empty", "出力が空", 20), ("nonl", "末尾に改行がない", 20),
         ("multi", "複数行のコマンド", 20), ("look_other", "別ホストのプロンプト似", 20), ("look_same", "自分と同じプロンプト", 20),
         ("quote", "「> 」で始まる行", 10), ("syntax", "構文エラー", 10), ("rawmarks", "目印そのものを含む", 10)]
COLS = [("regex", "正規表現（一般）", BEFORE), ("regex-tuned", "正規表現（調整済み）", BEFORE),
        ("marks", "目印（そのまま）", AFTER), ("marks-strict", "目印（規則 2 つ追加）", AFTER)]


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(50, 56, title, 31, weight=700), text(50, 90, sub, 18, INK2)]


def accuracy(s):
    o = head("ブロックを正しく切り出せた割合（%）", "コマンド文字列と出力が完全に一致した割合。200 件を 10 通りの順序で実行し、どの順序でも同じ値")
    x0, cw, top, rh = 400, 208, 160, 44
    for j, (_, label, color) in enumerate(COLS):
        o.append(text(x0 + cw * j + cw / 2, top - 16, label, 18, color, "middle", 700))
    for i, (k, label, n) in enumerate(KINDS):
        y = top + rh * i
        o.append(text(x0 - 18, y + 29, f"{label}（{n} 件）", 18, INK, "end"))
        for j, (c, _, color) in enumerate(COLS):
            v = s["kinds"][k][c]["boundary"]
            good = v == 100
            o.append(f'<rect x="{x0 + cw * j + 6}" y="{y + 4}" width="{cw - 12}" height="{rh - 8}" rx="5" '
                     f'fill="{color if good else "#ffffff"}" fill-opacity="{0.16 if good else 1}" stroke="{color if good else GRID}"/>')
            o.append(text(x0 + cw * j + cw / 2, y + 29, f"{v:g}", 19, INK if good else INK2, "middle", 700 if good else 400))
    y = top + rh * len(KINDS) + 40
    o.append(text(x0 - 18, y, "全体（この配合での値）", 19, INK, "end", 700))
    o.append(text(x0 - 18, y + 38, "終了コードが取れた割合", 19, INK, "end", 700))
    for j, (c, _, _) in enumerate(COLS):
        o.append(text(x0 + cw * j + cw / 2, y, f"{s['all'][c]['boundary']:g}", 25, INK, "middle", 700))
        o.append(text(x0 + cw * j + cw / 2, y + 38, f"{s['all'][c]['status']:g}", 22, INK, "middle", 700))
    return "\n".join(o + ["</svg>"])


def overhead(b):
    rows = [("plain", "目印なし", BEFORE), ("marks", "目印あり", AFTER), ("plain-again", "対照（目印なしをもう一度）", CONTROL)]
    top_us = max(max(b["conditions"][k]["samples_ms"]) for k, _, _ in rows) * 1000
    step = next(v for v in (5, 10, 20, 50, 100, 200, 500) if top_us / v <= 8)
    hi = step * (int(top_us / step) + 1)
    x0, x1, top, rh = 380, 1180, 190, 130
    sx = lambda v: x0 + (x1 - x0) * v / hi
    o = head("true 1 回あたりの時間（マイクロ秒）", f"点 = 1,000 回を 1 セッションで流した平均（各 {b['reps']} セッション）。縦線と数字 = 中央値")
    for k in range(int(hi / step) + 1):
        o.append(f'<line x1="{sx(k * step):.1f}" y1="140" x2="{sx(k * step):.1f}" y2="560" stroke="{GRID}"/>')
        o.append(text(sx(k * step), 588, f"{k * step}", 17, INK2, "middle"))
    o.append(text((x0 + x1) / 2, 622, "マイクロ秒 / コマンド", 18, INK2, "middle"))
    rng = random.Random(1)
    for i, (k, label, color) in enumerate(rows):
        c, y = b["conditions"][k], top + rh * i + 20
        o.append(text(x0 - 20, y + 6, label, 20, INK, "end"))
        for v in c["samples_ms"]:
            o.append(f'<circle cx="{sx(v * 1000):.1f}" cy="{y + rng.uniform(-20, 20):.1f}" r="4" fill="{color}" fill-opacity="0.5"/>')
        m = sx(c["median"] * 1000)
        o.append(f'<line x1="{m:.1f}" y1="{y - 32}" x2="{m:.1f}" y2="{y + 32}" stroke="{INK}" stroke-width="3"/>')
        o.append(text(m, y - 40, f"{c['median'] * 1000:.1f}", 20, INK, "middle", 700))
    return "\n".join(o + ["</svg>"])


def charts(run, out_dir):
    r = Path(out_dir) / "results" / "after"
    load = lambda n: json.loads((r / n).read_text())
    return {"accuracy": accuracy(load("summary.json")), "overhead": overhead(load("bench.json"))}
