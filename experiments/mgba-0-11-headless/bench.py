"""Time whole suite runs: one warm-up, then N timed runs of the same command.

    python3 bench.py LABEL OUT.json RUNS -- cmd ...   (the command must write $SUITE_OUT)

Wall time is measured from outside (process start to exit) the same way for
every tool. Emulated frames come from the tool's own JSON. fps = frames / wall.
"""
import json
import os
import statistics
import subprocess
import sys
import time

label, out, runs = sys.argv[1], sys.argv[2], int(sys.argv[3])
cmd = sys.argv[sys.argv.index("--") + 1:]
res_json = f"/tmp/bench-{label}.json"
env = {**os.environ, "SUITE_OUT": res_json}


def once():
    t0 = time.perf_counter()
    r = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wall = time.perf_counter() - t0
    if r.returncode:
        sys.exit(f"BENCH FAIL: {label} exited {r.returncode}")
    d = json.load(open(res_json))
    return wall, d["frames"], d["passes"], d["total"]


once()  # warm-up (page cache, CPU frequency)
rows = [once() for _ in range(runs)]
if len({(f, p, t) for _, f, p, t in rows}) != 1:
    sys.exit(f"BENCH FAIL: {label} gave different frames/results across runs: {set((f, p, t) for _, f, p, t in rows)}")
walls = [w for w, *_ in rows]
frames = rows[0][1]
fps = [frames / w for w in walls]
summary = {"label": label, "runs": runs, "frames": frames, "passes": rows[0][2], "total": rows[0][3],
           "wall_s": [round(w, 4) for w in walls], "wall_median_s": round(statistics.median(walls), 4),
           "fps_median": round(statistics.median(fps)), "fps_min": round(min(fps)), "fps_max": round(max(fps))}
json.dump(summary, open(out, "w"), indent=2)
print(f"{label}: {runs} runs x {frames} frames, wall median {summary['wall_median_s']:.3f} s, "
      f"{summary['fps_median']} fps (min {summary['fps_min']}, max {summary['fps_max']})")
