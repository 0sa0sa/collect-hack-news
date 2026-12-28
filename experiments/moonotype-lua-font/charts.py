"""Charts for the post, from sandbox/out/moonotype-lua-font/results/after/. Called by `digest term`.
Colours: the default categorical palette, slots 1-3 in order (blue, orange, aqua), validated on white."""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
HB, CR, OPS = "#257de0", "#f47230", "#00b894"
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(50, 56, title, 31, weight=700), text(50, 90, sub, 18, INK2)]


def fmt(v):
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 10:
        return f"{v:.0f}"
    if v >= 1:
        return f"{v:.1f}"
    return f"{v:.2f}"


def loglog_panel(o, box, title, series, xticks, yticks, xlabel, ylabel):
    """series: [(label, colour, [(x, y), ...])]; log axes. Labels at line ends, nudged apart."""
    x0, y0, x1, y1 = box
    lx0, lx1 = math.log10(xticks[0]), math.log10(xticks[-1])
    ly0, ly1 = math.log10(yticks[0]), math.log10(yticks[-1])
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - lx0) / (lx1 - lx0)  # noqa: E731
    sy = lambda v: y0 - (y0 - y1) * (math.log10(v) - ly0) / (ly1 - ly0)  # noqa: E731
    o.append(text(x0, y1 - 30, title, 22, INK, weight=700))
    for v in yticks:
        o.append(f'<line x1="{x0}" y1="{sy(v):.1f}" x2="{x1}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 10, sy(v) + 6, fmt(v), 16, INK2, "end"))
    for v in xticks:
        o.append(text(sx(v), y0 + 26, fmt(v), 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 56, xlabel, 17, INK2, "middle"))
    o.append(text(x0 - 10, y1 - 8, ylabel, 16, INK2, "end"))
    ends = []
    for label, colour, pts in series:
        pts = [(x, y) for x, y in pts if y is not None]
        d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(pts))
        o.append(f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="2.5"/>')
        for x, y in pts:
            o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="5" fill="{colour}" stroke="#ffffff" stroke-width="2"/>')
        ends.append([sy(pts[-1][1]), sx(pts[-1][0]), label, colour, pts[-1][1]])
    ends.sort()
    for i in range(1, len(ends)):  # keep end labels 24px apart
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 24)
    for y, x, label, colour, v in ends:
        o.append(f'<rect x="{x + 10:.1f}" y="{y - 7:.1f}" width="12" height="12" rx="3" fill="{colour}"/>')
        o.append(text(x + 28, y + 5, f"{label} {fmt(v)}", 16, INK, weight=700))


def fuel(f, b):
    rows = {r["id"]: r for r in f["rows"]}
    cr = {r["id"]: r for r in b["rows"]}
    o = head("答えが出る最短の行の長さ（プログラム + 行末の空白）",
             "1 から N まで足すループ。HarfBuzz 15.0.0 と Chromium 145 で二分探索。演算の上限を 256 倍にした HarfBuzz は空白なしで足りる")
    for k, (tier, title, ns) in enumerate((("fast", "速い段（fast tier、名前 1 つ）", [10, 100, 300, 1000, 3000, 5000, 10000]),
                                           ("machine", "機械（machine、名前 8 つ）", [10, 30, 100, 300, 1000, 3000]))):
        ids = [f"{tier}-{n}" for n in ns]
        ser = [("HarfBuzz 15", HB, [(n, rows[i]["need"]["wheel"]) for n, i in zip(ns, ids)]),
               ("Chromium 145", CR, [(n, cr[i]["need"]) for n, i in zip(ns, ids)]),
               ("演算上限 256 倍", OPS, [(n, rows[i]["need"]["ops"]) for n, i in zip(ns, ids)])]
        x0 = 140 + k * 590
        loglog_panel(o, (x0, 620, x0 + 330, 170), title, ser, [10, 100, 1000, 10000], [10, 100, 1000, 10000],
                     "ループの回数 N", "文字")
    o.append(text(50, H - 16, "縦軸・横軸とも対数。速い段の N = 10、100、300 と機械の N ≤ 100 は空白なし（プログラムの長さそのまま）で答えが出る", 15, INK2))
    return "\n".join(o + ["</svg>"])


