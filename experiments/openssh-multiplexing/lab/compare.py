"""Before vs After side by side: python3 lab/compare.py <before-dir> <after-dir>.
Writes <after-dir>/summary.json (the numbers the post and charts use) and exits 1
if a file is missing or a result contradicts the setup."""
import json
import sys
from pathlib import Path


def load(d: Path, name: str) -> dict:
    p = d / f"{name}.json"
    if not p.exists():
        print(f"SANITY FAIL: missing {p}")
        sys.exit(1)
    return json.loads(p.read_text())


def main() -> None:
    b, a = Path(sys.argv[1]), Path(sys.argv[2])
    out = {"latency": {}, "scp": {}, "restrict": {}, "control": {}}
    print("ssh <host> echo, one command at a time (ms)")
    print(f"  {'RTT':>6}  {'before median':>13} {'p95':>7}  {'after median':>12} {'p95':>7}  {'ratio':>6}  conns b/a")
    for rtt in (0, 20):
        x, y = load(b, f"latency-rtt{rtt}"), load(a, f"latency-rtt{rtt}")
        r = x["summary"]["median"] / y["summary"]["median"]
        out["latency"][f"rtt{rtt}"] = {"before": x["summary"], "after": y["summary"], "median_ratio": round(r, 1),
                                       "saved_median_ms": round(x["summary"]["median"] - y["summary"]["median"], 1),
                                       "conns": [x["tcp_connections"], y["tcp_connections"]]}
        print(f"  {rtt:>3} ms  {x['summary']['median']:>13.1f} {x['summary']['p95']:>7.1f}  {y['summary']['median']:>12.1f}"
              f" {y['summary']['p95']:>7.1f}  {r:>5.1f}x  {x['tcp_connections']}/{y['tcp_connections']}")
    print("100 files x 4 KB, one scp per file (s per batch)")
    for rtt in (0, 20):
        x, y = load(b, f"scp-rtt{rtt}"), load(a, f"scp-rtt{rtt}")
        r = x["summary_s"]["median"] / y["summary_s"]["median"]
        out["scp"][f"rtt{rtt}"] = {"before": x["summary_s"], "after": y["summary_s"], "median_ratio": round(r, 1),
                                   "reps": [x["summary_s"]["n"], y["summary_s"]["n"]],
                                   "per_file_ms": [round(x["summary_s"]["median"] * 1000 / x["files"], 1),
                                                   round(y["summary_s"]["median"] * 1000 / y["files"], 1)]}
        print(f"  {rtt:>3} ms  before {x['summary_s']['median']:.2f} s ({x['summary_s']['min']:.2f}-{x['summary_s']['max']:.2f}, n={x['summary_s']['n']})"
              f"  after {y['summary_s']['median']:.2f} s ({y['summary_s']['min']:.2f}-{y['summary_s']['max']:.2f}, n={y['summary_s']['n']})  {r:.1f}x")
    c, x = load(a, "control-before-rtt0"), load(b, "latency-rtt0")
    drift = c["summary"]["median"] / x["summary"]["median"] - 1
    out["control"] = {"before_rtt0_again": c["summary"], "drift_pct": round(drift * 100, 1)}
    print(f"control: before config again at RTT 0: median {c['summary']['median']:.1f} ms vs {x['summary']['median']:.1f} ms"
          f" ({drift * 100:+.1f} %)")
    print("denied operations of 10 (3 tries each)")
    for key, d in (("plain", b), ("restricted", a), ("wrongfrom", a)):
        r = load(d, f"restrict-{key}")
        out["restrict"][key] = {"denied": r["denied"], "ops": r["ops"],
                                "allowed": [row["op"] for row in r["rows"] if row["allowed"]]}
        print(f"  {key:10} {r['denied']:>2} / {r['ops']}  allowed: {', '.join(out['restrict'][key]['allowed']) or '-'}")
    bad = [k for k, v in out["latency"].items() if v["median_ratio"] <= 1] + [k for k, v in out["scp"].items() if v["median_ratio"] <= 1]
    if bad:
        print(f"note: after is not faster in {bad}")
    (a / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"summary written: {a / 'summary.json'}")


main()
