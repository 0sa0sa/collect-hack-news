"""After: the same 10 commands typed into Shellvetica and shaped with HarfBuzz (uharfbuzz).

    python3 lab/font.py --reps 3 --out results/after/outputs.json

Each command runs alone in a fresh session, --reps times. (Several commands in one session: limit.py.)
A run that does not reach the final prompt exits 1.
"""
import argparse
import json
from pathlib import Path

import uharfbuzz as hb

from sv import Shell, broken
from workload import COMMANDS


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sh = Shell()
    sh.run(["echo warm-up"])  # first shape loads the tables
    res, bad = [], 0
    for cmd in COMMANDS:
        runs = []
        for _ in range(a.reps):
            scr, dt = sh.run([cmd])
            why = broken(scr, 1)
            bad += why is not None
            runs.append({"lines": scr.output(0), "ms": round(dt * 1000, 3), "glyphs": scr.glyphs, "broken": why})
        same = all(r["lines"] == runs[0]["lines"] for r in runs)
        print(f"$ {cmd}\n" + "\n".join(runs[0]["lines"]) + ("" if same else "\n  (runs differ!)"))
        res.append({"cmd": cmd, "runs": runs})
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"side": "after", "versions": [f"uharfbuzz {hb.__version__}", f"HarfBuzz {hb.version_string()}"],
                                       "commands": res},
                                      indent=1))
    print(f"{len(COMMANDS)} commands x {a.reps} runs, {bad} broken -> {a.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
