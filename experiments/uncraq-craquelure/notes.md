# uncraq-craquelure

Source: https://omalled.com/projects/apps/uncraq/ (Show HN https://news.ycombinator.com/item?id=51096951, 2026-12-29).

## Question

Uncraq is a NAFNet fine-tuned to remove craquelure, run in the browser with ONNX Runtime Web. The page shows
before/after pictures but no numbers. With a ground truth (crack-free crops + a synthetic craquelure), how close to
the original does it get, compared with the classical route (find the cracks, inpaint them with OpenCV Telea)? How
much does it change the parts that are not cracks? How long does it take on a CPU, natively and in the browser?

## Security review (before any fetch)

- The page is a static site: `index.html`, `main.js`, `inference.js` (a module worker), `runtime/` (ONNX Runtime
  Web), `model/float.onnx` + `model/weights.bin` (external data, 58,319,430 bytes of 16-bit weights). Read
  `main.js` and `inference.js` in full: image bytes never leave the worker, the only fetch is `./model/weights.bin`.
- `runtime/ort.min.mjs`, `ort-wasm-simd-threaded.jsep.mjs` and `.wasm` are byte-identical (sha256) to `dist/` of
  `onnxruntime-web@1.31.1` on npm (integrity sha512 matches). We take them from the npm tarball, not the page.
- No account, key, GPU or install script. Model + paintings + runtime = 86.5 MB plus 129 MB of wheels.
- License: the page ships NAFNet's MIT notice (and BasicSR's Apache-2.0) under `model/` and Microsoft's MIT notice
  under `runtime/`, but states no license for the fine-tuned weights. Treated as unclear: the weights stay in
  `.cache/term/` and are never committed, published or copied into the site. Only our own outputs are published.
- Everything ran in the `digest term` container: 2 CPUs, 2 GB, `--cap-drop=ALL`, `no-new-privileges`. Network
  only in `[fetch]` (`pip download --require-hashes`, `fetch.py` checks size + sha256 of every file, and Commons'
  sha1 for paintings). Every step ran with `--network none`; the browser step serves files from 127.0.0.1.

## Setup

- Paintings (Wikimedia Commons, public domain, sources + sha256 in `sources.json`): Sargent *Carnation, Lily,
  Lily, Rose*, Monet *Water Lilies* (1906), van Gogh *Wheatfield with Crows*, Caillebotte *Paris Street; Rainy
  Day*, Cassatt *The Child's Bath*; Vermeer *Girl with a Pearl Earring* for real craquelure (pictures only).
- `bench/prepare.py`: each painting scaled to a 2048 px long side, cut into non-overlapping 512 x 512 cells, the 4
  most detailed (Laplacian variance) kept: 20 crops. On each, a procedural craquelure (warped Voronoi network,
  soft dark lines, broken segments, varying depth) in three styles in turn: fine (cell 28 px, ~1 px), medium
  (44 px), wide (70 px, 2-3 px). The exact mask is kept (crack alpha > 0.08; 8.9-10.5 % of pixels).
- Before (`bench/baseline.py`): OpenCV 5.1 `cv2.inpaint(..., 3, INPAINT_TELEA)`. Mask estimated from the picture:
  black-hat (5 x 5 ellipse) on grey > 45, dilated 1 px. Kernel/threshold are the best of a 15-cell sweep
  (`bench/sweep.py`) on these same 20 images: tuned on the test set, so this favours Before. Reference rows:
  `input` (do nothing) and `telea_oracle` (Telea with the exact mask, impossible on a real painting).
- After (`bench/uncraq_eval.py`): the page's model on onnxruntime 1.31.1 CPU, tiled exactly like
  `inference.js` (384 px tiles, 128 px overlap, start at -64, reflect padding, sin^2 blending, 0-1 RGB in,
  `255*x` rounded and clamped out). Port checked against the page's own worker in Chromium (below).
- Browser (`bench/browser_bench.py`): headless Chromium (Playwright 1.58) runs the page's unchanged
  `inference.js` (sha256 checked) through a tiny wrapper that hides `navigator.gpu`, so ONNX Runtime Web takes
  its WebAssembly path with `numThreads=1` as the page sets. Each run is a fresh worker, as on the page.

