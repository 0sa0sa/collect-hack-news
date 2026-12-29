"""Fails loudly (exit 1, "SANITY FAIL: ...") when the workload or an engine's output is wrong.

    python3 -I sanity.py WAV_DIR ENGINE [ENGINE ...]

Checks: the workload is the pinned 100 lines; every engine wrote 100 mono 16-bit WAVs at its own
sample rate; each lasts 0.4-25 s and is not silent; and longer sentences give longer audio
(Pearson r between characters and seconds >= 0.7), which a mix-up of files and lines would break."""
import array
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import LABEL, RATE, WORKLOAD, WORKLOAD_SHA, lines, read_wav, sha256  # noqa: E402


def pearson(x, y) -> float:
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


def main(wav_dir: str, *engines: str) -> None:
    bad = []
    ls = lines()
    if sha256(WORKLOAD) != WORKLOAD_SHA or len(ls) != 100:
        bad.append(f"workload is not the pinned 100 lines ({len(ls)} lines, sha256 {sha256(WORKLOAD)[:16]})")
    for e in engines:
        secs = []
        for i in range(1, len(ls) + 1):
            p = Path(wav_dir) / e / f"{i:03d}.wav"
            if not p.exists():
                bad.append(f"{e}: {p.name} missing"); continue
            rate, pcm = read_wav(p)
            s = array.array("h", pcm)
            dur = len(s) / rate
            rms = math.sqrt(sum(v * v for v in s) / max(len(s), 1))
            if rate != RATE[e]:
                bad.append(f"{e} line {i}: {rate} Hz, want {RATE[e]}")
            if not 0.4 <= dur <= 25:
                bad.append(f"{e} line {i}: {dur:.2f} s long")
            if rms < 200:
                bad.append(f"{e} line {i}: silent (RMS {rms:.0f})")
            secs.append(dur)
        if len(secs) == len(ls):
            r = pearson([len(x) for x in ls], secs)
            if r < 0.7:
                bad.append(f"{e}: length of text and of audio barely agree (r = {r:.2f})")
            print(f"{LABEL[e]:18s} 100 WAVs, {sum(secs):.1f} s in all, {min(secs):.2f}-{max(secs):.2f} s each, "
                  f"r(characters, seconds) = {r:.2f}")
    if bad:
        for b in bad[:10]:
            print("SANITY FAIL:", b)
        sys.exit(1)
    print(f"sanity ok: workload sha256 {WORKLOAD_SHA[:16]}..., {len(engines)} engine(s)")


if __name__ == "__main__":
    main(*sys.argv[1:])
