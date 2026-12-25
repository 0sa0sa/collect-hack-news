"""Put the four serializers side by side: python3 -I compare.py <before-results> <after-results>
Reads check-<variant>.json and bench-<variant>.json from both folders, writes
<after-results>/compare.json and prints the headline table."""
import json
import sys
from pathlib import Path

VARIANTS = [("before", "xml"), ("before", "xml-hack"), ("after", "haunt-2015"), ("after", "haunt-0.4.0")]


def main():
    dirs = {"before": Path(sys.argv[1]), "after": Path(sys.argv[2])}
    rows = []
    for side, v in VARIANTS:
        check = json.loads((dirs[side] / f"check-{v}.json").read_text())["summary"]
        bench = json.loads((dirs[side] / f"bench-{v}.json").read_text())
        if check["docs"] != 50 or bench["conversions_per_run"] != 10000 or len(bench["runs_ms"]) != 11:
            sys.exit(f"FAIL: {v} measured the wrong workload")
        rows.append({
            "side": side, "variant": v,
            "parse_errors": check["parse_errors"], "docs_with_errors": check["docs_with_errors"],
            "dom_broken": check["dom_broken"], "by_category": check["by_category"],
            "named_ref_pct": check["named_ref_pct"], "named_as_ref": check["named_as_ref"],
            "named_chars": check["named_chars"],
            "bytes_broken": check["bytes_broken"], "mojibake_only": check["mojibake_only"],
            "median_ms": bench["median_ms"], "min_ms": bench["min_ms"], "max_ms": bench["max_ms"],
            "runs_ms": bench["runs_ms"], "chars_per_run": bench["chars_per_run"],
        })
    base = rows[0]["median_ms"]
    for r in rows:
        r["time_vs_xml"] = round(r["median_ms"] / base, 3)
    out = dirs["after"] / "compare.json"
    out.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1) + "\n")
    print(f"{'variant':<12} {'errors':>6} {'DOM broken':>10} {'named refs':>10} {'no-charset bytes':>16} {'10k docs, median (min-max)':>28}")
    for r in rows:
        t = f"{r['median_ms']:.1f} ms ({r['min_ms']:.1f}-{r['max_ms']:.1f}) x{r['time_vs_xml']:.2f}"
        print(f"{r['variant']:<12} {r['parse_errors']:>6} {r['dom_broken']:>7}/50 {r['named_ref_pct']:>8.1f} % {r['bytes_broken']:>13}/50 {t:>28}")
    print(f"wrote {out}")


main()
