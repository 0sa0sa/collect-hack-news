"""Result charts for the post, from lab/results/{before,after}/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/cursed-qr-art-chart-<name>.svg.
"""
import json
import statistics as st
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, EMPTY = "#191919", "#666666", "#e5e5e5", "#f2f2f2"
# categorical slots 1-4 of the validated default palette, fixed order, each with its own marker shape
SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]  # sequential blue
LEVELS = "LMQH"
LEVEL_JA = {"L": "L（約 7%）", "M": "M（約 15%）", "Q": "Q（約 25%）", "H": "H（約 30%）"}
SERIES = [  # key, label, color, shape
    ("logo", "Before: 中央に貼る", SLOT[0], "circle"),
    ("pad", "After: 終端の後ろだけ（pad）", SLOT[2], "square"),
    ("qart", "After: 線形代数で狙う（qart）", SLOT[1], "diamond"),
    ("qart+ec100", "After: qart ＋ 誤り訂正を t 個", SLOT[3], "triangle"),
]


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "lab" / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w: int, h: int, title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]


def marker(shape: str, color: str, x: float, y: float, tip: str = "", r: float = 8) -> str:
    t = f"<title>{escape(tip)}</title>" if tip else ""
    ring = 'stroke="#ffffff" stroke-width="2"'
    if shape == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" {ring}>{t}</circle>'
    if shape == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r}" height="{2 * r}" rx="2" fill="{color}" {ring}>{t}</rect>'
    if shape == "diamond":
        d = r + 2
        return f'<path d="M{x:.1f},{y - d:.1f} L{x + d:.1f},{y:.1f} L{x:.1f},{y + d:.1f} L{x - d:.1f},{y:.1f} Z" fill="{color}" {ring}>{t}</path>'
    d = r + 2
    return f'<path d="M{x:.1f},{y - d:.1f} L{x + d:.1f},{y + d * 0.8:.1f} L{x - d:.1f},{y + d * 0.8:.1f} Z" fill="{color}" {ring}>{t}</path>'


def legend(o: list, x: float, y: float, series) -> None:
    for key, label, color, shape in series:
        o.append(marker(shape, color, x + 8, y - 6))
        o.append(text(x + 24, y, label, 16))
        x += 34 + 16 * len(label) * 0.95


def med(xs):
    return st.median(xs)


def shown(out: Path) -> dict:
    b, a = load(out, "before", "logo"), load(out, "after", "art")
    res = {}
    for ec in LEVELS:
        res[ec] = {"logo": [d["match_face"] for d in b["levels"][ec]["standard_mask"]]}
        for k in ("pad", "qart", "qart+ec100"):
            res[ec][k] = [d["match_face"] for d in a["levels"][ec]["methods"][k]]
    return res


def art_chart(out: Path) -> str:
    """Share of the smiley shown, per EC level and method (median of 20 URLs; all of these read on both readers)."""
    s = shown(out)
    W, H = 1280, 600
    x0, x1, y0, step = 260, 1180, 215, 88
    sx = lambda p: x0 + (x1 - x0) * (p - 0.5) / 0.5
    o = head(W, H, "絵がどれだけ出たか（顔の円の中のデータモジュールのうち、絵と一致した割合）",
             "20 個の URL の中央値。50% はでたらめと同じ。どの点も zbar と zxing-cpp の両方で読めた QR")
    legend(o, 60, 140, SERIES)
    ybot = y0 + step * 3 + 40
    for p in range(50, 101, 10):
        o.append(f'<line x1="{sx(p / 100):.1f}" x2="{sx(p / 100):.1f}" y1="{y0 - 34}" y2="{ybot}" stroke="{GRID}"/>')
        o.append(text(sx(p / 100), ybot + 26, f"{p}%", 16, INK2, "middle"))
    for i, ec in enumerate(LEVELS):
        y = y0 + step * i
        o.append(text(x0 - 24, y + 6, f"誤り訂正 {LEVEL_JA[ec]}", 19, INK, "end"))
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{GRID}"/>')
        for key, label, color, shape in SERIES:
            v = med(s[ec][key])
            o.append(marker(shape, color, sx(v), y, f"{ec} {label}: {100 * v:.1f}%"))
        lv, qv = med(s[ec]["logo"]), med(s[ec]["qart+ec100"])
        o.append(text(sx(lv), y - 16, f"{100 * lv:.1f}", 14, INK2, "middle"))
        o.append(text(sx(qv), y - 16, f"{100 * qv:.1f}", 14, INK2, "middle"))
    o.append("</svg>")
    return "\n".join(o)


