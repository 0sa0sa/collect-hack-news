"""Pictures for the post: the rendered frame next to how many times each pixel was written.

    python3 viz.py --size 8 --out results/frames            # 100 strips: frame | before | after (960 x 180)
    python3 viz.py --size 8 --frame 50 --out results/still  # one frame as three separate PNGs

Write counts: 1 dark blue, 2 green, 3 yellow, 4 orange, 5 or more red.
"""
import argparse
from pathlib import Path

import png
import raster
import scene

HEAT = [0x000000, 0x1F4E8C, 0x2E9A5E, 0xD9B92B, 0xE97B2C, 0xC62A3B]


def heat(root, cam, tex, method):
    counts = [0] * (raster.W * raster.H)
    real = raster.fill

    def counting(fb, y, x0, x1, g, t):
        o = y * raster.W
        for x in range(o + x0, o + x1):
            counts[x] += 1
        real(fb, y, x0, x1, g, t)

    raster.fill = counting
    try:
        fb = raster.RENDERERS[method](root, cam, tex, {})
    finally:
        raster.fill = real
    return fb, [HEAT[min(c, 5)] for c in counts], counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=8)
    ap.add_argument("--frame", type=int, default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    root, tex, _ = scene.prepare(a.size)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    frames = [a.frame] if a.frame is not None else range(scene.FRAMES)
    W, H = raster.W, raster.H
    for f in frames:
        cam = raster.Cam(*scene.camera(f))
        fb, hb, cb = heat(root, cam, tex, "before")
        fa, ha, ca = heat(root, cam, tex, "after")
        assert fb == fa, f"frame {f}: renderers disagree"
        assert max(ca) == 1 and min(ca) == 1, f"frame {f}: after wrote a pixel {max(ca)} times"
        if a.frame is not None:
            png.write_png(out / "frame.png", W, H, fa)
            png.write_png(out / "heat-before.png", W, H, hb)
            png.write_png(out / "heat-after.png", W, H, ha)
            hist = [sum(1 for c in cb if c == k) for k in range(1, 6)] + [sum(1 for c in cb if c >= 6)]
            print(f"frame {f}, rooms {a.size * a.size}: before writes per pixel 1..5,6+ = {hist}, max {max(cb)}; "
                  f"after max {max(ca)}")
        else:
            strip = []
            for y in range(H):
                strip += fa[y * W:(y + 1) * W] + hb[y * W:(y + 1) * W] + ha[y * W:(y + 1) * W]
            png.write_png(out / f"f{f:03d}.png", 3 * W, H, strip)
    print(f"wrote {len(frames)} frame(s) to {a.out}")


main()
