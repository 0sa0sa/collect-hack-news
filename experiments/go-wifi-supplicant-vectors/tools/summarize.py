"""Collect the numbers of both sides into results/after/summary.json and print the headline.

    python3 summarize.py <before results dir> <after results dir>
"""
import json
import statistics
import sys
from pathlib import Path

before, after = Path(sys.argv[1]), Path(sys.argv[2])
j = lambda p: json.loads(p.read_text())  # noqa: E731
rt, loc, rv = j(before / "repotests.json"), j(before / "loc.json"), j(before / "repovectors.json")
sup, sae = j(after / "supplicant.json"), j(after / "sae.json")
runs = sorted(after.glob("pmktime-go-run*.json"))
go_pmk = [j(p) for p in runs]
ossl_pmk = [j(p) for p in sorted(after.glob("pmktime-openssl-run*.json"))]
hunt = [j(p) for p in sorted(after.glob("hunt-timing-run*.json"))]
if len(go_pmk) != 3 or len(ossl_pmk) != 3 or len(hunt) != 3:
    sys.exit(f"SANITY FAILED: want 3 whole runs of each timing, got {len(go_pmk)}, {len(ossl_pmk)}, {len(hunt)}")
cat = {k: {"match": v["match"], "total": v["total"]} for k, v in {**sup, **{"sae_" + k: v for k, v in sae.items()}}.items()}
match, total = sum(v["match"] for v in cat.values()), sum(v["total"] for v in cat.values())
s = {
    "repo": {"code_lines": loc["code_lines"], "test_lines": loc["test_lines"],
             "test_results_per_run": [r["results"] for r in rt["runs"]], "coverage_total_pct": rt["coverage_total_pct"],
             "coverage_files_pct": rt["coverage_files_pct"], "wycheproof": rv["wycheproof"], "citing_tests": len(rv["citing_tests"])},
    "check": {"categories": cat, "match": match, "total": total,
              "published_match": sup["published"]["match"], "published_total": sup["published"]["total"]},
    "pmk_ms": {"go_median_per_run": [r["median_ms"] for r in go_pmk], "openssl_median_per_run": [r["median_ms"] for r in ossl_pmk],
               "go_min": min(r["min_ms"] for r in go_pmk), "go_max": max(r["max_ms"] for r in go_pmk),
               "openssl_min": min(r["min_ms"] for r in ossl_pmk), "openssl_max": max(r["max_ms"] for r in ossl_pmk)},
    "hunt": {"hunt_late_over_early_per_run": [h["hunt_late_over_early"] for h in hunt],
             "control_late_over_early_per_run": [h["control_late_over_early"] for h in hunt],
             "per_run": [{k: h[k] for k in ("hunt_early", "hunt_late", "early_exit_control_early", "early_exit_control_late")} for h in hunt]},
}
s["pmk_ms"]["go_median_of_runs"] = statistics.median(s["pmk_ms"]["go_median_per_run"])
s["pmk_ms"]["openssl_median_of_runs"] = statistics.median(s["pmk_ms"]["openssl_median_per_run"])
(after / "summary.json").write_text(json.dumps(s, indent=1))
r = s["repo"]["test_results_per_run"]
print(f"repo's own tests: {' / '.join(str(x.get('pass', 0)) + ' pass ' + str(x.get('fail', 0)) + ' fail ' + str(x.get('skip', 0)) + ' skip' for x in r)}"
      f"  coverage {s['repo']['coverage_total_pct']}%")
print(f"independent check: {match} / {total} values match ({s['check']['published_match']}/{s['check']['published_total']} published vectors)")
p = s["pmk_ms"]
print(f"PMK (PBKDF2 4096): vibe-supplicant {p['go_median_of_runs']:.3f} ms, OpenSSL {p['openssl_median_of_runs']:.3f} ms (median of 3 runs x 20)")
h = s["hunt"]
print("hunt() late/early time ratio per run: " + ", ".join(f"{x:.3f}" for x in h["hunt_late_over_early_per_run"])
      + "   leaky control: " + ", ".join(f"{x:.2f}" for x in h["control_late_over_early_per_run"]))
