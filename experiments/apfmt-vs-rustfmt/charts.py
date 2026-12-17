"""Result charts for the post, from results/{rustfmt,apfmt}/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/apfmt-vs-rustfmt-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
GROUPS = {"fn-sig": "関数の宣言", "generics": "ジェネリクス", "types": "型", "use": "use 宣言", "struct-enum": "構造体と列挙型",
          "expr": "式", "control": "if・for・loop", "match": "match", "closure": "クロージャ", "misc": "その他"}
# state: fill, text ink, glyph, legend
STATE = {"ok": ("#d7e8fb", INK, "○", "整形し、コメントも全部残した"),
         "asis": ("#f2c94c", INK, "△", "整形せず、元の書き方のまま出力"),
         "drop": ("#c0392b", "#ffffff", "×", "コメントが消えた")}
ARMS = [("rustfmt", "cargo fmt", "#257de0"), ("apfmt", "cargo apfmt（2 スレッド）", "#f47230"),
        ("apfmt-j1", "cargo apfmt -j 1（1 スレッド）", "#00b894")]


def load(out: Path, tool: str, name: str):
    return json.loads((out / "results" / tool / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str, h: int) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 {h}">', f'<rect width="1280" height="{h}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def state(r: dict) -> str:
    return "drop" if r["lost"] else "asis" if r["unformatted"] else "ok"


def cases(out: Path) -> str:
    """One cell per hand-written case, one block per tool."""
    o = head("コメントを変わった位置に置いた 50 例の結果", "1 マスが 1 例。各行は 5 例ずつ", 760)
    for x0, tool in ((260, "rustfmt"), (790, "apfmt")):
        rows = load(out, tool, "cases")
        n = {s: sum(state(r) == s for r in rows) for s in STATE}
        o.append(text(x0, 148, tool, 26, weight=700))
        o.append(text(x0 + 410, 148, f"○ {n['ok']}　△ {n['asis']}　× {n['drop']}", 22, INK, "end"))
        for i, g in enumerate(GROUPS):
            y = 168 + i * 50
            if tool == "rustfmt":
                o.append(text(240, y + 30, GROUPS[g], 20, INK, "end"))
            for j, r in enumerate([r for r in rows if r["group"] == g]):
                fill, ink, glyph, label = STATE[state(r)]
                x = x0 + j * 83
                o.append(f'<rect x="{x}" y="{y}" width="78" height="45" rx="4" fill="{fill}"><title>{escape(r["title"])}: {label}</title></rect>')
                o.append(text(x + 39, y + 31, glyph, 22, ink, "middle", 700))
    x = 120
    for fill, ink, glyph, label in STATE.values():
        o.append(f'<rect x="{x}" y="698" width="36" height="30" rx="4" fill="{fill}"/>' + text(x + 18, 720, glyph, 18, ink, "middle", 700))
        o.append(text(x + 48, 720, label, 19))
        x += 380
    return "\n".join(o + ["</svg>"]) + "\n"


def speed(out: Path) -> str:
    """Median wall time per crate and command; whiskers are min-max of 20 runs."""
    rows = {(r["crate"], r["arm"]): r for r in load(out, "apfmt", "time")["rows"]}
    crates = list(dict.fromkeys(c for c, _ in rows))
    top = max(rows[c, a]["max"] for c in crates for a, _, _ in ARMS)
    top = 100 * (int(top // 100) + 1)
    x0, x1 = 170, 1120
    sx = lambda v: x0 + (x1 - x0) * v / top
    o = head("整形済みのコードにコマンドを実行した時間（ms、短いほど速い）",
             "2 CPU のコンテナ。棒は 20 回の中央値、細い線は最小〜最大", 700)
    x = x0
    for _, label, color in ARMS:
        o.append(f'<rect x="{x}" y="122" width="22" height="22" rx="4" fill="{color}"/>' + text(x + 32, 141, label, 20))
        x += 330
    for v in range(0, top + 1, 100):
        o.append(f'<line x1="{sx(v)}" x2="{sx(v)}" y1="170" y2="640" stroke="{GRID}"/>' + text(sx(v), 668, str(v), 18, INK2, "middle"))
    for i, c in enumerate(crates):
        y = 185 + i * 155
        o.append(text(x0 - 16, y + 70, c, 22, INK, "end", 700))
        for j, (a, label, color) in enumerate(ARMS):
            r, yy = rows[c, a], y + j * 42
            w = sx(r["median"]) - x0
            o.append(f'<path d="M{x0},{yy} h{w - 4:.1f} q4,0 4,4 v28 q0,4 -4,4 h-{w - 4:.1f} z" fill="{color}"><title>{c} {escape(label)}: {r["median"]:.1f} ms</title></path>')
            o.append(f'<line x1="{sx(r["min"]):.1f}" x2="{sx(r["max"]):.1f}" y1="{yy + 18}" y2="{yy + 18}" stroke="{INK}" stroke-width="2"/>')
            o.append(text(sx(r["max"]) + 10, yy + 25, f'{r["median"]:.0f} ms', 20))
    return "\n".join(o + ["</svg>"]) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    return {"cases": cases(out_dir), "speed": speed(out_dir)}
