"""Build every program for one backend, 3 times, timing each stage and sizing the output.

usage: python3 compile.py <backend> <dither-root> <build-dir> <out.json>
backends: vm (Dither -> IR for the VM), dc (Dither -> C -> gcc), dj (Dither -> JS),
          c (hand-written C -> gcc), c-default (same C without -ffp-contract=off; control)
The last of the 3 builds is left in <build-dir> for bench.py.
"""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

PROGS = ["empty", "mandel", "particles", "life"]
REPS = 3
EXP = Path(__file__).resolve().parent.parent
CFLAGS = "-fsigned-char -ffp-contract=off"


def timed(cmd: list[str], cwd: Path) -> float:
    t = time.perf_counter()
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    dt = time.perf_counter() - t
    if r.returncode:
        sys.exit(f"FAILED: {' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return dt


def main() -> None:
    backend, root, build, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    build.mkdir(parents=True, exist_ok=True)
    cli = str(root / "editor/cmdline/index.js")
    res = {"backend": backend, "reps": REPS, "programs": {}}
    for p in PROGS:
        src_dh, src_c = EXP / "progs" / f"{p}.dh", EXP / "progs" / f"{p}.c"
        stages: dict[str, list[float]] = {}
        for _ in range(REPS):
            if backend == "vm":
                stages.setdefault("dither_to_ir", []).append(timed(["node", cli, "-t", "vm", "-o", f"{p}.dsm", str(src_dh)], build))
                art = build / f"{p}.dsm"
            elif backend == "dj":
                stages.setdefault("dither_to_js", []).append(timed(["node", cli, "-t", "js", "-o", f"{p}.dj.js", str(src_dh)], build))
                art = build / f"{p}.dj.js"
            elif backend == "dc":
                stages.setdefault("dither_to_c", []).append(timed(["node", cli, "-t", "c", "-o", f"{p}.dc.c", str(src_dh)], build))
                stages.setdefault("gcc", []).append(timed(["bash", str(EXP / "tools/dc.sh"), str(root), f"{p}.dc.c", f"{p}.dc", CFLAGS], build))
                art = build / f"{p}.dc"
            elif backend in ("c", "c-default"):
                flags = ["-O3"] + (["-ffp-contract=off"] if backend == "c" else [])
                name = f"{p}.{backend}.bin"
                stages.setdefault("gcc", []).append(timed(["gcc", *flags, str(src_c), "-o", name], build))
                art = build / name
            else:
                sys.exit(f"unknown backend {backend}")
        total = [sum(x) for x in zip(*stages.values())]
        res["programs"][p] = {
            "stages": {k: {"runs": [round(v, 4) for v in vs], "median": round(statistics.median(vs), 4)} for k, vs in stages.items()},
            "total_median_s": round(statistics.median(total), 4),
            "artifact": art.name, "bytes": art.stat().st_size,
        }
        if backend == "dc":
            res["programs"][p]["c_source_bytes"] = (build / f"{p}.dc.c").stat().st_size
            res["programs"][p]["c_source_lines"] = (build / f"{p}.dc.c").read_text().count("\n")
        r = res["programs"][p]
        extra = f"  (C source {r['c_source_lines']} lines)" if backend == "dc" else ""
        print(f"{backend:9s} {p:9s} build {r['total_median_s']*1000:8.1f} ms  {r['artifact']:18s} {r['bytes']/1024:8.1f} KB{extra}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n")


main()