## Method

- Metrics against the crack-free crop: PSNR (dB, whole image), SSIM (scikit-image 0.26, channel_axis=2), mean
  absolute error in 0-255 levels inside the crack mask and outside it (mask dilated by 2 px).
- Controls: both methods on the 20 crack-free crops (how much they change a picture with no cracks).
- Timing: one 512 x 512 crop (4 tiles), 1 warm-up + 10 runs: onnxruntime 1 thread and 2 threads, Chromium WASM
  1 thread (worker's own `seconds`, tiles only, plus wall time including model load), Telea 1 thread.

## Results

Measured run 2026-12-30 (`uv run digest term uncraq-craquelure`, 11 min 16 s including the wait for the lock; every
step `ok`). Numbers from `sandbox/out/uncraq-craquelure/results/after/compare.json` (+ `before/metrics.json`,
`after/metrics.json`, `after/timing.json`, `after/browser.json`).

| 20 crops, mean [min-max] | PSNR dB | SSIM | MAE in cracks | MAE outside |
|---|---|---|---|---|
| input (do nothing) | 25.40 [22.53-28.15] | 0.8390 | 35.07 | 0.00 |
| Before: Telea + estimated mask | 28.65 [20.67-34.18] | 0.8646 | 14.44 | 2.19 |
| After: Uncraq (no mask) | 32.09 [25.88-37.64] | 0.9413 | 13.04 | 0.44 |
| Telea + true mask (reference) | 36.76 [31.05-41.67] | 0.9677 | 8.56 | 0.00 |

- Uncraq > Telea+est on PSNR in 19 / 20; the loss is caillebotte-2 (wide): 31.09 vs 30.17 dB.
- Estimated mask covers 16.3 % of pixels (true cracks ~10 %), recall 0.61. Telea+est is below "do nothing" on all
  four Monet crops (20.67-23.97 vs 25.46-26.11 dB).
- By style, MAE in cracks (input / Telea est / Uncraq / Telea true): fine 33.57 / 12.63 / 8.53 / 7.77, medium
  35.57 / 14.47 / 12.58 / 9.05, wide 36.23 / 16.50 / 18.84 / 8.91. Uncraq leaves wide dark cracks mostly in place.
- Controls on crack-free crops (MAE): Telea+est 2.19 (max 10.55), Uncraq 0.10 (max 0.47; PSNR 54.55 dB).
- Real craquelure (Vermeer, 768 px, full res): mean change Uncraq 4.33, Telea 4.48; Uncraq's change map is the
  connected crack network, Telea's is broken pieces plus speckle along dark paint edges.
- Seconds per 512 x 512 (4 tiles), median of 10 after 1 warm-up: Telea+est 0.0167 (0.0162-0.0173); onnxruntime
  1 thread 4.54 (4.33-5.57), 2 threads 2.41 (2.36-2.49); Chromium 145.0.7632.0 WASM 1 thread 9.47 (9.15-10.63),
  10.63 (10.30-11.81) with model load. Browser output vs Python port: max 1 level, 0 % of values differ by > 1.

## Run-to-run

An earlier full trial (dev runs without the measurement lock, browser with 2 runs only) gave identical quality
numbers to every printed decimal and slower times: onnxruntime 1 thread 4.86 (4.80-5.40), 2 threads 2.92
(2.88-3.19), browser 10.48. In the measured run the browser's 10 runs drift up from 9.15 to 10.63 s.

## Caveats

- Our cracks are procedural and near-black; Uncraq was trained on real extracted patterns. The wide-crack failure
  may be a distribution mismatch; real wide cracks were not tested (no ground truth).
- Before is one classical pipeline, tuned on the test set (favourable). Navier-Stokes inpainting, patch-based
  methods, the base NAFNet and the generative models on the page were not tested.
- One scale only (long side 2048 px). No WebGPU (no GPU in the sandbox). Host not fully idle.
