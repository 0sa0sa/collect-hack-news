"""Compare the before (ecdsa 0.17.0) and after (0.17.1) runs and check the harness.

usage: python3 compare.py <before results dir> <after results dir> <out.json>

Prints how many of the 1,000 signatures per length are byte-identical between the
two versions, then checks invariants that must hold whatever the advisory says
(same inputs on both sides, 64-byte prehashes unaffected, controls behave).
Any broken invariant prints SANITY FAIL and exits 1.
"""
import json
import sys
from pathlib import Path


def rows(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        n, h, r, s = line.split("\t")
        out.setdefault(int(n), []).append((h, r, s))
    return out


def by_len(path):
    return {c["len"]: c for c in json.loads(Path(path).read_text())["by_length"]}


def main():
    b, a, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    rb, ra = rows(b / "sigs.tsv"), rows(a / "sigs.tsv")
    problems = []
    same = {}
    print(f"{'bytes':>6} {'identical 0.17.0 vs 0.17.1':>28}")
    for n in sorted(rb):
        pairs = list(zip(rb[n], ra[n]))
        if len(pairs) != 1000:
            problems.append(f"{n} B: {len(pairs)} signatures, want 1000")
        if any(x[0] != y[0] for x, y in pairs):
            problems.append(f"{n} B: the two sides signed different inputs")
        k = sum(x == y for x, y in pairs)
        same[n] = k
        print(f"{n:>6} {k:>21}/{len(pairs)}  ({100 * k / len(pairs):.1f}%)")
    if (b / "pub.hex").read_text() != (a / "pub.hex").read_text():
        problems.append("the two sides used different keys")
    for side, d in (("before", b), ("after", a)):
        go, rust = by_len(d / "go-verify.json"), by_len(d / "rust-verify.json")
        if go[64]["accepted"] != 1000:
            problems.append(f"{side}: Go rejected 64 B signatures (unaffected length)")
        if rust[64]["accepted"] != 1000:
            problems.append(f"{side}: Rust rejected Go's 64 B signatures (unaffected length)")
        groups = {g["group"]: g for g in json.loads((d / "pairs.json").read_text())["groups"]}
        if groups["random"]["r_differs"] != 1000:
            problems.append(f"{side}: independent random pairs shared r")
        if groups["tail"]["r_same_s_same"] != 1000:
            problems.append(f"{side}: bytes past 66 changed the signature")
    if same.get(64) != 1000:
        problems.append("64 B signatures changed between versions (should be untouched)")
    json.dump({"identical_by_length": same, "problems": problems}, out.open("w"), indent=1)
    if problems:
        print("SANITY FAIL:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("SANITY OK: same inputs and key on both sides, 64 B untouched, controls as expected")


main()
