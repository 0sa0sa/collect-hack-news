"""Result charts for the post, from sandbox/out/bamboui-memory/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/bamboui-memory-chart-<name>.svg. Medians of 10 runs per app
(fresh process each), min-max as whiskers where shown.
"""
import json
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
APP = {"egui": "#257de0", "bamboui": "#18a999"}
PART = [("lavapipe_llvm", "lavapipe + LLVM のコード（ソフトウェア Vulkan）", "#9a9a9a"),
        ("device_memfd", "lavapipe の「GPU メモリ」（memfd、実 GPU なら VRAM 側）", "#c9c9c9"),
        ("app", "アプリ本体のコード（egui のバイナリ / libbamboo.so）", "#257de0"),
        ("other_files", "そのほかの共有ライブラリ・ファイル", "#b9d3f0"),
        ("anon_heap_stack", "ヒープ・スタックなど（匿名メモリ）", "#f47230")]


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def svg(w, h, body, title, sub) -> str:
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
                      f'<rect width="{w}" height="{h}" fill="#ffffff"/>', text(50, 54, title, 28, weight=700),
                      text(50, 88, sub, 17, INK2), *body, "</svg>"]) + "\n"


def memory_chart(res) -> str:
    rows = [("egui", "egui", res["egui"]), ("BamboUI", "bamboui", res["bamboui"]),
            ("BamboUI（対照: ICD 絞り込み off）", "bamboui", res["bamboui-icd0"])]
    x0, w, y0, bh, gap = 420, 720, 170, 48, 40
    vmax = max(r[2]["summary"]["rss_max_mib"]["max"] for r in rows) * 1.12
    X = lambda v: x0 + w * v / vmax
    body = []
    ybot = y0 + len(rows) * (bh + gap) - gap
    for t in range(0, int(vmax) + 1, 20):
        body.append(f'<line x1="{X(t):.1f}" y1="{y0 - 10}" x2="{X(t):.1f}" y2="{ybot + 6}" stroke="{GRID}"/>')
        body.append(text(X(t), ybot + 30, f"{t}", 15, INK2, "middle"))
    body.append(text(x0 + w / 2, ybot + 54, "MiB（アニメーション中の RSS の内訳、10 回の中央値）", 15, INK2, "middle"))
    claim = 40
    body.append(f'<line x1="{X(claim):.1f}" y1="{y0 - 34}" x2="{X(claim):.1f}" y2="{ybot + 6}" stroke="#c0392b" stroke-width="2" stroke-dasharray="6 5"/>')
    body.append(text(X(claim) + 8, y0 - 18, "サイトの主張「40 MiB 未満」", 16, "#c0392b"))
    for i, (label, _, r) in enumerate(rows):
        y = y0 + i * (bh + gap)
        s = r["summary"]
        xa = x0
        for key, _, color in PART:
            v = s[f"rss_{key}_mib"]["median"]
            body.append(f'<rect x="{xa:.1f}" y="{y}" width="{X(v) - x0:.1f}" height="{bh}" fill="{color}"/>')
            xa += X(v) - x0
        body.append(text(x0 - 14, y + 31, label, 18, INK, "end"))
        body.append(text(xa + 10, y + 31, f"RSS 最大 {s['rss_max_mib']['median']:g} MiB", 18, INK, "start", 700))
    ly = ybot + 90
    for j, (_, name, color) in enumerate(PART):
        lx = 50 + (j % 2) * 610
        yy = ly + (j // 2) * 32
        body.append(f'<rect x="{lx}" y="{yy - 15}" width="18" height="18" rx="3" fill="{color}"/>')
        body.append(text(lx + 28, yy, name, 16))
    body.append(text(50, ly + 112, "内訳は計測の終わりに /proc/<pid>/smaps を対応ファイルごとに足したもの（同じ時点の RSS）。帯の合計は最大値とわずかにずれる", 14, INK2))
    return svg(1280, ly + 140, body, "GPU なし（lavapipe）では、BamboUI のほうが egui より RSS が大きかった",
               "Xvfb + lavapipe、2 CPU / 2 GB のサンドボックス、同じダッシュボード画面を 60 Hz で動かした。灰色の 2 本はソフトウェア Vulkan の分")


def bars(body, x0, y0, w, rows, vmax, unit, step):
    bh, gap = 40, 26
    ybot = y0 + len(rows) * (bh + gap) - gap
    X = lambda v: x0 + w * v / vmax
    t = 0
    while t <= vmax:
        body.append(f'<line x1="{X(t):.1f}" y1="{y0 - 8}" x2="{X(t):.1f}" y2="{ybot + 6}" stroke="{GRID}"/>')
        body.append(text(X(t), ybot + 28, f"{t:g}", 14, INK2, "middle"))
        t += step
    for i, (label, color, s) in enumerate(rows):
        y = y0 + i * (bh + gap)
        body.append(f'<rect x="{x0}" y="{y}" width="{X(s["median"]) - x0:.1f}" height="{bh}" rx="3" fill="{color}"/>')
        body.append(f'<line x1="{X(s["min"]):.1f}" y1="{y + bh / 2}" x2="{X(s["max"]):.1f}" y2="{y + bh / 2}" stroke="{INK}" stroke-width="1.6"/>')
        for v in (s["min"], s["max"]):
            body.append(f'<line x1="{X(v):.1f}" y1="{y + 10}" x2="{X(v):.1f}" y2="{y + bh - 10}" stroke="{INK}" stroke-width="1.6"/>')
        body.append(text(x0 - 12, y + 27, label, 17, INK, "end"))
        body.append(text(X(s["max"]) + 10, y + 27, f"{s['median']:g} {unit}", 17, INK, "start", 700))
    return ybot


def cpu_chart(res) -> str:
    e, b = res["egui"]["summary"], res["bamboui"]["summary"]
    body = []
    panels = [("CPU 使用率（1 コア = 100%）", "cpu_pct", "%", 50),
              ("画面に出たフレームの間隔の中央値", "frame_ms_median", "ms", 5),
              ("同 99 パーセンタイル（引っかかりの目安）", "frame_ms_p99", "ms", 10),
              ("起動から最初の描画関数まで", "first_render_ms", "ms", 10)]
    y = 150
    for title, key, unit, step in panels:
        body.append(text(50, y - 18, title, 19, weight=700))
        vmax = max(e[key]["max"], b[key]["max"]) * 1.25
        ybot = bars(body, 300, y, 820, [("egui", APP["egui"], e[key]), ("BamboUI", APP["bamboui"], b[key])], vmax, unit, step)
        y = ybot + 90
    body.append(text(50, y - 30, "棒 = 10 回の中央値、線 = 最小〜最大。フレーム間隔は X サーバーの DAMAGE 通知から外側で測った（60 Hz なら 16.7 ms）", 14, INK2))
    return svg(1280, y, body, "CPU とフレーム: 同じ画面を回すコストはどちらが軽いか",
               "lavapipe はピクセルを CPU で描くので、ここでの CPU にはレンダリングそのものが入る")


def charts(run, out_dir: Path) -> dict[str, str]:
    r = out_dir / "results"
    res = {n: json.loads((r / f"{n}.json").read_text()) for n in ("egui", "bamboui", "bamboui-icd0")}
    return {"memory": memory_chart(res), "cpu": cpu_chart(res)}
