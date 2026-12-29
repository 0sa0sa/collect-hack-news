"""Put Before and After side by side: one table of the 20-image means (PSNR, SSIM, error inside and outside the
cracks), the two controls on crack-free crops, per-style PSNR, and seconds per image. Writes compare.json (the
post's numbers come from it) and the pictures for the post (fig/*.jpg). Fails if a result is missing or was
computed on a different set of images."""
import json
import sys

import cv2
import numpy as np

import baseline
from common import DATA, dump, index, read

R = DATA.parent / "results"
EXAMPLES = ["cassatt-2", "monet-1", "caillebotte-1"]   # one per style: fine, wide, medium
ZOOM = {"cassatt-2": (0, 0), "monet-1": (0, 256), "caillebotte-1": (128, 128), "vermeer": (380, 300)}


def load(path):
    if not path.exists():
        raise SystemExit(f"FAIL: missing {path}")
    return json.loads(path.read_text())


def zoom(img, yx, size=192, k=3):
    y, x = yx
    return cv2.resize(img[y:y + size, x:x + size], None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)


def jpg(name, rgb):
    path = DATA.parent / sys.argv[1] / "fig" / f"{name}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])


def main() -> int:
    items = index()
    names = [it["name"] for it in items]
    before, after = load(R / "before/metrics.json"), load(R / "after/metrics.json")
    timing, browser = load(R / "after/timing.json"), load(R / "after/browser.json")
    if [r["name"] for r in before["rows"]] != names or [r["name"] for r in after["rows"]] != names:
        raise SystemExit("FAIL: Before and After were scored on different images")
    conds = {"input": before, "telea_est": before, "uncraq": after, "telea_oracle": before}
    label = {"input": "そのまま（ひび入り）", "telea_est": "Telea＋推定マスク", "uncraq": "Uncraq（マスクなし）",
             "telea_oracle": "Telea＋正解マスク（参考）"}
    table = {c: {k: src["summary"][c][k] for k in ("psnr", "ssim", "mae_crack", "mae_clean")} for c, src in conds.items()}
    print(f"{'':26s} PSNR(dB) 平均[最小-最大]     SSIM    ひびの中  ひびの外")
    for c, t in table.items():
        print(f"{label[c]:22s} {t['psnr']['mean']:6.2f} [{t['psnr']['min']:5.2f}-{t['psnr']['max']:5.2f}]  "
              f"{t['ssim']['mean']:.4f}  {t['mae_crack']['mean']:6.2f}  {t['mae_clean']['mean']:6.2f}")
    wins = sum(a["uncraq"]["psnr"] > b["telea_est"]["psnr"] for a, b in zip(after["rows"], before["rows"]))
    print(f"Uncraq が Telea＋推定マスクより PSNR が高かった画像: {wins} / {len(names)}")
    styles = {}
    print("ひびの種類ごと（そのまま / Telea＋推定マスク / Uncraq / Telea＋正解マスク）")
    for s in ("fine", "medium", "wide"):
        idx = [i for i, it in enumerate(items) if it["style"] == s]
        styles[s] = {k: {c: float(np.mean([(after if c == "uncraq" else before)["rows"][i][c][k] for i in idx]))
                         for c in conds} for k in ("psnr", "mae_crack")} | {"n": len(idx)}
        print(f"  {s:6s} {len(idx)} 枚  PSNR " + " / ".join(f"{styles[s]['psnr'][c]:5.2f}" for c in conds)
              + "   ひびの中 " + " / ".join(f"{styles[s]['mae_crack'][c]:5.2f}" for c in conds))
    ctrl = {"telea_est": before["summary"]["control_clean_telea_est"]["mae_clean"],
            "uncraq": after["summary"]["control_clean_uncraq"]["mae_clean"]}
    print(f"対照（ひびのない絵を通したときの変化）: Telea＋推定マスク {ctrl['telea_est']['mean']:.2f}、"
          f"Uncraq {ctrl['uncraq']['mean']:.2f}（0〜255 の平均絶対差）")
    secs = {"telea_est": before["timing_s"]["median"], "ort_1": timing["threads_1"]["median"],
            "ort_2": timing["threads_2"]["median"], "wasm_1": browser["seconds"]["median"]}
    print(f"1 枚（512×512）の時間 中央値: Telea {secs['telea_est'] * 1000:.1f} ms / onnxruntime 1 スレッド "
          f"{secs['ort_1']:.2f} 秒 / 2 スレッド {secs['ort_2']:.2f} 秒 / ブラウザ WASM {secs['wasm_1']:.2f} 秒")
    # pictures for the post
    for n in EXAMPLES:
        imgs = {"cracked": read(DATA / "cracked" / f"{n}.png"), "clean": read(DATA / "clean" / f"{n}.png"),
                "telea": read(R / "before/img/telea_est" / f"{n}.png"), "uncraq": read(R / "after/img/uncraq" / f"{n}.png")}
        for k, im in imgs.items():
            jpg(f"{n}-{k}", im)
            jpg(f"{n}-{k}-zoom", zoom(im, ZOOM[n]))
    real = read(DATA / "real/vermeer.png")
    fixed = read(R / "after/img/uncraq/vermeer.png")
    telea = baseline.telea(real, baseline.estimate_mask(real))
    for k, im in {"original": real, "uncraq": fixed, "telea": telea}.items():
        jpg(f"vermeer-{k}", im)
        jpg(f"vermeer-{k}-zoom", zoom(im, ZOOM["vermeer"]))
    for k, im in {"uncraq": fixed, "telea": telea}.items():   # what changed, x4, white = no change
        d = np.clip(255 - 4 * np.abs(im.astype(np.int16) - real).max(axis=2), 0, 255).astype(np.uint8)
        jpg(f"vermeer-{k}-change", np.repeat(d[..., None], 3, axis=2))
    real_change = {k: float(np.abs(im.astype(np.int16) - real).mean()) for k, im in {"uncraq": fixed, "telea": telea}.items()}
    print(f"実物のひび（Vermeer）: 元の絵からの平均変化 Uncraq {real_change['uncraq']:.2f}、Telea {real_change['telea']:.2f}")
    dump(DATA.parent / sys.argv[1] / "compare.json",
         {"labels": label, "table": table, "uncraq_beats_telea_est": wins, "n": len(names), "styles": styles,
          "control_clean": ctrl, "seconds_per_image": secs, "tiles_per_image": timing["tiles"],
          "browser": {k: browser[k] for k in ("chromium", "backend", "num_threads", "ort_web", "seconds",
                                              "wall_with_load", "vs_python")},
          "timing": {k: timing[k] for k in ("threads_1", "threads_2", "onnxruntime")},
          "telea_timing": before["timing_s"], "est_mask": {"pct": before["est_mask_pct_mean"],
                                                           "recall": before["est_mask_recall_mean"]},
          "vermeer_mean_change": real_change, "examples": EXAMPLES})
    return 0


if __name__ == "__main__":
    sys.exit(main())
