"""Speed and memory of one detector.  python3 bench.py bow|neural

cli:     the authors' predict.py on sample.txt, 1 warm-up + 5 runs; wall time and peak RSS of the process
latency: model already in memory, the same 20 texts of the matched set one at a time, 1 warm-up + 5 passes
"""
import json
import os
import re
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

import score

model = sys.argv[1]
WS = Path.cwd()
env = {**os.environ, "PYTHONPATH": "/work/cache/py"}
cmd = [sys.executable, "/work/cache/wb/predict.py", "--model", model, "--device", "cpu", "--cache-dir",
       str(score.MODELS), "--file", str(WS / "sample.txt")]
wall, rss = [], []
for i in range(6):
    t = time.perf_counter()
    r = subprocess.Popen(cmd, cwd="/work/cache/tok", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = r.stdout.read()
    _, code, ru = os.wait4(r.pid, 0)
    dt = time.perf_counter() - t
    if code or "P(AI)" not in out or "Downloading" in out:
        sys.exit(f"BENCH FAILED: exit {code}\n{out[-400:]}")
    if i:
        wall.append(dt)
        rss.append(ru.ru_maxrss / 1024)
print(out.strip())

rows = [r for r in score.eval_rows() if r["paired"]][::100]
texts = [score.norm(r["text"]) for r in rows]
if model == "bow":
    import joblib
    pipe = joblib.load(score.MODELS / "v0.3.1/v3_r1_bow.joblib")
    one = lambda t: pipe.predict_proba([t])
else:
    run = score.load_neural()
    one = lambda t: run([t])
ms = []
for rep in range(6):
    for j, t in enumerate(texts):
        a = time.perf_counter()
        one(t)
        if rep:
            ms.append((j, 1000 * (time.perf_counter() - a)))
per_pass = [st.median(v for _, v in ms[k * len(texts):(k + 1) * len(texts)]) for k in range(5)]
size = (score.MODELS / f"v0.3.1/v3_r1_{'bow.joblib' if model == 'bow' else 'ft.safetensors'}").stat().st_size
res = {"model": model, "cli_wall_s": wall, "cli_peak_mb": rss, "latency_ms_pass_medians": per_pass,
       "latency_ms_median": st.median(v for _, v in ms), "latency_ms_min": min(v for _, v in ms),
       "latency_ms_max": max(v for _, v in ms), "n_texts": len(texts), "file_mb": size / 1e6,
       "sample_verdict": re.findall(r"P\(AI\) = ([\d.]+)\s+-> (\w+)", out)}
for d in (score.CACHE / "run", Path("results")):
    (d / f"bench-{model}.json").write_text(json.dumps(res, indent=1))
print(f"CLI, 1 text     median {st.median(wall):6.2f} s   (min {min(wall):.2f}, max {max(wall):.2f}, n=5)")
print(f"CLI peak memory median {st.median(rss):6.0f} MB  (min {min(rss):.0f}, max {max(rss):.0f})")
print(f"1 text, loaded  median {res['latency_ms_median']:6.1f} ms  (per-pass medians {min(per_pass):.1f}-{max(per_pass):.1f}, n={len(ms)})")