def margin_chart(out: Path) -> str:
    """Extra random flips the finished code still survives (median of 20, worse of the two readers)."""
    b, a = load(out, "before", "margin")["levels"], load(out, "after", "margin")["levels"]
    series = [("clean", "絵なしの QR", "#8a8a8a", "circle")] + SERIES
    W, H = 1280, 620
    x0, x1, y0, step = 260, 1180, 235, 88
    xmax = 64
    sx = lambda v: x0 + (x1 - x0) * v / xmax
    o = head(W, H, "仕上がった QR の余力: あと何個ランダムに傷をつけても読めるか",
             "データ領域のモジュールを 0,1,2,3,4,6,8,12,16,24,32,48,64,… 個反転。20 シードの中央値（2 つの読み取りの悪いほう）")
    legend(o, 60, 140, series[:3])
    legend(o, 60, 172, series[3:])
    ybot = y0 + step * 3 + 40
    for v in range(0, xmax + 1, 8):
        o.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="{y0 - 34}" y2="{ybot}" stroke="{GRID}"/>')
        o.append(text(sx(v), ybot + 26, str(v), 16, INK2, "middle"))
    for i, ec in enumerate(LEVELS):
        y = y0 + step * i
        o.append(text(x0 - 24, y + 6, f"誤り訂正 {LEVEL_JA[ec]}", 19, INK, "end"))
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{GRID}"/>')
        src = {**b[ec], **a[ec]}
        seen = {}
        for j, (key, label, color, shape) in enumerate(series):
            v = min(med(src[key]["zbar"]), med(src[key]["zxing"]))
            dy = -12 + 6 * seen.get(v, 0)
            seen[v] = seen.get(v, 0) + 1
            o.append(marker(shape, color, sx(min(v, xmax)), y + dy, f"{ec} {label}: {v:g} 個"))
    o.append("</svg>")
    return "\n".join(o)


REG_JA = {"finder": "ファインダー（3 つ全部）", "finder-one": "ファインダー（右上の 1 つ）", "separator": "ファインダーの白枠",
          "timing": "タイミングパターン", "alignment": "アライメントパターン", "format-a": "形式情報（左上の写し）",
          "format-b": "形式情報（右上・左下の写し）", "format-both": "形式情報（両方）", "version-a": "型番情報（右上の写し）",
          "version-b": "型番情報（左下の写し）", "version-both": "型番情報（両方）", "dark": "常に黒の 1 マス",
          "data-payload": "データ: URL の部分", "data-pad": "データ: 終端の後ろ", "data-ec": "誤り訂正の符号語"}


def regions_chart(out: Path) -> str:
    d = load(out, "after", "regions")
    ec = "M"
    lv = d["levels"][ec]["regions"]
    names = list(lv)
    fr = d["fractions"]
    W, H = 1280, 190 + 40 * len(names) + 60
    cw, ch = 80, 36
    o = head(W, H, "どの部位なら崩しても読めるか（誤り訂正 M、1 つの部位だけを反転）",
             f"マスの数字は読めた割合（%）。10〜50% は反転するモジュールを変えた 20 シード、100% は 1 通り。濃いほど読めた")
    px = [500, 500 + len(fr) * cw + 50]
    for k, dec in enumerate(("zbar", "zxing")):
        o.append(text(px[k], 140, "zbar 0.23.93" if dec == "zbar" else "zxing-cpp 3.2.3", 19, INK, weight=700))
        for j, f in enumerate(fr):
            o.append(text(px[k] + j * cw + cw / 2, 168, f"{int(f * 100)}%", 15, INK2, "middle"))
    for i, n in enumerate(names):
        y = 180 + i * 40
        o.append(text(px[0] - 20, y + ch / 2 + 6, f"{REG_JA[n]}（{lv[n]['n']}）", 16, INK, "end"))
        for k, dec in enumerate(("zbar", "zxing")):
            for j, v in enumerate(lv[n][dec]):
                fill = EMPTY if v == 0 else RAMP[min(len(RAMP) - 1, int(v / 100 * (len(RAMP) - 1) + 0.5))]
                x = px[k] + j * cw
                o.append(f'<rect x="{x}" y="{y}" width="{cw - 2}" height="{ch - 2}" rx="2" fill="{fill}">'
                         f'<title>{escape(REG_JA[n])} {int(fr[j] * 100)}% 反転, {dec}: {v:g}%</title></rect>')
                o.append(text(x + cw / 2 - 1, y + ch / 2 + 5, f"{v:g}", 14, "#ffffff" if v >= 55 else INK, "middle"))
    o.append("</svg>")
    return "\n".join(o)


