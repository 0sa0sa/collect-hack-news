"""Put Before (flat table) and After (ipstory) side by side: python3 compare.py BEFORE_DIR AFTER_DIR"""
import json
import sys
from pathlib import Path

b, a = Path(sys.argv[1]), Path(sys.argv[2])
J = lambda d, n: json.loads((d / f"{n}.json").read_text())  # noqa: E731
cb, ca = J(b, "claims"), J(a, "claims")
lb, la = J(b, "load"), J(a, "load")
tb, ta = J(b, "totals"), J(a, "totals")
hb, ha = J(b, "holds"), J(a, "holds")
qb, qa = J(b, "queries"), J(a, "queries")
same_claims = [x["measured"] for x in cb["claims"]] == [x["measured"] for x in ca["claims"]]
if not same_claims or hb["days"] != ha["days"]:
    print("SANITY FAIL: the two sides disagree on the article's facts")  # never silently average them away
extra_rows = tb["rows"] - ta["rows"]
extra_addr = tb["ipv4_addresses"] - ta["ipv4_addresses"]
res = {
    "claims_matched": {"before": cb["matched"], "after": ca["matched"], "total": ca["total"]},
    "claims_identical_between_sides": same_claims,
    "holds_identical_between_sides": hb["days"] == ha["days"],
    "load_median_s": {"before": lb["seconds"]["median"], "after": la["seconds"]["median"],
                      "ratio": round(la["seconds"]["median"] / lb["seconds"]["median"], 2)},
    "db_bytes": {"before": lb["db_bytes"], "after": la["db_bytes"]},
    "rows": {"before": tb["rows"], "after": ta["rows"], "extra": extra_rows,
             "after_reported_by_both": ta["reported_by_both"]},
    "ipv4_addresses": {"before": tb["ipv4_addresses"], "after": ta["ipv4_addresses"], "extra": extra_addr,
                       "extra_pct": round(100 * extra_addr / ta["ipv4_addresses"], 2)},
    "inter_rir": {"before": tb["inter_rir_rows"], "after": ta["inter_rir_rows"]},
    "query_median_ms": {k: {"before": qb[k]["median"], "after": qa[k]["median"]} for k in qa},
    "oak_point_median_days": ha["median_days"],
}
print(f"claims: before {cb['matched']}/{cb['total']}, after {ca['matched']}/{ca['total']}, identical answers: {same_claims}")
print(f"load: before {lb['seconds']['median']:.2f} s, after {la['seconds']['median']:.2f} s "
      f"({res['load_median_s']['ratio']}x)")
print(f"rows: before {tb['rows']:,}, after {ta['rows']:,} (+{extra_rows:,}; ipstory joined {ta['reported_by_both']:,} "
      f"transfers reported by both registries)")
print(f"IPv4 addresses summed: before {tb['ipv4_addresses']:,}, after {ta['ipv4_addresses']:,} "
      f"(+{extra_addr:,}, {res['ipv4_addresses']['extra_pct']}% too many)")
out = a / "compare.json"
out.write_text(json.dumps(res, indent=1) + "\n")
print(f"wrote {out}")
sys.exit(0 if same_claims else 4)
