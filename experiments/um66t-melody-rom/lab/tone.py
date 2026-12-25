"""After 3: make the tones the way the post describes and measure their pitch with an FFT.

For each scale ROM row we run the fitted 7-bit LFSR (results/after/lfsr.json) tick by tick at
32768 Hz: load the start value, shift once per tick, reload when the end state comes up. The
output is high for the first N//2 ticks of each reload cycle (the 50 % duty is our assumption;
the period comes only from when the register reaches its end state). We measure the
fundamental of
  (a) the 32768 Hz tick stream itself, and
  (b) the same signal resampled to 44100 Hz by sample-and-hold, i.e. what the WAV file holds,
with a Hann window, zero padding to 2^21 points and parabolic interpolation of the peak.
Control: a square wave at the exact equal-tempered frequency, made and measured the same way,
shows the error of the measurement itself.

Writes WAV files for songs 1 and 3 (public domain melodies). Song 2 is a 1934 song still in
copyright in many places, so we render no audio for it.

    python3 -I tone.py results/after/lfsr.json results/after/tone.json results/after/wav
"""
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/work/cache/py")
import json  # noqa: E402

import numpy as np  # noqa: E402

from common import CLOCK, cents, decode, die, et_freq, nxt, parse_post, rev7, write_json  # noqa: E402

SR = 44100
SECONDS = 2.0
NFFT = 1 << 21


def lfsr_ticks(fit: dict, start: int, n: int, ticks: int) -> tuple[np.ndarray, list]:
    s0 = start if fit["bit_order"] == "msb-first" else rev7(start)
    out = np.zeros(ticks, dtype=np.float64)
    v, k, cycles = s0, 0, []
    for t in range(ticks):
        out[t] = 1.0 if k < n // 2 else 0.0
        v, k = nxt(fit["model"], fit["taps"], fit["xnor"], v), k + 1
        if v == fit["end"]:
            cycles.append(k)
            v, k = s0, 0
    return out - out.mean(), cycles


def hold(x: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    idx = (np.arange(int(len(x) * dst_rate / src_rate)) * src_rate) // dst_rate
    return x[idx]


def f0(x: np.ndarray, rate: int, lo: float = 200.0, hi: float = 1500.0) -> float:
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)), NFFT))
    freqs = np.fft.rfftfreq(NFFT, 1 / rate)
    band = np.nonzero((freqs >= lo) & (freqs <= hi))[0]
    i = band[np.argmax(spec[band])]
    a, b, c = np.log(spec[i - 1:i + 2] + 1e-300)
    return float(freqs[i] + (a - c) / (2 * (a - 2 * b + c)) * (freqs[1] - freqs[0]))


fit_doc = json.loads(Path(sys.argv[1]).read_text())
if not fit_doc["fits"]:
    die("no fitted LFSR in lfsr.json")
fit = next((f for f in fit_doc["fits"] if f["bit_order"] == "msb-first"), fit_doc["fits"][0])
post = parse_post()
rows = []
print("note    N   32768/N   FFT 32768Hz   FFT 44.1kHz   control(ET)")
for s in post["scale"]:
    n, expect, target = s["n"], CLOCK / s["n"], et_freq(s["note"])
    x, cycles = lfsr_ticks(fit, int(s["start"], 2), n, int(CLOCK * SECONDS))
    if set(cycles) != {n}:
        die(f"{s['note']}: reload cycles {sorted(set(cycles))}, expected all {n}")
    fa = f0(x, CLOCK)
    fb = f0(hold(x, CLOCK, SR), SR)
    t = np.arange(int(SR * SECONDS)) / SR
    ctrl = np.where((t * target) % 1.0 < 0.5, 1.0, 0.0)
    fc = f0(ctrl - ctrl.mean(), SR)
    rows.append({"note": s["note"], "n": n, "expect_hz": round(expect, 4), "fft_tick_hz": round(fa, 4),
                 "fft_wav_hz": round(fb, 4), "diff_tick_hz": round(fa - expect, 4), "diff_wav_hz": round(fb - expect, 4),
                 "wav_cents_vs_et": round(cents(fb, target), 3), "claimed_cents": s["cents"],
                 "control_target_hz": round(target, 4), "control_hz": round(fc, 4),
                 "control_diff_hz": round(fc - target, 4)})
    print(f"{s['note']:<4} {n:>4}  {expect:>8.3f}  {fa:>11.3f}  {fb:>12.3f}  {fc - target:>+9.4f} Hz")
mt = max(abs(r["diff_tick_hz"]) for r in rows)
mw = max(abs(r["diff_wav_hz"]) for r in rows)
mc = max(abs(r["control_diff_hz"]) for r in rows)
mcents = max(abs(r["wav_cents_vs_et"] - r["claimed_cents"]) for r in rows)
if mc > 0.05:
    die(f"control is off by {mc:.4f} Hz: the FFT measurement itself is not trustworthy")
print(f"max |FFT - 32768/N|: {mt:.4f} Hz (tick stream), {mw:.4f} Hz (44.1 kHz WAV); control {mc:.4f} Hz")
print(f"max |cents from the WAV - claimed cents|: {mcents:.3f}")

# Songs 1 and 3 as WAV, from the decoded ROM bits. Tempo is our choice: eighth = 0.16 s.
notes = decode(post["words"], post["scale"])
start_of = {s["note"]: (int(s["start"], 2), s["n"]) for s in post["scale"]}
beat = {"eighth": 0.16, "quarter": 0.32, "half": 0.64}
wavdir = Path(sys.argv[3])
wavdir.mkdir(parents=True, exist_ok=True)
songs = {}
for idx, song in ((1, "Jingle Bells"), (3, "We Wish You a Merry Christmas")):
    parts = []
    for nt in (n for n in notes if n["song"] == song):
        st, n = start_of[nt["note"]]
        x, _ = lfsr_ticks(fit, st, n, int(CLOCK * beat[nt["dur"]]))
        y = hold(x, CLOCK, SR)
        y[-int(SR * 0.012):] = 0.0  # short gap so repeated notes are heard as separate
        parts.append(y)
    sig = np.concatenate(parts) * 0.25
    path = wavdir / f"song{idx}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((sig * 32767).astype("<i2").tobytes())
    songs[song] = {"file": str(path), "seconds": round(len(sig) / SR, 2), "notes": len(parts)}
    print(f"wrote {path} ({len(parts)} notes, {len(sig) / SR:.2f} s)")
print("song 2 (1934, in copyright in many places): no audio rendered")
write_json(sys.argv[2], {"fit": fit, "rows": rows, "max_diff_tick_hz": mt, "max_diff_wav_hz": mw,
                         "max_control_diff_hz": mc, "max_cents_vs_claimed": mcents, "songs": songs})
