"""Before: the same 10 commands in a real bash with GNU coreutils, on the files copied out of the font.

    python3 lab/real.py <fs dir> --reps 3 --out results/before/outputs.json
"""
import argparse
import json
import subprocess
import time
from pathlib import Path

from workload import COMMANDS


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fs")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    res = []
    for cmd in COMMANDS:
        runs = []
        for _ in range(a.reps):
            t = time.perf_counter()
            p = subprocess.run(["bash", "-c", cmd], cwd=a.fs, env=env, capture_output=True, text=True)
            ms = (time.perf_counter() - t) * 1000
            runs.append({"lines": (p.stdout + p.stderr).rstrip("\n").split("\n"), "exit": p.returncode, "ms": round(ms, 3)})
        same = all(r["lines"] == runs[0]["lines"] for r in runs)
        print(f"$ {cmd}\n" + "\n".join(runs[0]["lines"]) + ("" if same else "\n  (runs differ!)"))
        res.append({"cmd": cmd, "runs": runs})
    ver = subprocess.run(["bash", "-c", "bash --version | head -1; sort --version | head -1"], capture_output=True, text=True).stdout
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"side": "before", "versions": ver.strip().split("\n"), "commands": res}, indent=1))
    failed = [c["cmd"] for c in res if any(r["exit"] != 0 or r["lines"] == [""] for r in c["runs"])]
    print(f"{len(COMMANDS)} commands x {a.reps} runs -> {a.out}" + (f"; FAILED or empty: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
