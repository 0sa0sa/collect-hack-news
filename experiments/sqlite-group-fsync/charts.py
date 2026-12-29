"""Result charts for the post, from sandbox/out/sqlite-group-fsync/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/sqlite-group-fsync-chart-<name>.svg. Bars = median of 10 interleaved runs,
whiskers = min-max. commit/batch come from the before side, group/nowait from the after side.
"""
import json
import math
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"
MODES = ["commit", "batch", "group", "nowait"]
COLOR = {"commit": "#257de0", "batch": "#18a999", "group": "#f47230", "nowait": "#9a9a9a"}
LABEL = {"commit": "commit（FULL・1 書き込み 1 fsync）", "batch": "batch（FULL・まとめ書き）",
         "group": "group（NORMAL + group fsync）", "nowait": "nowait（NORMAL・待たない／対照）"}


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def svg(w, h, body, title, sub) -> str:
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">',
                      f'<rect width="{w}" height="{h}" fill="#ffffff"/>', text(50, 54, title, 28, weight=700),
                      text(50, 88, sub, 17, INK2), *body, "</svg>"]) + "\n"


def cond(res, side, d, join, mode):
    return res[f"bench-{side}-d{d}"]["conditions"][f"{join}/{mode}"]


def side_of(mode):
    return "before" if mode == "commit" else "after"  # batch: the after side's interleaved rerun


def fmt_ms(v):
    return f"{v / 1000:.2f} s" if v >= 1000 else f"{v:.1f} ms"


def log_bars(x0, y0, w, rows, lo, hi, ticks, fmt, vfmt=None):
    vfmt = vfmt or fmt
    """Horizontal bars on a log axis. rows: (label, color, stat)."""
    out = []
    lx0, lx1 = math.log10(lo), math.log10(hi)
    X = lambda v: x0 + w * (math.log10(max(v, lo)) - lx0) / (lx1 - lx0)
    bh, gap = 34, 16
    ybot = y0 + len(rows) * (bh + gap)
    for t in ticks:
        out.append(f'<line x1="{X(t):.1f}" y1="{y0 - 6}" x2="{X(t):.1f}" y2="{ybot:.1f}" stroke="{GRID}"/>')
        out.append(text(X(t), ybot + 22, fmt(t), 15, INK2, "middle"))
    for i, (label, color, s) in enumerate(rows):
        y = y0 + i * (bh + gap)
        out.append(f'<rect x="{x0}" y="{y}" width="{X(s["median"]) - x0:.1f}" height="{bh}" rx="3" fill="{color}"/>')
        out.append(f'<line x1="{X(s["min"]):.1f}" y1="{y + bh / 2}" x2="{X(s["max"]):.1f}" y2="{y + bh / 2}" stroke="{INK}" stroke-width="1.6"/>')
        for v in (s["min"], s["max"]):
            out.append(f'<line x1="{X(v):.1f}" y1="{y + 9}" x2="{X(v):.1f}" y2="{y + bh - 9}" stroke="{INK}" stroke-width="1.6"/>')
        out.append(text(x0 - 12, y + 23, label, 17, INK, "end"))
        out.append(text(X(s["max"]) + 10, y + 23, vfmt(s["median"]), 17, INK, "start", 700))
    return out


def wall_chart(res, join, title, sub):
    body = []
    for k, (d, name) in enumerate(((0, "fsync そのまま（この VM で中央値 {p0} ms）"), (2400, "fsync ごとに 2.4 ms を足す（中央値 {p1} ms）"))):
        y0 = 150 + k * 300
        body.append(text(50, y0 - 22, name.format(p0=res["p0"], p1=res["p1"]), 21, weight=700))
        rows = [(m, COLOR[m], cond(res, side_of(m), d, join, m)["wall_ms"]) for m in MODES]
        body += log_bars(360, y0, 760, rows, 3, 20000, [3, 10, 30, 100, 300, 1000, 3000, 10000], lambda v: f"{v:,} ms" if v < 1000 else f"{v / 1000:g} s", fmt_ms)
    body.append(text(50, 760, "棒 = 中央値、線 = 最小〜最大（各 10 回、方式を交互に実行）。横軸は対数。commit は before 側、ほかは after 側の測定", 15, INK2))
    return svg(1280, 790, body, title, sub)


def fsync_chart(res):
    body = []
    y0 = 160
    rows = [(m, COLOR[m], cond(res, side_of(m), 2400, "sequential", m)["fsync_total"]) for m in MODES]
    body.append(text(50, y0 - 24, "1 回の実行（500 子 + 親の記録 = 論理トランザクション 1,503 個）での fsync / fdatasync の回数", 20, weight=700))
    body += log_bars(360, y0, 760, rows, 3, 3000, [3, 10, 30, 100, 300, 1000, 3000], lambda v: f"{v:,.0f}")
    y1 = 440
    rows = [(m, COLOR[m], cond(res, side_of(m), 2400, "sequential", m)["physical_commits"]) for m in MODES]
    body.append(text(50, y1 - 24, "物理コミット（SQLite の COMMIT）の回数", 20, weight=700))
    body += log_bars(360, y1, 760, rows, 3, 3000, [3, 10, 30, 100, 300, 1000, 3000], lambda v: f"{v:,.0f}")
    body.append(text(50, 730, "LD_PRELOAD シムで libc の fsync / fdatasync を数えた（WAL 以外の、起動・チェックポイント時の同期も含む）。中央値、線 = 最小〜最大", 15, INK2))
    return svg(1280, 760, body, "group は物理コミットの数が batch とほぼ同じでも、fsync を数十回に減らす",
               "fsync 遅延 2.4 ms・親が応答を 1 件ずつ記録する条件。横軸は対数")


