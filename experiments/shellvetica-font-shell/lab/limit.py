"""How long can a session get before the output breaks, and is HarfBuzz's operation budget the reason?

    python3 lab/limit.py --max 40 --out results/after/limit.json

For n = 1..max commands, a session is shaped and counted as correct only if no "Out of memory" text is
drawn, every command got a prompt line, and every command's output equals its output when run alone in
the same shaper. Three shapers read the same font and the same sessions:
  uharfbuzz  the PyPI wheel (HarfBuzz 15.0.0), what every other step uses
  c-stock    lab/hbshape.c on HarfBuzz 15.0.0 built from source with its own limits
  c-ops      the same source with HB_BUFFER_MAX_OPS_FACTOR raised 256x, nothing else changed
Workloads: the 10 commands of workload.py repeated (mixed), and single commands repeated. The C builds
run the first three only. A workload stops at its first broken n.
"""
import argparse
import json
from pathlib import Path

from sv import Shell, broken, run_c
from workload import COMMANDS, session

WORKLOADS = {"mixed": session,
             "echo hello world": lambda n: ["echo hello world"] * n,
             "true": lambda n: ["true"] * n,
             "echo a | cat": lambda n: ["echo a | cat"] * n,
             "echo " + "x" * 30: lambda n: ["echo " + "x" * 30] * n}
C_WORKLOADS = ["mixed", "echo hello world", "true"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=40)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sh = Shell()
    shapers = {
        "uharfbuzz": lambda cmds: sh.run(cmds)[0],
        "c-stock": lambda cmds: run_c("bin/hbshape-stock", cmds)[0],
        "c-ops": lambda cmds: run_c("bin/hbshape-ops", cmds)[0],
    }
    res = {}
    for sname, shape in shapers.items():
        for wname, make in WORKLOADS.items():
            if sname != "uharfbuzz" and wname not in C_WORKLOADS:
                continue
            solo = {c: shape([c]).output(0) for c in set(make(len(COMMANDS)))}
            first, why_first, rows = None, None, []
            for n in range(1, a.max + 1):
                cmds = make(n)
                scr = shape(cmds)
                why = broken(scr, n)
                if why is None:
                    bad = [k for k in range(n) if scr.output(k) != solo[cmds[k]]]
                    if bad:
                        why = f"command {bad[0] + 1} ({cmds[bad[0]]!r}) printed {scr.output(bad[0])!r}"
                rows.append({"n": n, "ok": why is None, "why": why, "glyphs": scr.glyphs})
                if why:
                    first, why_first = n, why
                    break
            res[f"{sname}/{wname}"] = {"first_broken": first, "why": why_first, "rows": rows}
            print(f"{sname:10s} {wname:18s} first broken at n = {first if first else f'none up to {a.max}'}"
                  + (f": {why_first}" if why_first else ""))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"max": a.max, "results": res}, indent=1))
    # Sanity: the C build with HarfBuzz's own limits must agree with the wheel, or the comparison means nothing.
    agree = all(res[f"c-stock/{w}"]["first_broken"] == res[f"uharfbuzz/{w}"]["first_broken"] for w in C_WORKLOADS)
    print("c-stock agrees with the uharfbuzz wheel" if agree else "c-stock DISAGREES with the uharfbuzz wheel")
    return 0 if agree else 1


if __name__ == "__main__":
    raise SystemExit(main())
