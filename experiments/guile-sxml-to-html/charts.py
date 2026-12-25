"""Result charts for the post, from the after side's lab/results/after/compare.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/guile-sxml-to-html-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, BEFORE2, AFTER2, AFTER = "#257de0", "#8dbbee", "#f7a56f", "#f47230"
COLOR = {"xml": BEFORE, "xml-hack": BEFORE2, "haunt-2015": AFTER2, "haunt-0.4.0": AFTER}
NAME = {"xml": "sxml->xml", "xml-hack": "sxml->xml + 空文字列", "haunt-2015": "Haunt 2015 年版",
        "haunt-0.4.0": "Haunt v0.4.0"}
SUB = {"xml": "Before: Guile 標準", "xml-hack": "Before: 記事の回避策を手で", "haunt-2015": "記事のモジュール（e3a548b）",
       "haunt-0.4.0": "After: 最新リリース"}
CAT = [("empty", "空の要素", 12), ("void", "void 要素", 10), ("text", "記号の文字", 10), ("attr", "属性値", 6),
       ("raw", "script/style", 6), ("page", "混在ページ", 6)]
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def labels(out, x, y, v):
    out.append(f'<rect x="{x - 300}" y="{y - 22}" width="10" height="44" fill="{COLOR[v]}"/>')
    out.append(text(x - 280, y - 2, NAME[v], 20, INK, "start", 700))
    out.append(text(x - 280, y + 22, SUB[v], 16, INK2))


def dom(rows) -> str:
    """Rows = variants, columns = categories; each cell: documents whose DOM came out wrong."""
    out = head("DOM が崩れた文書の数（カテゴリ別）",
               "html5lib で読み直した木が、SXML の意図した木と違った文書。右端は全 50 本の合計と、パースエラーの件数")
    x0, cw, top, rh = 370, 118, 190, 115
    for j, (_, lab, n) in enumerate(CAT):
        out.append(text(x0 + cw * j + cw / 2, top - 30, lab, 17, INK, "middle", 700))
        out.append(text(x0 + cw * j + cw / 2, top - 8, f"{n} 本", 15, INK2, "middle"))
    out.append(text(x0 + cw * 6 + 90, top - 30, "合計", 17, INK, "middle", 700))
    out.append(text(x0 + cw * 6 + 90, top - 8, "エラー", 15, INK2, "middle"))
    for i, r in enumerate(rows):
        y = top + rh * i + rh / 2
        labels(out, x0, y, r["variant"])
        for j, (cat, lab, n) in enumerate(CAT):
            k = r["by_category"][cat]["dom_broken"]
            share = k / n
            fill = "#f4f4f4" if k == 0 else f"rgba(196,48,43,{0.25 + 0.75 * share:.2f})"
            x = x0 + cw * j
            out.append(f'<rect x="{x + 4}" y="{y - 44}" width="{cw - 8}" height="88" rx="6" fill="{fill}">'
                       f'<title>{escape(NAME[r["variant"]])} / {escape(lab)}: {k}/{n}</title></rect>')
            out.append(text(x + cw / 2, y + 9, f"{k}", 28, SURF if share > 0.5 else INK, "middle", 700))
        out.append(text(x0 + cw * 6 + 90, y - 2, f"{r['dom_broken']}/50", 26, INK, "middle", 700))
        out.append(text(x0 + cw * 6 + 90, y + 26, f"エラー {r['parse_errors']} 件", 16, INK2, "middle"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def speed(rows) -> str:
    vals = [v for r in rows for v in (r["min_ms"], r["max_ms"])]
    lo = 10 ** math.floor(math.log10(min(vals)))
    hi = 10 ** math.ceil(math.log10(max(vals)))
    x0, x1 = 400, 1100
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    out = head("1 万文書を HTML 文字列にする時間（ms、対数目盛）",
               "同じ 50 本 × 200 回。空打ち 1 回のあと 11 回。印は中央値、線は最小〜最大。右は sxml->xml の中央値との比")
    top, step = 200, 120
    bottom = top + step * (len(rows) - 1) + 50
    for d in range(round(math.log10(lo)), round(math.log10(hi))):
        for m in (1, 2, 5):
            v = m * 10 ** d
            out.append(f'<line x1="{sx(v):.1f}" y1="{top - 50}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
            out.append(text(sx(v), bottom + 26, f"{v:g}", 16, INK2, "middle"))
    out.append(f'<line x1="{sx(hi):.1f}" y1="{top - 50}" x2="{sx(hi):.1f}" y2="{bottom}" stroke="{GRID}"/>')
    out.append(text(sx(hi), bottom + 26, f"{hi:g}", 16, INK2, "middle"))
    out.append(text(x1, bottom + 52, "ms（小さいほど速い）", 16, INK2, "end"))
    for i, r in enumerate(rows):
        y = top + step * i
        labels(out, x0, y, r["variant"])
        c = COLOR[r["variant"]]
        out.append(f'<line x1="{sx(r["min_ms"]):.1f}" y1="{y}" x2="{sx(r["max_ms"]):.1f}" y2="{y}" stroke="{c}" stroke-width="4" opacity="0.55"/>')
        out.append(f'<circle cx="{sx(r["median_ms"]):.1f}" cy="{y}" r="9" fill="{c}" stroke="{SURF}" stroke-width="2">'
                   f'<title>{escape(NAME[r["variant"]])}: median {r["median_ms"]:.1f} ms</title></circle>')
        out.append(text(sx(r["median_ms"]), y - 18, f"{r['median_ms']:.1f}", 17, INK, "middle", 700))
        out.append(text(1180, y + 7, f"×{r['time_vs_xml']:.2f}", 22, INK, "middle", 700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def chars(rows) -> str:
    """Two facts per variant: share of named-reference characters written as &name;, and documents that
    break when the UTF-8 bytes are read with no charset declared."""
    out = head("記号を &名前; で書くか、そのまま UTF-8 で書くか",
               "左: 名前付き文字参照になった記号の割合（67 文字中）。右: 文字コード宣言なしのバイト列から読んで崩れた文書（50 本中）")
    xa0, xa1, xb0, xb1 = 400, 740, 830, 1170
    top, step = 210, 120
    out.append(text(xa0, top - 60, "名前付き文字参照の割合（%）", 18, INK, "start", 700))
    out.append(text(xb0, top - 60, "宣言なしで崩れた文書（本）", 18, INK, "start", 700))
    for i, r in enumerate(rows):
        y = top + step * i
        labels(out, xa0, y, r["variant"])
        c = COLOR[r["variant"]]
        a = r["named_ref_pct"]
        out.append(f'<rect x="{xa0}" y="{y - 16}" width="{xa1 - xa0}" height="32" fill="#f4f4f4"/>')
        out.append(f'<rect x="{xa0}" y="{y - 16}" width="{max(1.0, (xa1 - xa0) * a / 100):.1f}" height="32" fill="{c}"/>')
        out.append(text(xa0 + 10 if a < 50 else xa0 + (xa1 - xa0) * a / 100 - 10, y + 7,
                        f"{a:g} %（{r['named_as_ref']}/{r['named_chars']}）", 17, INK if a < 50 else SURF,
                        "start" if a < 50 else "end", 700))
        b = r["bytes_broken"]
        out.append(f'<rect x="{xb0}" y="{y - 16}" width="{xb1 - xb0}" height="32" fill="#f4f4f4"/>')
        out.append(f'<rect x="{xb0}" y="{y - 16}" width="{max(1.0, (xb1 - xb0) * b / 50):.1f}" height="32" fill="{c}"/>')
        out.append(text(xb0 + (xb1 - xb0) * b / 50 + 10, y + 7, f"{b}/50", 17, INK, "start", 700))
        out.append(text(xb0, y + 40, f"うち DOM 自体は正しかった {r['mojibake_only']} 本は文字化けだけ", 15, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    rows = json.loads((out_dir / "lab/results/after/compare.json").read_text())["rows"]
    return {"dom": dom(rows), "speed": speed(rows), "chars": chars(rows)}


if __name__ == "__main__":  # redraw without rerunning: python3 charts.py <repo root>
    import sys
    root = Path(sys.argv[1])
    for name, svg in charts(None, root / "sandbox/out/guile-sxml-to-html").items():
        (root / f"content/media/guile-sxml-to-html-chart-{name}.svg").write_text(svg)
