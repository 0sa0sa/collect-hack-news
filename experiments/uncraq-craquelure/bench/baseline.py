"""Before: the classical route. OpenCV inpainting (Telea's fast marching method, radius 3) fills the pixels
under a crack mask from their surroundings. Two ways to get the mask:

  telea_est    found from the picture alone: morphological black-hat (5 x 5 ellipse) on grey,
               threshold 45 levels, grown by 1 px. What you could do on a real painting. Kernel and threshold
               are the best of a 3 x 5 sweep (5/7/9 px, 18-60 levels) on these same 20 images, which favours
               this route (see notes.md).
  telea_oracle the exact mask prepare.py drew. Not available on a real painting; an upper bound for this route.

Also `input` (do nothing) as the floor, and telea_est on the crack-free crops as a control
(how much the route changes a picture that has no cracks). Timing per image, 1 warm-up + 10 runs.
"""
import sys
import time

import cv2
import numpy as np

from common import DATA, dump, index, metrics, read, summary, write

KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
THRESH, RADIUS = 45, 3


def estimate_mask(rgb: np.ndarray) -> np.ndarray:
    hat = cv2.morphologyEx(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), cv2.MORPH_BLACKHAT, KERNEL)
    return cv2.dilate((hat > THRESH).astype(np.uint8), np.ones((3, 3), np.uint8))


def telea(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    return cv2.inpaint(rgb, mask.astype(np.uint8), RADIUS, cv2.INPAINT_TELEA)


def main() -> int:
    cv2.setNumThreads(1)
    out = sys.argv[1]
    rows = []
    for it in index():
        n = it["name"]
        clean, cracked = read(DATA / "clean" / f"{n}.png"), read(DATA / "cracked" / f"{n}.png")
        mask = cv2.imread(str(DATA / "mask" / f"{n}.png"), cv2.IMREAD_GRAYSCALE) > 127
        est = estimate_mask(cracked)
        results = {"input": cracked, "telea_est": telea(cracked, est), "telea_oracle": telea(cracked, mask)}
        row = {"name": n, "style": it["style"], "est_mask_pct": round(100 * float(est.mean()), 2),
               "est_mask_recall": round(float((est.astype(bool) & mask).sum() / mask.sum()), 3)}
        for cond, img in results.items():
            row[cond] = metrics(clean, img, mask)
            if cond != "input":
                write(DATA.parent / out / "img" / cond / f"{n}.png", img)
        ctrl = telea(clean, estimate_mask(clean))
        row["control_clean_telea_est"] = metrics(clean, ctrl, np.zeros_like(mask))
        rows.append(row)
        print(f"  {n:14s} {it['style']:6s} PSNR 入力 {row['input']['psnr']:5.2f} → Telea(推定マスク) "
              f"{row['telea_est']['psnr']:5.2f} / Telea(正解マスク) {row['telea_oracle']['psnr']:5.2f} dB")
    sample = read(DATA / "cracked" / f"{rows[0]['name']}.png")
    times = []
    for i in range(11):
        t = time.perf_counter()
        telea(sample, estimate_mask(sample))
        if i:
            times.append(time.perf_counter() - t)
    keys = ("psnr", "ssim", "mae_crack", "mae_clean")
    summ = {cond: {k: summary([r[cond] for r in rows], k) for k in keys}
            for cond in ("input", "telea_est", "telea_oracle", "control_clean_telea_est")}
    for cond in ("input", "telea_est", "telea_oracle"):
        s = summ[cond]
        print(f"{cond:13s} PSNR 平均 {s['psnr']['mean']:.2f} dB  SSIM {s['ssim']['mean']:.4f}  "
              f"ひびの中の誤差 {s['mae_crack']['mean']:.2f}  ひびの外の誤差 {s['mae_clean']['mean']:.2f}")
    c = summ["control_clean_telea_est"]
    print(f"対照: ひびのない絵に Telea(推定マスク) → ひびの外の誤差 {c['mae_clean']['mean']:.2f}（0 が理想）")
    print(f"Telea(推定マスク) 1 枚 {np.median(times) * 1000:.1f} ms（中央値、10 回、1 スレッド）")
    dump(DATA.parent / out / "metrics.json",
         {"method": {"inpaint": "cv2.INPAINT_TELEA", "radius": RADIUS, "blackhat_kernel": 5, "threshold": THRESH,
                     "opencv": cv2.__version__},
          "summary": summ, "rows": rows,
          "est_mask_pct_mean": float(np.mean([r["est_mask_pct"] for r in rows])),
          "est_mask_recall_mean": float(np.mean([r["est_mask_recall"] for r in rows])),
          "timing_s": {"runs": times, "median": float(np.median(times)), "min": min(times), "max": max(times),
                       "image": rows[0]["name"], "threads": 1}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
