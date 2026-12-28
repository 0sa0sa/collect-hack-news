"""Decode-speed benchmark: interleaved runs of one or more dav1d builds.

    python3 bench.py CLIP FRAMES RUNS OUT.json label=/path/to/dav1d [label=...]

For each thread count (1, 2, 4, 8): one warm-up decode per build, then RUNS rounds.
In each round every build decodes the clip once; the order alternates between
rounds (A B, B A, ...) so slow drift of the machine hits every build alike.
Output goes to --muxer null (decode only, nothing written).

Per decode, measured from outside the process: wall time (fps = FRAMES / wall),
and from wait4() rusage: voluntary + involuntary context switches, peak RSS, CPU time.
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time

THREADS = [1, 2, 4, 8]
clip, frames, runs, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
bins = dict(a.split("=", 1) for a in sys.argv[5:])


def once(exe, t):
    t0 = time.perf_counter()
    p = subprocess.Popen([exe, "-i", clip, "--muxer", "null", "--threads", str(t)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = p.stderr.read().decode(errors="replace")
    _, status, ru = os.wait4(p.pid, 0)
    wall = time.perf_counter() - t0
    p.returncode = os.waitstatus_to_exitcode(status)
    done = re.findall(r"Decoded (\d+)/(\d+) frames", err.replace("\r", "\n"))
    if p.returncode or not done or done[-1] != (str(frames), str(frames)):
        sys.exit(f"BENCH FAIL: {exe} threads={t} exit {p.returncode}, progress {done[-1:]}")
    return {"wall_s": round(wall, 4), "fps": round(frames / wall, 2), "vcsw": ru.ru_nvcsw, "ivcsw": ru.ru_nivcsw,
            "maxrss_mb": round(ru.ru_maxrss / 1024, 1), "cpu_s": round(ru.ru_utime + ru.ru_stime, 3)}


def summary(rows):
    def stat(key):
        v = [r[key] for r in rows]
        return {"median": round(statistics.median(v), 2), "min": min(v), "max": max(v)}
    s = {k: stat(k) for k in ("fps", "wall_s", "maxrss_mb", "cpu_s")}
    s["csw"] = {"median": statistics.median([r["vcsw"] + r["ivcsw"] for r in rows]),
                           "min": min(r["vcsw"] + r["ivcsw"] for r in rows),
                           "max": max(r["vcsw"] + r["ivcsw"] for r in rows)}
    return s


res = {"clip": os.path.basename(clip), "frames": frames, "runs": runs, "threads": THREADS,
       "cpu_quota": "docker --cpus 2", "nproc_visible": os.cpu_count(), "builds": {}}
for label in bins:
    res["builds"][label] = {}
print(f"{res['clip']}: {frames} frames, {runs} runs per point, median (min-max)")
for t in THREADS:
    for label, exe in bins.items():
        once(exe, t)  # warm-up
    rows = {label: [] for label in bins}
    order = list(bins.items())
    for i in range(runs):
        for label, exe in (order if i % 2 == 0 else order[::-1]):
            rows[label].append(once(exe, t))
    for label in bins:
        s = summary(rows[label])
        res["builds"][label][str(t)] = {"runs": rows[label], **s}
        print(f"{label} threads={t}: {s['fps']['median']:6.1f} fps ({s['fps']['min']:.1f}-{s['fps']['max']:.1f})"
              f"  ctx-sw {s['csw']['median']:>6.0f}  peak RSS {s['maxrss_mb']['median']:.0f} MB")
json.dump(res, open(out, "w"), indent=2)
print(f"wrote {os.path.basename(out)}: {len(bins)} build(s) x {len(THREADS)} thread counts x {runs} runs")
