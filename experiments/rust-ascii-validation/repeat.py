"""Run the whole benchmark again N more times, to see how much whole runs move.

    uv run python experiments/rust-ascii-validation/repeat.py 2

Same image, same isolation flags and the same machine-wide measurement lock as
`digest term`; network off. Writes sandbox/out/rust-ascii-validation/repeats/<n>/.
"""
import subprocess
import sys
from pathlib import Path

from digest.term import IMAGE, ISOLATION, measuring

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments/rust-ascii-validation"
FNS = "from_utf8,naive,branchless,neon,std_is_ascii"
CMD = ("cp -r /work/exp /tmp/ws && cd /tmp/ws/crate && cargo build --release --offline -q && "
       f"target/release/bench sweep {FNS} /work/out/sweep.json && "
       f"target/release/bench early {FNS} /work/out/early.json")

for n in range(1, int(sys.argv[1]) + 1):
    out = ROOT / "sandbox/out/rust-ascii-validation/repeats" / str(n)
    out.mkdir(parents=True, exist_ok=True)
    out.chmod(0o777)
    with measuring(ROOT):
        subprocess.run(["docker", "run", "--rm", *ISOLATION, "--network", "none", "-v", f"{EXP}:/work/exp:ro",
                        "-v", f"{out}:/work/out", "--entrypoint", "bash", IMAGE, "-c", CMD], check=True)
