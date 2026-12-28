"""Before: the same one-line programs in real Lua 5.4.9 (built from lua.org's source in the previous step).

    python3 lab/lua_run.py <lua binary> --reps 10 --out results/before/lua.json

Runs the 7 README programs, the loop sweeps and the limit cases with `lua -e`. Checks the 7 against outputs
written down in programs.py and exits 1 on any difference, so a wrong workload fails loudly.
"""
import argparse
import json
import statistics
import subprocess
import time
from pathlib import Path

from programs import EXPECT, LIMITS, PROGRAMS, sweep_programs


def lua(binary: str, program: str) -> tuple[str, str, int, float]:
    t0 = time.perf_counter()
    p = subprocess.run([binary, "-e", program], capture_output=True, text=True, timeout=60)
    return p.stdout.rstrip("\n"), p.stderr.strip(), p.returncode, (time.perf_counter() - t0) * 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lua")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    version = subprocess.run([a.lua, "-v"], capture_output=True, text=True).stdout.strip()
    print(version)
    lua(a.lua, "print(1)")  # warm-up
    res, bad = {}, 0
    print(f"{'program':12} {'lines':>5} {'ms (median of %d, process start included)' % a.reps}")
    for pid, label, prog, _, _ in PROGRAMS:
        out, err, code, _ = lua(a.lua, prog)
        ms = [lua(a.lua, prog)[3] for _ in range(a.reps)]
        ok = out == EXPECT[pid] and code == 0
        bad += not ok
        res[pid] = {"program": prog, "output": out, "error": err or None, "ms": [round(x, 3) for x in ms]}
        first = out.splitlines()
        print(f"{pid:12} {len(first):5d} {statistics.median(ms):8.3f}   {' '.join(first[:6]).replace(chr(9), ' ')}{' ...' if len(first) > 6 else ''}"
              + ("" if ok else "   <-- NOT THE EXPECTED OUTPUT"))
    sweeps, bad_sweep = {}, 0
    for sid, tier, n, prog, want in sweep_programs():
        out, err, code, _ = lua(a.lua, prog)
        bad_sweep += out != want
        sweeps[sid] = {"output": out}
    limits = {}
    for cid, _, prog, _, _ in LIMITS:
        out, err, code, _ = lua(a.lua, prog)
        limits[cid] = {"output": out or None, "error": err.splitlines()[0] if err else None}
    print("limit cases in real Lua: " + ", ".join(f"{k}={v['output'] or v['error']}" for k, v in limits.items() if k.startswith(("digits-11", "array-fast-25", "steps-loop-30000"))))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"version": version, "programs": res, "sweeps": sweeps, "limits": limits},
                                      ensure_ascii=False, indent=1))
    print(f"{len(PROGRAMS)} programs as expected: {len(PROGRAMS) - bad}/{len(PROGRAMS)}, sweep sums wrong: {bad_sweep} -> {a.out}")
    return 1 if bad or bad_sweep else 0


if __name__ == "__main__":
    raise SystemExit(main())
