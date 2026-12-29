"""Peak memory (max RSS) and wall time of each engine's own command line, one process per sentence.

    python3 -I cli_mem.py OUT.json ENGINE [ENGINE ...]     (engines: kanti espeak piper python true)

5 lines x 3 repetitions, each process pinned to core 0 and started by bin/peakrss (a small C parent,
see peakrss.c). Controls: `python` is an interpreter that does nothing (the floor under Piper's number)
and `true` is /bin/true (the floor under every number)."""
import os
import re
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import C, ESPEAK, ESPEAK_LIB, HERE, LABEL, PIPER_MODEL, lines, read_wav, write_json  # noqa: E402

PICK = [1, 13, 49, 50, 51]   # short, the classic pangram, the two longest Kanti lines, first Harvard line
REPS = 3


def cmd(engine: str, text: str, wav: str):
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp/home", "LANG": "C.UTF-8"}
    if engine == "kanti":
        return [str(HERE / "bin/kanti"), text, wav], env, None
    if engine == "espeak":
        return ([str(ESPEAK / "bin/espeak-ng"), f"--path={ESPEAK_LIB}", "-v", "en-us", "-w", wav, text],
                env | {"LD_LIBRARY_PATH": str(ESPEAK_LIB)}, None)
    if engine == "piper":
        return ([sys.executable, "-m", "piper_tts", "-m", str(PIPER_MODEL), "-f", wav],
                env | {"PYTHONPATH": str(C / "py")}, text)
    if engine == "python":
        return [sys.executable, "-c", "pass"], env, None
    if engine == "true":
        return ["/bin/true"], env, None
    raise ValueError(engine)


def main(out: str, *engines: str) -> None:
    ls = lines()
    res = {}
    for e in engines:
        rows = []
        for rep in range(REPS):
            for i in PICK:
                wav = f"/tmp/cli-{e}.wav"
                Path(wav).unlink(missing_ok=True)
                argv, env, stdin = cmd(e, ls[i - 1], wav)
                t0 = time.perf_counter()
                p = subprocess.run(["taskset", "-c", "0", str(HERE / "bin/peakrss"), *argv], env=env, cwd="/tmp",
                                   input=(stdin or "").encode(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                wall = time.perf_counter() - t0
                err = p.stderr.decode()
                m = re.search(r"peakrss_kb (\d+) exit (\d+)\s*$", err)
                if p.returncode or not m:
                    sys.exit(f"{e} line {i} failed: {err[-1500:]}")
                control = e in ("python", "true")
                samples = 0 if control else len(read_wav(wav)[1]) // 2
                if not control and samples == 0:
                    sys.exit(f"{e} line {i}: empty WAV")
                rows.append({"rep": rep + 1, "i": i, "maxrss_kb": int(m.group(1)), "wall_s": wall, "samples": samples})
        peak = [max(r["maxrss_kb"] for r in rows if r["rep"] == k + 1) for k in range(REPS)]
        res[e] = {"label": LABEL.get(e, {"python": "python3 -c pass", "true": "/bin/true"}.get(e)), "rows": rows, "peak_kb_per_rep": peak,
                  "wall_median_s": st.median(r["wall_s"] for r in rows)}
        print(f"{res[e]['label']:18s} peak RSS {st.median(peak) / 1024:7.1f} MB (reps: {', '.join(f'{p / 1024:.1f}' for p in peak)}), "
              f"median wall per command {res[e]['wall_median_s']:.3f} s", flush=True)
    write_json(out, {"lines": PICK, "reps": REPS, "cpu": "taskset -c 0", "engines": res})


if __name__ == "__main__":
    main(*sys.argv[1:])
