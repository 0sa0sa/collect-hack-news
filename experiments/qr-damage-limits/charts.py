"""Result charts for the post, from {before,after}/results/{torture,samples}.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/qr-damage-limits-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, EMPTY = "#191919", "#666666", "#e5e5e5", "#f2f2f2"
# categorical slots 1-2 in fixed order: Before/jsQR = blue, After/ZXing = orange (validated, light)
BLUE, ORANGE = "#257de0", "#f47230"
RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]  # sequential blue
CODE_ORDER = ["long-L", "long-L-alt", "short-H", "long-H", "short-L"]
CODE_LABEL = {
    "long-L": "Before: 長い URL＋L",
    "long-L-alt": "対照: 別の長い URL＋L",
    "short-H": "After: 短い URL＋H",
    "long-H": "分解: 長い URL＋H",
    "short-L": "分解: 短い URL＋L",
}
EFFECT_JA = {"perspective": "遠近（台形）", "crease": "折り目", "scratch": "白い擦り傷", "mask": "中央の白い四角",
             "glare": "反射光", "dim-noise": "暗さ＋ノイズ", "blur": "ぼかし"}


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w: int, h: int, title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 58, title, 30, weight=700), text(60, 92, sub, 18, INK2)]


def marker(kind: str, x: float, y: float, r: float = 8) -> str:
    """jsQR / Before = circle (blue), ZXing / After = diamond (orange): identity is not color alone."""
    if kind == "b":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{BLUE}" stroke="#ffffff" stroke-width="2"/>'
    return (f'<path d="M{x:.1f},{y - r - 2:.1f} L{x + r + 2:.1f},{y:.1f} L{x:.1f},{y + r + 2:.1f} L{x - r - 2:.1f},{y:.1f} Z" '
            f'fill="{ORANGE}" stroke="#ffffff" stroke-width="2"/>')


def codes(out: Path) -> dict:
    return {**load(out, "before", "torture")["codes"], **load(out, "after", "torture")["codes"]}


def passrate(out: Path) -> str:
    """Pass rate over 112 conditions x 20 seeds, per code and decoder: a dot plot, 0-100%."""
    cs = codes(out)
    W, H = 1280, 640
    x0, x1, y0, step = 420, 1180, 200, 82
    sx = lambda p: x0 + (x1 - x0) * p
    o = head(W, H, "読めた割合（112 条件 × 20 シード = 2,240 枚あたり）",
             "画像はどれも同じ 384 px 四方。元の文字列と完全に一致したときだけ「読めた」と数える")
    o += [marker("b", 68, 138), text(84, 144, "jsQR 1.4.0", 17), marker("z", 228, 138), text(246, 144, "ZXing JS 0.21.3", 17)]
    ybot = y0 + step * (len(CODE_ORDER) - 1) + 40
    for p in range(0, 101, 20):
        o.append(f'<line x1="{sx(p / 100):.1f}" x2="{sx(p / 100):.1f}" y1="{y0 - 30}" y2="{ybot}" stroke="{GRID}"/>')
        o.append(text(sx(p / 100), ybot + 26, f"{p}%", 16, INK2, "middle"))
    for i, name in enumerate(CODE_ORDER):
        c = cs[name]
        y = y0 + step * i
        o.append(text(x0 - 24, y - 2, CODE_LABEL[name], 19, INK, "end", 700 if name in ("long-L", "short-H") else 400))
        o.append(text(x0 - 24, y + 20, f"バージョン {c['version']}・{c['n']}×{c['n']} モジュール・{c['module_px']:.1f} px", 14, INK2, "end"))
        o.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{GRID}"/>')
        j, z = c["summary"]["jsqr"]["pass_rate"], c["summary"]["zxing"]["pass_rate"]
        o.append(marker("b", sx(j), y))
        o.append(marker("z", sx(z), y))
        lo, hi = (j, "jsQR"), (z, "ZXing")
        left, right = (lo, hi) if j <= z else (hi, lo)
        o.append(text(sx(left[0]) - 16, y + 6, f"{100 * left[0]:.1f}%", 15, INK, "end"))
        o.append(text(sx(right[0]) + 16, y + 6, f"{100 * right[0]:.1f}%", 15, INK))
    o.append("</svg>")
    return "\n".join(o)


def firstfail(out: Path) -> str:
    """Median first failing level per effect, Before -> After, one panel per decoder."""
    cs = codes(out)
    effects = [e["id"] for e in load(out, "before", "torture")["effects"]]
    W, H = 1280, 760
    o = head(W, H, "初めて読めなくなった段階（20 シードの中央値、右ほど強い傷まで耐えた）",
             "段階 1〜16 は傷の強さ（6.25%〜100%）。17 は最後の段階まで一度も失敗しなかったことを表す")
    o += [marker("b", 68, 138), text(84, 144, "Before: 長い URL＋L", 17), marker("z", 290, 138), text(308, 144, "After: 短い URL＋H", 17)]
    for k, (d, title) in enumerate((("jsqr", "jsQR"), ("zxing", "ZXing"))):
        px0, px1 = 230 + k * 530, 230 + k * 530 + 430
        y0, step = 225, 70
        sx = lambda v: px0 + (px1 - px0) * (v - 1) / 16
        o.append(text(px0, y0 - 40, title, 20, INK, weight=700))
        ybot = y0 + step * (len(effects) - 1) + 30
        for v in (1, 4, 8, 12, 16, 17):
            o.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="{y0 - 22}" y2="{ybot}" stroke="{GRID}"/>')
            o.append(text(sx(v), ybot + 24, "17" if v == 17 else str(v), 15, INK2, "middle"))
        for i, e in enumerate(effects):
            y = y0 + step * i
            if k == 0:
                o.append(text(px0 - 24, y + 6, EFFECT_JA[e], 18, INK, "end"))
            b = cs["long-L"]["summary"][d]["effects"][e]["first_fail_median"]
            a = cs["short-H"]["summary"][d]["effects"][e]["first_fail_median"]
            o.append(f'<line x1="{sx(b):.1f}" x2="{sx(a):.1f}" y1="{y}" y2="{y}" stroke="{INK2}" stroke-width="2"/>')
            o.append(marker("b", sx(b), y - (4 if a == b else 0)))
            o.append(marker("z", sx(a), y + (4 if a == b else 0)))
            fmt = lambda v: f"{v:g}"
            o.append(text(sx(min(a, b)) - 16, y + 6, fmt(min(a, b)) if a != b else "", 14, INK2, "end"))
            o.append(text(sx(max(a, b)) + 16, y + 6, fmt(max(a, b)) if a != b else f"{fmt(a)}（同じ）", 14, INK2))
    o.append("</svg>")
    return "\n".join(o)


def heat(out: Path) -> str:
    """Passes out of 20 seeds for every effect x level, Before and After, both decoders."""
    cs = codes(out)
    doc = load(out, "before", "torture")
    effects, seeds = [e["id"] for e in doc["effects"]], doc["seeds"]
    W, H = 1400, 800
    o = head(W, H, "どの傷の、どの強さで読めなくなるか（20 シードのうち読めた数）",
             "横は傷の強さの段階 1〜16（右ほど強い）。色が濃いほど多く読めた。白に近いマスはほぼ読めない")
    cw, ch = 25, 34
    panels = [("long-L", "jsqr", "Before・jsQR"), ("long-L", "zxing", "Before・ZXing"),
              ("short-H", "jsqr", "After・jsQR"), ("short-H", "zxing", "After・ZXing")]
    for k, (code, d, title) in enumerate(panels):
        px = 230 + (k % 2) * 520
        py = 165 + (k // 2) * 300
        o.append(text(px, py - 12, title, 19, INK, weight=700))
        cells = cs[code]["cells"][d]
        for i, e in enumerate(effects):
            y = py + i * ch
            if k % 2 == 0:
                o.append(text(px - 14, y + ch / 2 + 6, EFFECT_JA[e], 16, INK, "end"))
            for lv in range(16):
                n = sum(1 for v in cells[i][lv] if v == 1)
                fill = EMPTY if n == 0 else RAMP[min(len(RAMP) - 1, (n - 1) * len(RAMP) // seeds)]
                o.append(f'<rect x="{px + lv * cw:.1f}" y="{y:.1f}" width="{cw - 2}" height="{ch - 2}" rx="2" fill="{fill}">'
                         f'<title>{escape(title)} {escape(EFFECT_JA[e])} 段階 {lv + 1}: {n}/{seeds}</title></rect>')
        for lv in (1, 8, 16):
            o.append(text(px + (lv - 0.5) * cw, py + len(effects) * ch + 18, str(lv), 13, INK2, "middle"))
    # legend
    lx, ly = 1230, 150
    o.append(text(lx, ly, "読めた数 / 20", 15, INK2))
    labels = ["0"] + [f"{1 + j * seeds // len(RAMP)}–{(j + 1) * seeds // len(RAMP)}" for j in range(len(RAMP))]
    for j, fill in enumerate([EMPTY] + RAMP):
        o.append(f'<rect x="{lx}" y="{ly + 14 + j * 28}" width="22" height="22" rx="2" fill="{fill}"/>')
        o.append(text(lx + 32, ly + 31 + j * 28, labels[j], 15, INK))
    o.append("</svg>")
    return "\n".join(o)


def samples(out: Path) -> str:
    """Seed-0 thumbnails: what each effect looks like at levels 0/4/8/12/16, with read results."""
    b, a = load(out, "before", "samples"), load(out, "after", "samples")
    levels, effects = b["levels"], [e["id"] for e in b["effects"]]
    t, gap = 108, 10
    W = 230 + 2 * (len(levels) * (t + gap)) + 40
    H = 170 + len(effects) * (t + 34) + 20
    o = head(W, H, "傷の見た目（シード 0）と、その 1 枚が読めたか",
             "左 5 列が Before（長い URL＋L）、右 5 列が After（短い URL＋H）。J = jsQR、Z = ZXing。○ 読めた、× 読めない")
    for half, (doc, code, title) in enumerate(((b, "long-L", "Before: 長い URL＋L"), (a, "short-H", "After: 短い URL＋H"))):
        x0 = 230 + half * (len(levels) * (t + gap) + 30)
        o.append(text(x0, 140, title, 19, INK, weight=700))
        for j, lv in enumerate(levels):
            o.append(text(x0 + j * (t + gap) + t / 2, 166, "傷なし" if lv == 0 else f"段階 {lv}", 14, INK2, "middle"))
        for i, e in enumerate(effects):
            y = 178 + i * (t + 34)
            if half == 0:
                o.append(text(x0 - 16, y + t / 2 + 6, EFFECT_JA[e], 17, INK, "end"))
            for j, cell in enumerate(doc["codes"][code][i]):
                x = x0 + j * (t + gap)
                o.append(f'<image x="{x}" y="{y}" width="{t}" height="{t}" href="data:image/png;base64,{cell["png"]}"/>')
                o.append(f'<rect x="{x}" y="{y}" width="{t}" height="{t}" fill="none" stroke="{GRID}"/>')
                mark = lambda ok: "○" if ok else "×"
                o.append(text(x + t / 2, y + t + 20, f"J{mark(cell['jsqr'])}  Z{mark(cell['zxing'])}", 14,
                              INK if cell["jsqr"] or cell["zxing"] else INK2, "middle"))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir) -> dict[str, str]:
    out = Path(out_dir)
    return {"passrate": passrate(out), "firstfail": firstfail(out), "heat": heat(out), "samples": samples(out)}
