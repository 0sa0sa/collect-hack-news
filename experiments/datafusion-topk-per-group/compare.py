"""Before (flag off) vs After (flag on): speedups, the control, peak memory, and the same-answer check.

    python3 compare.py <before results dir> <after results dir>   -> prints a summary, writes <after>/compare.json

Fails loudly if a fingerprint differs between the sides or the control is outside 0.75-1.33x.
"""
import json
import sys
from pathlib import Path

bdir, adir = Path(sys.argv[1]), Path(sys.argv[2])
bt, at = (json.loads((d / "timing.json").read_text()) for d in (bdir, adir))
br, ar = (json.loads((d / "rss.json").read_text()) for d in (bdir, adir))


def key(r):
    return (r["kind"], r["groups"], r["k"])


before = {key(r): r for r in bt["results"]}
rows, bad = [], []
print(f"{bt['rows']:,} rows, {bt['runs']} runs per condition. speedup = Before median / After median")
print(f"{'query':8} {'groups':>9} {'K':>4} {'Before ms (min-max)':>24} {'After ms (min-max)':>24} {'speedup':>8}")
for a in at["results"]:
    b = before[key(a)]
    sp = b["median_ms"] / a["median_ms"]
    same = a["fingerprint"] == b["fingerprint"] and a["rows_out"] == b["rows_out"]
    if not same:
        bad.append(f"{key(a)}: result fingerprint {b['fingerprint']} vs {a['fingerprint']}")
    rows.append({"kind": a["kind"], "groups": a["groups"], "k": a["k"], "before": b, "after": a, "speedup": round(sp, 2),
                 "same_result": same})
    rng = lambda r: f"{r['median_ms']:.1f} ({r['min_ms']:.0f}-{r['max_ms']:.0f})"
    print(f"{a['kind']:8} {a['groups']:>9,} {a['k'] if a['k'] else '-':>4} {rng(b):>24} {rng(a):>24} {sp:>7.2f}x"
          f"{'' if same else '  RESULT DIFFERS'}")
ctrl = next(r for r in rows if r["kind"] == "control")
if not 0.75 <= ctrl["speedup"] <= 1.33:
    bad.append(f"control moved: {ctrl['speedup']}x")
print(f"control (GROUP BY, flag has no effect): {ctrl['speedup']:.2f}x   identical results: "
      f"{sum(r['same_result'] for r in rows if r['kind'] == 'topk')}/{sum(r['kind'] == 'topk' for r in rows)}")

print(f"\npeak RSS of a fresh process, MB (median of {ar['repeat']}, min-max)")
bm = {r["groups"]: r for r in br["results"]}
mem = []
for a in ar["results"]:
    b = bm[a["groups"]]
    mem.append({"query": a["query"], "groups": a["groups"], "before": b, "after": a,
                "ratio": round(b["median_mb"] / a["median_mb"], 2)})
    print(f"{a['query']:9} {a['groups'] if a['groups'] else '-':>9} Before {b['median_mb']:>7.1f} ({b['min_mb']:.0f}-{b['max_mb']:.0f})"
          f"  After {a['median_mb']:>7.1f} ({a['min_mb']:.0f}-{a['max_mb']:.0f})  Before/After {b['median_mb'] / a['median_mb']:.2f}x")

(adir / "compare.json").write_text(json.dumps({"timing": rows, "memory": mem, "problems": bad}, indent=1))
if bad:
    print("\n!!! SANITY CHECK FAILED:\n  " + "\n  ".join(bad))
    sys.exit(1)
print(f"\nwrote {adir / 'compare.json'}")
