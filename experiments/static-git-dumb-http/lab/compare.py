"""Put before (smart) and after (dumb) side by side.

    python3 lab/compare.py <before results dir> <after results dir> <summary.json>

Reads the JSON files lab.py wrote, prints one table, writes summary.json.
Fails if a file is missing or a number the post relies on is not what the
workload implies (same bytes for every rep of a deterministic transfer).
"""
import json
import sys
from pathlib import Path


def die(msg):
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def load(d: Path, name: str) -> dict:
    p = d / f"{name}.json"
    if not p.exists():
        die(f"missing {p}")
    return json.loads(p.read_text())


def row(label, r):
    b = r["bytes_out"]
    # dumb serves fixed files: every rep must be byte-identical. smart builds a pack per
    # request with threaded delta search, so a few hundred bytes of spread are normal.
    spread = (b["max"] - b["min"]) / b["median"]
    if (r["mode"] == "dumb" and spread) or spread > 0.01:
        die(f"{label}: bytes vary between reps ({b['min']}..{b['max']}); the workload is not what we think")
    return {"label": label, "median_s": r["wall_s"]["median"], "min_s": r["wall_s"]["min"], "max_s": r["wall_s"]["max"],
            "n": r["wall_s"]["n"], "requests": r["requests"]["median"], "bytes": b["median"],
            "bytes_min": b["min"], "bytes_max": b["max"]}


def main():
    before, after, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    clones = [
        row("smart packed RTT0", load(before, "clone-packed-rtt0")),
        row("smart packed RTT20", load(before, "clone-packed-rtt20")),
        row("smart loose RTT0 (control)", load(before, "clone-loose-rtt0")),
        row("dumb packed RTT0", load(after, "clone-packed-rtt0")),
        row("dumb packed RTT20", load(after, "clone-packed-rtt20")),
        row("dumb loose RTT0", load(after, "clone-loose-rtt0")),
        row("dumb loose RTT20", load(after, "clone-loose-rtt20")),
    ]
    fetches = [row("smart push RTT0", load(before, "incr-push-rtt0")),
               row("smart push RTT20", load(before, "incr-push-rtt20")),
               row("dumb push only RTT0 (stale)", load(after, "incr-push-rtt0"))]
    for pol in ("update-server-info", "repack-incr", "repack-all"):
        for rtt in (0, 20):
            fetches.append(row(f"dumb {pol} RTT{rtt}", load(after, f"incr-{pol}-rtt{rtt}")))
    if clones[0]["bytes"] != clones[2]["bytes"]:
        print(f"note: smart sends {clones[0]['bytes']} B from a packed repo and {clones[2]['bytes']} B from a loose one")
    doc = {"clones": clones, "fetches": fetches, "publish": load(after, "publish"), "shallow": load(after, "shallow")}
    print(f"{'clone':30} {'median s':>9} {'min-max s':>16} {'req':>6} {'MB':>7}")
    for r in clones:
        print(f"{r['label']:30} {r['median_s']:9.3f} {r['min_s']:7.3f}-{r['max_s']:<8.3f} {r['requests']:6.0f} {r['bytes'] / 1e6:7.3f}")
    print(f"{'fetch after 5 new commits':30} {'median s':>9} {'min-max s':>16} {'req':>6} {'kB':>7}")
    for r in fetches:
        print(f"{r['label']:30} {r['median_s']:9.3f} {r['min_s']:7.3f}-{r['max_s']:<8.3f} {r['requests']:6.0f} {r['bytes'] / 1e3:7.1f}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n")
    print("summary written")


main()
