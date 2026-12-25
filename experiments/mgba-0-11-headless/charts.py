"""Result charts for the post, from sandbox/out/mgba-0-11-headless/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/mgba-0-11-headless-chart-<name>.svg.
"""
import json
import statistics
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order (validated, labels carry identity)
JA = {"Memory tests": "メモリ", "I/O read tests": "I/O レジスタ読み出し", "Timing tests": "命令タイミング",
      "Timer count-up tests": "タイマーのカウント", "Timer IRQ tests": "タイマー割り込み", "Shifter tests": "シフタ",
      "Carry tests": "キャリーフラグ", "Multiply long tests": "64 ビット乗算", "BIOS math tests": "BIOS の算術関数",
      "DMA tests": "DMA", "SIO register R/W tests": "シリアル通信レジスタ", "SIO timing tests": "シリアル通信タイミング",
      "Misc. edge case tests": "その他の境界ケース"}


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def head(w, h, title, sub) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">', f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def passes(old: dict, new: dict) -> str:
    """Per suite: share of tests passed, 0.10.5 vs 0.11.0, with the raw counts as labels."""
    w, h = 1280, 900
    out = head(w, h, f"テストスイートの合格数: 0.10.5 は {old['passes']}/{old['total']}、0.11.0 は {new['passes']}/{new['total']}",
               "スイートごとの合格率（棒）と合格数/総数（右の数字）。同じ ROM、同じボタン操作、同じ C の駆動プログラム")
    x0, x1 = 330, 980
    top = 150
    for v in (0, 25, 50, 75, 100):
        x = x0 + (x1 - x0) * v / 100
        out.append(f'<line x1="{x:.1f}" y1="{top - 14}" x2="{x:.1f}" y2="{h - 90}" stroke="{GRID}"/>')
        out.append(text(x, h - 62, f"{v}%", 18, INK2, "middle"))
    out.append(text(1010, top - 22, "0.10.5 → 0.11.0", 18, INK2))
    y = top
    for a, b in zip(old["suites"], new["suites"]):
        changed = (a["passes"], a["total"]) != (b["passes"], b["total"])
        out.append(text(x0 - 14, y + 26, JA[a["name"]], 20, INK, "end", 700 if changed else 400))
        for k, (s, color) in enumerate([(a, SERIES[0]), (b, SERIES[1])]):
            bw = (x1 - x0) * s["passes"] / s["total"]
            out.append(f'<rect x="{x0}" y="{y + k * 20}" width="{max(bw, 2):.1f}" height="18" rx="4" fill="{color}"/>')
        out.append(text(1010, y + 26, f"{a['passes']}/{a['total']} → {b['passes']}/{b['total']}", 19, INK, weight=700 if changed else 400))
        y += 52
    lx = 60
    for name, color in [("0.10.5", SERIES[0]), ("0.11.0", SERIES[1])]:
        out.append(f'<rect x="{lx}" y="{h - 34}" width="18" height="18" rx="4" fill="{color}"/>')
        out.append(text(lx + 26, h - 18, name, 20, INK))
        lx += 160
    out.append(text(400, h - 18, "太字 = 結果が変わったスイート", 18, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def changed(diff: dict) -> str:
    """How many individual tests flipped, per suite (from the suite's PASS/FAIL log lines)."""
    w, h = 1280, 640
    rows = [(s, v) for s, v in diff["by_suite"].items()]
    rows.sort(key=lambda r: -(r[1]["fixed"] + r[1]["added"]))
    out = head(w, h, f"0.10.5 から結果が変わった個別テスト: FAIL→PASS {diff['fail_to_pass']} 件、PASS→FAIL {diff['pass_to_fail']} 件",
               f"両方の版で同じ名前のテストを突き合わせた。0.11.0 で新しく現れたテスト {diff['added']} 件（どれも FAIL）は別に数えた")
    x0, x1, top_v = 380, 900, 40
    sx = lambda v: x0 + (x1 - x0) * v / top_v
    base = h - 110
    for v in range(0, top_v + 1, 10):
        out.append(f'<line x1="{sx(v):.1f}" y1="140" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}"/>')
        out.append(text(sx(v), base + 30, v, 18, INK2, "middle"))
    out.append(text((x0 + x1) / 2, base + 58, "テストの件数", 18, INK2, "middle"))
    y = 160
    for s, v in rows:
        out.append(text(x0 - 14, y + 18, JA[s], 20, INK, "end"))
        x = x0
        for key, color, label in [("fixed", SERIES[0], "FAIL→PASS"), ("broke", SERIES[1], "PASS→FAIL"), ("added", SERIES[2], "新しいテスト")]:
            if v[key]:
                bw = sx(v[key]) - x0
                out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(bw - 2, 3):.1f}" height="24" rx="4" fill="{color}"/>')
                x += bw
        parts = [f"FAIL→PASS {v['fixed']}" if v["fixed"] else "", f"PASS→FAIL {v['broke']}" if v["broke"] else "",
                 f"新しいテスト {v['added']}（FAIL）" if v["added"] else ""]
        out.append(text(x + 10, y + 19, "、".join(p for p in parts if p), 18, INK))
        y += 52
    lx = 60
    for name, color in [("FAIL→PASS", SERIES[0]), ("PASS→FAIL", SERIES[1]), ("0.11.0 で増えたテスト", SERIES[2])]:
        out.append(f'<rect x="{lx}" y="{h - 34}" width="18" height="18" rx="4" fill="{color}"/>')
        out.append(text(lx + 26, h - 18, name, 20, INK))
        lx += 260
    out.append("</svg>")
    return "\n".join(out) + "\n"


def speed(benches: list[dict]) -> str:
    """Every timed whole-suite run, as emulated frames per second; bar = median."""
    w, h = 1280, 560
    out = head(w, h, f"テストスイート 1 回通しの速さ（点 = 1 回、縦線 = 中央値、各 {benches[0]['runs']} 回）",
               "プロセスの起動から終了まで外から測った時間で、エミュレートしたフレーム数（約 1,100）を割った値")
    x0, x1, lo, hi = 380, 1180, 4500, 6500
    sx = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo)
    base = h - 90
    for v in range(lo, hi + 1, 500):
        out.append(f'<line x1="{sx(v):.1f}" y1="140" x2="{sx(v):.1f}" y2="{base}" stroke="{GRID}"/>')
        out.append(text(sx(v), base + 30, f"{v:,}", 18, INK2, "middle"))
    out.append(text((x0 + x1) / 2, base + 60, "フレーム/秒（右ほど速い。横軸は 4,500 から）", 18, INK2, "middle"))
    names = {"c-0.10.5": "0.10.5 + C の駆動", "c-0.11.0": "0.11.0 + C の駆動", "lua-0.11.0": "0.11.0 mgba-headless + Lua"}
    y = 190
    for i, b in enumerate(benches):
        fps = [b["frames"] / t for t in b["wall_s"]]
        out.append(text(x0 - 14, y + 7, names[b["label"]], 20, INK, "end"))
        for j, f in enumerate(fps):
            jit = ((j * 7) % 5 - 2) * 4
            out.append(f'<circle cx="{sx(f):.1f}" cy="{y + jit}" r="7" fill="{SERIES[i]}" fill-opacity=".8" stroke="#ffffff" stroke-width="2"/>')
        m = sx(statistics.median(fps))
        out.append(f'<line x1="{m:.1f}" y1="{y - 24}" x2="{m:.1f}" y2="{y + 24}" stroke="{INK}" stroke-width="3"/>')
        out.append(text(m, y - 32, f"中央値 {b['fps_median']:,}", 18, INK, "middle"))
        y += 100
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    r = out_dir / "results"
    load = lambda n: json.loads((r / n).read_text())
    return {
        "passes": passes(load("run-0.10.5.json"), load("run-c-0.11.0.json")),
        "changed": changed(load("changed-tests.json")),
        "speed": speed([load("bench-c-0.10.5.json"), load("bench-c-0.11.0.json"), load("bench-lua-0.11.0.json")]),
    }
