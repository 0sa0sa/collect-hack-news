"""Result charts for the post, from sandbox/out/uncraq-craquelure/results/{before,after}/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/uncraq-craquelure-chart-<name>.svg. Colours: categorical slots 1-3 of the dataviz default palette
in fixed order (Telea + estimated mask = blue, Uncraq = orange, Telea + true mask = aqua), "do nothing" in grey.
Every mark is also labelled in text, so identity never rests on colour alone.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID, SURF = "#191919", "#666666", "#e5e5e5", "#ffffff"
COLOR = {"input": "#9c9c9c", "telea_est": "#257de0", "uncraq": "#f47230", "telea_oracle": "#00b894"}
NAME = {"input": "何もしない（ひび入りのまま）", "telea_est": "Before: Telea＋推定マスク", "uncraq": "After: Uncraq（マスクなし）",
        "telea_oracle": "参考: Telea＋正解マスク"}
W, H = 1280, 720


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', f'<rect width="{W}" height="{H}" fill="{SURF}"/>',
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


def axis(out, sx, lo, hi, step, top, bottom, unit, fmt="{:g}"):
    v = lo
    while v <= hi + 1e-9:
        out.append(f'<line x1="{sx(v):.1f}" y1="{top}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(text(sx(v), bottom + 26, fmt.format(v), 16, INK2, "middle"))
        v += step
    out.append(text(sx(hi), bottom + 52, unit, 16, INK2, "end"))


def psnr(before, after) -> str:
    """20 dots per condition (one per image) and the mean as a bar tick."""
    conds = ["input", "telea_est", "uncraq", "telea_oracle"]
    rows = {c: [(after if c == "uncraq" else before)["rows"][i][c]["psnr"] for i in range(20)] for c in conds}
    lo, hi, x0, x1 = 20, 44, 470, 1180
    sx = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo)
    out = head("元の絵にどれだけ戻ったか（PSNR、dB。高いほど元に近い）",
               "合成したひびを入れた 20 枚。点が 1 枚ずつ、縦の太線が平均。マスク = 「ここがひび」という印")
    top, step = 170, 115
    bottom = top + step * 3 + 50
    axis(out, sx, lo, hi, 4, top - 30, bottom, "dB")
    for k, c in enumerate(conds):
        y = top + step * k + 20
        out.append(text(x0 - 20, y + 7, NAME[c], 19, INK, "end"))
        for v in rows[c]:
            out.append(f'<circle cx="{sx(v):.1f}" cy="{y}" r="8" fill="{COLOR[c]}" fill-opacity="0.75" stroke="{SURF}" '
                       f'stroke-width="2"><title>{escape(NAME[c])}: {v:.2f} dB</title></circle>')
        m = sum(rows[c]) / len(rows[c])
        out.append(f'<rect x="{sx(m) - 2:.1f}" y="{y - 24}" width="4" height="48" rx="2" fill="{INK}"/>')
        out.append(text(sx(m), y - 32, f"平均 {m:.2f}", 17, INK, "middle", 700))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def bars(title, sub, groups, series, unit, hi, step_v, notes=None) -> str:
    """groups: [(label, {series: value})]. A heading per group, then one horizontal bar per series."""
    x0, x1 = 420, 1120
    sx = lambda v: x0 + (x1 - x0) * v / hi
    bar, pitch, head_h, gap = 24, 30, 34, 26
    gh = head_h + len(series) * pitch + gap
    top = 150
    bottom = top + gh * len(groups) - gap
    height = bottom + 70 + 26 * len(notes or [])
    out = head(title, sub)
    out[0] = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}">'
    out[1] = f'<rect width="{W}" height="{height}" fill="{SURF}"/>'
    axis(out, sx, 0, hi, step_v, top, bottom, unit)
    for g, (label, vals) in enumerate(groups):
        y0 = top + g * gh
        out.append(text(50, y0 + 22, label, 20, INK, "start", 700))
        for k, s in enumerate(series):
            y = y0 + head_h + k * pitch
            v = vals[s]
            out.append(text(x0 - 12, y + bar / 2 + 6, NAME[s].split("（")[0], 16, INK2, "end"))
            out.append(f'<rect x="{x0}" y="{y}" width="{max(2.0, sx(v) - x0):.1f}" height="{bar}" rx="4" fill="{COLOR[s]}">'
                       f'<title>{escape(label)} / {escape(NAME[s])}: {v:.2f} {escape(unit)}</title></rect>')
            out.append(text(max(sx(v), x0 + 2) + 10, y + bar / 2 + 6, f"{v:.2f}", 17, INK))
    for i, n in enumerate(notes or []):
        out.append(text(50, bottom + 86 + 26 * i, n, 17, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def styles(cmp) -> str:
    st = cmp["styles"]
    lab = {"fine": "細いひび（1 px、小さな区画）", "medium": "中くらい", "wide": "太く濃いひび（2〜3 px）"}
    groups = [(f"{lab[s]}・{st[s]['n']} 枚", st[s]["mae_crack"]) for s in ("fine", "medium", "wide")]
    return bars("ひびの上に残った誤差（0〜255 の平均絶対差。低いほど良い）",
                "ひびの画素だけで、元の絵との差を測る。何もしないと 34〜36。太く濃いひびでは Uncraq が Telea に負ける",
                groups, ["input", "telea_est", "uncraq", "telea_oracle"], "0〜255 の差", 40, 5)


def clean(cmp, before, after) -> str:
    t = cmp["table"]
    ctrl = cmp["control_clean"]
    groups = [("ひび入り 20 枚の、ひびの外", {"telea_est": t["telea_est"]["mae_clean"]["mean"],
                                         "uncraq": t["uncraq"]["mae_clean"]["mean"]}),
              ("対照: ひびのない 20 枚（全体）", {"telea_est": ctrl["telea_est"]["mean"], "uncraq": ctrl["uncraq"]["mean"]})]
    return bars("ひびでない所をどれだけ変えてしまったか（0〜255 の平均絶対差。0 が理想）",
                "筆の跡などの細部を壊していないかの目安。ひびの外 = 正解マスクを 2 px 広げた外側",
                groups, ["telea_est", "uncraq"], "0〜255 の差", 2.5, 0.5,
                ["Telea は「暗くて細い所」をひびと見なして埋めるので、ひびのない絵でも筆の跡を消してしまう。"])


def speed(cmp) -> str:
    s, b = cmp["seconds_per_image"], cmp["browser"]
    t = cmp["timing"]
    rows = [("Telea＋推定マスク（1 スレッド）", s["telea_est"], COLOR["telea_est"], f"{s['telea_est'] * 1000:.1f} ms"),
            ("Uncraq onnxruntime CPU 2 スレッド", s["ort_2"], COLOR["uncraq"],
             f"{s['ort_2']:.2f} 秒（{t['threads_2']['min']:.2f}〜{t['threads_2']['max']:.2f}）"),
            ("Uncraq onnxruntime CPU 1 スレッド", s["ort_1"], COLOR["uncraq"],
             f"{s['ort_1']:.2f} 秒（{t['threads_1']['min']:.2f}〜{t['threads_1']['max']:.2f}）"),
            ("Uncraq ブラウザ WASM 1 スレッド", s["wasm_1"], COLOR["uncraq"],
             f"{s['wasm_1']:.2f} 秒（{b['seconds']['min']:.2f}〜{b['seconds']['max']:.2f}）")]
    x0, x1, hi = 470, 1100, 12
    sx = lambda v: x0 + (x1 - x0) * v / hi
    out = head("512×512 の 1 枚にかかる時間（秒、10 回の中央値。括弧は最小〜最大）",
               f"Uncraq は 384×384 のタイル {cmp['tiles_per_image']} 枚に分けて処理。モデルの読み込みは含まない。2 CPU のサンドボックス")
    top, step = 190, 110
    bottom = top + step * 3 + 40
    axis(out, sx, 0, hi, 2, top - 40, bottom, "秒")
    for k, (lab, v, c, note) in enumerate(rows):
        y = top + step * k
        out.append(text(x0 - 16, y + 7, lab, 19, INK, "end"))
        out.append(f'<rect x="{x0}" y="{y - 16}" width="{max(2.0, sx(v) - x0):.1f}" height="32" rx="4" fill="{c}">'
                   f'<title>{escape(lab)}: {v:.3f} 秒</title></rect>')
        out.append(text(max(sx(v), x0 + 2) + 10, y + 7, note, 18, INK))
    out.append(text(50, H - 30, f"ブラウザは Chromium {b['chromium']}、ONNX Runtime Web {b['ort_web']}。"
                    f"モデル読み込み込みでは {b['wall_with_load']['median']:.2f} 秒。WebGPU は使っていない", 16, INK2))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def charts(run, out_dir: Path) -> dict[str, str]:
    r = out_dir / "results"
    before = json.loads((r / "before/metrics.json").read_text())
    after = json.loads((r / "after/metrics.json").read_text())
    cmp = json.loads((r / "after/compare.json").read_text())
    return {"psnr": psnr(before, after), "styles": styles(cmp), "clean": clean(cmp, before, after), "speed": speed(cmp)}


if __name__ == "__main__":  # redraw without rerunning: python3 charts.py <repo root> [<out dir>]
    import sys
    root = Path(sys.argv[1])
    src = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "sandbox/out/uncraq-craquelure"
    for name, svg in charts(None, src).items():
        (root / f"content/media/uncraq-craquelure-chart-{name}.svg").write_text(svg)
