"""Result charts for the post, from sandbox/out/kanti-tts-cpu/lab/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/kanti-tts-cpu-chart-<name>.svg. Every number comes from summary.json (after side),
which itself reads the before side's bench/cli/asr/sizes JSON, or from the fpcheck step's output.
"""
import json
import math
import re
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
ORDER = ["espeak", "piper", "kanti"]
COLOR = {"kanti": "#f47230", "espeak": "#257de0", "piper": "#18a999", "ctl": "#9a9a9a"}
NAME = {"kanti": "Kanti Tiny", "espeak": "espeak-ng 1.51", "piper": "Piper lessac-low"}


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def svg(w, h, body, title, sub) -> str:
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
                      f'<rect width="{w}" height="{h}" fill="#ffffff"/>', text(50, 54, title, 28, weight=700),
                      text(50, 88, sub, 17, INK2), *body, "</svg>"]) + "\n"


def log_bars(x0, y0, w, rows, lo, hi, ticks, tfmt, vfmt):
    """Horizontal bars on a log axis. rows: (label, color, median, min, max)."""
    out = []
    lx0, lx1 = math.log10(lo), math.log10(hi)
    X = lambda v: x0 + w * (math.log10(min(max(v, lo), hi)) - lx0) / (lx1 - lx0)
    bh, gap = 40, 18
    ybot = y0 + len(rows) * (bh + gap)
    for t in ticks:
        out.append(f'<line x1="{X(t):.1f}" y1="{y0 - 6}" x2="{X(t):.1f}" y2="{ybot:.1f}" stroke="{GRID}"/>')
        out.append(text(X(t), ybot + 22, tfmt(t), 15, INK2, "middle"))
    for i, (label, color, med, mn, mx) in enumerate(rows):
        y = y0 + i * (bh + gap)
        out.append(f'<rect x="{x0}" y="{y}" width="{X(med) - x0:.1f}" height="{bh}" rx="3" fill="{color}"/>')
        if mn is not None and mx > mn:
            out.append(f'<line x1="{X(mn):.1f}" y1="{y + bh / 2}" x2="{X(mx):.1f}" y2="{y + bh / 2}" stroke="{INK}" stroke-width="1.6"/>')
            for v in (mn, mx):
                out.append(f'<line x1="{X(v):.1f}" y1="{y + 11}" x2="{X(v):.1f}" y2="{y + bh - 11}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(text(x0 - 14, y + 27, label, 18, INK, "end"))
        out.append(text(X(mx if mx is not None else med) + 10, y + 27, vfmt(med), 18, INK, "start", 700))
    return out, ybot


def rtf_chart(s):
    e = s["engines"]
    rows = [(NAME[k], COLOR[k], e[k]["rtf_median"] * 1000, e[k]["rtf_min"] * 1000, e[k]["rtf_max"] * 1000) for k in ORDER]
    body, yb = log_bars(330, 150, 780, rows, 0.1, 300, [0.1, 1, 10, 100], lambda v: f"{v:g} ms",
                        lambda v: f"{v:.1f} ms" if v >= 1 else f"{v:.2f} ms")
    body.append(text(50, yb + 60, "1 秒ぶんの音声を作るのにかかった CPU 時間（= 実時間係数 × 1000）。棒 = 10 回の中央値、線 = 最小〜最大。横軸は対数", 15, INK2))
    body.append(text(50, yb + 84, "どれも taskset -c 0 で 1 コアに固定し、声の読み込みとウォームアップ（5 文）を除いて 100 文を合成した時間", 15, INK2))
    return svg(1280, yb + 110, body, "1 秒の音声を作るのにかかる時間（短いほど速い）",
               "同じ 100 文・同じコンテナ・1 コア。espeak-ng はニューラルではない規則合成")


def wer_chart(s):
    e = s["engines"]
    models = list(e["kanti"]["wer"])
    sets = [("kanti50", "Kanti のテスト文 50"), ("harvard50", "Harvard 文 50")]
    vmax = max(e[k]["wer"][m][st] for k in ORDER for m in models for st, _ in sets) * 1.12
    body = []
    x0, w = 330, 760
    y = 150
    for m in models:
        body.append(text(50, y, f"Whisper {m} で書き起こしたとき", 21, INK, "start", 700))
        y += 20
        for k in ORDER:
            for j, (st, lab) in enumerate(sets):
                v = e[k]["wer"][m][st]
                bh = 22
                body.append(f'<rect x="{x0}" y="{y}" width="{w * v / vmax:.1f}" height="{bh}" rx="3" fill="{COLOR[k]}" '
                            f'fill-opacity="{1 if j == 0 else 0.55}"/>')
                body.append(text(x0 - 14, y + 17, f"{NAME[k]}・{lab}", 16, INK, "end"))
                body.append(text(x0 + w * v / vmax + 8, y + 17, f"{v * 100:.1f}%", 16, INK, "start", 700))
                y += bh + 6
            y += 10
        y += 26
    body.append(text(50, y, "単語誤り率 = (置換 + 脱落 + 挿入) ÷ 正解の単語数。両方を openai-whisper の英語正規化にかけてから数えた。各 1 回の書き起こし（round 1 の WAV）", 15, INK2))
    body.append(text(50, y + 24, "Whisper の聞き取りやすさであって、人の耳での評価ではない。対照: 1 文ずらして採点すると、どれも 100% 前後になる", 15, INK2))
    return svg(1280, y + 50, body, "Whisper が書き起こせなかった単語の割合（低いほど聞き取りやすい）",
               "濃い棒 = Kanti 自身のテスト文、薄い棒 = Kanti と関係のない Harvard 文")


def mem_chart(s):
    e = s["engines"]
    f = s["rss_floors_kb"]
    rows = [(NAME[k], COLOR[k], e[k]["cli_peak_kb_median"] / 1024, min(e[k]["cli_peak_kb_reps"]) / 1024,
             max(e[k]["cli_peak_kb_reps"]) / 1024) for k in ORDER]
    rows += [("対照: python3 -c pass", COLOR["ctl"], f["python"] / 1024, None, None),
             ("対照: /bin/true", COLOR["ctl"], f["true"] / 1024, None, None)]
    body, yb = log_bars(330, 150, 780, rows, 0.5, 500, [0.5, 1, 10, 100, 500], lambda v: f"{v:g} MiB",
                        lambda v: f"{v:.1f} MiB")
    body.append(text(50, yb + 60, "各エンジンの CLI を 1 文ごとに起動し（5 文 × 3 回）、小さな C の親プロセスで wait4 の ru_maxrss を読んだ。", 15, INK2))
    body.append(text(50, yb + 84, "棒 = 3 回それぞれの 5 文中の最大の中央値。Piper は Python の CLI なので、インタプリタの分も入る", 15, INK2))
    return svg(1280, yb + 110, body, "1 文を読み上げるコマンドの最大メモリ（ピーク RSS、少ないほど軽い）", "横軸は対数。1 MiB = 1,048,576 バイト")


def size_chart(s):
    e = s["engines"]
    rows = [(NAME[k], COLOR[k], e[k]["disk_bytes"] / 1e6, None, None) for k in ORDER]
    body, yb = log_bars(330, 150, 780, rows, 0.1, 1000, [0.1, 1, 10, 100, 1000], lambda v: f"{v:g} MB",
                        lambda v: f"{v:.2f} MB" if v < 10 else f"{v:.0f} MB")
    body.append(text(50, yb + 60, "Kanti = strip した CLI 1 本（声・辞書・規則を含む、arm64 Linux）。espeak-ng = CLI + 共有ライブラリ + 英語のデータ。", 15, INK2))
    body.append(text(50, yb + 84, "Piper = 声のモデル（ONNX）+ onnxruntime + numpy + piper_tts のパッケージ（Python 本体は数えていない）", 15, INK2))
    return svg(1280, yb + 110, body, "英語を話すのに要るファイルの大きさ（小さいほど軽い）", "横軸は対数")


def det_chart(s, fp):
    e = s["engines"]
    body = []
    x0, w, y = 430, 640, 150
    items = [(f"{NAME[k]}: 10 回とも同じ WAV", COLOR[k], e[k]["identical_lines"], 100) for k in ORDER]
    items += [(f"Kanti 公式テスト（{k}）", COLOR["kanti"] if k.endswith("off") else COLOR["ctl"], v, 50) for k, v in fp]
    for lab, col, v, n in items:
        body.append(f'<rect x="{x0}" y="{y}" width="{w}" height="38" rx="3" fill="#f2f2f2"/>')
        body.append(f'<rect x="{x0}" y="{y}" width="{w * v / n:.1f}" height="38" rx="3" fill="{col}"/>')
        body.append(text(x0 - 14, y + 25, lab, 17, INK, "end"))
        body.append(text(x0 + w + 12, y + 25, f"{v} / {n}", 18, INK, "start", 700))
        y += 56
    body.append(text(50, y + 20, "上 3 本: 100 文 × 10 回で、WAV の SHA-256 が 10 回とも一致した文の数。", 15, INK2))
    body.append(text(50, y + 44, "下 2 本: Kanti の test/expected.txt（作者の環境で出したサンプル数とチェックサム）と一致した文の数。fast は積和の融合だけを許したビルド", 15, INK2))
    return svg(1280, y + 70, body, "同じ文から、毎回まったく同じ音が出るか", "ビット単位の一致。Piper の声（VITS）は既定で合成のたびに乱数のゆらぎを入れる")


def charts(run, out_dir: Path) -> dict[str, str]:
    s = json.loads((out_dir / "lab/results/after/summary.json").read_text())
    out = next(st.output for st in run.side("after").steps if "fpcheck" in st.cmd)
    fp = [(f"-ffp-contract={m.group(1)}", int(m.group(2))) for m in re.finditer(r"-ffp-contract=(\w+): (\d+) of 50", out)]
    assert len(fp) == 2, out
    return {"rtf": rtf_chart(s), "wer": wer_chart(s), "memory": mem_chart(s), "size": size_chart(s), "determinism": det_chart(s, fp)}
