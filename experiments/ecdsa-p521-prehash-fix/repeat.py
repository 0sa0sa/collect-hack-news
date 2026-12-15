"""Time signing again in N more whole runs per version, to see how much whole runs move.

    uv run python experiments/ecdsa-p521-prehash-fix/repeat.py 10

Same image, same isolation flags and the same machine-wide measurement lock as
`digest term`; network off, crates from the cache filled by `digest term`'s fetch.
Each run is a fresh container that builds both versions, then runs `p521lab bench`
(10 warm-up + 100 samples per length) for 0.17.0 and 0.17.1 in alternating order.
Writes sandbox/out/ecdsa-p521-prehash-fix/repeats/<n>/bench-{before,after}.json and
repeats/summary.json.
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path

from digest.term import IMAGE, ISOLATION, measuring

ROOT = Path(__file__).resolve().parents[2]
SLUG = "ecdsa-p521-prehash-fix"
EXP, CACHE = ROOT / "experiments" / SLUG, ROOT / ".cache/term" / SLUG
OUTS = ROOT / "sandbox/out" / SLUG / "repeats"


def cmd(n: int) -> str:
    order = ("before", "after") if n % 2 else ("after", "before")
    build = " && ".join(f"(cd /tmp/ws/{s} && cargo build --release --offline --locked -q)" for s in order)
    runs = " && ".join(f"/tmp/ws/{s}/target/release/p521lab bench /work/out/bench-{s}.json" for s in order)
    return f"cp -r /work/exp /tmp/ws && {build} && {runs}"


def main() -> None:
    n_runs = int(sys.argv[1])
    for n in range(1, n_runs + 1):
        out = OUTS / str(n)
        out.mkdir(parents=True, exist_ok=True)
        out.chmod(0o777)
        with measuring(ROOT):
            subprocess.run(["docker", "run", "--rm", *ISOLATION, "--network", "none",
                            "--env", "CARGO_HOME=/work/cache/cargo", "--env", "CARGO_NET_OFFLINE=true",
                            "-v", f"{EXP}:/work/exp:ro", "-v", f"{CACHE}:/work/cache:ro", "-v", f"{out}:/work/out",
                            "--entrypoint", "bash", IMAGE, "-c", cmd(n)], check=True)
    rows = {}
    for side in ("before", "after"):
        for n in range(1, n_runs + 1):
            for c in json.loads((OUTS / str(n) / f"bench-{side}.json").read_text())["by_length"]:
                rows.setdefault(f"{side}/{c['len']}", []).append(c["median_us"])
    summary = {k: {"run_medians_us": v, "median_of_medians_us": statistics.median(v), "min_us": min(v), "max_us": max(v)}
               for k, v in rows.items()}
    ratios = [a / b for a, b in zip(rows["after/66"], rows["before/66"])]
    summary["after_over_before_66B_per_run"] = [round(r, 4) for r in ratios]
    (OUTS / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"{'version/bytes':<14} {'median of run medians':>22} {'min-max across runs':>22}")
    for k, v in summary.items():
        if "/" in k:
            print(f"{k:<14} {v['median_of_medians_us']:>22.1f} {v['min_us']:>10.1f}-{v['max_us']:<10.1f}")
    print("0.17.1 / 0.17.0 at 66 B, per run:", ", ".join(f"{r:.3f}" for r in ratios))


main()
