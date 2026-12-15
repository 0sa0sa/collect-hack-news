"""Result charts for the post, from each side's results/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/ecdsa-p521-prehash-fix-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
SIDE = {"before": "#f47230", "after": "#257de0"}  # color follows the version on every chart
SIDE_LABEL = {"before": "0.17.0（Before）", "after": "0.17.1（After）"}
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / side / "results" / f"{name}.json").read_text())


def text(x, y, s, size=22, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
            text(60, 62, title, 32, weight=700), text(60, 98, sub, 20, INK2)]


def legend(x, y) -> list[str]:
    o = []
    for i, side in enumerate(("before", "after")):
        o.append(f'<rect x="{x + i * 260}" y="{y - 16}" width="20" height="20" rx="3" fill="{SIDE[side]}"/>')
        o.append(text(x + i * 260 + 30, y, SIDE_LABEL[side], 20))
    return o


def interop(out: Path) -> str:
    """Acceptance rate per prehash length, both directions, before vs after."""
    o = head("ほかの実装と話が通じるか（受け入れられた割合、各 1,000 件）",
             "左: Rust が署名 → Go の crypto/ecdsa が検証。右: Go が署名 → Rust が検証。長さはプリハッシュのバイト数")
    o += legend(60, 140)
    panels = [("go-verify", "Rust の署名を Go が検証", 80), ("rust-verify", "Go の署名を Rust が検証", 680)]
    y0, y1 = 600, 250
    for name, title, px in panels:
        data = {s: {c["len"]: c for c in load(out, s, name)["by_length"]} for s in ("before", "after")}
        lens = sorted(data["before"])
        pw = 520
        o.append(text(px + pw / 2, 200, title, 22, INK, "middle", 700))
        for v in (0, 50, 100):
            y = y0 - (y0 - y1) * v / 100
            o.append(f'<line x1="{px + 40}" x2="{px + pw}" y1="{y}" y2="{y}" stroke="{GRID}"/>')
            o.append(text(px + 32, y + 7, f"{v}%", 16, INK2, "end"))
        gw = (pw - 60) / len(lens)
        for i, n in enumerate(lens):
            gx = px + 60 + i * gw
            for j, side in enumerate(("before", "after")):
                c = data[side][n]
                pct = 100 * c["accepted"] / c["total"]
                bw = gw * 0.34
                bx = gx + j * (bw + 4) + gw * 0.12
                top = y0 - (y0 - y1) * pct / 100
                o.append(f'<rect x="{bx:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{y0 - top:.1f}" fill="{SIDE[side]}"/>')
                o.append(text(bx + bw / 2, top - 8, f"{pct:.0f}%", 16, INK, "middle"))
            o.append(text(gx + gw * 0.12 + gw * 0.36, y0 + 30, f"{n} B", 18, INK2, "middle"))
        o.append(f'<line x1="{px + 40}" x2="{px + pw}" y1="{y0}" y2="{y0}" stroke="{INK2}"/>')
    o.append(text(60, 680, "64 B（SHA-512 の長さ）はどちらの版でも 100%。66 B 以上は 0.17.0 だけが 0% になる", 20, INK2))
    o.append("</svg>")
    return "\n".join(o)


def pairs(out: Path) -> str:
    """For 1,000 pairs of different prehashes per group: how often r repeats with a different s."""
    cats = [("r_same_s_differs", "r が同じで s が違う（ナンスの使い回し）", "#d03b3b"),
            ("r_same_s_same", "署名がまるごと同じ（同じ整数に署名）", "#9aa5b1"),
            ("r_differs", "r が違う（ふつう）", "#00b894")]
    o = head("違う入力 1,000 組で、署名の r が重なった数",
             "ナンス k が同じなら r も同じになる。r が同じで s だけ違う組は、勧告が言う危険な状態")
    for i, (_, label, col) in enumerate(cats):
        o.append(f'<rect x="{60 + i * 400}" y="{124}" width="20" height="20" rx="3" fill="{col}"/>')
        o.append(text(90 + i * 400, 141, label, 18))
    groups = [("low7", "66 B・最後の 7 ビットだけ違う（勧告の条件）"),
              ("tail", "72 B・67 バイト目以降だけ違う（対照）"),
              ("random", "66 B・無関係な乱数どうし（対照）")]
    data = {s: {g["group"]: g for g in load(out, s, "pairs")["groups"]} for s in ("before", "after")}
    x0, x1 = 420, 1200
    y = 200
    for g, glabel in groups:
        o.append(text(60, y + 10, glabel, 20, INK, weight=700))
        for side in ("before", "after"):
            y += 40
            o.append(text(x0 - 14, y + 22, SIDE_LABEL[side], 19, SIDE[side], "end", 700))
            x = x0
            for key, _, col in cats:
                n = data[side][g][key]
                w = (x1 - x0) * n / 1000
                if n:
                    o.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="32" fill="{col}"/>')
                    o.append(text(x + w / 2, y + 23, f"{n:,}", 18, "#ffffff", "middle", 700))
                x += w
        y += 70
    o.append(text(60, 690, "鍵を取り出す計算はしていない。数えたのは r と s が一致したかどうかだけ", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def bench(out: Path) -> str:
    """100 samples of one sign_prehash call, per version and prehash length; median marked."""
    o = head("署名 1 回にかかった時間（マイクロ秒、小さいほど速い）",
             "各 100 回（空回し 10 回のあと）。点は 1 回ずつ、太い縦線は中央値")
    rows = [(side, c) for side in ("before", "after") for c in load(out, side, "bench")["by_length"]]
    allv = [v for _, c in rows for v in c["samples_us"]]
    lo, hi = 250, max(700, 50 * (int(sorted(allv)[int(len(allv) * 0.98)]) // 50 + 1))
    x0, x1 = 360, 1200
    sx = lambda v: x0 + (x1 - x0) * (min(v, hi) - lo) / (hi - lo)
    for v in range(lo, hi + 1, 50):
        o.append(f'<line x1="{sx(v)}" x2="{sx(v)}" y1="150" y2="600" stroke="{GRID}"/>')
        o.append(text(sx(v), 630, str(v), 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, 670, f"マイクロ秒（{hi} を超えた回は右端に寄せて表示）", 18, INK2, "middle"))
    y = 200
    for side, c in rows:
        o.append(text(x0 - 16, y + 7, f"{SIDE_LABEL[side]}・{c['len']} B", 19, SIDE[side], "end", 700))
        for i, v in enumerate(c["samples_us"]):
            jitter = ((i * 37) % 21 - 10) * 1.6
            o.append(f'<circle cx="{sx(v):.1f}" cy="{y + jitter:.1f}" r="4" fill="{SIDE[side]}" opacity="0.35"/>')
        m = sx(c["median_us"])
        o.append(f'<line x1="{m:.1f}" x2="{m:.1f}" y1="{y - 24}" y2="{y + 24}" stroke="{INK}" stroke-width="4"/>')
        o.append(text(m + 8, y - 28, f"中央値 {c['median_us']:.1f}", 17, INK))
        y += 110
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"interop": interop(out), "pairs": pairs(out), "bench": bench(out)}
