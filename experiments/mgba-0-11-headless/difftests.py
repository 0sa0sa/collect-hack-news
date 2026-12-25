"""Which individual tests changed between two versions, from the suite's own PASS/FAIL log lines.

    python3 difftests.py OLD.log NEW.log OUT.json
"""
import collections
import json
import sys


def results(path):
    out, suite, seen = {}, None, collections.Counter()
    for line in open(path, errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("BEGIN: "):
            suite = line[7:]
        elif line.startswith(("PASS: ", "FAIL: ")):
            key = (suite, line[6:])
            seen[key] += 1
            out[(suite, line[6:], seen[key])] = line[:4]
    return out


old, new = results(sys.argv[1]), results(sys.argv[2])
fixed = [k for k in new if new[k] == "PASS" and old.get(k) == "FAIL"]
broke = [k for k in new if new[k] == "FAIL" and old.get(k) == "PASS"]
added = [k for k in new if k not in old]
gone = [k for k in old if k not in new]
by_suite = collections.defaultdict(lambda: {"fixed": 0, "broke": 0, "added": 0, "added_pass": 0, "gone": 0})
for k in fixed:
    by_suite[k[0]]["fixed"] += 1
for k in broke:
    by_suite[k[0]]["broke"] += 1
for k in added:
    by_suite[k[0]]["added"] += 1
    by_suite[k[0]]["added_pass"] += new[k] == "PASS"
for k in gone:
    by_suite[k[0]]["gone"] += 1
summary = {"old_tests": len(old), "new_tests": len(new), "fail_to_pass": len(fixed), "pass_to_fail": len(broke),
           "added": len(added), "removed": len(gone), "by_suite": by_suite,
           "examples_fixed": [f"{s}: {n}" for s, n, _ in fixed[:40]],
           "examples_broke": [f"{s}: {n}" for s, n, _ in broke[:40]],
           "added_tests": [f"{s}: {n} = {new[(s, n, i)]}" for s, n, i in added],
           "removed_tests": [f"{s}: {n} = {old[(s, n, i)]}" for s, n, i in gone]}
json.dump(summary, open(sys.argv[3], "w"), indent=2, ensure_ascii=False)
print(f"{len(old)} -> {len(new)} tests; FAIL->PASS {len(fixed)}, PASS->FAIL {len(broke)}, "
      f"added {len(added)}, removed {len(gone)}")
for s, v in by_suite.items():
    print(f"  {s}: " + ", ".join(f"{k} {n}" for k, n in v.items() if n))
