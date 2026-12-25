# LED 3D localisation from 8 camera views, on synthetic data

## Question

The club films 1000 lights blinking their ID in binary from 8 angles and says it
"calculated accurate 3D positions for all lights" (no number given). How accurate
is the club's published solver (Jelkulator, `position_calculator.Smreka` + notebook
cells 9, 13, 17), and how much does a pinhole camera model change that?

## Setup

- Source read before fetching: the article, the org's repo list, and Jelkulator
  (`GenerateStils.ipynb`, `position_calculator.py`) as text via the GitHub API.
  Jelkulator is a numpy/scipy notebook: no network, no install scripts, no binaries.
- Pinned: Jelkulator `06752d281cac0eda8fc442da7c858d4e3fd764bf` (2024-12-17, the
  last commit; the 2026 article describes the same method), `position_calculator.py`
  sha256 `4faf21c0...abc8` checked in fetch. numpy 2.2.6 and scipy 1.15.3 wheels by
  sha256 (requirements.txt). No Docker images from the club, no opencv/skimage
  (scipy.ndimage stands in for cv2.dilate / skimage.label).
- Network only in `[fetch]` (`fetch.sh`). All steps `--network none`, 2 CPUs, 2 GB.

Scene (lab/scene.py): 1000 lights on one string wound 14 times up a 200 cm cone
(base radius 70 cm, lights at 55-100 % of the radius); 8 views every 45 deg; phone
camera 300 cm from the trunk at 100 cm height, 540x960 px, f = 1000 px (half of the
club's calibrated fx 1975 px at full size). Foliage hides most lights facing away
(10 % show through, 3 % hidden anyway). Frames: 10 bits + 10 complement frames
(the club used 9 + 9 for 500 lights), Gaussian spots, pixel noise and per-frame
flicker at three levels (low 3 / 5 %, mid 8 / 15 %, high 15 / 30 %).

Decoder = the club's rule, vectorised: threshold 230, a pixel belongs to ID c iff
its on/off pattern equals c's code, dilate 2x, largest component > 10 px, integer
centroid. Both solvers get the same detections (hash checked).

- Before: notebook cell 13 as written (center_x set to the true trunk column instead
  of hand-tuned values; scale from the image height of the detections), Smreka
  unchanged, cell 17's fill for never-decoded IDs (its weights favour the farther
  neighbour; kept).
- After: rays from the camera centre through the pixel, closed-form least squares;
  then (cumulative) lights seen once go to interpolation, rays > 3 cm off are dropped
  when >= 3 remain, linear interpolation weights.

Score: Euclidean error after the best similarity transform (rotation, scale, shift,
no mirror), fitted on the lights seen >= 2 times, same for both; in % of 200 cm.
10 trees (seeds) per condition. Median and p95 per tree, then median (min-max) over trees.

## Results (sandbox/out/xmas-tree-led-localization/after/results/compare.json, before/results/club.json)

| condition | Before median | After median | Before p95 | After p95 |
|---|---|---|---|---|
| low noise, 8 views | 0.67 | 0.07 | 2.60 | 0.14 |
| mid, 2 views | 6.78 | 8.52 | 23.00 | 36.40 |
| mid, 4 views | 1.51 | 0.13 | 18.18 | 8.25 |
| mid, 8 views | 0.81 (0.79-0.83) | 0.08 (0.08-0.08) | 3.13 (2.76-3.35) | 0.17 (0.16-0.18) |
| high, 8 views | 2.05 | 0.16 | 20.45 | 10.29 |
| telephoto control, 8 | 0.14 | 0.10 | 2.61 | 1.85 |

Decomposition (mid, 8 views, median / p95): club 0.81 / 3.13; pinhole 0.08 / 0.18;
+2-view rule 0.08 / 0.18; +reject 0.08 / 0.17; +linear fill 0.08 / 0.17.
The pinhole model is the whole gain at 8 views.

Controls: telephoto (10x farther, nearly orthographic) brings the club to 0.14 /
0.43 on lights seen twice: the error is the perspective the orthographic model
ignores. Turntable angles off by up to 2.5 deg (and f +5 % for After): club 0.85 /
3.17, After 0.20 / 0.73. Re-rendered detections hash the same on both sides.

Decoder (light-views in frame but not decoded): low 4.99 %, mid 20.00 %, high 60.44 %
(median of 10). Misplaced detections (> 4 px off) per tree (8 views): low 2, mid 7, high 24.5 (median of 10). Telephoto control loses 29.95 % (near lights are not brighter there).

Solve time, 1000 lights, 8 views: club 5.10 s (4.95-5.86), After 0.020 s.

## Caveats

- Synthetic: the scene, noise and occlusion model are ours; the club's real
  photos are not public in the repo. Absolute numbers depend on them; the
  orthographic error depends on camera distance (control).
- After knows the camera distance, height and focal length. A wrong distance or
  height only scales / shifts the result (removed by the alignment); wrong angles
  and focal length do hurt (control).
- The club hand-tuned center_x per view; we gave it the true value.
- At 2 views After is worse than Before: half the lights are seen once, and the
  ray's point nearest the trunk beats interpolating over long gaps.
- The pattern runtime (CSV in, colours on stdout) and fps were not tested.
