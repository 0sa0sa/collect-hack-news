"""Result charts for the post, from sandbox/out/umber-finch-check/results/.

Called by `digest term` as charts(run, out_dir) -> {name: svg}; written to
content/media/umber-finch-check-chart-<name>.svg.
"""
import json
import math
import random
from html import escape
from pathlib import Path

FONT = 'font-family="Noto Sans CJK JP, sans-serif"'
MONO = 'font-family="DejaVu Sans Mono, Menlo, monospace"'
INK, INK2, GRID, SURF, MUTE = "#191919", "#666666", "#e5e5e5", "#ffffff", "#c8c8c8"
BLUE, ORANGE, GREEN = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3, fixed order
W, H = 1280, 720


def load(out: Path, side: str, name: str) -> dict:
    return json.loads((out / "results" / side / f"{name}.json").read_text())


def text(x, y, s, size=20, fill=INK, anchor="start", weight=400, font=FONT) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" {font} font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(s))}</text>')


def rect(x, y, w, h, fill, rx=4) -> str:
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"/>'


def head(title: str, sub: str) -> list[str]:
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">', rect(0, 0, W, H, SURF, 0),
            text(50, 58, title, 32, weight=700), text(50, 94, sub, 19, INK2)]


STAGE = {"none": "痕跡なし", "started": "開始", "activated": "起動", "ran": "受理まで",
         "unclear": "対照: 不明", "could-not-check": "対照: 調べられない"}


