"""Shaping time and peak memory against session length.

    python3 lab/bench.py --reps 20 --mem-reps 5 --out results/after/bench.json

Sessions of 1, 5, 10, 20, 40 commands (workload.LENGTHS), two workloads: `mixed` (the 10 commands of
workload.py, repeated) and `true` (the cheapest command, repeated). Control: the identical text shaped
with FreeMono (GNU FreeFont, an ordinary monospace font with no shell in it).
Time: hb.shape() only, after one warm-up shape, median and min-max of --reps shapes per point. Rounds are
interleaved (every point once, then again) so slow drift spreads over all points.
Memory: a fresh Python process per sample (uharfbuzz already imported) records VmRSS, loads the font,
shapes once, and reports how much its peak resident memory (VmHWM) rose above the RSS before loading.
"0 commands" = load the font, shape nothing (the baseline). Python's own ~50 MB is not counted.
"""
import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import uharfbuzz as hb

from sv import FONT, Shell, broken, session_text
from workload import LENGTHS, session

CONTROL = "/usr/share/fonts/truetype/freefont/FreeMono.ttf"
WORKLOADS = {"mixed": session, "true": lambda n: ["true"] * n}

CHILD = r"""
import sys, uharfbuzz as hb
def kb(key):
    for line in open("/proc/self/status"):
        if line.startswith(key + ":"):
            return int(line.split()[1])
text = open(sys.argv[2]).read()
r0, h0 = kb("VmRSS"), kb("VmHWM")
font = hb.Font(hb.Face(hb.Blob.from_file_path(sys.argv[1])))
buf = hb.Buffer(); buf.add_str(text or "x"); buf.guess_segment_properties()
if text:
    hb.shape(font, buf, {})
print(r0, h0, kb("VmRSS"), kb("VmHWM"))
"""


def shaper(path):
    font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))

    def shape(text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        t = time.perf_counter()
        hb.shape(font, buf, {})
        return (time.perf_counter() - t) * 1000

    return shape


def summary(xs):
    return {"median": round(statistics.median(xs), 4), "min": round(min(xs), 4), "max": round(max(xs), 4), "n": len(xs)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--mem-reps", type=int, default=5)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    fonts = {"shellvetica": shaper(FONT), "freemono": shaper(CONTROL)}
    sh = Shell()
    points = [(w, n) for w in WORKLOADS for n in LENGTHS]
    texts = {p: session_text(WORKLOADS[p[0]](p[1])) for p in points}
    status = {}
    for w, n in points:
        scr, _ = sh.run(WORKLOADS[w](n))
        status[(w, n)] = broken(scr, n)
    for f in fonts.values():
        f("$ echo warm-up \\")
    times = {(f, w, n): [] for f in fonts for w, n in points}
    for _ in range(a.reps):
        for f, shape in fonts.items():
            for w, n in points:
                times[(f, w, n)].append(shape(texts[(w, n)]))
    rows = []
    for (f, w, n), xs in times.items():
        s = summary(xs)
        rows.append({"font": f, "workload": w, "commands": n, "chars": len(texts[(w, n)]), "ms": s,
                     "broken": status[(w, n)] if f == "shellvetica" else None})
        print(f"time {f:11s} {w:5s} {n:2d} commands: median {s['median']:9.4f} ms (min {s['min']}, max {s['max']})"
              + (f"  [{status[(w, n)]}]" if f == "shellvetica" and status[(w, n)] else ""))
    mem = []
    tmp = Path("/tmp/bench-text.txt")
    for f, path in (("shellvetica", FONT), ("freemono", CONTROL)):
        for n in [0] + LENGTHS:
            tmp.write_text(texts[("mixed", n)] if n else "")
            rise, raw = [], []
            for _ in range(a.mem_reps):
                out = subprocess.run([sys.executable, "-c", CHILD, path, str(tmp)], capture_output=True, text=True, check=True)
                r0, h0, r1, h1 = map(int, out.stdout.split())
                raw.append({"rss_before_kb": r0, "hwm_before_kb": h0, "rss_after_kb": r1, "hwm_after_kb": h1})
                rise.append((h1 - r0) / 1024)
            s = summary(rise)
            mem.append({"font": f, "workload": "mixed", "commands": n, "rise_mb": s, "samples": raw})
            print(f"peak RSS rise {f:11s} {n:2d} commands: median {s['median']:.2f} MB (min {s['min']}, max {s['max']})")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"reps": a.reps, "mem_reps": a.mem_reps, "font_bytes": Path(FONT).stat().st_size,
                                       "control": CONTROL, "time": rows, "memory": mem}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
