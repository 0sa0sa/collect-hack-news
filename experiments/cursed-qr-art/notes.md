# cursed-qr-art: notes

## Question

The 40C3 talk "youre telling me a QR coded this?" (media.ccc.de/v/40c3-2813) makes QR
"art" that still scans. The 2026-12-16 post (qr-damage-limits) already measured how
much *physical damage* (scratches, blur, a white centre square ...) codes survive at L vs H.
This experiment asks a different question: **when you design the picture yourself, which
modules may carry it, and how much of a picture fits at each error-correction (EC) level?**

- Where: flip one region at a time (finder, timing, alignment, format info copy A/B,
  version info copy A/B, dark module, URL data, data after the terminator, EC codewords).
- How much: same URL family, same smiley, version 7 (45x45), EC L/M/Q/H:
  - Before: ordinary code + picture pasted over a centred disk (the "logo" approach),
    grow the disk until a reader fails. Also the best of all 8 masks.
  - After 1 (pad): end the URL with the terminator; every data bit after it is ignored by
    readers, so set it to the picture (mask-compensated) and recompute EC. Zero errors.
  - After 2 (qart): Reed-Solomon is linear over GF(2), so the free bits can steer any module
    (data or EC) via Gaussian elimination, centre first. Still zero errors.
  - After 3 (qart+ecK): then overwrite K codewords per block that disagree most with the
    picture: K = t/2, t (t = ec/2). Control: K = t+1 must not read.
- What it costs: extra random module flips the finished code still survives.

## Setup

- Sandbox image (Ubuntu 24.04 arm64, Python 3.12.3). `--network none` for all steps.
- Fetch (network on): wheels zxing-cpp 3.2.3, pyzbar 0.1.9, segno 1.6.6, numpy 2.6.0 from
  PyPI with `--only-binary :all: --require-hashes --no-deps`; libzbar0t64 0.23.93-4build3
  (Ubuntu noble universe, arm64) from ports.ubuntu.com, SHA-256 from the Packages index,
  unpacked with `dpkg-deb -x` (no maintainer scripts). Its deps are already in the image.
- Our encoder `lab/qr.py` (byte mode, version 7 only) exposes region/codeword/block/bit
  of every module. Sanity: bit-for-bit equal to segno for 4 EC x 8 masks.
- Images: clean digital renders, 5 px per module, 4-module quiet zone (265 px square).
- Readers called with library defaults (zxing-cpp: try_rotate/downscale/invert on).

## Security review

The talk page and the companion web tool were read (the slides page is over 10 MB and was
not fetched). Everything here generates our own codes for example.com URLs and decodes them
locally; nothing touches third-party systems, no accounts, nothing phones home.
No sdists or install scripts; the only binaries are the official zxing-cpp wheel and the
Ubuntu-signed libzbar package, both hash-pinned.

## Results

See `sandbox/out/cursed-qr-art/lab/results/{before,after}/*.json` and the post.

## Side findings

- segno 1.6.6 appends one extra 0x00 byte when the bit stream already ends on a byte
  boundary (`8 - (length % 8)` without a modulo) - always the case for byte mode in v1-9.
  Harmless (it sits after the terminator). Our encoder emulates it only for the comparison.
- Flipping all 15 bits of format copy A breaks both readers, but flipping all of copy B does
  not: the complement of a format codeword is another valid codeword (all-ones is a codeword
  of the BCH(15,5) code), and both readers trust copy A first.

## Caveats

- Perfect digital images only: no print, camera, blur. Phones' scanners were not tested.
- One picture, one URL length, one version. Picture share is measured on the data modules
  inside the face disk (radius 19, 972 modules).
- "Margin" steps are coarse (0,1,2,3,4,6,8,12,...).
