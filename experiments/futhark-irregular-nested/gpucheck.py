"""Can this Futhark compiler turn each program into GPU code?

For every progs/*.fut: `futhark opencl --library` (generates the OpenCL host
and kernel code; needs no GPU, nothing is run) three times, timed, and
`futhark dev --gpu` to count the segmented reductions/scans/histograms the
compiler made, i.e. inner parallelism that stays parallel on the GPU.
Usage: python3 gpucheck.py <futhark> <progs_dir> <out.json>
"""
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

futhark, progs, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
version = subprocess.run([futhark, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
rows = []
for src in sorted(progs.glob("*.fut")):
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp) / src.name
        shutil.copy(src, prog)
        times, rc, err = [], 0, ""
        for _ in range(3):
            t0 = time.monotonic()
            r = subprocess.run([futhark, "opencl", "--library", str(prog)], capture_output=True, text=True)
            times.append(time.monotonic() - t0)
            rc, err = r.returncode, r.stderr
        made = sorted(p.name for p in Path(tmp).iterdir() if p.suffix in (".c", ".h"))
        ir = subprocess.run([futhark, "dev", "--gpu", str(prog)], capture_output=True, text=True).stdout
    lines = [line.strip() for line in err.splitlines()]
    limit = next((x for x in lines if x.startswith("Cannot handle")), next((x for x in lines if "limitation" in x), ""))
    rows.append({"program": src.stem, "gpu_code": rc == 0 and bool(made), "exit": rc, "files": made,
                 "compile_s": [round(t, 3) for t in times], "compile_median_s": round(statistics.median(times), 3),
                 "seg_ops": len(re.findall(r"\bseg(?:red|scan|hist)\(", ir)),
                 "segmaps": len(re.findall(r"\bsegmap\(", ir)), "error": limit.split(": (")[0][:160]})

print(f"{version}  (futhark opencl --library, no GPU needed)")
print(f"{'program':10} {'GPU code':10} {'compile (median of 3)':>22} {'segred/scan':>12}")
for r in rows:
    ok = "\x1b[32mOK\x1b[0m        " if r["gpu_code"] else "\x1b[31mREFUSED\x1b[0m   "
    print(f"{r['program']:10} {ok} {r['compile_median_s']:>20.2f} s {r['seg_ops']:>12}")
    if r["error"]:
        print(f"           {r['error'][:80]}")
n_ok = sum(r["gpu_code"] for r in rows)
print(f"GPU code generated: {n_ok}/{len(rows)} programs")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"futhark": version, "programs": rows, "gpu_ok": n_ok, "total": len(rows)}, indent=1) + "\n")
