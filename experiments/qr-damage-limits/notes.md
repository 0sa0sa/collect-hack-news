# qr-damage-limits: notes

Source item: "Show HN: QR Torture Lab – 112 simulated QR code stress tests"
(threedollarqrcode.com/qr-print-lab/, HN 2026-12-16). The page damages an uploaded QR
image 7 ways x 16 strengths (6.25% .. 100%), fitted to a white 384 x 384 square, and
reads it with jsQR 1.4.0 and ZXing JS 0.21.3 in the browser; a pass is an exact text
match. Its samples use ECC level M; it does not publish effect parameters or pass rates.
We did not use the page or its code: this is our own re-creation of its conditions in Node.

## Security review

- Read the page before anything ran: a client-side tool, no account, nothing to install.
  We never contacted it from the sandbox; the payloads point at example.com (reserved for
  documentation) and are never fetched.
- Dependencies, pure JavaScript, pinned by package-lock.json: qrcode 1.5.4 (+ pngjs 5,
  yargs 15, dijkstrajs), jsqr 1.4.0, @zxing/library 0.21.3 (+ ts-custom-error,
  optional @zxing/text-encoding), pngjs 7.0.0. The lockfile has no `hasInstallScript`;
  `npm ci --ignore-scripts` anyway. 34 packages, a few MB.
- The triage suggested sharp; dropped, because it ships prebuilt native libvips binaries.
  All image work is plain JS on Float32Array gray levels.
- Only the `[fetch]` phase has network (npm ci). Every step runs `--network none`.

## Question

Does a QR code survive more print damage if it carries a short URL at error-correction
level H instead of a long URL at level L, at the same print size? Which part of the
gain comes from the ECC level and which from the shorter payload (bigger modules)?

## Setup

- Codes (lib/codes.mjs), all drawn on the same 384 x 384 canvas with a 4-module quiet zone,
  nearest-neighbour:
  - Before `long-L`: 118-char URL, L -> version 6, 41 x 41 modules, 7.84 px/module
  - Control `long-L-alt`: another 118-char URL, L -> version 6 (should match Before)
  - After `short-H`: 21-char URL, H -> version 3, 29 x 29, 10.38 px/module
  - Decomposition `long-H` (v10, 57 x 57, 5.91 px) and `short-L` (v2, 25 x 25, 11.64 px)
- Damage (lib/damage.mjs), s = level/16; parameters are ours (the page gives none):
  perspective (right edge shrinks to 1 - 0.7 s), shaded crease (dark fold line + shadow),
  white scratch at 20 deg through the middle (width up to 14% of the canvas), white centre
  square (side up to 60% of the code), glare (Gaussian bright spot), dim + Gaussian noise
  (gain 1 - 0.8 s, sd 75 s), two-pass box blur (radius 0.5 .. 8 px).
- Seeds: each seed shifts the code by a random fraction of a module on the pixel grid, adds
  small placement jitter to the effect (same at all 16 levels), and drives the noise.
- Decoders (lib/decode.mjs): jsQR with `inversionAttempts: "dontInvert"`; ZXing
  `QRCodeReader` + `HybridBinarizer`, no hints (no TRY_HARDER). Both get the same 8-bit gray.
- Pass = decoded text equals the payload exactly. Misread (text differs) counted separately.

## Method

- `sanity`: 112 conditions; every code reads exactly with both decoders at 20 grid offsets;
  a blank image does not read; a different payload is detected as a mismatch; every effect
  changes pixels, more at level 16 than 1. Any failure exits 1 (`SANITY FAIL`).
- `torture`: 5 codes x 112 conditions x 20 seeds = 11,200 images, each read by both
  decoders. Metrics: pass rate; per effect the first failing level per seed (17 = never),
  median over seeds; "re-read after first fail" = passes at a level stronger than that
  seed's first failure.
- `timing`: per code 8 images (undamaged + each effect at level 8, seed 0), 5 warm-up then
  30 timed decodes each, decoder call only (pixel conversion outside the timer).
- Three whole runs (`digest term`; runs 2 and 3 only re-made the recording: block glyphs in the
  strips were replaced by ASCII). Pass/fail cells are seeded and deterministic: every cell was
  identical in all three runs. Timing differs; run 1 is kept in sandbox/out/qr-damage-limits/run1/,
  run 3 is the recorded one.

## Results

Copied from sandbox/out/qr-damage-limits/{before,after}/results/torture.json and the
`compare` step (identical in all runs).

| code | jsQR | ZXing | either | misread | re-read after first fail (jsQR / ZXing) |
|---|---|---|---|---|---|
| Before long-L | 47.2% (1058/2240) | 46.2% (1034/2240) | 48.6% | 0 | 0 / 20 |
| Control long-L-alt | 47.4% (1061/2240) | 46.1% (1033/2240) | 48.0% | 0 | 0 / 8 |
| After short-H | 67.4% (1509/2240) | 66.2% (1482/2240) | 69.7% | 0 | 18 / 62 |
| long-H | 69.0% (1545/2240) | 65.2% (1460/2240) | 70.1% | 0 | 2 / 42 |
| short-L | 48.9% (1096/2240) | 48.3% (1083/2240) | 51.4% | 0 | 13 / 11 |

First failing level, median of 20 seeds (17 = never failed), Before -> After:

| effect | jsQR | ZXing |
|---|---|---|
| perspective | 10 -> 13 | 8 -> 11 |
| crease | 15.5 -> 17 | 16 -> 17 |
| scratch | 3 -> 12.5 | 3 -> 12 |
| centre mask | 7 -> 11 | 7 -> 11 |
| glare | 11 -> 13 | 11 -> 13 |
| dim + noise | 6 -> 5 | 7 -> 5 |
| blur | 7 -> 11 | 7 -> 10 |

Decomposition (pass rate per effect, jsQR): H helps area damage (scratch 14% -> 100% for
long; mask 38% -> 77%; glare 61% -> 100%) but long-H has the smallest modules and loses on
blur (37% -> 25%) and perspective (57% -> 44%). The short payload alone (short-L) helps blur
(76%) and perspective (84%) but not scratch (10%) or mask (32%). Dim + noise got worse with
fewer, bigger modules (short-L 15%, short-H 24%, long-L 33%, long-H 37%); not investigated.

Timing, undamaged image, median of 30 (ms), run 3 / run 1 (timing.json):

| | jsQR | ZXing |
|---|---|---|
| Before long-L | 3.75 / 4.11 | 0.58 / 0.68 |
| After short-H | 2.92 / 3.15 | 0.58 / 0.55 |
| dim-noise level 8, run 3, Before / After | 27.14 / 30.35 | 0.88 / 1.15 |

## Caveats

- Simulated damage on a synthetic, perfectly aligned print. No camera, no paper, no lens.
- Effect parameters are ours; "level 8" here is not level 8 on the page.
- Scratch angle 20 deg avoids the finder squares. In a calibration run (not kept, 2 seeds,
  long-L and short-H only) a 45 deg scratch across the top-left finder square already failed
  at level 1 for short-H with both decoders, so the effect said nothing about ECC.
- ZXing without TRY_HARDER; jsQR without inverted tries. Other settings may change results.
- ECC level M (the page's samples) and Q not tested. One print size (384 px).
