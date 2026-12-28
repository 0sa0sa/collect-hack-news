"""Run the whole benchmark again N more times, to see how much whole runs move.

    uv run python experiments/json-string-mask-scan/repeat.py 2

Same image, same isolation flags and the same machine-wide measurement lock as
`digest term`; network off; rayon comes from the crates `digest term` already fetched
into .cache/term/json-string-mask-scan/cargo. Writes sandbox/out/json-string-mask-scan/repeats/<n>/.
"""
import subprocess
import sys
from pathlib import Path

from digest.term import IMAGE, ISOLATION, measuring

ROOT = Path(__file__).resolve().parents[2]
SLUG = "json-string-mask-scan"
EXP = ROOT / "experiments" / SLUG
CACHE = ROOT / ".cache/term" / SLUG
CMD = ("cp -r /work/exp /tmp/ws && cd /tmp/ws/crate && cargo build --release --offline --locked -q && "
       "target/release/jmask bench fsm,naive,bk,blocked,copy 1,2,4 1,10,100 11 /work/out/speed.json")

for n in range(1, int(sys.argv[1]) + 1):
    out = ROOT / "sandbox/out" / SLUG / "repeats" / str(n)
    out.mkdir(parents=True, exist_ok=True)
    out.chmod(0o777)
    with measuring(ROOT):
        subprocess.run(["docker", "run", "--rm", *ISOLATION, "--network", "none", "-v", f"{EXP}:/work/exp:ro",
                        "-v", f"{out}:/work/out", "-v", f"{CACHE}:/work/cache:ro", "--env", "CARGO_HOME=/work/cache/cargo",
                        "--env", "CARGO_NET_OFFLINE=true", "--entrypoint", "bash", IMAGE, "-c", CMD], check=True)