LAYOUT_COLORS = [  # region key(s), label, color
    (("finder",), "ファインダー", "#191919"), (("separator",), "白枠", "#bdbdbd"),
    (("timing",), "タイミング", SLOT[4]), (("alignment",), "アライメント", SLOT[6]),
    (("format-a", "format-b", "dark"), "形式情報", SLOT[7]), (("version-a", "version-b"), "型番情報", SLOT[5]),
    (("data-payload",), "URL（終端まで）", SLOT[0]), (("data-pad",), "終端の後ろ（自由）", SLOT[2]),
    (("data-ec",), "誤り訂正", SLOT[1]),
]


def layout_chart(out: Path) -> str:
    """The 45x45 symbol coloured by part, for EC L (which modules are URL / free / error correction)."""
    d = load(out, "after", "regions")
    lay = d["layout"]  # data modules already split into payload / pad / ec for EC L
    m = 12
    W, H = 1280, 160 + 45 * m + 40
    o = head(W, H, "バージョン 7（45×45）の QR の部位。誤り訂正 L、URL は 29 バイト",
             "色の付いたデータ領域 1,568 モジュールのうち、URL は 248、終端の後ろ（読み取りでは無視される）は 1,000、誤り訂正は 320")
    color = {k: c for keys, _, c in LAYOUT_COLORS for k in keys}
    x0, y0 = 60, 130
    for r in range(45):
        for c in range(45):
            k = lay[r][c]
            o.append(f'<rect x="{x0 + c * m}" y="{y0 + r * m}" width="{m - 1}" height="{m - 1}" fill="{color[k]}"/>')
    lx = x0 + 45 * m + 60
    for i, (keys, label, c) in enumerate(LAYOUT_COLORS):
        y = y0 + 20 + i * 52
        o.append(f'<rect x="{lx}" y="{y - 18}" width="24" height="24" rx="2" fill="{c}"/>')
        n = sum(1 for r in range(45) for cc in range(45) if lay[r][cc] in keys)
        o.append(text(lx + 38, y, f"{label}（{n}）", 19))
    o.append("</svg>")
    return "\n".join(o)


COL_JA = {"clean": "絵なし", "logo": "Before: 貼る", "pad": "終端の後ろ", "qart": "qart", "qart+ec100": "qart＋誤り訂正 t"}


def samples_chart(out: Path) -> str:
    d = json.loads((out / "lab/results/after/samples/samples.json").read_text())
    t, gap = 160, 26
    cols, rows = d["cols"], d["rows"]
    W = 230 + len(cols) * (t + gap) + 30
    H = 190 + len(rows) * (t + 52)
    o = head(W, H, "同じ URL・同じ顔の絵で作った QR（URL 00）",
             "下の数字は顔の円の中で絵と一致した割合。Z = zbar、X = zxing-cpp、○ 読めた、× 読めない")
    for j, c in enumerate(cols):
        o.append(text(230 + j * (t + gap) + t / 2, 160, COL_JA[c], 17, INK, "middle", 700))
    for i, ec in enumerate(rows):
        y = 178 + i * (t + 52)
        o.append(text(210, y + t / 2 + 6, f"誤り訂正 {LEVEL_JA[ec]}", 17, INK, "end"))
        for j, c in enumerate(cols):
            cell = d["cells"][f"{ec}/{c}"]
            x = 230 + j * (t + gap)
            o.append(f'<image x="{x}" y="{y}" width="{t}" height="{t}" href="data:image/png;base64,{cell["png"]}" style="image-rendering:pixelated"/>')
            o.append(f'<rect x="{x}" y="{y}" width="{t}" height="{t}" fill="none" stroke="{GRID}"/>')
            mk = lambda v: "○" if v == 1 else "×"
            o.append(text(x + t / 2, y + t + 22, f"{100 * cell['match_face']:.0f}%  Z{mk(cell['zbar'])} X{mk(cell['zxing'])}", 15, INK, "middle"))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir) -> dict[str, str]:
    out = Path(out_dir)
    return {"art": art_chart(out), "margin": margin_chart(out), "regions": regions_chart(out),
            "layout": layout_chart(out), "samples": samples_chart(out)}
