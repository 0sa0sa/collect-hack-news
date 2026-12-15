"""Time the top-K-per-group query in one process: 1 warm-up + RUNS timed runs per condition.

    python3 timing.py --topn off|on --out results/<side>/timing.json

Conditions: K=2 for every group count, K in KS at K_SWEEP_GROUPS groups, and the control
(a GROUP BY that the flag must not affect). Each result is also fingerprinted (sorted rows,
sha256) so the two sides can be checked for the same answer.
"""
import json
import statistics
import sys
import time

from common import GROUPS, K_SWEEP_GROUPS, KS, ROWS, control_sql, fingerprint, session, topk_sql, topn_arg

RUNS = 10
EVENTS = "/sys/fs/cgroup/memory.events"


def memory_max_hits() -> int:
    """How many times the container hit its 2 GB limit (the kernel then reclaims or swaps)."""
    try:
        return int(dict(line.split() for line in open(EVENTS))["max"])
    except (OSError, KeyError, ValueError):
        return -1


topn = topn_arg()
out = sys.argv[sys.argv.index("--out") + 1]
ctx = session(topn)

# The control and the K sweep first, the group sweep last: 1 M groups with the flag on is the heaviest.
conds = ([("control", K_SWEEP_GROUPS, 0)] + [("topk", K_SWEEP_GROUPS, k) for k in KS if k != 2]
         + [("topk", g, 2) for g in GROUPS])
results = []
print(f"Top-K per group {'ON' if topn else 'OFF'}: {ROWS:,} rows, 1 warm-up + {RUNS} runs each (ms)")
print(f"{'query':8} {'groups':>9} {'K':>4} {'median':>9} {'min':>9} {'max':>9} {'rows out':>9} {'fingerprint':16} 2GB-hits")
for kind, g, k in conds:
    sql = topk_sql(g, k) if kind == "topk" else control_sql()
    ctx.sql(sql).collect()  # warm-up
    hits0 = memory_max_hits()
    ms = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        ctx.sql(sql).collect()
        ms.append((time.perf_counter() - t0) * 1000)
    r = {"kind": kind, "groups": g, "k": k, "ms": [round(x, 2) for x in ms],
         "median_ms": round(statistics.median(ms), 2), "min_ms": round(min(ms), 2), "max_ms": round(max(ms), 2),
         "rows_out": 0, "fingerprint": "-", "memory_limit_hits": memory_max_hits() - hits0}
    if kind == "topk":
        r["rows_out"], r["fingerprint"] = fingerprint(ctx, sql)
    results.append(r)
    print(f"{kind:8} {g:>9,} {k if k else '-':>4} {r['median_ms']:>9.1f} {r['min_ms']:>9.1f} {r['max_ms']:>9.1f} "
          f"{r['rows_out']:>9,} {r['fingerprint']:16} {r['memory_limit_hits']}", flush=True)

json.dump({"topn": topn, "rows": ROWS, "runs": RUNS, "results": results}, open(out, "w"), indent=1)
print(f"wrote {out}")
