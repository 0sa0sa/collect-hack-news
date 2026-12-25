# UM66T melody ROM (HN item 51039205): claimed vs measured

## Question

The Hacker News Christmas thread's post prints a "reconstruction" of the UM66T melody chip's ROM:
64 six-bit words (4-bit pitch code + 2-bit length) holding three tunes, and an 11-row scale ROM
with a 7-bit LFSR start value, a shift count N, f = 32768/N and the deviation from equal
temperament (largest: C6, +17.3 cents). Do those numbers hold up, is the table consistent with
itself, and how close are the tunes to the real ones?

## Security review (step 1.5)

- Input is one public HN post, fetched once from the official HN API
  (`hacker-news.firebaseio.com/v0/item/51039205.json`) in `[fetch]`, saved to
  `.cache/term/um66t-melody-rom/`, sha256 `01f19fe6…0784` pinned in `fetch.sh`. Everything else is
  our own Python. No accounts, keys, GPU, devices; nothing acts on other systems.
- numpy 2.3.5 (cp312 aarch64 wheel) installed with `--require-hashes`. ~15 MB of downloads in all.
- All steps run with `--network none`, `--cap-drop=ALL`, `no-new-privileges`, 2 CPUs, 2 GB.
- Music: only public-domain melodies are written out (Jingle Bells, 1857; We Wish You a Merry
  Christmas, traditional). Santa Claus Is Coming to Town (1934) is in copyright in many places:
  no score is written out, no audio rendered; only the ROM's own shape is checked.
- The post names the reverse-engineering article's author; the HN poster is not named anywhere.

## Method

- before: parse the saved post (`lab/common.py`); check every word's printed label against its own
  bits; print the claims. Sanity step: a copy with one word's bits changed (w08) must fail loudly.
- after:
  1. `cents.py`: 32768/N and 1200·log2(f/f_ET) with A4 = 440 Hz; diff to the printed values;
     whether each N is the integer closest to its target note.
  2. `lfsr.py`: every 7-bit LFSR of 4 shapes (Fibonacci/Galois × right/left), 127 tap masks,
     XOR/XNOR, both bit orders = 2032 configurations; a fit = all 11 start values reach one common
     end state after exactly N shifts and not earlier. Control: 10000 random permutations of the
     start column (seed 20261225).
  3. `tone.py`: tick-by-tick simulation of the fitted LFSR at 32768 Hz (reload at the end state,
     output high for the first N//2 ticks: duty is our assumption); FFT (Hann, 2 s, zero-padded to
     2^21, parabolic peak) of the tick stream and of a 44.1 kHz sample-and-hold copy. Control: a
     square wave at the exact ET frequency through the same FFT. WAVs for songs 1 and 3.
  4. `melody.py`: Levenshtein distance to hand-written PD scores, pitch only and pitch+length
     (dotted 8th / 16th counted as 8th), divided by the score's note count.

## Results (sandbox/out/um66t-melody-rom/lab/results/after/*.json)

| what | result |
|---|---|
| max \|recomputed − printed cents\| | 0.042 cents (printed to 0.1) |
| largest deviation | C6 +17.33 cents (printed +17.3); N=32 would give −37.63 |
| N closest integer to target | 11/11 |
| LFSR configurations that fit the start column | 2 of 2032 (one circuit and its mirror): Fibonacci, shift right, taps 0000011, XOR, end state 1000000, period 127 |
| control: shuffled start columns that fit | 0/10000 strict (36/10000 loose) |
| FFT − 32768/N | max 0.0000 Hz (tick stream), 0.0001 Hz (44.1 kHz) ; control 0.0000 Hz |
| Jingle Bells vs score | pitch 2/26 = 7.7 %, pitch+length 6/26 = 23.1 % |
| We Wish vs score | pitch 10/24 = 41.7 %, pitch+length 13/24 = 54.2 %; Bb5 not in the scale ROM |
| We Wish 2nd note | ROM eighth, score quarter (the discussion's claim holds) |
| Santa Claus (ROM only) | 3 five-note phrases, each the previous one moved up one scale step, + closing half note |

Deterministic: three further runs of the whole pipeline in the same container gave byte-identical
JSON and WAV files.

## Caveats

- Everything is checked against the post itself. The LFSR fit shows the table is internally
  consistent (and not a hand-typed guess), not that it was read from a real chip. We did not read the
  reverse-engineering article (one fetch only) or a chip.
- f = 32768/N treats N shifts as one full output period; a chip that toggles its output once per
  reload would play an octave lower (16384/N). Not checkable from the post.
- The FFT step only confirms our simulation reproduces 32768/N; it says nothing about real hardware.
- Scores are one common modern form; other arrangements differ in small details (e.g. the
  sixteenths in Jingle Bells), which moves the pitch+length distance.
