"""How the Before route's crack mask was tuned: black-hat kernel 5/7/9 px x threshold 18-60 levels, Telea
inpainting with each mask on all 20 images, mean PSNR. baseline.py uses the best cell; this step fails if
that is no longer the best (so the baseline is never handicapped by a stale setting)."""
import sys

import cv2
import numpy as np
from skimage.metrics import peak_signal_noise_ratio

import baseline
from common import DATA, dump, index, read

cv2.setNumThreads(1)
data = [(read(DATA / "clean" / f"{i['name']}.png"), read(DATA / "cracked" / f"{i['name']}.png"),
         cv2.imread(str(DATA / "mask" / f"{i['name']}.png"), cv2.IMREAD_GRAYSCALE) > 127) for i in index()]
grid = []
print("kernel  閾値  PSNR平均   マスク面積  正解ひびの捕捉率")
for k in (5, 7, 9):
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    for t in (18, 25, 35, 45, 60):
        ps, area, rec = [], [], []
        for clean, cracked, mask in data:
            hat = cv2.morphologyEx(cv2.cvtColor(cracked, cv2.COLOR_RGB2GRAY), cv2.MORPH_BLACKHAT, kern)
            est = cv2.dilate((hat > t).astype(np.uint8), np.ones((3, 3), np.uint8))
            ps.append(peak_signal_noise_ratio(clean, baseline.telea(cracked, est), data_range=255))
            area.append(100 * est.mean())
            rec.append((est.astype(bool) & mask).sum() / mask.sum())
        grid.append({"kernel": k, "threshold": t, "psnr_mean": float(np.mean(ps)), "mask_pct": float(np.mean(area)),
                     "recall": float(np.mean(rec))})
        g = grid[-1]
        print(f"{k:4d}px {t:5d}  {g['psnr_mean']:6.2f} dB  {g['mask_pct']:6.1f} %  {g['recall']:6.3f}")
best = max(grid, key=lambda g: g["psnr_mean"])
used = (baseline.KERNEL.shape[0], baseline.THRESH)
print(f"best: kernel {best['kernel']} px, threshold {best['threshold']} (baseline.py uses {used[0]} px, {used[1]})")
if (best["kernel"], best["threshold"]) != used:
    raise SystemExit("FAIL: baseline.py does not use the best setting")
dump(DATA.parent / sys.argv[1] / "sweep.json", {"grid": grid, "best": best})
