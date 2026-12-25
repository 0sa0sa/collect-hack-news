"""Result charts for the post, from sandbox/out/futhark-irregular-nested/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/futhark-irregular-nested-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order
ORDER = ["tri", "spmv", "shrink", "grow", "regular"]
LABEL = {"tri": "tri（記事の例）", "spmv": "spmv（疎行列）", "shrink": "shrink（縮む配列）",
         "grow": "grow（伸びる配列）", "regular": "regular（対照: 均一）"}


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(w, h, title, sub) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 70, title, 34, weight=700), text(60, 108, sub, 22, INK2)]


def gpu(before: dict, after: dict) -> str:
    """Per program: did each compiler emit GPU code, and how many segmented ops."""
    w, h = 1280, 720
    out = head(w, h, "GPU 向け（OpenCL）コード生成: 0.25.37 と 1.0.1",
               "同じ 5 本を futhark opencl --library に通した結果。数字は GPU 中間表現の segred/segscan/seghist の数")
    cols = [(before, "0.25.37（Before）", 620), (after, "1.0.1（After）", 960)]
    for _, name, x in cols:
        out.append(text(x, 175, name, 26, INK, "middle", 700))
    y = 240
    for prog in ORDER:
        out.append(text(60, y + 8, LABEL[prog], 24, INK, weight=700 if prog != "regular" else 400))
        for res, _, x in cols:
            r = next(p for p in res["programs"] if p["program"] == prog)
            if r["gpu_code"]:
                out.append(f'<rect x="{x - 150}" y="{y - 26}" width="300" height="48" rx="4" fill="{SERIES[0]}" fill-opacity=".14" stroke="{SERIES[0]}" stroke-width="2"/>')
                out.append(text(x, y + 8, f"✓ 生成できた　seg 演算 {r['seg_ops']}", 22, INK, "middle"))
            else:
                out.append(f'<rect x="{x - 150}" y="{y - 26}" width="300" height="48" rx="4" fill="#ffffff" stroke="{SERIES[1]}" stroke-width="2" stroke-dasharray="6 4"/>')
                out.append(text(x, y + 8, "✗ コンパイラが断った", 22, INK, "middle", 700))
        y += 80
    for res, _, x in cols:
        out.append(text(x, y + 10, f"{res['gpu_ok']}/{res['total']} 本", 30, INK, "middle", 700))
    out.append(text(60, y + 10, "GPU コードを作れた数", 22, INK2))
    out.append(text(60, h - 30, "seg 演算 0 = 内側の並列を各スレッドの逐次ループに落とした（並列は外側の map だけ）", 20, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def speedup(summary: dict) -> str:
    """Median speedup of multicore over sequential C, two thread settings, one axis."""
    w, h = 1280, 720
    cfg = summary["configs"]
    out = head(w, h, f"マルチコア ÷ 逐次 C の速度向上（中央値、各 {summary['runs']} 回）",
               f"Futhark 1.0.1、CPU 枠 {summary['cpu_quota']:g} 個（cgroup）、nproc は {summary['nproc']}。縦線 = 1 倍と 2 倍")
    x0, x1, top = 330, 1180, 8.0
    sx = lambda v: x0 + (x1 - x0) * v / top
    base = 610
    for v in range(0, int(top) + 1):
        out.append(f'<line x1="{sx(v):.1f}" y1="150" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID if v not in (1, 2) else INK2}" stroke-width="{1 if v not in (1, 2) else 2}"/>')
        out.append(text(sx(v), base + 32, f"{v}×", 20, INK2, "middle"))
    series = [("mc2", "2 スレッド（CPU 枠に合わせた）", SERIES[0]), ("mcdefault", "既定 = 15 スレッド（枠を一時的に超えて走る）", SERIES[1])]
    y = 185
    for prog in ORDER:
        out.append(text(60, y + 22, LABEL[prog], 22, INK))
        for k, (key, _, color) in enumerate(series):
            r = cfg[key][prog]
            yy = y + k * 26
            out.append(f'<rect x="{x0}" y="{yy}" width="{max(sx(r["speedup_vs_c"]) - x0, 2):.1f}" height="22" rx="4" fill="{color}"/>')
            out.append(text(sx(r["speedup_vs_c"]) + 8, yy + 18, f"{r['speedup_vs_c']:.2f}×", 18, INK))
        y += 84
    lx = 60
    for key, name, color in series:
        out.append(f'<rect x="{lx}" y="{h - 52}" width="18" height="18" rx="4" fill="{color}"/>')
        out.append(text(lx + 26, h - 36, name, 20, INK))
        lx += 560
    out.append("</svg>")
    return "\n".join(out) + "\n"


def times(summary: dict) -> str:
    """Every measured run for the three long-running programs, c vs 2 threads."""
    w, h = 1280, 720
    cfg = summary["configs"]
    progs = ["tri", "shrink", "grow"]
    out = head(w, h, "1 回の実行時間（点 = 1 回、縦棒 = 中央値）",
               "逐次 C と 2 スレッドのマルチコア。入出力を除いた計算だけの時間（futhark bench）")
    x0, x1 = 330, 1180
    top = 20 * (int(max(max(cfg[k][p]["runs_us"]) for k in ("c", "mc2") for p in progs) / 1000 / 20) + 1)
    sx = lambda v: x0 + (x1 - x0) * v / top
    base = 620
    for v in range(0, top + 1, 20):
        out.append(f'<line x1="{sx(v):.1f}" y1="150" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(sx(v), base + 32, f"{v}", 20, INK2, "middle"))
    out.append(text((x0 + x1) / 2, base + 68, "ミリ秒", 21, INK2, "middle"))
    y = 200
    for prog in progs:
        for k, (key, name, color) in enumerate([("c", "逐次 C", SERIES[0]), ("mc2", "マルチコア 2 スレッド", SERIES[1])]):
            r = cfg[key][prog]
            yy = y + k * 60
            out.append(text(60, yy + 8, f"{prog} / {name}", 22, INK))
            for i, us in enumerate(r["runs_us"]):
                jitter = ((i * 7) % 5 - 2) * 4
                out.append(f'<circle cx="{sx(us / 1000):.1f}" cy="{yy + jitter}" r="7" fill="{color}" fill-opacity=".75" stroke="#ffffff" stroke-width="2"/>')
            m = sx(r["median_ms"])
            out.append(f'<line x1="{m:.1f}" y1="{yy - 20}" x2="{m:.1f}" y2="{yy + 20}" stroke="{INK}" stroke-width="3"/>')
            out.append(text(m + 10, yy - 22, f"{r['median_ms']:.1f}", 18, INK))
        y += 140
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    before = json.loads((out_dir / "before/results/gpu.json").read_text())
    after = json.loads((out_dir / "after/results/gpu.json").read_text())
    summary = json.loads((out_dir / "after/results/summary.json").read_text())
    return {"gpu": gpu(before, after), "speedup": speedup(summary), "times": times(summary)}
