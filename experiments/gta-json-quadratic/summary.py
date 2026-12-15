"""Print this side's results and, for each size series, the slope of
log(time) against log(items) (1 = linear, 2 = quadratic).

    python3 summary.py      # reads results/*.json, writes results/summary.json

Files named <variant>_<items>[#part].json (name <variant>@<items>[#part] inside) are one condition; parts of the
same condition (a long one split across steps) are pooled.
"""
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

B, X = "\x1b[1m", "\x1b[0m"
groups = defaultdict(list)
loads = defaultdict(list)
meta = {}
for f in sorted(Path("results").glob("*_*.json")):
    r = json.loads(f.read_text())
    variant, rest = r["name"].split("@")
    n = int(rest.split("#")[0])
    groups[(variant, n)] += [x["wall_s"] for x in r["runs"]]
    loads[(variant, n)] += [x["load_s"] for x in r["runs"]]
    meta[(variant, n)] = {k: r[k] for k in ("bytes", "items", "compares", "sscanf_calls", "bytes_measured", "checksum")}

rows = []
print(f"{'variant':<10} {'items':>6} {'runs':>4} {'median s':>10} {'min-max s':>19} {'compares':>15} {'GB to sscanf':>12}")
for (variant, n), walls in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    m = meta[(variant, n)]
    row = {"variant": variant, "items_requested": n, **m, "runs": len(walls), "walls": walls,
           "median_s": statistics.median(walls), "min_s": min(walls), "max_s": max(walls),
           "load_median_s": statistics.median(loads[(variant, n)])}
    rows.append(row)
    print(f"{variant:<10} {n:>6} {len(walls):>4} {row['median_s']:>10.3f} "
          f"{row['min_s']:>9.3f}-{row['max_s']:<9.3f} {m['compares']:>15,} {m['bytes_measured'] / 1e9:>12.2f}")



def slope(pts):
    mx = statistics.mean(p[0] for p in pts)
    my = statistics.mean(p[1] for p in pts)
    return sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)


slopes = {}
for variant in sorted({r["variant"] for r in rows}):
    mine = [r for r in rows if r["variant"] == variant]
    if len(mine) >= 3:
        slopes[variant] = {
            "wall": slope([(math.log(r["items"]), math.log(r["median_s"])) for r in mine]),
            "load": slope([(math.log(r["items"]), math.log(r["load_median_s"])) for r in mine]),
            "sizes": [r["items"] for r in mine]}
        print(f"{B}{variant}: time grows as items^{slopes[variant]['wall']:.2f} "
              f"(load only: ^{slopes[variant]['load']:.2f}) over {len(mine)} sizes{X}")
Path("results/summary.json").write_text(json.dumps({"rows": rows, "slopes": slopes}, indent=2) + "\n")
