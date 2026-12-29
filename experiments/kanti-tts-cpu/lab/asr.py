"""Intelligibility: transcribe round 1's WAVs with Whisper (faster-whisper, CTranslate2 weights) and
score the word error rate against the text each engine was given.

    python3 -I asr.py WAV_DIR OUT.json MODEL[,MODEL] ENGINE [ENGINE ...]

Both sides of the comparison go through openai-whisper's EnglishTextNormalizer (so "2.4" and
"two point four", "o'clock" etc. count as the same words). Decoding: English, beam 5, temperature 0,
no previous-text conditioning, no VAD, int8 weights on 2 threads. WER = (S + D + I) / reference words.
Sanity check: the same transcripts scored against the wrong sentence (shifted by one) must score
far worse, or the pairing of files and sentences is broken."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["HF_HUB_OFFLINE"] = "1"
from common import C, LABEL, lines, write_json  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402
from normalizers import EnglishTextNormalizer  # noqa: E402

NORM = EnglishTextNormalizer()


def words(s: str) -> list[str]:
    return NORM(s).split()


def edits(ref: list[str], hyp: list[str]) -> int:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1]


def wer(pairs) -> float:
    e = sum(edits(words(r), words(h)) for r, h in pairs)
    return e / sum(len(words(r)) for r, _ in pairs)


def main(wav_dir: str, out: str, models: str, *engines: str) -> None:
    refs = lines()
    res = {}
    for m in models.split(","):
        model = WhisperModel(str(C / f"models/whisper-{m}"), device="cpu", compute_type="int8", cpu_threads=2)
        res[m] = {}
        for e in engines:
            t0 = time.perf_counter()
            rows = []
            for i, ref in enumerate(refs, 1):
                segs, _ = model.transcribe(f"{wav_dir}/{e}/{i:03d}.wav", language="en", beam_size=5, temperature=0.0,
                                           condition_on_previous_text=False, vad_filter=False)
                hyp = " ".join(s.text.strip() for s in segs)
                rows.append({"i": i, "ref": ref, "hyp": hyp, "errors": edits(words(ref), words(hyp)), "ref_words": len(words(ref))})
            pairs = [(r["ref"], r["hyp"]) for r in rows]
            shifted = [(refs[(k + 1) % len(refs)], h) for k, (_, h) in enumerate(pairs)]
            by_set = {"kanti50": wer(pairs[:50]), "harvard50": wer(pairs[50:]), "all100": wer(pairs)}
            wrong = wer(shifted)
            if wrong < 0.6 or wrong < 3 * by_set["all100"]:
                sys.exit(f"SANITY FAIL: {e}/{m}: WER against shifted sentences is only {wrong:.1%}")
            res[m][e] = {"label": LABEL[e], "wer": by_set, "wer_shifted_control": wrong,
                         "perfect_lines": sum(r["errors"] == 0 for r in rows), "seconds": time.perf_counter() - t0, "rows": rows}
            print(f"whisper {m:8s} {LABEL[e]:18s} WER all {by_set['all100']:6.1%}  kanti50 {by_set['kanti50']:6.1%}  "
                  f"harvard50 {by_set['harvard50']:6.1%}  perfect {res[m][e]['perfect_lines']:3d}/100  "
                  f"(shifted control {wrong:.0%})", flush=True)
    write_json(out, res)


if __name__ == "__main__":
    main(*sys.argv[1:])
