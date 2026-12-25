"""Result charts for the post, from sandbox/out/um66t-melody-rom/lab/results/after/*.json.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/um66t-melody-rom-chart-<name>.svg.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
BEFORE, AFTER = "#257de0", "#f47230"
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def cents_chart(c: dict) -> str:
    out = head("11 音の、平均律からのずれ（セント）",
               "棒 = 32768/N から計算し直した値、黒い横線 = 投稿の表の値。0 より上は高め、下は低め（A4 = 440 Hz 基準）")
    rows = c["rows"]
    x0, x1, y0 = 140, 1220, 400  # y0 = the 0-cent line
    scale = 9.0  # px per cent
    bw = (x1 - x0) / len(rows)
    for v in (-15, -10, -5, 5, 10, 15, 20):
        y = y0 - v * scale
        out.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{GRID}"/>')
        out.append(text(x0 - 12, y + 6, f"{v:+d}", 16, INK2, "end"))
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{y0}" y2="{y0}" stroke="{INK2}" stroke-width="1.5"/>')
    out.append(text(x0 - 12, y0 + 6, "0", 16, INK2, "end"))
    for i, r in enumerate(rows):
        cx = x0 + bw * i + bw / 2
        v = r["cents"]
        top, h = (y0 - v * scale, v * scale) if v >= 0 else (y0, -v * scale)
        out.append(f'<rect x="{cx - bw * 0.3:.1f}" y="{top:.1f}" width="{bw * 0.6:.1f}" height="{h:.1f}" rx="4" fill="{AFTER}">'
                   f'<title>{r["note"]}: {v:+.2f} セント（投稿 {r["claimed_cents"]:+.1f}）</title></rect>')
        yc = y0 - r["claimed_cents"] * scale
        out.append(f'<line x1="{cx - bw * 0.38:.1f}" x2="{cx + bw * 0.38:.1f}" y1="{yc:.1f}" y2="{yc:.1f}" stroke="{INK}" stroke-width="3"/>')
        ly = top - 12 if v >= 0 else top + h + 26
        out.append(text(cx, ly, f"{v:+.2f}", 17, INK, "middle", 700))
        out.append(text(cx, 610, r["note"], 20, INK, "middle", 700))
        out.append(text(cx, 638, f"N={r['n']}", 15, INK2, "middle"))
    out.append(text(50, 690, f"計算し直した値と投稿の値の差は最大 {c['max_abs_diff_cents']:.3f} セント（投稿は 0.1 セント単位）。"
                    f"N は 11 音すべてで、目標の音にいちばん近い整数", 18, INK2))
    out.append("</svg>")
    return "\n".join(out)


def lfsr_chart(l: dict, c: dict) -> str:
    fit = l["fits"][0]
    out = head("start 列は、1 つの 7 ビット LFSR の「終点から N 歩手前」だった",
               f"右シフト、下位 2 ビットの XOR を最上位へ戻す LFSR（周期 {fit['period']}）。"
               f"どの音も start から N 回シフトすると 1000000 に着く")
    x0, x1, y = 120, 1180, 330
    span = 90  # steps shown before the end state
    px = (x1 - x0) / span
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="{INK2}" stroke-width="2"/>')
    for k in range(0, span + 1, 10):
        xx = x1 - k * px
        out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{y - 6}" y2="{y + 6}" stroke="{INK2}"/>')
        out.append(text(xx, y + 30, f"{k}", 15, INK2, "middle"))
    out.append(text((x0 + x1) / 2, y + 210, "横軸: 終点（1000000）までの残りシフト回数", 17, INK2, "middle"))
    out.append(f'<circle cx="{x1}" cy="{y}" r="10" fill="{INK}"/>')
    out.append(text(x1, y - 22, "終点", 17, INK, "middle", 700))
    rows = c["rows"]
    for i, r in enumerate(sorted(rows, key=lambda r: -r["n"])):
        xx = x1 - r["n"] * px
        up = i % 2 == 0
        ly = y - 60 - (i % 4 // 2) * 60 if up else y + 100 + (i % 4 // 2) * 60
        out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{y}" y2="{ly + (10 if up else -26):.1f}" stroke="{GRID}" stroke-width="2"/>')
        out.append(f'<circle cx="{xx:.1f}" cy="{y}" r="8" fill="{AFTER}" stroke="{SURF}" stroke-width="2"/>')
        out.append(text(xx, ly, f"{r['note']}  N={r['n']}", 16, INK, "middle", 700))
    out.append(text(50, 600, f"2032 通り（形 4 種 × タップ 127 × XOR/XNOR × ビットの向き 2）を総当たりして、合うのはこの 1 つと、その左右反転だけ。",
                    18, INK))
    out.append(text(50, 632, f"対照: 同じ 11 個の start 値を別の音に入れ替えた表 {l['control_trials']} 通りでは、合ったのは {l['control_fits_strict']} 通り。",
                    18, INK))
    out.append(text(50, 664, "表が内部で矛盾していないことは示すが、実物のチップを読んだ値かどうかは示さない。", 18, INK2))
    out.append("</svg>")
    return "\n".join(out)


def melody_chart(m: dict) -> str:
    out = head("復元した旋律と楽譜の編集距離（楽譜の音の数で割った割合）",
               "パブリックドメインの 2 曲だけ。音名だけ比べた場合と、音の長さも含めた場合（付点 8 分と 16 分は 8 分に丸める）")
    songs = [("Jingle Bells", "Jingle Bells（1857）"), ("We Wish You a Merry Christmas", "We Wish You a Merry Christmas（伝承曲）")]
    x0, x1 = 200, 1120
    px = (x1 - x0) / 0.6
    for v in (0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        xx = x0 + v * px
        for gy in (196, 386):
            out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{gy}" y2="{gy + 124}" stroke="{GRID}"/>')
        out.append(text(xx, 545, f"{v:.0%}", 16, INK2, "middle"))
    y = 200
    for key, label in songs:
        r = m[key]
        out.append(text(50, y - 30, f"{label}　ROM {r['rom_notes']} 音 / 楽譜 {r['ref_notes']} 音", 20, INK, "start", 700))
        for j, (k, name, col) in enumerate((("pitch", "音名だけ", BEFORE), ("pitch_len", "音名＋長さ", AFTER))):
            yy = y + j * 56
            rate, ed = r[f"{k}_rate"], r[f"{k}_edits"]
            out.append(text(x0 - 14, yy + 27, name, 17, INK, "end"))
            out.append(f'<rect x="{x0}" y="{yy + 6}" width="{max(rate * px, 2):.1f}" height="34" rx="4" fill="{col}">'
                       f'<title>{escape(label)} {name}: {ed} 手 / {r["ref_notes"]} 音</title></rect>')
            out.append(text(x0 + rate * px + 10, yy + 30, f"{rate:.1%}（{ed} 手）", 18, INK, "start", 700))
        y += 190
    out.append(text(50, 640, "We Wish の ROM は、2 つ目のフレーズで 1 つ目の型をほぼ繰り返している。楽譜にある B♭5 は音階 ROM に無い。", 18, INK2))
    out.append(text(50, 672, "Santa Claus Is Coming to Town は著作権が残る曲なので、楽譜との比較はしていない。", 18, INK2))
    out.append("</svg>")
    return "\n".join(out)


def charts(run, out_dir: Path) -> dict:
    d = Path(out_dir) / "lab/results/after"
    c, l, m = (json.loads((d / f"{n}.json").read_text()) for n in ("cents", "lfsr", "melody"))
    made = {"cents": cents_chart(c), "melody": melody_chart(m)}
    if l["fits"]:
        made["lfsr"] = lfsr_chart(l, c)
    return made
