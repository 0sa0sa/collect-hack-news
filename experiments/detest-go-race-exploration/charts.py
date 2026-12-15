"""Result charts for the post, from shop/results/after/summary.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/detest-go-race-exploration-chart-<name>.svg.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER = "#257de0", "#f47230"  # categorical slots 1-2 (validated, labels carry the values)
W, H = 1280, 720


def load(out: Path) -> dict:
    return json.loads((out / "shop/results/after/summary.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(x: float, y: float) -> list[str]:
    out = []
    for color, name in ((BEFORE, "Before: ふつうの並行テスト（go test -race）"), (AFTER, "After: detest")):
        out.append(f'<rect x="{x}" y="{y - 14}" width="16" height="16" rx="3" fill="{color}"/>')
        out.append(text(x + 24, y, name, 18))
        x += 60 + 17 * len(name)
    return out


def detect(s: dict) -> str:
    """Share of launches that reported the oversell (bars, 0-100%), bug and fixed versions."""
    b, a = s["before"], s["after"]
    rows = [
        ("バグ版", None, None, None),
        ("1,000 回の試行 × 10 起動", BEFORE, b["racy-1000"]["launches_failed"], b["racy-1000"]["launches"]),
        ("10 万回の試行 × 10 起動", BEFORE, b["racy-100000"]["launches_failed"], b["racy-100000"]["launches"]),
        ("同じテストを再実行（1 回ずつ × 100）", BEFORE, b["rerun-racy-1"]["failed"], b["rerun-racy-1"]["launches"]),
        ("mutex 版を探索 × 20 起動", AFTER, a["mutex-racy"]["found"], a["mutex-racy"]["launches"]),
        ("SQL 版を探索 × 20 起動", AFTER, a["sql-racy"]["found"], a["sql-racy"]["launches"]),
        ("mutex 版 DETEST_REPLAY × 100", AFTER, a["mutex-racy"]["replay"]["reproduced"], a["mutex-racy"]["replay"]["launches"]),
        ("SQL 版 DETEST_REPLAY × 100", AFTER, a["sql-racy"]["replay"]["reproduced"], a["sql-racy"]["replay"]["launches"]),
        ("修正版（対照: 0% であるべき）", None, None, None),
        ("1,000 回の試行 × 10 起動", BEFORE, b["locked-1000"]["launches_failed"], b["locked-1000"]["launches"]),
        ("10 万回の試行 × 10 起動", BEFORE, b["locked-100000"]["launches_failed"], b["locked-100000"]["launches"]),
        ("mutex 版を探索 × 20 起動", AFTER, a["mutex-locked"]["found"], a["mutex-locked"]["launches"]),
        ("SQL 版（FOR UPDATE）を探索 × 20 起動", AFTER, a["sql-forupdate"]["found"], a["sql-forupdate"]["launches"]),
    ]
    out = head("二重予約を見つけた（再現した）起動の割合",
               "1 起動 = テストのバイナリを 1 回実行。棒の右の数字は「見つけた起動 / 起動の数」")
    x0, x1 = 470, 1060
    sx = lambda v: x0 + (x1 - x0) * v
    y = 140
    top = y
    for label, color, k, n in rows:
        if color is None:
            out.append(text(50, y + 18, label, 20, weight=700))
            y += 36
            continue
        out.append(text(x0 - 14, y + 20, label, 17, INK2, "end"))
        frac = k / n
        w = max(sx(frac) - x0, 0)
        if w > 0:
            out.append(f'<rect x="{x0}" y="{y + 4}" width="{w:.1f}" height="22" rx="4" fill="{color}">'
                       f'<title>{escape(label)}: {k}/{n}</title></rect>')
        else:
            out.append(f'<rect x="{x0}" y="{y + 4}" width="3" height="22" fill="{color}"/>')
        out.append(text(x0 + w + 10, y + 21, f"{k}/{n}（{100 * frac:.0f}%）", 17))
        y += 37
    for v in (0, 0.5, 1):
        x = sx(v)
        out.append(f'<line x1="{x}" y1="{top}" x2="{x}" y2="{y}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x, y + 22, f"{100 * v:.0f}%", 16, INK2, "middle"))
    out += legend(50, H - 22)
    out.append("</svg>")
    return "\n".join(out)


def timing(s: dict) -> str:
    """Wall time per launch (median dot, min-max whisker), log scale."""
    b, a = s["before"], s["after"]
    rows = [
        ("1,000 回の試行を回し終えるまで", BEFORE, b["racy-1000"]["ms_per_launch"], ""),
        ("10 万回の試行を回し終えるまで", BEFORE, b["racy-100000"]["ms_per_launch"], ""),
        ("10 万回のうち最初の二重予約まで", BEFORE, b["racy-100000"].get("first_ms"), ""),
        ("mutex 版: 最初の違反の報告まで", AFTER, a["mutex-racy"]["ms"], ""),
        ("mutex 版: 修正版を探索し終えるまで", AFTER, a["mutex-locked"]["ms"], ""),
        ("SQL 版: 最初の違反の報告まで *", AFTER, a["sql-racy"]["ms"], ""),
        ("SQL 版: FOR UPDATE 版を探索し終えるまで *", AFTER, a["sql-forupdate"]["ms"], ""),
    ]
    out = head("1 起動あたりの時間（ミリ秒、対数目盛）",
               "点 = 中央値、線 = 最小〜最大（Before 10 起動、After 20 起動）。テストの中で計った時間で、プロセスの起動は含まない")
    lo, hi = 0.05, 2000
    x0, x1 = 520, 1100
    sx = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    y = 150
    top = y
    for label, color, m, note in rows:
        out.append(text(x0 - 14, y + 6, label, 17, INK2, "end"))
        if m:
            out.append(f'<line x1="{sx(m["min"]):.1f}" y1="{y}" x2="{sx(m["max"]):.1f}" y2="{y}" stroke="{color}" stroke-width="2"/>')
            out.append(f'<circle cx="{sx(m["median"]):.1f}" cy="{y}" r="8" fill="{color}" stroke="{SURF}" stroke-width="2">'
                       f'<title>{escape(label)}: 中央値 {m["median"]:.2f} ms（{m["min"]:.2f}〜{m["max"]:.2f}）</title></circle>')
            out.append(text(sx(m["max"]) + 14, y + 6, f'{m["median"]:.2f} ms' + (f"（{note}）" if note else ""), 16))
        y += 62
    for v in (0.1, 1, 10, 100, 1000):
        x = sx(v)
        out.append(f'<line x1="{x}" y1="{top - 25}" x2="{x}" y2="{y - 30}" stroke="{GRID}" stroke-width="1"/>')
        out.append(text(x, y - 8, f"{v:g} ms", 16, INK2, "middle"))
    out.append(text(50, y + 30, "* SQL 版は、PostgreSQL の SQL パーサー（WebAssembly）の準備に毎回かかる時間を含む", 17, INK2))
    out += legend(50, H - 22)
    out.append("</svg>")
    return "\n".join(out)


def charts(run, out_dir: Path) -> dict[str, str]:
    s = load(out_dir)
    return {"detect": detect(s), "time": timing(s)}
