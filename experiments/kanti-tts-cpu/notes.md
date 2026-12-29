# Kanti Tiny vs espeak-ng vs Piper: notes

## Question

Kanti Tiny (Show HN 2026-12-29, https://kantiai.com/, HN item 51104266) says it is a complete English
neural TTS in 254 KB of plain C99 (voice weights, engine, dictionary and rules), CPU only, no malloc,
about 0.5 MB of working memory, and that every build (desktop, browser, ESP32 boards) makes the same
samples for its 50 test sentences. On a desktop CPU: how fast, how much memory, how intelligible, and how
reproducible is it, next to the two usual small English engines?

- Before: espeak-ng 1.51 (rule-based formant synthesis, Ubuntu 24.04 package) and Piper 1.9.3 with the
  en_US lessac "low" voice (VITS neural TTS, ONNX, 63 MB).
- After: Kanti Tiny at commit e451882c6bf0efe8b6c698e9820cdea91f7a0465 (Apache-2.0), built with its own Makefile.

## Setup

- Host: Apple M5 Pro, OrbStack Docker (arm64 Linux VM). Image `digest-sandbox` (Ubuntu 24.04, gcc 13.3,
  Python 3.12.3). Container: `--cpus 2 --memory 2g --cap-drop=ALL --network none` for every step.
  Every synthesis process pinned to one core (`taskset -c 0`); Piper's ONNX session told to use one thread.
- Fetch (network on, `fetch.sh`): Kanti by git commit (and its own SHA256SUMS: 77 files ok), espeak-ng
  .debs from ports.ubuntu.com by sha256 (unpacked with dpkg-deb -x, no root), wheels by sha256
  (`requirements.txt`), Piper voice and Whisper tiny.en / base.en (CTranslate2) from Hugging Face at fixed
  revisions by sha256, openai-whisper's sdist by sha256 (only `whisper/normalizers/` and LICENSE are kept;
  setup.py never runs). 676 MB in the cache in all.
- Workload: 100 lines = Kanti's own `test/sentences.txt` (50) + Harvard sentences lists 1-5 (50, IEEE 1969).
  sha256 df19d3bed9a8f764... checked by `sanity.py`.

## Method

- Speed (`bench.py`): per engine and round, a fresh process loads the voice, warms up on 5 lines, then
  times each of the 100 lines in memory (Kanti: `kt_say`; espeak-ng: `espeak_Synth`, synchronous;
  Piper: `PiperVoice.synthesize`). WAV writing is outside the timed part. RTF = synthesis time / audio
  length, per round over all 100 lines. 10 rounds; Before alternates espeak/piper, After runs Kanti.
  Control: Kanti and Piper re-run interleaved for 3 rounds at the end of After.
- Memory (`cli_mem.py`): each engine's own CLI (kanti, espeak-ng -w, python -m piper_tts), one process
  per sentence, 5 sentences x 3 reps, started by `peakrss` (a small C parent that reads ru_maxrss from
  wait4). Forking from Python put a ~16 MB floor under every number (Linux counts the pre-exec memory),
  found in a trial run, hence the C parent. Controls: `python3 -c pass`, `/bin/true`.
- Intelligibility (`asr.py`): round 1's WAVs, faster-whisper 1.2.1 with tiny.en and base.en (int8, beam 5,
  temperature 0, English, no VAD). WER after openai-whisper's EnglishTextNormalizer on both sides.
  Control: the same transcripts scored against the next sentence (must be far worse).
- Reproducibility: sha256 of every WAV in all 10 rounds; Kanti's `make test` against its
  `test/expected.txt`; and a control build with `-ffp-contract=fast` (`fpcheck.sh`).
- Size (`sizes.py`): bytes needed to speak English as installed here.
- Sanity (`sanity.py`): workload hash, 100 WAVs per engine at the right rate, 0.4-25 s, not silent,
  r(characters, seconds) >= 0.7. A deliberately silenced copy must fail (`SANITY FAIL: espeak line 7`).

## Results (sandbox/out/kanti-tts-cpu/lab/results/after/summary.json, final run)

| | espeak-ng 1.51 | Piper lessac-low | Kanti Tiny |
|---|---:|---:|---:|
| RTF, 1 core, median of 10 (min-max) | 0.000526 (0.000480-0.000581) | 0.0582 (0.0564-0.0656) | 0.0210 (0.0206-0.0222) |
| Same WAV in all 10 rounds | 100/100 | 0/100 | 100/100 |
| Peak RSS of the CLI, median of 3 reps | 6,996 KB | 228,576 KB | 2,192 KB |
| CLI wall per sentence (median of 15) | 0.012 s | 1.60 s | 0.072 s |
| WER, Whisper tiny.en (all 100) | 27.0% | 3.6% | 2.9% |
| WER, Whisper base.en (all 100) | 18.9% | 3.3% | 1.8% |
| WER base.en: Kanti set / Harvard set | 13.8% / 24.3% | 3.4% / 3.1% | 1.5% / 2.0% |
| Lines with 0 errors (tiny.en / base.en) | 28 / 32 | 82 / 81 | 86 / 90 |
| Bytes on disk to speak English | 1,615,602 | 248,155,260 | 329,720 |

- Piper / Kanti time ratio: 2.77 in the main runs; 2.77, 2.75, 2.68 in the interleaved control.
- Kanti `make test`: 50 of 50 sentences match, sample for sample. `-ffp-contract=fast`: 0 of 50 match.
- Controls: shifted-sentence WER 104-106% for every engine and judge. RSS floors: /bin/true 884 KB,
  python3 -c pass 8,752 KB.

## Caveats

- Run-to-run variance: an earlier full run (`run1-earlier.log`) gave Kanti RTF 0.0278 (0.0215-0.0296)
  while other agents were building on the same host; the final run's control shows the Piper/Kanti ratio
  steady at 2.7-2.8. Absolute RTFs depend on the machine (Apple M5 Pro core under OrbStack).
- Piper's output changes every run (its VITS graph has 10 RandomNormalLike nodes; noise_scale 0.667,
  noise_w 0.8 by default), so its WER is one draw: tiny.en gave 4.0% in the earlier run, 3.6% in the final.
  Kanti and espeak-ng are deterministic, so their WER was identical in both runs.
- WER from Whisper is machine intelligibility, not naturalness or human listening. Normalisation leaves
  some formatting differences (3:15 vs 3.15, drug store vs drugstore) that count as errors for all.
- Kanti's 50 test sentences are its authors' own; its training text is partly "the things devices say".
  The Harvard set is the fairer one, and Kanti still had the lowest WER there.
- Kanti's 254 KB is the ESP32-S3 build; the arm64 Linux CLI here is 329,720 bytes stripped. Peak RSS
  2,192 KB includes the process and libc (floor 884 KB); the site's desktop figure is 1,589,536 bytes.
- Not tested: microcontrollers, Kanti Small (weights not released), multiple threads, long texts,
  latency to first sample (Kanti streams 192-sample chunks), other Piper voices.
