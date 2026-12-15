"""Contact sheet of the six 1024x1024 source images (every 4th pixel), for the post.

    python3 -I experiments/jxl-art-tiny-files/gallery.py .cache/term/jxl-art-tiny-files/run OUT.ppm
    ffmpeg -i OUT.ppm -q:v 3 content/media/jxl-art-tiny-files-gallery.jpg

Order (left to right, top to bottom): gradient, plaid, sierpinski / stripes, texture, noise.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench  # noqa: E402

NAMES = ["gradient", "plaid", "sierpinski", "stripes", "texture", "noise"]
TILE, GAP, COLS, STEP = 256, 12, 3, 4


def main(run: str, out: str) -> None:
    rows = (len(NAMES) + COLS - 1) // COLS
    w, h = COLS * TILE + (COLS - 1) * GAP, rows * TILE + (rows - 1) * GAP
    sheet = bytearray(b"\xff" * (w * h * 3))
    for k, name in enumerate(NAMES):
        sw, sh_, px = bench.ppm_read(Path(run) / f"{name}-1024.ppm")
        oy, ox = (k // COLS) * (TILE + GAP), (k % COLS) * (TILE + GAP)
        for y in range(TILE):
            src = y * STEP * sw * 3
            row = b"".join(px[src + x * STEP * 3:src + x * STEP * 3 + 3] for x in range(TILE))
            o = ((oy + y) * w + ox) * 3
            sheet[o:o + len(row)] = row
    bench.ppm_write(Path(out), w, h, bytes(sheet))


if __name__ == "__main__":
    main(*sys.argv[1:])
