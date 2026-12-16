"""Result charts for the post, from sandbox/out/s-buffer-software-3d/render/results/{before,after}/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/s-buffer-software-3d-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # categorical slots 1-4, fixed order (validated, light)
W, H = 1280, 720


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title, sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 70, title, 34, weight=700), text(60, 108, sub, 22, INK2)]


def legend(out, items, y=145):
    x = 60
    for label, color in items:
        out.append(f'<circle cx="{x + 8}" cy="{y - 7}" r="8" fill="{color}"/>')
        out.append(text(x + 24, y, label, 20))
        x += 40 + 22 * len(label)


def load(out_dir: Path):
    r = out_dir / "render/results"
    return {"before": json.loads((r / "before/timing.json").read_text()),
            "after": json.loads((r / "after/timing.json").read_text()),
            "sweep": json.loads((r / "after/sweep.json").read_text()),
            "profile": json.loads((r / "after/profile.json").read_text())}


def by_rooms(d, sizes, key):
    """[(rooms, median, min, max)] for a timing file (key None) or a sweep overdraw method."""
    rows = []
    for n in sizes:
        if key is None:
            s = d["sizes"][n]
            rows.append((s["rooms"], s["median_ms"], s["min_ms"], s["max_ms"]))
        else:
            s = d["sizes"][n]
            o = s["overdraw"][key]
            rows.append((s["rooms"], o["median"], o["min"], o["max"]))
    return rows


def line_chart(title, sub, series, ymax, yticks, yfmt, xlabel_fmt, label_all=None):
    out = head(title, sub)
    legend(out, [(name, SERIES[slot]) for name, slot, _ in series])
    x0, x1, y0, y1 = 170, 1010, 630, 180
    rooms = [r[0] for r in series[0][2]]
    sx = lambda i: x0 + 70 + (x1 - x0 - 140) * i / (len(rooms) - 1)
    sy = lambda v: y0 + (y1 - y0) * v / ymax
    for t in yticks:
        out.append(f'<line x1="{x0}" y1="{sy(t):.1f}" x2="{x1}" y2="{sy(t):.1f}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x0 - 14, sy(t) + 7, yfmt(t), 20, INK2, "end"))
    for i, r in enumerate(rooms):
        out.append(text(sx(i), y0 + 34, xlabel_fmt(r), 20, INK2, "middle"))
    for name, slot, rows in series:
        c = SERIES[slot]
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(m):.1f}" for i, (_, m, _, _) in enumerate(rows))
        out.append(f'<path d="{path}" fill="none" stroke="{c}" stroke-width="2"/>')
        for i, (r, m, lo, hi) in enumerate(rows):
            if hi - lo > 0:
                out.append(f'<line x1="{sx(i):.1f}" y1="{sy(lo):.1f}" x2="{sx(i):.1f}" y2="{sy(hi):.1f}" stroke="{c}" '
                           f'stroke-width="2" stroke-linecap="round" opacity="0.6"/>')
            out.append(f'<circle cx="{sx(i):.1f}" cy="{sy(m):.1f}" r="8" fill="{c}" stroke="#ffffff" stroke-width="2">'
                       f'<title>{escape(name)} 部屋 {r}: 中央値 {yfmt(m)}（最小 {yfmt(lo)}、最大 {yfmt(hi)}）</title></circle>')
            if label_all is None or name in label_all or i == len(rows) - 1:
                if slot == 0:  # first series above-left of its point, second below-right: clear of both lines
                    out.append(text(sx(i) - 12, sy(m) - 14, yfmt(m), 19, INK, "end", 700))
                else:
                    out.append(text(sx(i) + 12, sy(m) + 30, yfmt(m), 19, INK, "start", 700))
        r, m, _, _ = rows[-1]
        out.append(text(sx(len(rows) - 1) + 90, sy(m) + 7, name.split("（")[0], 22, INK, weight=700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def time_chart(d):
    sizes = sorted(d["before"]["sizes"], key=int)
    b, a = by_rooms(d["before"], sizes, None), by_rooms(d["after"], sizes, None)
    top = max(r[3] for r in b)
    ymax = 10 * (int(top / 10) + 1)
    return line_chart("1 フレームの描画時間（320×180、100 フレームの経路 × 10 回）",
                      "点 = 10 回の中央値、縦線 = 最小〜最大。横軸 = シーンの部屋数",
                      [("Before（奥から全部塗る）", 0, b), ("After（S バッファ）", 1, a)],
                      ymax, list(range(0, ymax + 1, 10)), lambda v: f"{v:.1f} ms", lambda r: f"{r} 部屋")


def overdraw_chart(d):
    sizes = sorted(d["sweep"]["sizes"], key=int)
    b, a = by_rooms(d["sweep"], sizes, "before"), by_rooms(d["sweep"], sizes, "after")
    top = max(r[3] for r in b)
    ymax = int(top) + 1
    return line_chart("塗り重ね率 = 書き込んだ画素数 ÷ 画面の画素数（各 100 フレーム）",
                      "点 = 100 フレームの中央値、縦線 = 最小〜最大。1.00 なら 1 画素を 1 回だけ塗っている",
                      [("Before", 0, b), ("After", 1, a)],
                      ymax, list(range(0, ymax + 1)), lambda v: f"{v:.2f}", lambda r: f"{r} 部屋", label_all={"Before"})


PARTS = [("fill", "画素を塗る", 0), ("sbuffer", "S バッファ", 1), ("setup", "面の準備", 2), ("cull", "ノードの箱判定", 3),
         ("other", "その他（木の巡回など）", None)]


def breakdown_chart(d):
    p = d["profile"]
    frames = p["frames"]
    out = head(f"1 フレームの時間の内訳（{p['rooms']} 部屋、100 フレーム × 3 回の中央値）",
               "長さ = 計時なしの 1 フレームの時間 × 計時ありで測った各部分の割合")
    legend(out, [(lab, SERIES[s] if s is not None else "#b8b8b8") for _, lab, s in PARTS])
    x0, x1 = 230, 1130
    total = {m: v["plain_median_s"] * 1000 / frames for m, v in p["methods"].items()}
    scale = (x1 - x0) / max(total.values())
    for k, (m, label) in enumerate((("before", "Before"), ("after", "After"))):
        y = 240 + k * 200
        out.append(text(60, y + 42, label, 26, weight=700))
        out.append(text(60, y + 74, f"{total[m]:.1f} ms", 22, INK2))
        x = x0
        for key, lab, slot in PARTS:
            share = p["methods"][m]["share_median"][key]
            wpx = max(0.0, share / 100 * total[m] * scale)
            if wpx < 0.5:
                continue
            c = SERIES[slot] if slot is not None else "#b8b8b8"
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(wpx - 2, 1):.1f}" height="80" rx="4" fill="{c}">'
                       f'<title>{label} {lab}: {share:.1f}%（約 {share / 100 * total[m]:.1f} ms）</title></rect>')
            if wpx > 70:
                out.append(text(x + wpx / 2, y + 50, f"{share:.0f}%", 22, INK, "middle", 700))
            if key == "sbuffer" and m == "after":
                out.append(text(x + wpx / 2, y + 112, f"↑ S バッファの管理 {share:.1f}%（約 {share / 100 * total[m]:.1f} ms）", 20, INK2, "start"))
            x += wpx
    out.append(f'<line x1="{x0}" y1="660" x2="{x1}" y2="660" stroke="{GRID}"/>')
    out.append(text(x0, 690, "0 ms", 20, INK2, "middle"))
    out.append(text(x1, 690, f"{max(total.values()):.1f} ms", 20, INK2, "middle"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir) -> dict:
    d = load(Path(out_dir))
    return {"time": time_chart(d), "overdraw": overdraw_chart(d), "breakdown": breakdown_chart(d)}
