"""Peak resident memory (max RSS) of a fresh process running one query, REPEAT times per condition.

    python3 rss.py --topn off|on --out results/<side>/rss.json

`baseline` runs no query (Python + DataFusion + the registered table): the floor every number includes.
"""
import json
import os
import statistics
import subprocess
import sys

from common import topn_arg

REPEAT = 5
GROUPS = [100, 10_000, 1_000_000]
topn = topn_arg()
out = sys.argv[sys.argv.index("--out") + 1]
here = os.path.dirname(os.path.abspath(__file__))

res = []
print(f"peak RSS (MB) of a fresh process, Top-K per group {'ON' if topn else 'OFF'}, {REPEAT} runs each")
print(f"{'query':10} {'groups':>9} {'median':>8} {'min':>8} {'max':>8}")
for g, k in [(0, 0)] + [(g, 2) for g in GROUPS]:
    mb = []
    for _ in range(REPEAT):
        p = subprocess.Popen([sys.executable, os.path.join(here, "one.py"), "--topn", "on" if topn else "off",
                              "--groups", str(g or 100), "--k", str(k)], stdout=subprocess.DEVNULL)
        _, status, ru = os.wait4(p.pid, 0)
        if status:
            print(f"!!! SANITY CHECK FAILED: one.py exited with status {status}")
            sys.exit(1)
        mb.append(ru.ru_maxrss / 1024)  # Linux: KiB
    r = {"query": "baseline" if not k else "top2", "groups": g, "mb": [round(x, 1) for x in mb],
         "median_mb": round(statistics.median(mb), 1), "min_mb": round(min(mb), 1), "max_mb": round(max(mb), 1)}
    res.append(r)
    print(f"{r['query']:10} {g if g else '-':>9} {r['median_mb']:>8.1f} {r['min_mb']:>8.1f} {r['max_mb']:>8.1f}", flush=True)
json.dump({"topn": topn, "repeat": REPEAT, "results": res}, open(out, "w"), indent=1)
print(f"wrote {out}")
