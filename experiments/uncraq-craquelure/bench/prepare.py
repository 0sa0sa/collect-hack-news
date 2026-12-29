"""Make the test set: 20 crack-free crops (512 x 512) from five public-domain paintings, the same crops with a
synthetic craquelure painted on, and the exact crack mask. Plus one crop of real craquelure (Vermeer), with no
ground truth, for the pictures only.

Cracks are our own procedural pattern, not the author's: a Voronoi cell network whose coordinates are warped by
smooth noise (so edges wander like real cracks), drawn as soft dark lines, with segments randomly broken off and
the depth varying along each crack. Three styles in turn: fine (small cells, 1 px), medium, wide (big cells, 2-3 px).
Seeds are fixed, so the set is the same on every run (the sha256 of every PNG goes into index.json).
"""
import json
import sys

import cv2
import numpy as np
from scipy.spatial import cKDTree

from common import CACHE, DATA, dump, sha256, write

PAINTINGS = ["sargent", "monet", "vangogh", "caillebotte", "cassatt"]
LONG_SIDE, CROP, PER = 2048, 512, 4
STYLES = {"fine": dict(cell=28, width=0.5, depth=(0.45, 0.7)),
          "medium": dict(cell=44, width=0.75, depth=(0.55, 0.8)),
          "wide": dict(cell=70, width=1.1, depth=(0.6, 0.85))}
CRACK_RGB = np.array([38, 30, 24], np.float32)
VERMEER = dict(x=1600, y=1200, size=768)


def smooth(rng, h, w, cells):
    small = rng.standard_normal((max(2, h // cells), max(2, w // cells))).astype(np.float32)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def craquelure(rng, h, w, style):
    p = STYLES[style]
    cell = p["cell"]
    gy, gx = np.mgrid[-cell:h + cell:cell, -cell:w + cell:cell]  # jittered grid of cell centres
    pts = np.stack([gy.ravel(), gx.ravel()], 1) + rng.uniform(-0.45, 0.45, (gy.size, 2)) * cell
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    warp = cell * 0.07                                                  # gentle bends plus a little roughness
    qy = yy + warp * smooth(rng, h, w, cell) + 0.7 * smooth(rng, h, w, 6)
    qx = xx + warp * smooth(rng, h, w, cell) + 0.7 * smooth(rng, h, w, 6)
    d, _ = cKDTree(pts).query(np.stack([qy.ravel(), qx.ravel()], 1), k=2)
    edge = ((d[:, 1] - d[:, 0]) / 2).reshape(h, w)                      # distance to the nearest cell border
    width = p["width"] * (1 + 0.25 * np.tanh(smooth(rng, h, w, cell)))
    alpha = np.exp(-(edge / width) ** 2)
    alpha *= smooth(rng, h, w, cell // 2) > -0.9                          # break some segments off
    lo, hi = p["depth"]
    depth = lo + (hi - lo) * (0.5 + 0.5 * np.tanh(smooth(rng, h, w, cell)))
    return (alpha * depth).astype(np.float32)


def detail(img):
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), cv2.CV_32F).var())


def crops(img):
    """The PER most detailed cells of the image cut into non-overlapping CROP x CROP cells (centred)."""
    h, w, _ = img.shape
    oy, ox = (h % CROP) // 2, (w % CROP) // 2
    cells = sorted(((detail(img[y:y + CROP, x:x + CROP]), y, x) for y in range(oy, h - CROP + 1, CROP)
                    for x in range(ox, w - CROP + 1, CROP)), reverse=True)
    if len(cells) < PER:
        raise SystemExit("FAIL: not enough crops")
    return sorted((y, x) for _, y, x in cells[:PER])


def main() -> int:
    src = {p["key"]: p for p in json.loads(open("../sources.json").read())["paintings"]}
    items, n = [], 0
    for key in PAINTINGS:
        path = CACHE / "paintings" / f"{key}.jpg"
        if sha256(path) != src[key]["sha256"]:
            raise SystemExit(f"FAIL: {path.name} does not match the pinned sha256")
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        h, w = bgr.shape[:2]
        s = LONG_SIDE / max(h, w)
        img = cv2.cvtColor(cv2.resize(bgr, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA),
                           cv2.COLOR_BGR2RGB)
        for i, (y, x) in enumerate(crops(img)):
            style = list(STYLES)[n % 3]
            rng = np.random.default_rng(1000 + n)
            clean = np.ascontiguousarray(img[y:y + CROP, x:x + CROP])
            a = craquelure(rng, CROP, CROP, style)[..., None]
            cracked = np.clip(np.rint(clean * (1 - a) + CRACK_RGB * a), 0, 255).astype(np.uint8)
            mask = a[..., 0] > 0.08
            name = f"{key}-{i}"
            write(DATA / "clean" / f"{name}.png", clean)
            write(DATA / "cracked" / f"{name}.png", cracked)
            (DATA / "mask").mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(DATA / "mask" / f"{name}.png"), mask.astype(np.uint8) * 255)
            items.append({"name": name, "painting": key, "style": style, "crop_xy": [x, y], "scale": round(s, 4),
                          "crack_pixels_pct": round(100 * float(mask.mean()), 2),
                          "sha256": {k: sha256(DATA / k / f"{name}.png") for k in ("clean", "cracked", "mask")}})
            n += 1
    cov = [it["crack_pixels_pct"] for it in items]
    if len(items) != 20 or not (1 <= min(cov) and max(cov) <= 25):
        raise SystemExit(f"FAIL: wrong workload: {len(items)} crops, crack coverage {min(cov)}-{max(cov)} %")
    v = VERMEER
    if sha256(CACHE / "paintings/vermeer.jpg") != src["vermeer"]["sha256"]:
        raise SystemExit("FAIL: vermeer.jpg does not match the pinned sha256")
    full = cv2.cvtColor(cv2.imread(str(CACHE / "paintings/vermeer.jpg"), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    write(DATA / "real" / "vermeer.png", np.ascontiguousarray(full[v["y"]:v["y"] + v["size"], v["x"]:v["x"] + v["size"]]))
    by = {s: [it["crack_pixels_pct"] for it in items if it["style"] == s] for s in STYLES}
    for s, c in by.items():
        print(f"  {s:7s} {len(c):2d} 枚  ひびの画素 {min(c):.1f}-{max(c):.1f} %")
    print(f"{len(items)} crops of {CROP}x{CROP} from {len(PAINTINGS)} paintings + 1 real-crack crop (Vermeer, "
          f"{v['size']}x{v['size']}, full resolution)")
    dump(DATA / "index.json", {"crop": CROP, "long_side": LONG_SIDE, "styles": STYLES, "vermeer": VERMEER,
                               "items": items})
    return 0


if __name__ == "__main__":
    sys.exit(main())