def matrix(out: Path) -> str:
    d = load(out, "before", "matrix")
    o = head(f"README の表どおりの判定: 4 段階 × 5 通りで {d['match']}/{d['total']} 一致",
             "合成した偽フォルダ 1 個につき 1 回実行。青 = 想定どおりの終了コードと RESULT、橙 = 不一致")
    x0, cw, top, rh = 260, 196, 140, 82
    for i, stage in enumerate(STAGE):
        rows = [c for c in d["cases"] if c["stage"] == stage]
        y = top + i * rh
        o.append(text(x0 - 20, y + 40, STAGE[stage], 20, INK, "end", 700))
        o.append(text(x0 - 20, y + 62, f"exit {rows[0]['exit']}", 15, INK2, "end"))
        for j, c in enumerate(rows):
            x = x0 + j * cw
            o.append(rect(x, y + 6, cw - 6, rh - 12, BLUE if c["ok"] else ORANGE))
            o.append(text(x + (cw - 6) / 2, y + 36, "一致" if c["ok"] else "不一致", 17, SURF, "middle", 700))
            o.append(text(x + (cw - 6) / 2, y + 58, c["label"], 13, SURF, "middle"))
    leaks = sum(c["leaks_fake_value"] for c in d["cases"])
    o.append(text(50, H - 30, f"偽の記録に入れた値（FAKE-…）を出力に表示した回数: {leaks} 回（{len(d['cases'])} 件中）", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


VERD = {"activated": ("起動（IT WAS ACTIVATED）", BLUE), "no-trace-covered": ("痕跡なし・たぶん動いていない", ORANGE),
        "no-trace-uncovered": ("痕跡なし・ログが足りない", MUTE)}


def trim(out: Path) -> str:
    d = load(out, "after", "trim")
    o = head("ログを古い方から削ると、判定はどう変わるか",
             "28 日分の合成ログ。▼ = umber-finch の行の位置。記録ファイルを消した場面（上 3 段）と残した場面（下 3 段）")
    levels = d["levels"]
    x0, x1, top, rh = 330, 1220, 160, 66
    cw = (x1 - x0) / len(levels)
    rows = [(s, sc) for sc in ("logs-only", "records-kept") for s in d["seeds"]]
    for i, (seed, sc) in enumerate(rows):
        runs = {r["trim_pct"]: r for r in d["runs"] if r["seed"] == seed and r["scenario"] == sc}
        y = top + i * rh + (24 if sc == "records-kept" else 0)
        r0 = runs[0]
        o.append(text(x0 - 16, y + 30, f"{'記録なし' if sc == 'logs-only' else '記録あり'}・12/{r0['event_day']:02d} に起動",
                      18, INK, "end", 700 if sc == "logs-only" else 400))
        for j, p in enumerate(levels):
            o.append(rect(x0 + j * cw + 1, y + 6, cw - 2, rh - 16, VERD[runs[p]["verdict"]][1], 3))
        xe = x0 + cw * r0["event_at_pct"] / (levels[1] - levels[0]) + cw / 2  # level L sits at cell L/step
        o.append(f'<path d="M{xe - 8:.1f},{y - 2:.1f} L{xe + 8:.1f},{y - 2:.1f} L{xe:.1f},{y + 8:.1f} z" fill="{INK}"/>')
    yb = top + len(rows) * rh + 34
    for j, p in enumerate(levels):
        if p % 10 == 0:
            o.append(text(x0 + j * cw + cw / 2, yb, f"{p}", 15, INK2, "middle"))
    o.append(text((x0 + x1) / 2, yb + 26, "削ったログの割合（%、古い方から）", 17, INK2, "middle"))
    lx = 60
    for k, (label, color) in VERD.items():
        o.append(rect(lx, H - 46, 22, 22, color, 3) + text(lx + 30, H - 28, label, 17))
        lx += 360
    o.append("</svg>")
    return "\n".join(o)


def formats(out: Path) -> str:
    d = load(out, "before", "matrix")["formats"]
    o = head("同じ「worker forked」行を、書き方だけ変えて読ませる",
             "スクリプトの正規表現が前提にする形を試すもので、Claude Desktop が実際に書く形ではない")
    top, rh = 150, 72
    for i, f in enumerate(d):
        y = top + i * rh
        ok = f["detected"]
        o.append(rect(50, y, 150, rh - 14, BLUE if ok else ORANGE))
        o.append(text(125, y + 37, "検出" if ok else "見逃し", 20, SURF, "middle", 700))
        o.append(text(220, y + 24, f["label"], 18, INK, weight=700))
        o.append(text(220, y + 50, f["line"], 17, INK2, font=MONO))
    o.append("</svg>")
    return "\n".join(o)


def syscalls(out: Path) -> str:
    d = load(out, "after", "trace")
    jp = {"ran: records 1+2+3, app with module": "検出: 記録 1+2+3 とモジュール入り app",
          "activated: line in a gzipped log": "検出: gzip 済みログに起動の行",
          "28-day log, trimmed 0%": "検出: 28 日分のログ"}
    rows = [(jp.get(r["label"], r["label"]), r) for r in d["runs"]] + [("基準: python3 -I -c pass", d["baseline"]),
                                                    ("対照: わざと通信・書き込み・起動", d["control"])]
    cols = [("network", "通信系"), ("open_for_write", "書き込みで open"), ("fs_change", "削除・改名など"),
            ("execve", "新しいプロセス"), ("syscalls", "システムコール総数")]
    o = head("strace で数えたシステムコール（--network none）",
             "「新しいプロセス」は python 自身の起動 1 回を引いた数。橙 = 0 でない値")
    x0, cw, top, rh = 470, 150, 170, 84
    for j, (_, label) in enumerate(cols):
        o.append(text(x0 + j * cw + cw / 2, top - 16, label, 16, INK2, "middle"))
    for i, (label, r) in enumerate(rows):
        y = top + i * rh
        o.append(text(x0 - 20, y + 42, label, 17, INK, "end", 700 if i < 3 else 400))
        for j, (key, _) in enumerate(cols):
            v = r[key] - 1 if key == "execve" else r[key]
            hot = key != "syscalls" and v != 0
            o.append(rect(x0 + j * cw + 4, y + 6, cw - 8, rh - 14, ORANGE if hot else "#f2f2f2"))
            o.append(text(x0 + j * cw + cw / 2, y + 50, v, 24, SURF if hot else INK, "middle", 700))
    o.append(text(50, H - 26, "書き込み先は 3 回とも標準出力のパイプ 1 回だけ（結果の表示）", 18, INK2))
    o.append("</svg>")
    return "\n".join(o)


def timing(out: Path) -> str:
    d = load(out, "after", "timing")
    lo, hi = 2, 1000
    x0, x1 = 420, 1080

    def sx(v):
        return x0 + (x1 - x0) * (math.log10(max(v, lo)) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    o = head("1 回の実行時間（ms、対数目盛）", f"プロセス起動から終了まで。点 = 1 回（{d['reps']} 回）、縦線 = 中央値")
    top, step = 170, 110
    names = {"small: records 1+2+3": "小さい偽フォルダ", "28-day log": "28 日分のログ",
             "20 MB log": "20 MB のログ", "control: python3 -I -c pass": "対照: Python の起動だけ"}
    bottom = top + step * len(d["runs"]) - 30
    for v in (2, 5, 10, 20, 50, 100, 200, 500, 1000):
        o.append(f'<line x1="{sx(v):.1f}" y1="{top - 30}" x2="{sx(v):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        o.append(text(sx(v), bottom + 26, f"{v}", 16, INK2, "middle"))
    o.append(text((x0 + x1) / 2, bottom + 54, "ms", 17, INK2, "middle"))
    rng = random.Random(1)
    for i, r in enumerate(d["runs"]):
        y = top + step * i + 20
        color = GREEN if r["label"].startswith("control") else BLUE
        o.append(text(x0 - 20, y + 6, names.get(r["label"], r["label"]), 19, INK, "end"))
        o.append(text(x0 - 20, y + 30, f"{r['bytes']:,} バイト" if r["bytes"] else "", 15, INK2, "end"))
        for v in r["reps"]:
            o.append(f'<circle cx="{sx(v):.1f}" cy="{y + rng.uniform(-14, 14):.1f}" r="6" fill="{color}" '
                     f'fill-opacity="0.8" stroke="{SURF}" stroke-width="2"/>')
        m = r["ms"]["median"]
        o.append(f'<line x1="{sx(m):.1f}" y1="{y - 26}" x2="{sx(m):.1f}" y2="{y + 26}" stroke="{INK}" stroke-width="3"/>')
        o.append(text(1100, y + 6, f"{m:.1f} ms", 19, INK, weight=700))
        o.append(text(1100, y + 30, f"{r['ms']['min']:.1f}–{r['ms']['max']:.1f}", 15, INK2))
    o.append("</svg>")
    return "\n".join(o)


def charts(run, out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    return {"matrix": matrix(out), "trim": trim(out), "formats": formats(out), "syscalls": syscalls(out),
            "timing": timing(out)}
