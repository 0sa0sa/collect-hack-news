"""After: Uncraq (the page's ONNX model on onnxruntime's CPU provider), run exactly as the page's inference.js
tiles an image (common.uncraq). No mask: the model sees only the cracked picture.

  --check   sanity step: model checksums, input/output names and shapes, and one cracked crop must lose most of
            its crack error while a crack-free crop barely moves. Fails loudly on a wrong model, wrong channel
            order or wrong scaling (any of those breaks one of the two conditions).
  default   all 20 cracked crops (scored against the crack-free originals, same metrics as baseline.py), the
            20 crack-free crops as a control, and the real-craquelure Vermeer crop (pictures only).
"""
import sys
import time

import cv2
import numpy as np

from common import DATA, dump, index, metrics, read, session, summary, tiles, uncraq, write

THREADS = 2


def check() -> int:
    sess = session(THREADS)
    i, o = sess.get_inputs()[0], sess.get_outputs()[0]
    print(f"input {i.name} {i.shape} {i.type} / output {o.name} {o.shape} {o.type}")
    if (i.name, i.shape, o.name, o.shape) != ("image", [1, 3, 384, 384], "result", [1, 3, 384, 384]):
        raise SystemExit("FAIL: not the model the page loads")
    it = index()[0]
    n = it["name"]
    clean, cracked = read(DATA / "clean" / f"{n}.png"), read(DATA / "cracked" / f"{n}.png")
    mask = cv2.imread(str(DATA / "mask" / f"{n}.png"), cv2.IMREAD_GRAYSCALE) > 127
    before = metrics(clean, cracked, mask)["mae_crack"]
    fixed = metrics(clean, uncraq(sess, cracked), mask)
    moved = float(np.abs(uncraq(sess, clean).astype(np.int16) - clean).mean())
    print(f"{n}: ひびの中の誤差 {before:.2f} → {fixed['mae_crack']:.2f}、ひびのない版を通したときの変化 {moved:.2f}")
    if not fixed["mae_crack"] < 0.6 * before:
        raise SystemExit("FAIL: Uncraq did not remove the cracks (wrong model or wrong input scaling?)")
    if not moved < 4:
        raise SystemExit("FAIL: Uncraq changed a crack-free crop too much (wrong channel order or range?)")
    print("sanity OK: cracks shrink, crack-free picture stays")
    return 0


def main() -> int:
    if "--check" in sys.argv:
        return check()
    out = DATA.parent / sys.argv[1]
    sess = session(THREADS)
    rows = []
    t0 = time.perf_counter()
    for it in index():
        n = it["name"]
        clean, cracked = read(DATA / "clean" / f"{n}.png"), read(DATA / "cracked" / f"{n}.png")
        mask = cv2.imread(str(DATA / "mask" / f"{n}.png"), cv2.IMREAD_GRAYSCALE) > 127
        fixed = uncraq(sess, cracked)
        write(out / "img" / "uncraq" / f"{n}.png", fixed)
        ctrl = uncraq(sess, clean)
        row = {"name": n, "style": it["style"], "uncraq": metrics(clean, fixed, mask),
               "control_clean_uncraq": metrics(clean, ctrl, np.zeros_like(mask))}
        rows.append(row)
        print(f"  {n:14s} {it['style']:6s} PSNR {row['uncraq']['psnr']:5.2f} dB  SSIM {row['uncraq']['ssim']:.4f}  "
              f"ひびの外の誤差 {row['uncraq']['mae_clean']:.2f}")
    wall = time.perf_counter() - t0
    real = read(DATA / "real" / "vermeer.png")
    write(out / "img" / "uncraq" / "vermeer.png", uncraq(sess, real))
    keys = ("psnr", "ssim", "mae_crack", "mae_clean")
    summ = {c: {k: summary([r[c] for r in rows], k) for k in keys} for c in ("uncraq", "control_clean_uncraq")}
    s, c = summ["uncraq"], summ["control_clean_uncraq"]
    print(f"uncraq PSNR 平均 {s['psnr']['mean']:.2f} dB  SSIM {s['ssim']['mean']:.4f}  ひびの中の誤差 "
          f"{s['mae_crack']['mean']:.2f}  ひびの外の誤差 {s['mae_clean']['mean']:.2f}")
    print(f"対照: ひびのない絵に Uncraq → 変化 {c['mae_clean']['mean']:.2f}（0 が理想）、PSNR {c['psnr']['mean']:.2f} dB")
    dump(out / "metrics.json", {"threads": THREADS, "tiles_per_image": tiles(512, 512), "wall_s_40_images": wall,
                                "summary": summ, "rows": rows})
    return 0


if __name__ == "__main__":
    sys.exit(main())
