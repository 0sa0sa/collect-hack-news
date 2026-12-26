"""What vectors do the repository's own tests carry? Counts Wycheproof cases and the
test functions that cite a standard."""
import json
import re
import sys
from pathlib import Path

repo, out = Path(sys.argv[1]), Path(sys.argv[2])
wy = {}
for p in sorted((repo / "internal/supplicant/testdata/wycheproof").glob("*.json")):
    d = json.loads(p.read_text())
    n = sum(len(g["tests"]) for g in d["testGroups"])
    valid = sum(t["result"] == "valid" for g in d["testGroups"] for t in g["tests"])
    wy[p.name] = {"cases": n, "valid": valid, "invalid_or_acceptable": n - valid}
    print(f"Wycheproof {p.name:22} {n:3} cases ({valid} valid, {n - valid} invalid/acceptable)")
cites = []
for p in sorted(repo.rglob("*_test.go")):
    if "zz_ext_" in p.name:
        continue
    lines = p.read_text().splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"func (Test\w+)\(", line)
        if not m:
            continue
        doc = " ".join(l.strip("/ ") for l in lines[max(0, i - 4):i] if l.startswith("//"))
        if re.search(r"RFC \d+|IEEE 802\.11|Annex J|J\.\d+|Wycheproof", doc):
            cites.append({"file": str(p.relative_to(repo)), "test": m.group(1), "doc": doc})
print(f"test functions whose comment cites an RFC / IEEE 802.11 / Wycheproof: {len(cites)}")
for c in cites:
    print(f"  {c['file'].split('/')[-1]:18} {c['test']}")
out.write_text(json.dumps({"wycheproof": wy, "citing_tests": cites}, indent=1))
if not wy or not cites:
    sys.exit("SANITY FAILED: no vectors found in the repository")