def timing(f, b):
    rows = {r["id"]: r for r in f["rows"]}
    cr = {r["id"]: r for r in b["rows"]}
    ctl = max(r["control_ms"]["max"] for r in f["rows"])
    cctl = max(r["control_ms"]["max"] for r in b["rows"])
    o = head("1 行を処理する時間（ミリ秒、中央値）",
             f"HarfBuzz 15 は hb_shape() だけを {f['reps']} 回、Chromium 145 は 1 行のレイアウトを {b['reps']} 回。各点は答えが出る最短の行")
    for k, (tier, title, ns) in enumerate((("fast", "速い段（fast tier）", [10, 100, 300, 1000, 3000, 5000, 10000]),
                                           ("machine", "機械（machine）", [10, 30, 100, 300, 1000, 3000]))):
        ids = [f"{tier}-{n}" for n in ns]
        ser = [("HarfBuzz 15", HB, [(n, rows[i]["ms"]["median"]) for n, i in zip(ns, ids)]),
               ("Chromium 145", CR, [(n, cr[i]["ms"]["median"]) for n, i in zip(ns, ids)])]
        x0 = 140 + k * 590
        loglog_panel(o, (x0, 620, x0 + 330, 170), title, ser, [10, 100, 1000, 10000], [0.01, 0.1, 1, 10, 100, 1000],
                     "ループの回数 N", "ms")
    o.append(text(50, H - 16, f"縦軸・横軸とも対数。対照: 同じ行を等幅フォント Liberation Mono で整形すると HarfBuzz で最大 {ctl:.3f} ms、"
                  f"Chromium で最大 {cctl:.1f} ms（Chromium の時計は 0.1 ms 刻み）", 15, INK2))
    return "\n".join(o + ["</svg>"])


def depth(lim):
    bd = lim["bounds"]
    rows = [("速い段 return 1+d(n-1)", "depth: fast 1+d(n-1)", "約 100"),
            ("速い段 return d(n-1)+1", "depth: fast d(n-1)+1", "約 100"),
            ("機械 return d(n-1)+1", "depth: machine d(n-1)+1", "16 以下"),
            ("速い段 末尾呼び出し f(n-1)", "tail: fast f(n-1)", "上限なし"),
            ("速い段 末尾呼び出し f(n-1, a+1)", "tail: fast f(n-1, a+1)", "上限なし"),
            ("機械 末尾呼び出し f(n-1)", "tail: machine f(n-1)", "上限なし")]
    o = head("再帰はどこまで深く呼べたか（HarfBuzz 15.0.0、行 40,000 文字）",
             "正しい答えが出た最大の深さ k を二分探索。右は k + 1 で出たエラーと、README の記述")
    x0, x1, top, rh = 470, 860, 130, 80
    ticks = [10, 100, 1000, 10000]
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - 1) / 3  # noqa: E731
    for v in ticks:
        o.append(f'<line x1="{sx(v):.1f}" y1="{top - 8}" x2="{sx(v):.1f}" y2="{top + rh * len(rows)}" stroke="{GRID}"/>')
        o.append(text(sx(v), top + rh * len(rows) + 26, fmt(v), 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, top + rh * len(rows) + 50, "正しく返った最大の深さ（対数）", 17, INK2, "middle"))
    o.append(text(x1 + 110, top - 16, "次の深さで / README", 16, INK2))
    for i, (label, key, claim) in enumerate(rows):
        r = bd[key]
        y = top + rh * i + 14
        v = r["last_ok"]
        o.append(text(x0 - 16, y + 30, label, 19, INK, "end"))
        o.append(f'<rect x="{x0}" y="{y + 8}" width="{sx(v) - x0:.1f}" height="32" rx="4" fill="{HB}"/>')
        o.append(text(sx(v) + 10, y + 31, f"{v:,}", 19, INK, weight=700))
        o.append(text(x1 + 110, y + 22, r["next_prints"].replace("error: ", ""), 16, INK))
        o.append(text(x1 + 110, y + 44, f"README: {claim}", 16, INK2))
    o.append(text(50, H - 12, "末尾呼び出しの上限は「20,224 ステップ」の打ち切りと同じ所にある（速い段で 4,678 回）", 15, INK2))
    return "\n".join(o + ["</svg>"])


def charts(run, out_dir):
    r = Path(out_dir) / "after" / "results" / "after"
    if not r.exists():
        r = Path(out_dir) / "results" / "after"
    load = lambda n: json.loads((r / n).read_text())  # noqa: E731
    f, b, lim = load("fuel.json"), load("browser.json"), load("limits.json")
    return {"fuel": fuel(f, b), "time": timing(f, b), "depth": depth(lim)}
