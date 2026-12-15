"""Result charts for the post, from the after side's results/after/compare.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/go-xsync-vs-syncmap-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order
COLOR = {"syncmap": SERIES[0], "xsync": SERIES[1], "rwmutex": SERIES[2]}
NAME = {"syncmap": "sync.Map", "xsync": "xsync.Map", "rwmutex": "RWMutex+map"}
W, H = 1280, 720


def load(out: Path) -> dict:
    return json.loads((out / "bench/results/after/compare.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def mark(impl: str, cx: float, cy: float, r: float = 7, tip: str = "") -> str:
    """Shape as secondary encoding: circle sync.Map, diamond xsync, square RWMutex."""
    c = COLOR[impl]
    t = f"<title>{escape(tip)}</title>" if tip else ""
    if impl == "xsync":
        p = f"{cx},{cy - r * 1.3} {cx + r * 1.3},{cy} {cx},{cy + r * 1.3} {cx - r * 1.3},{cy}"
        return f'<polygon points="{p}" fill="{c}" stroke="{SURF}" stroke-width="2">{t}</polygon>'
    if impl == "rwmutex":
        return f'<rect x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" rx="2" fill="{c}" stroke="{SURF}" stroke-width="2">{t}</rect>'
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{c}" stroke="{SURF}" stroke-width="2">{t}</circle>'


def legend(x: float, y: float, impls: list[str]) -> list[str]:
    out = []
    for impl in impls:
        out.append(mark(impl, x + 8, y - 6))
        out.append(text(x + 24, y, NAME[impl], 19))
        x += 40 + 11 * len(NAME[impl])
    return out


def logaxis(x0, x1, lo, hi):
    return lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


def speedup(res: dict) -> str:
    """Per condition: sync.Map time / xsync.Map time (dot) and the control
    (sync.Map before / sync.Map after, ring). Log scale, 1 = no difference."""
    c = res["conditions"]
    lo, hi = 0.25, 32
    out = head("sync.Map に比べた xsync.Map の速さ（倍、中央値どうしの比）",
               "1 より右なら xsync.Map が速い。線 = 10 回ずつの最遅〜最速の組み合わせ。輪 = 対照（同じ sync.Map を Before と After で 2 回計った比）")
    rows = [(k, s, r) for k in ("int", "string") for s in (16, 1000, 100000) for r in (100, 99, 75)]
    for p, cpu in enumerate((1, 2)):
        x0 = 250 + p * 520
        x1 = x0 + 440
        sx = logaxis(x0, x1, lo, hi)
        out.append(text((x0 + x1) / 2, 140, f"ゴルーチン {cpu} 個（GOMAXPROCS={cpu}）", 22, anchor="middle", weight=700))
        for v in (0.25, 0.5, 1, 2, 4, 8, 16, 32):
            x = sx(v)
            out.append(f'<line x1="{x}" y1="155" x2="{x}" y2="{150 + 28 * len(rows) + 8}" stroke="{INK2 if v == 1 else GRID}" '
                       f'stroke-width="{1.5 if v == 1 else 1}"/>')
            if v in (0.25, 1, 4, 16) or v == 32:
                out.append(text(x, 150 + 28 * len(rows) + 30, f"{v:g}×", 16, INK2, "middle"))
        for i, (k, s, r) in enumerate(rows):
            y = 172 + 28 * i
            if p == 0:
                out.append(text(225, y + 6, f"{'整数' if k == 'int' else '文字列'} {s:,} 件 読み{r}%", 16, INK2, "end"))
            row = next(q for q in c if (q["keys"], q["size"], q["reads"], q["cpu"]) == (k, s, r, cpu))
            a, b = max(lo, row["speedup_worst"]), min(hi, row["speedup_best"])
            out.append(f'<line x1="{sx(a):.1f}" y1="{y}" x2="{sx(b):.1f}" y2="{y}" stroke="{COLOR["xsync"]}" stroke-width="2" opacity="0.55"/>')
            ctl = min(hi, max(lo, row["control"]))
            out.append(f'<circle cx="{sx(ctl):.1f}" cy="{y}" r="6" fill="none" stroke="{INK2}" stroke-width="2">'
                       f'<title>対照 {row["control"]:.2f}×</title></circle>')
            out.append(mark("xsync", sx(min(hi, max(lo, row["speedup"]))), y, 6,
                            f"{k} {s} 件 読み{r}% {cpu} ゴルーチン: {row['speedup']:.2f}×"))
            out.append(text(x1 + 12, y + 6, f"{row['speedup']:.2f}", 15, INK))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def nsop(res: dict) -> str:
    """ns/op of all three maps at 2 goroutines, median with min-max, log scale."""
    c = [q for q in res["conditions"] if q["cpu"] == 2]
    vals = [q[f"{i}_{e}"] for q in c for i in COLOR for e in ("min", "max")]
    lo = 10 ** math.floor(math.log10(min(vals)))
    hi = 10 ** math.ceil(math.log10(max(vals)))
    x0, x1 = 300, 1200
    sx = logaxis(x0, x1, lo, hi)
    out = head("1 操作あたりの時間（ns、ゴルーチン 2 個、10 回の中央値と最小〜最大）",
               "左ほど速い。対数目盛。RWMutex+map と 1 回目の sync.Map は Before、xsync.Map と 2 回目の sync.Map は After の実行")
    out += legend(300, 130, ["syncmap", "xsync", "rwmutex"])
    rows = sorted(c, key=lambda q: (q["keys"], q["size"], -q["reads"]))
    v = lo
    while v <= hi:
        x = sx(v)
        out.append(f'<line x1="{x}" y1="150" x2="{x}" y2="{160 + 29 * len(rows)}" stroke="{GRID}"/>')
        out.append(text(x, 182 + 29 * len(rows), f"{v:g}", 16, INK2, "middle"))
        v *= 10
    for i, q in enumerate(rows):
        y = 172 + 29 * i
        out.append(text(280, y + 6, f"{'整数' if q['keys'] == 'int' else '文字列'} {q['size']:,} 件 読み{q['reads']}%", 16, INK2, "end"))
        for j, impl in enumerate(("syncmap", "xsync", "rwmutex")):
            yy = y + (j - 1) * 7
            out.append(f'<line x1="{sx(q[impl + "_min"]):.1f}" y1="{yy}" x2="{sx(q[impl + "_max"]):.1f}" y2="{yy}" '
                       f'stroke="{COLOR[impl]}" stroke-width="2" opacity="0.6"/>')
            out.append(mark(impl, sx(q[impl]), yy, 5, f"{NAME[impl]}: {q[impl]:.2f} ns/op"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def memory(res: dict) -> str:
    """Live heap of one map after GC, by number of entries."""
    mem = {(r["impl"], r["keys"], r["size"]): r for r in res["memory"]}
    sizes = sorted({r["size"] for r in res["memory"]})
    impls = [i for i in ("syncmap", "xsync", "rwmutex") if any(k[0] == i for k in mem)]
    lo, hi = 10, 1e8
    x0, x1 = 300, 1060
    sx = logaxis(x0, x1, lo, hi)
    out = head("マップ 1 個が GC 後に持っているメモリ（バイト、10 回の中央値）",
               "対数目盛。キーの文字列そのものは数えない。空や 16 件では sync.Map が小さく、1,000 件からは xsync.Map が小さい")
    out += legend(300, 130, impls)
    y = 180
    for keys in ("string", "int"):
        out.append(text(50, y + 4, "文字列キー" if keys == "string" else "整数キー", 20, weight=700))
        y += 10
        for s in sizes:
            y += 44
            out.append(text(280, y + 6, f"{s:,} 件", 17, INK2, "end"))
            out.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" stroke="{GRID}"/>')
            for j, impl in enumerate(impls):
                r = mem[(impl, keys, s)]
                out.append(mark(impl, sx(max(lo, r["median"])), y + (j - 1) * 9, 6, f"{NAME[impl]} {keys} {s}: {r['median']:.0f} B"))
            sm, xm = mem[("syncmap", keys, s)]["median"], mem[("xsync", keys, s)]["median"]
            out.append(text(x1 + 25, y + 6, f"{sm / xm:.2f}×", 16, INK))
        y += 50
    for v in (10, 100, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8):
        out.append(text(sx(v), H - 22, {10: "10 B", 100: "100 B", 1e3: "1 KB", 1e4: "10 KB", 1e5: "100 KB", 1e6: "1 MB",
                                        1e7: "10 MB", 1e8: "100 MB"}[v], 16, INK2, "middle"))
    out.append(text(x1 + 25, 160, "sync.Map ÷", 15, INK2))
    out.append(text(x1 + 25, 180, "xsync.Map", 15, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def scaling(res: dict) -> str:
    """Throughput gain from 1 to 2 goroutines, by map and read share."""
    sc = res["scaling"]
    out = head("ゴルーチンを 1 個から 2 個にしたときの処理量の伸び（倍、幾何平均）",
               "2 CPU のコンテナ。理想は 2.0×、1.0× より下は 2 個にしてかえって遅くなったこと。線 = 6 条件（キー 2 種 × 件数 3 種）の最小〜最大")
    out += legend(300, 130, ["syncmap", "xsync", "rwmutex"])
    lo, hi = 0.25, 8
    x0, x1 = 300, 1150
    sx = logaxis(x0, x1, lo, hi)
    for v in (0.25, 0.5, 1, 2, 4, 8):
        x = sx(v)
        out.append(f'<line x1="{x}" y1="160" x2="{x}" y2="620" stroke="{INK2 if v in (1, 2) else GRID}" '
                   f'stroke-dasharray="{"" if v == 1 else "4 4" if v == 2 else ""}"/>')
        out.append(text(x, 648, f"{v:g}×", 16, INK2, "middle"))
    y = 190
    for reads in (100, 99, 75):
        out.append(text(50, y + 4, f"読み取り {reads}%", 20, weight=700))
        for impl in ("syncmap", "xsync", "rwmutex"):
            g = sc.get(f"{impl}/reads={reads}")
            if not g:
                continue
            y += 36
            out.append(text(280, y + 6, NAME[impl], 17, INK2, "end"))
            out.append(f'<line x1="{sx(max(lo, g["min"])):.1f}" y1="{y}" x2="{sx(min(hi, g["max"])):.1f}" y2="{y}" '
                       f'stroke="{COLOR[impl]}" stroke-width="2" opacity="0.6"/>')
            out.append(mark(impl, sx(g["gain"]), y, 7))
            out.append(text(x1 + 15, y + 6, f"{g['gain']:.2f}×", 16, INK))
        y += 50
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    res = load(out_dir)
    return {"speedup": speedup(res), "nsop": nsop(res), "memory": memory(res), "scaling": scaling(res)}