def ratio_chart(res):
    s = res["summary"]["speed"]
    items = [("d0/none", "応答を記録しない・fsync そのまま"), ("d2400/none", "応答を記録しない・+2.4 ms"),
             ("d0/sequential", "応答を 1 件ずつ記録・fsync そのまま"), ("d2400/sequential", "応答を 1 件ずつ記録・+2.4 ms")]
    vmax = max(s[k]["batch_over_group"] for k, _ in items) * 1.15
    x0, w, y0, bh, gap = 470, 680, 150, 46, 34
    body = []
    for v in range(0, int(vmax) + 1, 5 if vmax > 15 else 1):
        x = x0 + w * v / vmax
        body.append(f'<line x1="{x:.1f}" y1="{y0 - 8}" x2="{x:.1f}" y2="{y0 + 4 * (bh + gap)}" stroke="{INK if v == 1 else GRID}"/>')
        body.append(text(x, y0 + 4 * (bh + gap) + 24, f"{v}×", 15, INK2, "middle"))
    for i, (k, lab) in enumerate(items):
        y = y0 + i * (bh + gap)
        r = s[k]["batch_over_group"]
        body.append(f'<rect x="{x0}" y="{y}" width="{w * r / vmax:.1f}" height="{bh}" rx="3" fill="{COLOR["group"]}"/>')
        body.append(text(x0 - 14, y + 30, lab, 18, INK, "end"))
        body.append(text(x0 + w * r / vmax + 10, y + 30, f"{r:.1f} 倍", 19, INK, "start", 700))
    body.append(text(50, 520, "倍率 = batch の所要時間の中央値 ÷ group の所要時間の中央値（同じ after 側で交互に 10 回ずつ）", 15, INK2))
    return svg(1280, 550, body, "group fsync の効き目は、fsync の重さと「順番待ちの書き込み」の有無で決まる",
               "batch（FULL のまとめ書き）に対して group が何倍速いか")


def crash_chart(res):
    t = res["summary"]["crash"]
    body = []
    x0, y0, rowh = 50, 150, 64
    cols = [(330, "外に見せた記録（ack）"), (620, "プロセスの強制終了（実測）"), (950, "電源断のモデル")]
    for x, h in cols:
        body.append(text(x, y0, h, 19, INK, "middle", 700))
    for i, m in enumerate(MODES):
        y = y0 + 30 + i * rowh
        body.append(f'<rect x="{x0}" y="{y}" width="1180" height="{rowh - 8}" rx="6" fill="{"#fff4ec" if m == "group" else "#f7f7f7"}"/>')
        body.append(f'<rect x="{x0 + 14}" y="{y + 18}" width="20" height="20" rx="4" fill="{COLOR[m]}"/>')
        body.append(text(x0 + 46, y + 35, m, 20, INK, "start", 700))
        tt = t[m]
        body.append(text(330, y + 35, f"{tt['acks']:,} 件（{tt['trials']} 回）", 19, INK, "middle"))
        for x, key in ((620, "lost_process_crash"), (950, "lost_power_loss_model")):
            lost = tt[key]
            body.append(text(x, y + 35, "失われたもの 0 件" if lost == 0 else f"{lost:,} 件が消えた", 20,
                             INK if lost == 0 else "#c0392b", "middle", 700))
    body.append(text(50, y0 + 30 + 4 * rowh + 30, "電源断のモデル = WAL を「最後に完了した fsync の開始時点の長さ」まで切り詰めてから開き直す。"
                     "本物の電源断・ディスクのキャッシュの嘘は試せていない", 15, INK2))
    return svg(1280, y0 + 30 + 4 * rowh + 60, body, "実行の途中で kill -9 して、外に見せた記録が DB に残っているか",
               "fsync 遅延 2.4 ms、親が応答を 1 件ずつ記録、ランダムな時点（20〜80%）で SIGKILL")


def charts(run, out_dir: Path) -> dict[str, str]:
    r = out_dir / "results"
    res = {p.stem: json.loads(p.read_text()) for p in r.glob("bench-*.json")}
    res["summary"] = json.loads((r / "summary.json").read_text())
    probe = res["summary"]["fdatasync_probe_ms_median"]
    res["p0"], res["p1"] = f"{probe['0']:.1f}", f"{probe['2400']:.1f}"
    return {
        "wall": wall_chart(res, "sequential", "500 並列ファンアウトが終わるまでの時間（短いほど速い）",
                           "親ワークフローが応答を 1 件ずつ自分の履歴に記録する条件（この実験の主条件）"),
        "wall-nojoin": wall_chart(res, "none", "同じ計測で、親が応答を記録しない条件（短いほど速い）",
                                  "順番待ちの書き込みがないと、batch だけでほとんど追いつく"),
        "fsyncs": fsync_chart(res),
        "ratio": ratio_chart(res),
        "crash": crash_chart(res),
    }
