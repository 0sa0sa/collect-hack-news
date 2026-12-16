"""Result charts for the post, from the after side's results/after/compare.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/go-llm-sdk-binary-size-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3, fixed order (same as earlier posts)
MODES = ["plain", "tmpl", "tmplclient"]
MODE_NAME = {"plain": "テンプレートなし", "tmpl": "html/template を使う",
             "tmplclient": "html/template + クライアントをデータに渡す"}
PROGS = ["direct", "sdk-anthropic", "sdk-openai", "sdk-both"]
PROG_NAME = {"direct": "net/http 直接（After）", "sdk-anthropic": "Anthropic SDK", "sdk-openai": "OpenAI SDK",
             "sdk-both": "両方の SDK"}
W, H = 1280, 720


def load(out: Path) -> dict:
    return json.loads((out / "results/after/compare.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">',
            f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def legend(y: float) -> list[str]:
    out, x = [], 50
    for i, m in enumerate(MODES):
        out.append(f'<rect x="{x}" y="{y - 14}" width="16" height="16" rx="3" fill="{SERIES[i]}"/>')
        out.append(text(x + 24, y, MODE_NAME[m], 18))
        x += 60 + sum(18 if ord(ch) > 0x2000 else 10 for ch in MODE_NAME[m])
    return out


def bar(x0, y, w, h, color, tip) -> str:
    """Rounded at the data end only, anchored at the baseline x0."""
    r = min(4, w / 2, h / 2)
    d = (f"M{x0},{y} H{x0 + w - r} Q{x0 + w},{y} {x0 + w},{y + r} V{y + h - r} "
         f"Q{x0 + w},{y + h} {x0 + w - r},{y + h} H{x0} Z")
    return f'<path d="{d}" fill="{color}"><title>{escape(tip)}</title></path>'


def grouped(rows, title, sub, value, unit, fmt, vmax, ticks, progs, note="") -> str:
    """One row group per program, one bar per build mode, value labels at the bar end."""
    out = head(title, sub) + legend(138)
    x0, x1 = 330, 1150
    top, gh = 170, (H - 70 - 170) / len(progs)
    bh = min(30, (gh - 24) / 3)
    sx = lambda v: x0 + (x1 - x0) * v / vmax  # noqa: E731
    for t in ticks:
        out.append(f'<line x1="{sx(t):.1f}" y1="{top - 6}" x2="{sx(t):.1f}" y2="{H - 66}" stroke="{GRID}"/>')
        out.append(text(sx(t), H - 42, f"{t:g}{unit}", 16, INK2, "middle"))
    out.append(f'<line x1="{x0}" y1="{top - 6}" x2="{x0}" y2="{H - 66}" stroke="{INK2}" stroke-width="1.5"/>')
    for g, prog in enumerate(progs):
        gy = top + g * gh
        out.append(text(x0 - 16, gy + 1.5 * (bh + 2) + 7, PROG_NAME[prog], 19, INK, "end", 700))
        for i, m in enumerate(MODES):
            v = value(rows[f"{prog}-{m}"])
            y = gy + i * (bh + 2)
            w = max(sx(v) - x0, 1)
            out.append(bar(x0, y, w, bh, SERIES[i], f"{PROG_NAME[prog]} / {MODE_NAME[m]}: {fmt(v)}{unit}"))
            out.append(text(x0 + w + 8, y + bh * 0.72, f"{fmt(v)}{unit}", 16, INK))
    if note:
        out.append(text(50, H - 14, note, 16, INK2))
    return "\n".join(out + ["</svg>"]) + "\n"


def charts(run, out_dir: Path) -> dict:
    rows = load(out_dir)["rows"]
    vmax = max(r["bytes"] for r in rows.values()) / 1e6
    size = grouped(rows, "バイナリの大きさ（MB、go build の既定）", "同じ 1 回の API 呼び出し。After は SDK なし。棒の色はビルドの仕方",
                   lambda r: r["bytes"] / 1e6, " MB", lambda v: f"{v:.1f}", vmax * 1.12,
                   [0, 20, 40, 60, 80], PROGS, "-ldflags='-s -w'（シンボル表とデバッグ情報を外す）の値は本文の表に")
    svc = grouped(rows, "リンクされた SDK のサービスメソッドの数（個）",
                  "go tool nm で (*XxxService).Method の形のシンボルを数えた。呼んでいるのは各 SDK で 1 個だけ",
                  lambda r: r["service_methods"], "", lambda v: f"{v:,}",
                  max(r["service_methods"] for r in rows.values()) * 1.15,
                  [0, 200, 400, 600, 800], PROGS[1:])
    smax = max(r["startup_median_ms"] for r in rows.values())
    start = grouped(rows, "起動から終了までの時間（ミリ秒、50 回の中央値）",
                    "模擬サーバーへ送って終わるまで。片方の SDK だけの版は 1 回、ほかは 2 回送る（同じ数どうしで比べる）",
                    lambda r: r["startup_median_ms"], " ms", lambda v: f"{v:.2f}", smax * 1.2,
                    [t for t in (0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20) if t <= smax * 1.2], PROGS)
    return {"size": size, "service-methods": svc, "startup": start}
