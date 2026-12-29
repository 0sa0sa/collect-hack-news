"""Time every engine on the same 100 lines, pinned to one CPU core, for R rounds.

    python3 -I bench.py OUT_DIR ROUNDS ENGINE [ENGINE ...]

Each round starts a fresh process per engine (load the voice, warm up on 5 lines, then time each of
the 100 lines in memory; the WAV is written outside the timed part). Engine order rotates per
round. Writes OUT_DIR/bench-<engine>.json and keeps round 1's WAVs in OUT_DIR/wav/<engine>/."""
import os
import shutil
import statistics as st
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import LABEL, RATE, WORKLOAD, bench_cmd, lines, read_wav, sha256, write_json  # noqa: E402


def one(engine: str, rnd: int) -> dict:
    tmp = Path(f"/tmp/wav-{engine}-{rnd}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    cmd, env = bench_cmd(engine, str(tmp))
    p = subprocess.run(["taskset", "-c", "0", *cmd], env=env, capture_output=True, text=True, cwd="/tmp")
    if p.returncode:
        sys.exit(f"{engine} round {rnd} failed: {p.stderr[-2000:]}")
    rows, maxrss = [], None
    for ln in p.stdout.splitlines():
        a = ln.split()
        if a[0] == "maxrss_kb":
            maxrss = int(a[1])
        else:
            i, n, ns = map(int, a)
            wav = tmp / f"{i:03d}.wav"
            rate, pcm = read_wav(wav)
            assert rate == RATE[engine] and len(pcm) == 2 * n, (engine, i, rate, len(pcm), n)
            rows.append({"i": i, "samples": n, "ns": ns, "sha256": sha256(wav)})
    return {"round": rnd, "maxrss_kb": maxrss, "lines": rows, "dir": str(tmp)}


def main(out: str, rounds: str, *engines: str) -> None:
    out, rounds = Path(out), int(rounds)
    n = len(lines())
    runs = {e: [] for e in engines}
    for r in range(1, rounds + 1):
        order = engines[(r - 1) % len(engines):] + engines[:(r - 1) % len(engines)]
        for e in order:
            res = one(e, r)
            if len(res["lines"]) != n:
                sys.exit(f"{e} round {r}: {len(res['lines'])} of {n} lines")
            if r == 1:
                dst = out / "wav" / e
                shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(res["dir"], dst)
            shutil.rmtree(res.pop("dir"))
            runs[e].append(res)
        print(f"round {r}/{rounds}: " + ", ".join(
            f"{e} {sum(x['ns'] for x in runs[e][-1]['lines']) / 1e9:.2f} s" for e in engines), flush=True)
    for e in engines:
        rtf = [sum(x["ns"] for x in rr["lines"]) / 1e9 / (sum(x["samples"] for x in rr["lines"]) / RATE[e]) for rr in runs[e]]
        audio = sum(x["samples"] for x in runs[e][0]["lines"]) / RATE[e]
        same = sum(len({rr["lines"][i]["sha256"] for rr in runs[e]}) == 1 for i in range(n))
        write_json(out / f"bench-{e}.json", {"engine": e, "label": LABEL[e], "rate": RATE[e], "rounds": rounds,
                                             "workload_sha256": sha256(WORKLOAD), "cpu": "taskset -c 0 (one core)",
                                             "rtf_per_round": rtf, "audio_s": audio, "identical_lines": same, "runs": runs[e]})
        print(f"{LABEL[e]:18s} RTF median {st.median(rtf):.4f} (min {min(rtf):.4f}, max {max(rtf):.4f}), "
              f"{audio:.1f} s of audio, identical WAV in all {rounds} rounds: {same}/{n} lines")


if __name__ == "__main__":
    main(*sys.argv[1:])
