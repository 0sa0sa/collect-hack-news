"""Result charts for the post, from before/results/{sizes,decode}.json and after/results/{tree,decode}.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/jxl-art-tiny-files-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
# categorical slots 1-4 in fixed order; color follows the format on every chart
COLOR = {"png": "#257de0", "webp": "#f47230", "jxl": "#00b894", "tree": "#f2a600"}
LABEL = {"png": "PNG（oxipng）", "webp": "WebP 可逆", "jxl": "JXL 可逆（cjxl）", "tree": "JXL 木から（jxl_from_tree）"}
ORDER = ("png", "webp", "jxl", "tree")
NAMES = {"gradient": "グラデーション", "plaid": "格子じま", "sierpinski": "シェルピンスキー", "stripes": "斜めじま",
         "texture": "模様", "noise": "ノイズ（対照）", "1x1": "1×1（起動の下限）"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]


def marker(fmt: str, x: float, y: float, r: float = 7) -> str:
    """The tree gets a diamond, the usual formats a circle: identity is not color alone."""
    if fmt == "tree":
        return (f'<path d="M{x:.1f},{y - r - 2:.1f} L{x + r + 2:.1f},{y:.1f} L{x:.1f},{y + r + 2:.1f} L{x - r - 2:.1f},{y:.1f} Z" '
                f'fill="{COLOR[fmt]}" stroke="#ffffff" stroke-width="2"/>')
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{COLOR[fmt]}" stroke="#ffffff" stroke-width="2"/>'


def legend(x: float, y: float, fmts=ORDER) -> list[str]:
    o = []
    for f in fmts:
        o.append(marker(f, x + 8, y - 6))
        o.append(text(x + 22, y, LABEL[f], 17))
        x += 30 + 15.5 * len(LABEL[f])
    return o


def human(n: float) -> str:
    return f"{n / 1e6:.2f} MB" if n >= 1e6 else f"{n / 1e3:.1f} kB" if n >= 1e3 else f"{n:.0f} B"


def rows_all(out: Path) -> list[dict]:
    return load(out, "before", "sizes")["rows"] + load(out, "after", "tree")["rows"]


def sizes(out: Path) -> str:
    """Bytes at 1024 px, one row per image, log axis: a dot plot."""
    rows = [r for r in rows_all(out) if r["size"] == 1024]
    imgs = sorted({r["image"] for r in rows if r["image"] != "noise"}) + ["noise"]
    lo, hi = 10, 10 ** math.ceil(math.log10(max(r["bytes"] for r in rows)))
    x0, x1, y0 = 270, 1180, 170
    step = 78
    sx = lambda b: x0 + (x1 - x0) * (math.log10(b) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    o = head("1024×1024 の同じ画素を保存したときのバイト数（対数目盛、左ほど小さい）",
             "画素は 4 形式とも 1 ビットも違わない（可逆）。生の RGB は 3,145,728 バイト")
    o += legend(60, 135)
    ybot = y0 + step * (len(imgs) - 1) + 40
    for e in range(int(math.log10(lo)), int(math.log10(hi)) + 1):
        x = sx(10 ** e)
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y0 - 20}" y2="{ybot}" stroke="{GRID}"/>')
        o.append(text(x, ybot + 26, human(10 ** e), 16, INK2, "middle"))
    raw = sx(1024 * 1024 * 3)
    o.append(f'<line x1="{raw:.1f}" x2="{raw:.1f}" y1="{y0 - 20}" y2="{ybot}" stroke="{INK2}" stroke-dasharray="4 4"/>')
    o.append(text(raw - 6, ybot + 50, "生の RGB", 15, INK2, "end"))
    for i, img in enumerate(imgs):
        y = y0 + step * i
        o.append(text(x0 - 24, y + 6, NAMES.get(img, img), 19, INK, "end"))
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{GRID}" stroke-width="1"/>')
        pts = {r["format"]: r["bytes"] for r in rows if r["image"] == img}
        for f in ORDER:
            if f in pts:
                o.append(marker(f, sx(pts[f]), y))
        if "tree" in pts:
            best = min(v for k, v in pts.items() if k != "tree")
            o.append(text(sx(pts["tree"]), y - 16, f"{pts['tree']} B", 15, INK, "middle"))
            o.append(text(sx(best), y + 28, f"最小 {best:,} B", 15, INK2, "middle"))
        else:
            o.append(text(sx(min(pts.values())) - 14, y + 28, "木で書けない画像。どの形式も生の RGB とほぼ同じ", 15, INK2, "end"))
    o.append("</svg>")
    return "\n".join(o)


def scaling(out: Path) -> str:
    """Bytes against image side length, small multiples per image, shared log y."""
    rows = rows_all(out)
    imgs = sorted({r["image"] for r in rows if r["image"] != "noise"}) + ["noise"]
    sides = sorted({r["size"] for r in rows})
    lo, hi = 10, 10 ** math.ceil(math.log10(max(r["bytes"] for r in rows)))
    o = head("画像を大きくしたときのバイト数（両対数）",
             "横軸は一辺の画素数（256・1024・4096）。木の JXL はほとんど増えないが、普通の形式は画素数とともに増える")
    o += legend(60, 130)
    cols, pw, ph = 3, 360, 190
    for i, img in enumerate(imgs):
        px, py = 100 + (i % cols) * (pw + 40), 190 + (i // cols) * (ph + 75)
        sx = lambda s: px + pw * (math.log2(s) - math.log2(sides[0])) / (math.log2(sides[-1]) - math.log2(sides[0]))
        sy = lambda b: py + ph - ph * (math.log10(b) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
        o.append(text(px, py - 14, NAMES.get(img, img), 18, INK, weight=700))
        for e in range(int(math.log10(lo)), int(math.log10(hi)) + 1, 2):
            o.append(f'<line x1="{px}" x2="{px + pw}" y1="{sy(10 ** e):.1f}" y2="{sy(10 ** e):.1f}" stroke="{GRID}"/>')
            if i % cols == 0:
                o.append(text(px - 8, sy(10 ** e) + 5, human(10 ** e), 14, INK2, "end"))
        for s in sides:
            o.append(text(sx(s), py + ph + 22, str(s), 14, INK2, "middle"))
        for f in ORDER:
            pts = sorted((r["size"], r["bytes"]) for r in rows if r["image"] == img and r["format"] == f)
            if not pts:
                continue
            d = " ".join(f"{'M' if j == 0 else 'L'}{sx(s):.1f},{sy(b):.1f}" for j, (s, b) in enumerate(pts))
            o.append(f'<path d="{d}" fill="none" stroke="{COLOR[f]}" stroke-width="2"/>')
            for s, b in pts:
                o.append(marker(f, sx(s), sy(b), 5))
            if f == "tree":
                o.append(text(sx(pts[-1][0]) - 4, sy(pts[-1][1]) - 12, f"{pts[0][1]}→{pts[-1][1]} B", 14, INK, "end"))
    o.append("</svg>")
    return "\n".join(o)


def decode(out: Path) -> str:
    """Decode time per file at 1024 px: median dot, min-max whisker."""
    rows = load(out, "before", "decode")["rows"] + [dict(r, format="tree") for r in load(out, "after", "decode")["rows"]
                                                    if r["format"] == "tree"]
    imgs = sorted({r["image"] for r in rows if r["image"] not in ("noise", "1x1")}) + ["noise", "1x1"]
    top = max(r["ms"]["max"] for r in rows)
    top = 10 * math.ceil(top / 10)
    x0, x1, y0, step = 270, 1180, 175, 78
    sx = lambda v: x0 + (x1 - x0) * v / top
    o = head("1024×1024 を展開する時間（ミリ秒、左ほど速い）",
             "コマンドを 1 回起動して展開し終わるまで（起動の時間込み、1 スレッド）。点は 30 回の中央値、横線は最小〜最大")
    o += legend(60, 135)
    ybot = y0 + step * (len(imgs) - 1) + 40
    tick = 10 if top <= 100 else 20 if top <= 200 else 50
    for v in range(0, top + 1, tick):
        o.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="{y0 - 20}" y2="{ybot}" stroke="{GRID}"/>')
        o.append(text(sx(v), ybot + 26, str(v), 16, INK2, "middle"))
    for i, img in enumerate(imgs):
        y = y0 + step * i
        o.append(text(x0 - 24, y + 6, NAMES.get(img, img), 19, INK, "end"))
        for j, f in enumerate(ORDER):
            r = next((r for r in rows if r["image"] == img and r["format"] == f), None)
            if not r:
                continue
            yy = y - 21 + j * 14
            o.append(f'<line x1="{sx(r["ms"]["min"]):.1f}" x2="{sx(r["ms"]["max"]):.1f}" y1="{yy}" y2="{yy}" '
                     f'stroke="{COLOR[f]}" stroke-width="2"/>')
            o.append(marker(f, sx(r["ms"]["median"]), yy, 5))
    o.append("</svg>")
    return "\n".join(o)


def charts(run: dict, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"sizes": sizes(out), "scaling": scaling(out), "decode": decode(out)}
