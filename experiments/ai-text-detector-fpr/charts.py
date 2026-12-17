"""Result charts for the post, from results/summary.json. Called by `digest term`: charts(run, out_dir) -> {name: svg}."""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BLUE, ORANGE = "#257de0", "#f47230"     # Before/BoW = blue circle, After/BERT = orange diamond
SRC = {"reddit_eli5": "Reddit の質問回答", "wiki_csai": "Wikipedia の用語説明"}
PTS = ["0.5", "0.1% 設定（既定）", "0.01% 設定"]


def text(x, y, s, size=18, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w, h, title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]


def mark(kind, x, y, r=8):
    if kind == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{BLUE}" stroke="#ffffff" stroke-width="2"/>'
    if kind == "ring":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r - 1}" fill="#ffffff" stroke="{BLUE}" stroke-width="3"/>'
    q = r + 2
    return f'<path d="M{x:.1f},{y - q:.1f} L{x + q:.1f},{y:.1f} L{x:.1f},{y + q:.1f} L{x - q:.1f},{y:.1f} Z" fill="{ORANGE}" stroke="#ffffff" stroke-width="2"/>'


def axis(o, sx, ticks, y0, y1, fmt):
    for v in ticks:
        o.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="{y0}" y2="{y1}" stroke="{GRID}"/>')
        o.append(text(sx(v), y1 + 24, fmt(v), 15, INK2, "middle"))


def whisk(o, sx, ci, y, color):
    o.append(f'<line x1="{sx(ci[0]):.1f}" x2="{sx(ci[1]):.1f}" y1="{y}" y2="{y}" stroke="{color}" stroke-width="3" stroke-opacity="0.45"/>')


def spacing(d):
    W, H = 1280, 470
    o = head(W, H, "空白の崩れを直すと、人間の文の誤判定が増えた（軽量版、しきい値 0.5）",
             "点は誤判定率、横線は 95% 信頼区間。学習データとの重なりが見つからなかった人間の文だけ")
    o += [mark("ring", 68, 130), text(84, 136, "HC3 のまま", 17), mark("circle", 210, 130), text(226, 136, "空白を直したあと", 17)]
    sx = lambda v: 400 + 700 * v / 1.5
    rows = [("全体", d["human_raw"], d["human"])] + [(SRC[s], d["human_raw_by_source"][s], d["human_by_source"][s]) for s in SRC]
    axis(o, sx, [0, .25, .5, .75, 1, 1.25, 1.5], 170, 400, lambda v: f"{v:g}%")
    for i, (name, a, b) in enumerate(rows):
        y = 208 + i * 74
        o += [text(376, y - 2, name, 19, INK, "end", 700 if i == 0 else 400), text(376, y + 20, f"{b['n']:,} 件", 14, INK2, "end")]
        for c, k, yy in ((a, "ring", y - 12), (b, "circle", y + 14)):
            whisk(o, sx, c["ci"][0], yy, BLUE)
            o.append(mark(k, sx(c["pct"][0]), yy))
            o.append(text(sx(c["ci"][0][1]) + 14, yy + 5, f"{c['pct'][0]:.2f}%（{c['flagged'][0]} 件）", 15))
    return "\n".join(o + ["</svg>"])


def matched(s):
    W, H = 1280, 600
    o = head(W, H, "同じ 2,000 件：誤判定は少ないが、初期の ChatGPT の文は見逃す",
             "人間 1,500 件、AI（初期の ChatGPT）500 件。点は割合、横線は 95% 信頼区間")
    o += [mark("circle", 68, 130), text(84, 136, "軽量版", 17), mark("diamond", 170, 130), text(188, 136, "BERT 版", 17)]
    for k, (key, title, top, ticks) in enumerate((("matched_human", "人間の文を AI と誤った割合", 2, [0, .5, 1, 1.5, 2]),
                                                  ("matched_ai", "AI の文を見つけた割合", 100, [0, 25, 50, 75, 100]))):
        x0 = 210 + k * 545
        sx = lambda v, x0=x0, top=top: x0 + 400 * v / top
        o.append(text(x0, 190, title, 20, weight=700))
        axis(o, sx, ticks, 210, 520, lambda v: f"{v:g}%")
        for j, name in enumerate(PTS):
            y = 262 + j * 100
            if k == 0:
                o.append(text(x0 - 22, y + 6, name, 18, INK, "end"))
            for m, kind, col, yy in (("bow", "circle", BLUE, y - 16), ("neural", "diamond", ORANGE, y + 16)):
                c = s[m][key]
                whisk(o, sx, c["ci"][j], yy, col)
                o.append(mark(kind, sx(c["pct"][j]), yy))
                o.append(text(sx(c["ci"][j][1]) + 14, yy + 5, f"{c['pct'][j]:.2f}%" if k == 0 else f"{c['pct'][j]:.1f}%", 15))
    return "\n".join(o + ["</svg>"])


def generations(s):
    """Same threshold, two kinds of AI text: the authors' held-out 2026 models, and early ChatGPT (HC3, January 2023)."""
    W, H = 1280, 520
    o = head(W, H, "検出率は、どの AI が書いた文かで大きく変わる（しきい値 0.5）",
             "上は作者が用意した AI 文（学習に使っていない 4 モデル）977 件、下は HC3 の 初期の ChatGPT 500 件")
    b = s["control-bow"]["heldout"]
    rows = [("作者の AI 文", "軽量版（今回の再現）", 100 * b["flagged"][0] / b["n"], BLUE), ("", "BERT 版（作者の公表値）", 98.567, ORANGE),
            ("初期の ChatGPT", "軽量版（今回）", s["bow"]["matched_ai"]["pct"][0], BLUE), ("", "BERT 版（今回）", s["neural"]["matched_ai"]["pct"][0], ORANGE)]
    sx = lambda v: 520 + 600 * v / 100
    axis(o, sx, [0, 25, 50, 75, 100], 130, 450, lambda v: f"{v}%")
    for i, (group, name, v, col) in enumerate(rows):
        y = 150 + i * 64 + (30 if i > 1 else 0)
        if group:
            o.append(text(60, y + 26, group, 20, weight=700))
        o.append(text(500, y + 26, name, 17, INK, "end"))
        o.append(f'<rect x="{sx(0)}" y="{y}" width="{max(2, sx(v) - sx(0)):.1f}" height="40" rx="3" fill="{col}"/>')
        o.append(text(sx(v) + 12, y + 27, f"{v:.1f}%", 18, weight=700))
    return "\n".join(o + ["</svg>"])


def charts(run, out: Path) -> dict:
    s = json.loads((Path(out) / "results/summary.json").read_text())
    return {"spacing": spacing(s["bow"]), "matched": matched(s), "generations": generations(s)}
