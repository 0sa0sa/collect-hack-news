"""Result charts for the post, from both sides' bench/results/*/ JSON.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/rir-ip-transfer-history-chart-<name>.svg. Palette and layout follow the
other posts (categorical slots 1-2: Before blue circle, After orange square).
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER = "#257de0", "#f47230"
W, H = 1280, 720
QLABEL = {"skymall_block_history": "SkyMall の /21 の履歴", "to_oak_point": "Oak Point が受け取った全件",
          "wayne_to_amazon": "Wayne → Amazon", "enron_to_oak_point": "Enron → Oak Point"}


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(x, y, a, b) -> list[str]:
    return [f'<circle cx="{x + 8}" cy="{y - 6}" r="7" fill="{BEFORE}"/>', text(x + 24, y, a, 19),
            f'<rect x="{x + 380}" y="{y - 13}" width="14" height="14" fill="{AFTER}"/>', text(x + 402, y, b, 19)]


def mark(side, cx, cy, tip) -> str:
    c = BEFORE if side == "before" else AFTER
    if side == "before":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="8" fill="{c}" stroke="{SURF}" stroke-width="2"><title>{escape(tip)}</title></circle>'
    return (f'<rect x="{cx - 8:.1f}" y="{cy - 8:.1f}" width="16" height="16" fill="{c}" stroke="{SURF}" stroke-width="2">'
            f'<title>{escape(tip)}</title></rect>')


def load(lb, la) -> str:
    x0, x1 = 420, 1080
    hi = math.ceil(max(la["seconds"]["max"], lb["seconds"]["max"]) / 2) * 2
    sx = lambda v: x0 + (x1 - x0) * v / hi
    out = head("5 つのファイルを読み込んで問い合わせ可能にするまで（秒）",
               "毎回新しいプロセスで 1 回の空打ち + 10 回。印は中央値、線は最小〜最大。同じ 2 CPU・2 GB のコンテナ")
    top, bottom = 250, 520
    v = 0
    while v <= hi + 1e-9:
        out.append(f'<line x1="{sx(v):.1f}" y1="{top - 60}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 28, f"{v:g}", 16, INK2, "middle"))
        v += 2
    out.append(text(x1, bottom + 56, "秒", 16, INK2, "end"))
    rows = [("before", "Before: 1 枚の表に平らに入れる", lb, f"行 {lb['rows']:,}、DB {lb['db_bytes'] / 1e6:.0f} MB"),
            ("after", "After: ipstory（取り込み + rebuild）", la, f"行 {la['rows']:,}、DB {la['db_bytes'] / 1e6:.0f} MB")]
    for i, (side, lab, d, note) in enumerate(rows):
        y = top + 150 * i
        s = d["seconds"]
        c = BEFORE if side == "before" else AFTER
        out.append(text(x0 - 20, y + 7, lab, 19, INK, "end"))
        out.append(text(x0 - 20, y + 36, note, 16, INK2, "end"))
        out.append(f'<line x1="{sx(s["min"]):.1f}" y1="{y}" x2="{sx(s["max"]):.1f}" y2="{y}" stroke="{c}" stroke-width="3" opacity="0.5"/>')
        out.append(mark(side, sx(s["median"]), y, f"{side}: 中央値 {s['median']:.2f} 秒"))
        out.append(text(sx(s["max"]) + 16, y + 7, f"{s['median']:.2f} 秒（{s['min']:.2f}〜{s['max']:.2f}）", 19, INK))
    out.append(text(50, 650, f"After は Before の {la['seconds']['median'] / lb['seconds']['median']:.1f} 倍かかる。"
                    "ipstory は元の記録をそのまま保存し、rebuild で両側の報告を突き合わせた表を作る", 19, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def holds(h) -> str:
    d = h["days"]
    width = 30
    nb = math.ceil((max(d) + 1) / width)
    counts = [sum(1 for v in d if b * width <= v < (b + 1) * width) for b in range(nb)]
    x0, x1, y0, y1 = 120, 1200, 600, 180
    hi = math.ceil(max(counts) / 5) * 5
    bw = (x1 - x0) / nb
    sy = lambda v: y0 - (y0 - y1) * v / hi
    out = head("Oak Point が IPv4 ブロックを受け取ってから次に移転するまでの日数",
               f"受け取った {h['received_ipv4']} ブロックのうち、その後に一部でも移転したのは {h['resold']} 件。30 日刻みの件数")
    v = 0
    while v <= hi:
        out.append(f'<line x1="{x0}" y1="{sy(v):.1f}" x2="{x1}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        out.append(text(x0 - 12, sy(v) + 6, f"{v}", 16, INK2, "end"))
        v += 5
    for b, c in enumerate(counts):
        x = x0 + b * bw
        if c:
            out.append(f'<rect x="{x + 1:.1f}" y="{sy(c):.1f}" width="{bw - 2:.1f}" height="{y0 - sy(c):.1f}" fill="{AFTER}" rx="3">'
                       f'<title>{b * width}〜{(b + 1) * width - 1} 日: {c} 件</title></rect>')
        out.append(text(x, y0 + 26, f"{b * width}", 15, INK2, "middle"))
    out.append(text(x1, y0 + 56, "日", 16, INK2, "end"))
    out.append(text(x0 - 12, y1 - 24, "件", 16, INK2, "end"))
    sx = lambda days: x0 + (x1 - x0) * days / (nb * width)
    for days, lab, dy, anchor in ((48, "SkyMall 48 日", 0, "end"), (51, "Enron 51 日", 30, "start"),
                                  (h["median_days"], f"中央値 {h['median_days']:g} 日", 60, "start")):
        x = sx(days)
        out.append(f'<line x1="{x:.1f}" y1="{y1 - 10}" x2="{x:.1f}" y2="{y0}" stroke="{INK}" stroke-width="2" stroke-dasharray="4 4"/>')
        out.append(f'<rect x="{x + 4 if anchor == "start" else x - 4 - 9.5 * len(lab):.1f}" y="{y1 - 14 + dy}" width="{9.5 * len(lab) + 4:.1f}" height="24" fill="{SURF}" opacity="0.85"/>')
        out.append(text(x + 8 if anchor == "start" else x - 8, y1 + 4 + dy, lab, 18, INK, anchor, 700))
    out.append(text(50, 680, f"四分位 {h['q1_days']:g}〜{h['q3_days']:g} 日、最短 {h['min_days']} 日、最長 {h['max_days']} 日。"
                    f"60 日以内は {h['within_60_days']} 件。Before と After で同じ日数の並びになった", 18, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def totals(tb, ta) -> str:
    x0, x1 = 420, 1080
    hi = 160_000
    sx = lambda v: x0 + (x1 - x0) * v / hi
    out = head("表全体の件数: 素朴に足すと何件多く数えるか",
               "同じ 5 ファイル。Before は公開された記録 1 範囲 = 1 行、After は ipstory が突き合わせた後の移転の数")
    top, bottom = 230, 470
    for v in range(0, hi + 1, 40_000):
        out.append(f'<line x1="{sx(v):.1f}" y1="{top - 50}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 28, f"{v:,}", 16, INK2, "middle"))
    out.append(text(x1, bottom + 56, "件", 16, INK2, "end"))
    for i, (lab, d, c) in enumerate((("Before: 平らな表の行", tb, BEFORE), ("After: ipstory の移転", ta, AFTER))):
        y = top + 130 * i
        out.append(text(x0 - 20, y + 7, lab, 19, INK, "end"))
        out.append(f'<rect x="{x0}" y="{y - 18}" width="{sx(d["rows"]) - x0:.1f}" height="36" fill="{c}" rx="3">'
                   f'<title>{escape(lab)}: {d["rows"]:,}</title></rect>')
        out.append(text(sx(d["rows"]) + 12, y + 7, f"{d['rows']:,}", 19, INK, weight=700))
        out.append(text(x0, y + 46, f"うちレジストリ間 {d['inter_rir_rows']:,}　IPv4 アドレス合計 {d['ipv4_addresses']:,}", 16, INK2))
    extra = tb["ipv4_addresses"] - ta["ipv4_addresses"]
    out.append(text(50, 590, f"差 {tb['rows'] - ta['rows']:,} 件。ipstory は両方のレジストリが報告した {ta['reported_by_both']:,} 件を 1 件にまとめた",
                    20, INK))
    out.append(text(50, 625, f"IPv4 アドレスを素朴に合計すると {extra:,} 個（{100 * extra / ta['ipv4_addresses']:.1f}%）多くなる",
                    20, INK))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def queries(qb, qa) -> str:
    names = list(qa)
    vals = [q[n][k] for q in (qb, qa) for n in names for k in ("min", "max")]
    lo = 10 ** math.floor(math.log10(min(vals)))
    hi = 10 ** math.ceil(math.log10(max(vals)))
    x0, x1 = 400, 1160
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    out = head("問い合わせ 1 件あたりの時間（ms、対数目盛）",
               "1 回の空打ちのあと 10 回、同じプロセス内。印は中央値、線は最小〜最大。After は CLI の名前照合と JSON 出力込み")
    out += legend(400, 140, "Before（SQL を直接）", "After（ipstory の CLI）")
    top, step = 230, 110
    bottom = top + step * (len(names) - 1) + 40
    v = lo
    while v <= hi * 1.001:
        out.append(f'<line x1="{sx(v):.1f}" y1="{top - 40}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 26, f"{v:g} ms", 16, INK2, "middle"))
        v *= 10
    for i, n in enumerate(names):
        y = top + step * i
        out.append(text(x0 - 16, y + 6, f"{QLABEL.get(n, n)}（{qa[n]['results']} 件）", 19, INK, "end"))
        for side, d, dy in (("before", qb[n], -12), ("after", qa[n], 12)):
            c = BEFORE if side == "before" else AFTER
            out.append(f'<line x1="{sx(d["min"]):.1f}" y1="{y + dy}" x2="{sx(d["max"]):.1f}" y2="{y + dy}" stroke="{c}" stroke-width="3" opacity="0.5"/>')
            out.append(mark(side, sx(d["median"]), y + dy, f"{n} {side}: {d['median']:.2f} ms"))
            out.append(text(sx(d["max"]) + 12, y + dy + 6, f"{d['median']:.2f}", 15, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    r = lambda side, n: json.loads((out_dir / f"bench/results/{side}/{n}.json").read_text())  # noqa: E731
    return {"load": load(r("before", "load"), r("after", "load")),
            "holds": holds(r("after", "holds")),
            "totals": totals(r("before", "totals"), r("after", "totals")),
            "queries": queries(r("before", "queries"), r("after", "queries"))}


if __name__ == "__main__":  # redraw without rerunning: python3 charts.py <repo root>
    import sys
    root = Path(sys.argv[1])
    for name, svg in charts(None, root / "sandbox/out/rir-ip-transfer-history").items():
        (root / f"content/media/rir-ip-transfer-history-chart-{name}.svg").write_text(svg)
