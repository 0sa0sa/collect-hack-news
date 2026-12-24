"""Compare Before (real bash) and After (Shellvetica) output, line for line.

    python3 lab/compare.py <before outputs.json> <after outputs.json> --out results/after/match.json

A pair matches only if every line is identical. The font draws each output in a 2-row screen area;
its empty padding rows are already removed by sv.Screen.output, and bash's final newline by real.py.
"""
import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    b = json.loads(Path(a.before).read_text())["commands"]
    f = json.loads(Path(a.after).read_text())["commands"]
    if [c["cmd"] for c in b] != [c["cmd"] for c in f]:
        print("WORKLOAD DIFFERS between the sides")
        return 1
    rows, pairs, same = [], 0, 0
    for cb, cf in zip(b, f):
        hits = [rb["lines"] == rf["lines"] for rb, rf in zip(cb["runs"], cf["runs"])]
        pairs += len(hits)
        same += sum(hits)
        rows.append({"cmd": cb["cmd"], "bash": cb["runs"][0]["lines"], "font": cf["runs"][0]["lines"],
                     "match": f"{sum(hits)}/{len(hits)}"})
        print(f"{'same' if all(hits) else 'DIFF'} {sum(hits)}/{len(hits)}  $ {cb['cmd']}")
        if not all(hits):
            print(f"      bash: {cb['runs'][0]['lines']}\n      font: {cf['runs'][0]['lines']}")
    rate = same / pairs
    print(f"exact match: {same}/{pairs} = {rate:.0%}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"pairs": pairs, "same": same, "rate": rate, "rows": rows}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
