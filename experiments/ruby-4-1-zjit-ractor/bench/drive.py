"""Measurement driver: runs each condition in fresh processes, writes JSON, prints a table.

  python3 -I drive.py boot   RUBY OUT.json     # startup time, 3 warm-ups + 20 runs per command
  python3 -I drive.py ractor RUBY OUT.json     # Ractor vs fork JSON parsing, inline/pre, N = 1, 2, 4; 1 warm-up + 10 runs
  python3 -I drive.py jit    RUBY OUT.json     # ruby-bench: interpreter / YJIT / ZJIT, 5 warm-up + 10 timed iterations

Any wrong output (missing suggestion, bad checksum, JIT not actually on) exits 1.
"""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = Path("/work/cache/ruby-bench")
JIT_BENCHES = ["optcarrot", "rubykon", "ruby-json", "binarytrees", "nbody", "fannkuchredux"]


def summary(xs: list[float]) -> dict:
    return {"median": round(statistics.median(xs), 4), "min": round(min(xs), 4), "max": round(max(xs), 4),
            "count": len(xs), "runs": [round(x, 4) for x in xs]}


def fail(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def boot(ruby: str, out: Path) -> None:
    cases = {
        "ruby -e 0": ([ruby, "-e", "0"], None),
        "ruby --disable-gems -e 0": ([ruby, "--disable-gems", "-e", "0"], None),
        "NameError + did_you_mean": ([ruby, "-e", "putz 1"], "Did you mean?"),
    }
    res = {}
    for name, (cmd, want) in cases.items():
        times = []
        for i in range(23):
            t0 = time.perf_counter()
            p = subprocess.run(cmd, capture_output=True, text=True)
            dt = (time.perf_counter() - t0) * 1000
            if want and want not in p.stderr:
                fail(f"{name}: expected {want!r} in stderr, got {p.stderr[-300:]!r}")
            if not want and p.returncode:
                fail(f"{name}: exit {p.returncode}")
            if i >= 3:
                times.append(dt)
        res[name] = summary(times)
        print(f"{name:28s} median {res[name]['median']:7.1f} ms  (min {res[name]['min']:.1f}, max {res[name]['max']:.1f}, n=20)", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"unit": "ms", "cases": res}, indent=1) + "\n")


def ractor(ruby: str, out: Path) -> None:
    res = []
    for gen in ("inline", "pre"):
      for mode in ("ractor", "fork"):
        for n in (1, 2, 4):
            secs = []
            for i in range(11):
                p = subprocess.run([ruby, str(HERE / "ractor_json.rb"), mode, str(n), gen], capture_output=True, text=True)
                if p.returncode:
                    fail(f"{gen} {mode} N={n}: {p.stderr.strip()[-400:]}")
                line = json.loads(p.stdout.strip().splitlines()[-1])
                if line["docs"] != 20000 * n or line["json"] != "3.3.2" or line["gen"] != gen:
                    fail(f"wrong workload: {line}")
                if i:
                    secs.append(line["secs"])
            s = summary(secs)
            res.append({"gen": gen, "mode": mode, "workers": n, "docs": 20000 * n, **s})
            print(f"{gen:6s} {mode:6s} N={n}  {20000 * n:6d} docs  median {s['median']:.3f} s  (min {s['min']:.3f}, max {s['max']:.3f}, n=10)", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"unit": "s", "results": res}, indent=1) + "\n")


def jit(ruby: str, out: Path) -> None:
    res = []
    for bench in JIT_BENCHES:
        row = {"bench": bench}
        for mode, flag, tag in (("interp", None, None), ("yjit", "--yjit", "+YJIT"), ("zjit", "--zjit", "+ZJIT")):
            rj = Path(f"/tmp/jit-{bench}-{mode}.json")
            rj.unlink(missing_ok=True)
            env = {**os.environ, "WARMUP_ITRS": "5", "MIN_BENCH_ITRS": "10", "MIN_BENCH_TIME": "0",
                   "RESULT_JSON_PATH": str(rj)}
            cmd = [ruby] + ([flag] if flag else []) + [str(BENCH / "benchmarks" / bench / "benchmark.rb")]
            p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=BENCH)
            if p.returncode or not rj.exists():
                fail(f"{bench} {mode}: exit {p.returncode}: {p.stderr.strip()[-400:]}")
            d = json.loads(rj.read_text())
            desc = d["RUBY_DESCRIPTION"]
            if (tag and tag not in desc) or (not tag and ("+YJIT" in desc or "+ZJIT" in desc)) or len(d["bench"]) != 10:
                fail(f"{bench} {mode}: JIT state or iteration count wrong: {desc!r}, {len(d['bench'])} iterations")
            ms = [t * 1000 for t in d["bench"]]
            row[mode] = {**summary(ms), "maxrss_mib": round(d.get("maxrss", 0) / 2**20, 1)}
        row["zjit_over_yjit"] = round(row["zjit"]["median"] / row["yjit"]["median"], 3)
        res.append(row)
        print(f"{bench:14s} interp {row['interp']['median']:8.1f} ms  yjit {row['yjit']['median']:7.1f} ms  "
              f"zjit {row['zjit']['median']:7.1f} ms  zjit/yjit {row['zjit_over_yjit']:.2f}", flush=True)
    faster = sum(r["zjit_over_yjit"] < 1 for r in res)
    clear = sum(r["zjit_over_yjit"] < 0.95 for r in res)
    slower = sum(r["zjit_over_yjit"] > 1.05 for r in res)
    print(f"ZJIT faster than YJIT on {faster} of {len(res)} benchmarks "
          f"(by more than 5%: {clear}, slower by more than 5%: {slower})", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"unit": "ms per iteration", "commit": "ad736c2140ac3baa10b7fab4ed18f760f27a47d9",
                               "results": res, "zjit_faster": faster,
                               "zjit_faster_5pct": clear, "zjit_slower_5pct": slower}, indent=1) + "\n")


if __name__ == "__main__":
    {"boot": boot, "ractor": ractor, "jit": jit}[sys.argv[1]](os.path.abspath(sys.argv[2]), Path(sys.argv[3]))
