"""Sanity check and overdraw sweep: render every frame with all three renderers and compare them pixel by pixel.

    python3 sweep.py --sizes 2,4,6,8 --out results/after/sweep.json

Overdraw = pixels written / pixels on screen. Fails loudly (exit 1, MISMATCH)
if any pixel differs between renderers, if a pixel is left uncovered, if the
front-to-back renderers write a pixel more than once, or if the frames look
like a broken workload (too few colours, the painter writing no more than the screen).
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

import raster
import scene

SCREEN = raster.W * raster.H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="2,4,6,8")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cams = [raster.Cam(*scene.camera(f)) for f in range(scene.FRAMES)]
    out = {"frames": scene.FRAMES, "screen_pixels": SCREEN, "sizes": {}}
    problems = []
    for n in map(int, a.sizes.split(",")):
        root, tex, faces = scene.prepare(n)
        rec = {m: [] for m in raster.RENDERERS}
        diff = {"after": 0, "sbuf": 0}
        uncovered = 0
        skipped = []
        colours = set()
        for f, cam in enumerate(cams):
            fbs = {}
            for m, render in raster.RENDERERS.items():
                st = {}
                fbs[m] = render(root, cam, tex, st)
                rec[m].append(st["written"])
                if m == "after":
                    skipped.append(st["skipped_nodes"])
            ref = fbs["before"]
            for m in diff:
                diff[m] += sum(1 for p, q in zip(ref, fbs[m]) if p != q)
            bg = ref.count(raster.BG)
            uncovered += bg
            if f % 10 == 0:
                colours |= set(ref[::7])
            for m in ("after", "sbuf"):
                if rec[m][-1] != SCREEN - bg:
                    problems.append(f"{m} wrote {rec[m][-1]} pixels on a {SCREEN}-pixel screen (rooms {n * n}, frame {f})")
        od = {m: [w / SCREEN for w in v] for m, v in rec.items()}
        row = {"rooms": n * n, "faces": faces,
               "overdraw": {m: {"median": round(statistics.median(v), 4), "min": round(min(v), 4), "max": round(max(v), 4),
                                "mean": round(statistics.mean(v), 4)} for m, v in od.items()},
               "written_total": {m: sum(v) for m, v in rec.items()},
               "diff_pixels": diff, "diff_percent": {m: 100 * d / (SCREEN * len(cams)) for m, d in diff.items()},
               "uncovered_pixels": uncovered, "skipped_nodes_median": statistics.median(skipped),
               "distinct_colours_sampled": len(colours)}
        out["sizes"][str(n)] = row
        print(f"rooms {n * n:3d} faces {faces:5d}  overdraw before {row['overdraw']['before']['median']:.2f} "
              f"(max {row['overdraw']['before']['max']:.2f})  after {row['overdraw']['after']['median']:.2f}  "
              f"differing pixels after {diff['after']} sbuf {diff['sbuf']}  uncovered {uncovered}  "
              f"skipped nodes/frame {statistics.median(skipped)}", flush=True)
        if diff["after"] or diff["sbuf"]:
            problems.append(f"rooms {n * n}: renderers disagree on {diff} pixels")
        if uncovered:
            problems.append(f"rooms {n * n}: {uncovered} pixels left uncovered")
        if len(colours) < 50:
            problems.append(f"rooms {n * n}: only {len(colours)} colours, textures not drawn?")
        if row["overdraw"]["before"]["median"] <= 1.0:
            problems.append(f"rooms {n * n}: painter shows no overdraw, the scene is not what we think")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    total = sum(r["diff_pixels"]["after"] + r["diff_pixels"]["sbuf"] for r in out["sizes"].values())
    frames = len(out["sizes"]) * scene.FRAMES
    if problems:
        print("MISMATCH")
        for p in problems[:20]:
            print("  " + p)
        sys.exit(1)
    print(f"{frames} frames x 3 renderers: {total} differing pixels, 0 uncovered")
    print(f"wrote {a.out}")


main()
