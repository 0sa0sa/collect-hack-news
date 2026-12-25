"""Result charts for the post, from before/results/trim.json and after/results/{trim,optimize}.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/rust-1-101-trim-paths-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
NOTRIM, TRIM = "#257de0", "#00b894"  # categorical slots 1 and 3 of the site palette, fixed per meaning
W, H = 1280, 720


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def bar(x, y, w, h, color) -> str:
    """Horizontal bar anchored at x, rounded only at the data end."""
    if w <= 0:
        return ""
    r = min(4, w / 2, h / 2)
    return (f'<path d="M{x},{y} H{x + w - r} Q{x + w},{y} {x + w},{y + r} V{y + h - r} '
            f'Q{x + w},{y + h} {x + w - r},{y + h} H{x} Z" fill="{color}"/>')


def paths(out: Path) -> str:
    before = json.loads((out / "before/results/trim.json").read_text())["variants"]
    after = json.loads((out / "after/results/trim.json").read_text())["variants"]
    rows = []
    for tc, vs in (("1.100.1", before), ("1.101.0", after)):
        for v in vs:
            label = f"Rust {tc}  " + ("デバッグ情報あり" if v["debug"] else "リリース既定") + ("  + trim-paths" if v["trim"] else "")
            rows.append((label, v))
    x0, x1, top = 470, 1000, 170
    step = 460 / len(rows)
    vmax = max(v["dirs"]["alice"]["abs_path_strings"] for _, v in rows if v.get("supported"))
    o = head("バイナリに残った「/tmp/u/…」を含む文字列の数",
             "同じソースを /tmp/u/alice・/tmp/u/bob・/tmp/u/carol/src/work でビルド。右の列は 3 つのバイナリの sha256 が一致したか")
    o.append(text(1040, top - 10, "3 か所で同じ sha256?", 18, INK2))
    for i in range(vmax + 1):
        x = x0 + (x1 - x0) * i / vmax
        o.append(f'<line x1="{x}" x2="{x}" y1="{top}" y2="{top + 460}" stroke="{GRID}"/>')
        o.append(text(x, top + 486, str(i), 18, INK2, "middle"))
    o.append(text((x0 + x1) / 2, top + 520, "個数（alice でのビルド。bob・carol でも同じ数）", 18, INK2, "middle"))
    for i, (label, v) in enumerate(rows):
        y = top + i * step + step * 0.2
        h = step * 0.6
        o.append(text(x0 - 16, y + h / 2 + 7, label, 19, INK, "end"))
        if not v.get("supported"):
            o.append(text(x0 + 8, y + h / 2 + 7, "ビルドできない（feature `trim-paths` is required）", 18, INK2))
            o.append(text(1040, y + h / 2 + 7, "—", 20, INK2))
            continue
        n = v["dirs"]["alice"]["abs_path_strings"]
        o.append(bar(x0, y, (x1 - x0) * n / vmax, h, TRIM if v["trim"] else NOTRIM))
        o.append(text(x0 + (x1 - x0) * n / vmax + 10, y + h / 2 + 7, str(n), 20, INK, weight=700))
        o.append(text(1040, y + h / 2 + 7, "一致" if v["identical_across_dirs"] else "不一致", 20, INK, weight=700 if v["identical_across_dirs"] else 400))
    o.append(f'<rect x="60" y="{top - 26}" width="16" height="16" rx="3" fill="{NOTRIM}"/>' + text(84, top - 12, "trim-paths なし", 18, INK2))
    o.append(f'<rect x="240" y="{top - 26}" width="16" height="16" rx="3" fill="{TRIM}"/>' + text(264, top - 12, 'trim-paths = "object"（0 本なので棒は見えない）', 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def optimize(out: Path) -> str:
    rows = json.loads((out / "after/results/optimize.json").read_text())["rows"]
    label = {"default": "指定なし", "speed": "#[optimize(speed)]", "size": "#[optimize(size)]", "none": "#[optimize(none)]"}
    o = head("#[optimize] の指定ごとの機械語の大きさと速さ",
             "Rust 1.101.0、--release（opt-level 3）。右は 1 Mi 要素を 1 回処理する時間、15 回の中央値（線は最小〜最大）")
    panels = [("関数本体のバイト数", lambda r: r["bytes"], lambda r: None, 60, 600),
              ("µs / 回（小さいほど速い）", lambda r: r["us"]["median"], lambda r: (r["us"]["min"], r["us"]["max"]), 680, 1220)]
    top, step = 170, 110
    for title, val, rng, px0, px1 in panels:
        lx = px0 + 230
        vmax = max(max(val(r), (rng(r) or (0, 0))[1]) for r in rows)
        o.append(text(px0, top - 24, title, 20, INK2, weight=700))
        for i, r in enumerate(rows):
            y = top + i * step + 20
            h = 48
            o.append(text(lx - 14, y + h / 2 + 7, label[r["fn"]], 18, INK, "end"))
            w = (px1 - 90 - lx) * val(r) / vmax
            o.append(bar(lx, y, w, h, NOTRIM))
            if rng(r):
                lo, hi = rng(r)
                xa, xb = lx + (px1 - 90 - lx) * lo / vmax, lx + (px1 - 90 - lx) * hi / vmax
                o.append(f'<line x1="{xa}" x2="{xb}" y1="{y + h / 2}" y2="{y + h / 2}" stroke="{INK}" stroke-width="2"/>')
                end = max(xb, lx + w)
            else:
                end = lx + w
            v = val(r)
            o.append(text(end + 10, y + h / 2 + 7, f"{v:,.1f}" if isinstance(v, float) else f"{v:,}", 19, INK, weight=700))
            note = []
            if r["same_address_as"]:
                note.append("同じ機械語を共有")
            if r["calls"] and title.startswith("関数本体"):
                note.append(f"関数呼び出し {r['calls']} 回")
            if note:
                o.append(text(lx, y + h + 22, "・".join(note), 16, INK2))
    o.append(text(60, H - 40, "none の本体が小さいのは、ループの中身を別の関数（イテレータの next など）として呼び出しているため。呼び出し先のバイト数は含まない", 17, INK2))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir) -> dict:
    out = Path(out_dir)
    return {"paths": paths(out), "optimize": optimize(out)}
