"""Before vs After: python3 lab/compare.py <before-results> <after-results>
Writes <after-results>/summary.json and exits 1 if a control did not behave as a control."""
import json
import statistics as st
import sys
from pathlib import Path

import workload

b, a = Path(sys.argv[1]), Path(sys.argv[2])
load = lambda p: json.loads(p.read_text())
COLS = {"regex": b / "regex.json", "regex-tuned": b / "regex-tuned.json",
        "marks": a / "marks.json", "marks-strict": a / "marks-strict.json"}
scores = {k: load(p) for k, p in COLS.items()}


def med(d, metric, kind=None):
    return st.median((r["kinds"][kind] if kind else r["all"])[metric] for r in d["runs"])


out = {"kinds": {}, "all": {}, "blocks": {}}
print(f"{'boundary exact, %':<14}" + "".join(f"{k:>14}" for k in COLS))
for k in workload.KINDS:
    out["kinds"][k] = {c: {m: med(d, m, k) for m in ("boundary", "output", "status")} for c, d in scores.items()}
    print(f"{k:<17}" + "".join(f"{out['kinds'][k][c]['boundary']:>14.1f}" for c in COLS))
for c, d in scores.items():
    out["all"][c] = {m: med(d, m) for m in ("boundary", "output", "status")}
    out["all"][c]["moved_between_orders"] = len({json.dumps([r["all"], r["kinds"]]) for r in d["runs"]}) > 1
    out["blocks"][c] = st.median(r["blocks"] for r in d["runs"])
for m in ("boundary", "output", "status"):
    print(f"{'ALL ' + m:<17}" + "".join(f"{out['all'][c][m]:>14.1f}" for c in COLS))
print(f"{'blocks (of 200)':<17}" + "".join(f"{out['blocks'][c]:>14.0f}" for c in COLS))

same = [r["kinds"] for r in load(a / "control-regex-on-marks.json")["runs"]] == [r["kinds"] for r in scores["regex"]["runs"]]
nomarks = load(a / "control-marks-on-plain.json")
none_found = all(r["blocks"] == 0 for r in nomarks["runs"])
out["controls"] = {"regex_same_with_and_without_marks": same, "strict_finds_nothing_without_marks": none_found}
print(f"control: regex scores the same with and without marks in the stream: {same}")
print(f"control: strict marks parser on a shell without marks finds 0 blocks: {none_found}")
(a / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
if not (same and none_found):
    sys.exit("SANITY FAIL: a control moved")
print("summary written")
