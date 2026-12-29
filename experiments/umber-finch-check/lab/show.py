"""Build one synthetic case and print the detector's whole output, as a user would see it."""
import sys
import tempfile
from pathlib import Path

from common import detect
from fixtures import CASES, build

stage, label = sys.argv[1], sys.argv[2]
case = next(c for s, l, c in CASES if s == stage and l == label)
with tempfile.TemporaryDirectory(prefix="fake-") as tmp:
    args = build(Path(tmp), case)
    for p in sorted(Path(tmp).rglob("*")):
        if p.is_file():
            print(f"  fake file: {p.relative_to(tmp)} ({p.stat().st_size} bytes)")
    print("$ python3 umber_finch_check.py --data-dir Claude --log-dir logs --app app.asar")
    r = detect(args)
    print(r["stdout"].replace(tmp + "/", "").rstrip())
    print(f"(exit {r['exit']})")
