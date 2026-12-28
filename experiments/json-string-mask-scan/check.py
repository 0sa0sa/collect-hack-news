"""Sanity check of the generated inputs: every file must parse as JSON with Python's
own parser, and we count its strings (keys and values) for `jmask verify` to compare.
Usage: python3 -I check.py DIR   -> DIR/python.json"""
import json
import sys
from pathlib import Path


def count(v) -> int:
    if isinstance(v, str):
        return 1
    if isinstance(v, list):
        return sum(count(x) for x in v)
    if isinstance(v, dict):
        return len(v) + sum(count(x) for x in v.values())
    return 0


d = Path(sys.argv[1])
made = json.loads((d / "made.json").read_text())
counts = {}
for name in made:
    doc = json.loads((d / f"{name}.json").read_bytes())  # raises (exit 1) on invalid JSON
    if not isinstance(doc, list) or not doc:
        sys.exit(f"FAIL: {name} is not a non-empty JSON array")
    quotes = sum('"' in s for r in doc for s in [r["name"], r["note"], *r["tags"]])
    counts[name] = count(doc)
    print(f"{name:<14} records {len(doc):>6}  strings {counts[name]:>7}  strings holding a quote {quotes:>6}")
    if counts[name] != made[name]["strings"]:
        sys.exit(f"FAIL: {name}: Python counts {counts[name]} strings, the generator says {made[name]['strings']}")
(d / "python.json").write_text(json.dumps(counts) + "\n")
print(f"all {len(counts)} inputs are valid JSON; string counts match the generator")
