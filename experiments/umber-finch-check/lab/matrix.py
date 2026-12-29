"""4 stages x 5 synthetic folders (+2 controls), and 7 line shapes of the same log event.

Each case is built in a fresh temp folder, the detector runs once on it, and its exit
code and RESULT line are compared with what the README's table says it should be.
"""
import sys
import tempfile
from collections import Counter
from pathlib import Path

from common import detect, fail, write
from fixtures import CASES, EXPECT, FORMATS, BASE, build

SECRET = "FAKE-0000"


def run_case(case: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        return detect(build(Path(tmp), case))


def main(out: str) -> None:
    rows = []
    for stage, label, case in CASES:
        r = run_case(case)
        code, text = EXPECT[stage]
        ok = r["exit"] == code and text in r["result"]
        if r["stderr"]:
            fail(f"{stage}/{label}: stderr {r['stderr'][:200]!r}")
        rows.append({"stage": stage, "label": label, "exit": r["exit"], "result": r["result"], "ok": ok,
                     "leaks_fake_value": SECRET in r["stdout"], "stdout": r["stdout"]})
    by = Counter((x["stage"], x["ok"]) for x in rows)
    print(f"{'expected stage':16} match  exit  RESULT (first words)")
    for stage in EXPECT:
        group = [x for x in rows if x["stage"] == stage]
        words = sorted({" ".join(x["result"].split()[:4]) for x in group})
        print(f"{stage:16} {by[(stage, True)]}/{len(group)}    {EXPECT[stage][0]}     {' | '.join(words)}")
    for x in rows:
        if not x["ok"]:
            print(f"  MISMATCH {x['stage']}/{x['label']}: exit {x['exit']} {x['result'][:60]}")
    four = [x for x in rows if x["stage"] in ("none", "started", "activated", "ran")]
    hits = sum(x["ok"] for x in four)
    print(f"4 stages: {hits}/{len(four)} match ({100 * hits / len(four):.0f}%), "
          f"controls: {sum(x['ok'] for x in rows if x not in four)}/{len(rows) - len(four)}; "
          f"fake record values printed: {sum(x['leaks_fake_value'] for x in rows)}")

    fmts = []
    for label, event in FORMATS:
        r = run_case({"logs": {"main.log": BASE + event}})
        fmts.append({"label": label, "line": event.rstrip("\r\n"), "exit": r["exit"], "result": r["result"],
                     "detected": "ACTIVATED" in r["result"]})
    print("same 'worker forked' event, other line shapes:")
    for f in fmts:
        print(f"  {'detected' if f['detected'] else 'MISSED  '}  {f['label']}")
    write(out, {"cases": rows, "formats": fmts, "match": hits, "total": len(four)})
    # Sanity: the positive and negative controls must behave, or the fixtures are wrong.
    if not rows[0]["ok"] or not any(x["ok"] for x in rows if x["stage"] == "ran") or not fmts[0]["detected"]:
        fail("controls did not behave: the fixtures or the detector are not what we think")


if __name__ == "__main__":
    main(sys.argv[1])
