"""After side: compare the two sides' bench.json and mem.json.

    python3 compare.py <before dir> <after dir>   # writes <after dir>/compare.json

- speedup: sync.Map ns/op / xsync.Map ns/op, both measured in the after run,
  one right after the other for each condition.
- control: sync.Map in the before run vs sync.Map in the after run. Same code,
  so this ratio shows run-to-run drift, not a real effect.
- scaling: throughput at 2 goroutines / at 1 (= ns/op at 1 / ns/op at 2).
- memory: live heap per map from mem.json.
"""
import json
import math
import sys
from pathlib import Path


def geomean(xs):
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def index(rows):
    return {(r["keys"], r["size"], r["reads"], r["impl"], r["cpu"]): r for r in rows}


def main() -> None:
    bdir, adir = Path(sys.argv[1]), Path(sys.argv[2])
    before = json.loads((bdir / "bench.json").read_text())
    after = json.loads((adir / "bench.json").read_text())
    b, a = index(before), index(after)
    conds = sorted({k[:3] for k in a}, key=lambda c: (c[0], c[1], -c[2]))
    cpus = sorted({k[4] for k in a})
    out = {"conditions": [], "geomean": {}, "scaling": {}, "memory": []}

    for keys, size, reads in conds:
        for cpu in cpus:
            s, x = a[(keys, size, reads, "syncmap", cpu)], a[(keys, size, reads, "xsync", cpu)]
            sb, rw = b[(keys, size, reads, "syncmap", cpu)], b[(keys, size, reads, "rwmutex", cpu)]
            out["conditions"].append({
                "keys": keys, "size": size, "reads": reads, "cpu": cpu,
                "syncmap": s["median"], "syncmap_min": s["min"], "syncmap_max": s["max"],
                "xsync": x["median"], "xsync_min": x["min"], "xsync_max": x["max"],
                "rwmutex": rw["median"], "rwmutex_min": rw["min"], "rwmutex_max": rw["max"],
                "syncmap_before": sb["median"],
                "speedup": s["median"] / x["median"],
                "speedup_worst": s["min"] / x["max"], "speedup_best": s["max"] / x["min"],
                "control": sb["median"] / s["median"],
                "allocs": {"syncmap": s["allocs_op"], "xsync": x["allocs_op"], "rwmutex": rw["allocs_op"]},
                "bytes": {"syncmap": s["bytes_op"], "xsync": x["bytes_op"], "rwmutex": rw["bytes_op"]},
            })
    c = out["conditions"]
    for keys in ("int", "string"):
        for cpu in cpus:
            sel = [r for r in c if r["keys"] == keys and r["cpu"] == cpu]
            out["geomean"][f"{keys}/{cpu}cpu"] = {
                "speedup": geomean([r["speedup"] for r in sel]),
                "speedup_min": min(r["speedup"] for r in sel), "speedup_max": max(r["speedup"] for r in sel),
                "control": geomean([r["control"] for r in sel]),
                "control_min": min(r["control"] for r in sel), "control_max": max(r["control"] for r in sel),
                "rwmutex_vs_syncmap": geomean([r["syncmap_before"] / r["rwmutex"] for r in sel]),
                "cases": len(sel)}
    out["geomean"]["all"] = {"speedup": geomean([r["speedup"] for r in c]), "control": geomean([r["control"] for r in c]),
                             "cases": len(c)}
    if len(cpus) > 1:
        lo, hi = cpus[0], cpus[-1]
        for impl, src in (("syncmap", a), ("xsync", a), ("rwmutex", b)):
            for reads in sorted({k[2] for k in a}, reverse=True):
                gains = [src[(k, s, reads, impl, lo)]["median"] / src[(k, s, reads, impl, hi)]["median"]
                         for k, s, r in conds if r == reads]
                out["scaling"][f"{impl}/reads={reads}"] = {"gain": geomean(gains), "min": min(gains), "max": max(gains),
                                                           "cases": len(gains)}

    mem = json.loads((bdir / "mem.json").read_text()) + json.loads((adir / "mem.json").read_text())
    out["memory"] = mem

    (adir / "compare.json").write_text(json.dumps(out, indent=1) + "\n")

    print("sync.Map / xsync.Map time ratio (>1 = xsync faster), geomean over sizes x read%")
    print(f"{'keys/cpu':12} {'speedup':>8} {'(min-max)':>14} {'control':>8} {'(min-max)':>14}")
    for k, g in out["geomean"].items():
        if k == "all":
            continue
        print(f"{k:12} {g['speedup']:8.2f} {'(%.2f-%.2f)' % (g['speedup_min'], g['speedup_max']):>14} "
              f"{g['control']:8.2f} {'(%.2f-%.2f)' % (g['control_min'], g['control_max']):>14}")
    g = out["geomean"]["all"]
    print(f"{'all':12} {g['speedup']:8.2f} {'':>14} {g['control']:8.2f}   ({g['cases']} cases)")
    print("control = sync.Map before-run / sync.Map after-run (same code: should be ~1.00)")
    print()
    print(f"throughput gain 1 -> {cpus[-1]} goroutines (2 CPUs), geomean over keys x sizes")
    for k, s in out["scaling"].items():
        print(f"  {k:20} x{s['gain']:.2f}  ({s['min']:.2f}-{s['max']:.2f})")
    print()
    print("mallocs/op and heap B/op at 75% reads, 2 goroutines (median)")
    for r in c:
        if r["reads"] == 75 and r["cpu"] == cpus[-1]:
            al, by = r["allocs"], r["bytes"]
            print(f"  {r['keys']:6} size={r['size']:<6} " + "  ".join(
                f"{i} {al[i]:.3f} ({by[i]:.1f} B)" for i in ("syncmap", "xsync", "rwmutex")))
    print()
    print("live heap per map, median of 10 (bytes)")
    m = {(r["impl"], r["keys"], r["size"]): r for r in mem}
    for keys in ("string", "int"):
        for size in sorted({r["size"] for r in mem}):
            s, x = m[("syncmap", keys, size)], m[("xsync", keys, size)]
            print(f"  {keys:6} size={size:<6} syncmap {s['median']:>10.0f}  xsync {x['median']:>10.0f}  "
                  f"ratio {s['median'] / x['median']:.2f}")


if __name__ == "__main__":
    main()
