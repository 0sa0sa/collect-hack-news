# jxl-art-tiny-files: notes

Source item: "JXL Art Gallery – JPEG XL" (https://jpegxl.info/art/, Lobsters
https://lobste.rs/s/sc7ltz/jxl_art_gallery_jpeg_xl, picked 2026-12-14). Handson triage:
`data/handson/2026-12-15.json`.

## Security review

- Read the gallery page itself before anything ran. It is a gallery of small JPEG XL files
  made from MA-tree descriptions, plus a history of the `jxl_from_tree` tool. Nothing acts on
  systems we do not own; no account, key, GPU or large download.
- The gallery pieces themselves were not fetched or copied (other people's artwork). All five
  trees in `trees/` are written for this experiment.
- Ubuntu 24.04's `libjxl-tools` (0.7.0) ships cjxl/djxl/jxlinfo but not `jxl_from_tree`
  (a libjxl "devtool"), so libjxl is built from source. Everything is pinned and built from
  source in `fetch.sh`, the only phase with network:
  - libjxl v0.13.0, tag checked against commit 5a7da83447212fe4900fc29ce97430b881caa67e,
    official GitHub repository, submodules (highway, brotli, skcms, libpng headers) at the
    commits that tag records. Built: jxl_from_tree, cjxl, djxl.
  - libwebp v1.6.0, commit 4fa21912338357f89e4fd51cf2368325b59e9bd9, chromium.googlesource.com.
    Built: cwebp, dwebp (PNM in/out, no libpng).
  - oxipng 10.2.1 and jxl-oxide-cli 0.12.6 from crates.io with `cargo install --locked`.
  - CMake 3.31.12 linux-aarch64 (build tool only): Kitware's release tarball, SHA-256
    83f8fd91d2038a56556e1400390fcfe42f79602940c494f6c6f1cdae7f9e7f40 checked before use.
  - `pngdec.c` (ours) links the image's own Ubuntu libpng 1.6.43 runtime.
  No install step runs code fetched at install time beyond these builds; no postinstall hooks.
- Every step of `steps.toml` runs with `--network none`, `--cap-drop=ALL`, 2 CPUs, 2 GB.

## Question

The page claims JXL art works because JPEG XL's MA tree (meta-adaptive context model) plus
compact headers and its entropy coder can encode perfectly predicted pixels "in literally
zero bits", so rule-made images fit in tens of bytes. How small, compared with what the usual
lossless formats make of the very same pixels, and does it hold as the image grows? Control:
a noise image (no rule) should not shrink in any format.

## Setup

- 5 trees (`trees/*.tree`): gradient, plaid, sierpinski, stripes, texture. Width/Height set to
  256, 1024 and 4096 by `bench.py`.
- Source pixels: `jxl_from_tree` -> `djxl` -> 8-bit RGB PPM. Noise: Python
  `random.Random(20261215).randbytes`.
- Before (same pixels): `oxipng -o 4 --strip all` (input: a plain PNG we write),
  `cwebp -lossless -z 9`, `cjxl -d 0 -e 7` (default effort).
- After: the `jxl_from_tree` output itself.
- libjxl uses 1024x1024 groups here (`modular_group_size_shift = 3` in jxl_from_tree), and
  the tree's x/y/neighbour properties start over in each group, so the 4096 images are 4x4
  tiles of the pattern. That is what the tree describes; the usual formats get the same
  pixels.

## Method

- Sizes: bytes of each file, 6 images x 3 sizes x 4 formats.
- Determinism: jxl_from_tree run 3 times per tree and size; sha256 of the 3 files must match.
- Pixel check: every file decoded back to RGB (PNG via libpng, WebP via dwebp, JXL via djxl;
  tree JXL via djxl and jxl-oxide, an independent decoder) and sha256 of the pixels compared
  with the source. The step exits 1 on any mismatch; a self-test first checks that flipping one
  bit changes the hash.
- Decode time: whole-process wall time of each command-line decoder, decode only (no output
  file), djxl with `--num_threads=0`; 1 warm-up + 30 runs per file at 1024 px; median, min,
  max. A 1x1 image per format gives each decoder's start-up floor. cjxl's JXL files are timed
  on both sides as a cross-run control.

## Results (recorded run; `sandbox/out/jxl-art-tiny-files/{before,after}/results/*.json`)

Bytes at 1024x1024 (raw RGB 3,145,728):

| image | tree JXL | PNG (oxipng) | WebP lossless | cjxl -d 0 | best usual / tree |
|---|---|---|---|---|---|
| gradient | 27 | 4,614 | 442 | 1,477 | 16x |
| plaid | 50 | 4,796 | 512 | 2,435 | 10x |
| sierpinski | 31 | 3,766 | 3,700 | 578 | 19x |
| stripes | 34 | 4,843 | 1,318 | 1,303 | 38x |
| texture | 31 | 409,935 | 386,056 | 145,538 | 4,695x |
| noise | - | 3,147,080 | 3,145,808 | 3,415,225 | - |

- Tree JXL at 256 / 1024 / 4096: 26-49 / 27-50 / 70-93 bytes (+44 bytes for every tree from 256
  to 4096). Best usual / tree: 1.8-317x, 10-4,695x, 64-22,207x.
- Noise / raw: PNG 1.0002-1.0017, WebP 1.0000-1.0004, cjxl 1.0856-1.0861.
- Pixel check: Before 0 of 54 mismatches, After 0 of 30 (djxl and jxl-oxide). jxl_from_tree:
  15 of 15 files identical over 3 runs.
- Decode, ms median at 1024 (recorded run): PNG 1.5-7.9, WebP 1.4-8.7, cjxl JXL 32.7-60.1
  (noise 200.5), tree JXL 25.6-50.6; 1x1 floors 0.3-1.7.
- Control (cjxl JXL timed on both sides): +33% to +44% slower on the After side of the recorded
  run (other agents' non-measurement work shared the machine). In the earlier full run (same
  code, output not kept) the control moved -1.1% to +0.7%, tree JXL took 18.1-36.7 ms, and
  tree / cjxl was 0.31-0.80 (recorded run: 0.29-0.79).
- File sizes were identical in both full runs.

## Caveats

- One machine (Apple Silicon Mac, Docker Desktop VM, arm64), CPU frequency not fixed.
- The trees are ours and chosen to be describable as trees; the comparison says nothing about
  photographs. It shows how far the usual encoders are from the shortest description of these
  particular images, not that JXL art is a general-purpose compressor.
- Encoder settings are one reasonable choice each (not the slowest/strongest: no `oxipng -Z`,
  no `cjxl -e 10`).
- Decode time includes process start and file read; it is not an in-library decode benchmark.
