"""Charts for the post, from sandbox/out/shellvetica-font-shell/results/after/. Called by `digest term`."""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
BEFORE, AFTER, CONTROL = "#257de0", "#f47230", "#00b894"
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(50, 56, title, 31, weight=700), text(50, 90, sub, 18, INK2)]


def limit(d):
    """Commands that ran before the font printed Out of memory, per kind of typing."""
    r = d["results"]
    rows = [("true（何もしない）", "true"), ("echo hello world", "echo hello world"), ("echo a | cat（パイプ 1 本）", "echo a | cat"),
            ("記事向け 10 コマンドの繰り返し", "mixed"), ("echo と 30 文字", "echo " + "x" * 30)]
    o = head("「Out of memory」が出るまでに動いたコマンド数",
             "同じコマンドを 1 行ずつ足していき、最初に壊れた行の 1 つ手前まで。HarfBuzz の演算上限を 256 倍にしても同じ値")
    x0, x1, top, rh = 420, 1000, 150, 92
    hi = 20
    sx = lambda v: x0 + (x1 - x0) * v / hi
    for k in range(0, hi + 1, 5):
        o.append(f'<line x1="{sx(k):.1f}" y1="{top - 10}" x2="{sx(k):.1f}" y2="{top + rh * len(rows)}" stroke="{GRID}"/>')
        o.append(text(sx(k), top + rh * len(rows) + 28, str(k), 17, INK2, "middle"))
    o.append(text((x0 + x1) / 2, top + rh * len(rows) + 62, "動いたコマンド数（行）", 18, INK2, "middle"))
    for i, (label, key) in enumerate(rows):
        fb = r[f"uharfbuzz/{key}"]["first_broken"]
        ok = fb - 1
        y = top + rh * i + 20
        o.append(text(x0 - 18, y + 30, label, 20, INK, "end"))
        o.append(f'<rect x="{x0}" y="{y + 6}" width="{sx(ok) - x0:.1f}" height="36" rx="4" fill="{AFTER}"/>')
        o.append(text(sx(ok) + 12, y + 32, f"{ok}（{fb} 行目で停止）", 20, INK, "start", 700))
    return "\n".join(o + ["</svg>"])


def line_chart(title, sub, series, ylabel, ymax, ystep, fmt):
    x0, x1, y0, y1 = 140, 950, 620, 150
    xs = [1, 5, 10, 20, 40]
    sx = lambda v: x0 + (x1 - x0) * v / 40
    sy = lambda v: y0 - (y0 - y1) * v / ymax
    o = head(title, sub)
    v = 0
    while v <= ymax + 1e-9:
        o.append(f'<line x1="{x0}" y1="{sy(v):.1f}" x2="{x1}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        o.append(text(x0 - 14, sy(v) + 6, fmt(v), 17, INK2, "end"))
        v += ystep
    for x in xs:
        o.append(text(sx(x), y0 + 30, str(x), 17, INK2, "middle"))
    o.append(text((x0 + x1) / 2, y0 + 64, "セッションのコマンド数（行）", 18, INK2, "middle"))
    o.append(text(x0 - 100, y1 - 24, ylabel, 18, INK2))
    for label, color, pts in series:
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y, _) in enumerate(pts))
        o.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        for x, y, bad in pts:
            o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="6" fill="{"#ffffff" if bad else color}" stroke="{color}" stroke-width="2.5"/>')
        lx, ly, _ = pts[-1]
        o.append(text(sx(lx) + 14, sy(ly) + 6, f"{label} {fmt(ly)}", 19, INK, "start", 700))
    o.append(f'<circle cx="{x0 + 10}" cy="{H - 22}" r="6" fill="#ffffff" stroke="{INK2}" stroke-width="2.5"/>')
    o.append(text(x0 + 24, H - 16, "白抜き = フォントが「Out of memory」を描いた（出力は壊れている）", 16, INK2))
    return "\n".join(o + ["</svg>"])


def timing(b):
    t = {(r["font"], r["workload"], r["commands"]): r for r in b["time"]}
    ser = []
    for wl, label, color in (("mixed", "10 コマンド", AFTER), ("true", "true のみ", BEFORE)):
        ser.append((label, color, [(n, t[("shellvetica", wl, n)]["ms"]["median"], bool(t[("shellvetica", wl, n)]["broken"]))
                                   for n in (1, 5, 10, 20, 40)]))
    fm = t[("freemono", "mixed", 40)]["ms"]["median"]
    ser.append(("対照 FreeMono", CONTROL, [(n, t[("freemono", "mixed", n)]["ms"]["median"], False) for n in (1, 5, 10, 20, 40)]))
    top = max(p[1] for s in ser for p in s[2])
    ymax = 10 * (int(top / 10) + 1)
    return line_chart("1 回の整形にかかる時間（ミリ秒、中央値）",
                      f"hb.shape() だけを計測、各点 {b['reps']} 回。同じ文字列を普通の等幅フォント FreeMono で整形すると 40 行でも {fm * 1000:.0f} マイクロ秒",
                      ser, "ミリ秒", ymax, 10, lambda v: f"{v:.2f}" if 0 < v < 1 else (f"{v:.1f}" if v < 10 else f"{v:.0f}"))


def memory(b):
    m = {(r["font"], r["commands"]): r["rise_mb"]["median"] for r in b["memory"]}
    bad = {r["commands"]: bool(r["broken"]) for r in b["time"] if r["font"] == "shellvetica" and r["workload"] == "mixed"}
    ser = [("Shellvetica", AFTER, [(n, m[("shellvetica", n)], bad[n]) for n in (1, 5, 10, 20, 40)]),
           ("対照 FreeMono", CONTROL, [(n, m[("freemono", n)], False) for n in (1, 5, 10, 20, 40)])]
    top = max(p[1] for s in ser for p in s[2])
    step = next(v for v in (0.5, 1, 2, 5, 10, 20, 50) if top / v <= 6)
    ymax = step * (int(top / step) + 1)
    base_s, base_f = m[("shellvetica", 0)], m[("freemono", 0)]
    return line_chart("フォントを読んで 1 回整形したときのメモリの増え方（MB、中央値）",
                      f"新しい Python で計測、各点 {b['mem_reps']} 回。整形なし（読むだけ）は Shellvetica {base_s:.2f} MB、FreeMono {base_f:.2f} MB",
                      ser, "MB", ymax, step, lambda v: f"{v:.1f}")


def charts(run, out_dir):
    r = Path(out_dir) / "results" / "after"
    load = lambda n: json.loads((r / n).read_text())
    b = load("bench.json")
    return {"limit": limit(load("limit.json")), "time": timing(b), "memory": memory(b)}
