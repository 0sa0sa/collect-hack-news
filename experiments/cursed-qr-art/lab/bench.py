"""cursed-qr-art bench: python3 bench.py <command> [args]

  versions                       library versions
  sanity                         checks that fail loudly (exit 1) on a wrong encoder / reader / workload
  regions OUT SEEDS              flip part of one region at a time; which parts may carry art?
  logo OUT                       Before: paste the picture over a centred disk, grow it until a reader fails
  art OUT                        After: pad / qart / qart + error-correction budget, and the t+1 control
  margin OUT METHOD...           extra random module flips each finished code still survives
  timing OUT REPS                decode time per image (median of REPS after 5 warm-up runs)
  samples OUT                    PNG pictures for the post
  compare BEFORE AFTER MARGIN... one table, Before vs After
"""
from __future__ import annotations

import base64
import json
import os
import random
import statistics as st
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, "/work/cache/py")  # pinned wheels from fetch.sh (no pip install at run time)
import numpy as np  # noqa: E402
import segno

import art
import decoders as D
import qr

EC_LEVELS = "LMQH"
PAYLOADS = [f"https://example.com/qr-art/{i:02d}".encode() for i in range(20)]  # 29 bytes each


def T(ec: str) -> int:
    return qr.BLOCKS[ec][0] // 2


def segno_mask(p: bytes, ec: str) -> int:
    return segno.make(p.decode(), version=7, error=ec, mode="byte", boost_error=False, micro=False).mask


def both(M: np.ndarray, p: bytes) -> dict[str, int]:
    img = qr.render(M)
    return {n: D.read(n, img, p) for n in D.NAMES}


def save(path: str, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False))


def med(xs):
    return st.median(xs) if xs else None


def rng_str(xs, fmt="{:.1f}"):
    return f"{fmt.format(med(xs))} ({fmt.format(min(xs))}-{fmt.format(max(xs))})"


# ------------------------------------------------------------------ versions
def cmd_versions():
    for k, v in D.versions().items():
        print(f"{k:38s} {v}")
    print(f"QR version {qr.VERSION}: {qr.SIZE}x{qr.SIZE} modules, {qr.TOTAL_CODEWORDS} codewords")


# ------------------------------------------------------------------ sanity
def cmd_sanity():
    fails = []

    def check(ok, msg):
        print(("ok    " if ok else "FAIL  ") + msg)
        if not ok:
            fails.append(msg)

    p = PAYLOADS[0]
    diff = 0
    for ec in EC_LEVELS:
        for m in range(8):
            s = segno.make(p.decode(), version=7, error=ec, mask=m, mode="byte", boost_error=False, micro=False)
            S = np.array([[bool(v) for v in row] for row in s.matrix])
            diff += int((S != qr.encode(p, ec, m, segno_quirk=True)).sum())
    check(diff == 0, f"our encoder == segno 1.6.6, 4 EC levels x 8 masks: {diff} modules differ")
    from collections import Counter
    cnt = Counter(qr.LAYOUT.region.ravel())
    want = {"data": 1568, "finder": 147, "separator": 45, "timing": 48, "alignment": 150,
            "format-a": 15, "format-b": 15, "version-a": 18, "version-b": 18, "dark": 1}
    check(dict(cnt) == want, f"layout of version 7: {dict(cnt)}")
    syn = 0
    for ec in EC_LEVELS:
        cw = qr.read_codewords(qr.encode(p, ec, 0), ec, 0)
        cmap = qr.codeword_map(ec)
        for b in range(len(qr.BLOCKS[ec][1])):
            blk = [cw[i] for i in sorted(range(len(cw)), key=lambda i: cmap[i][1]) if cmap[i][0] == b]
            syn += sum(1 for s in qr.rs_syndromes(blk, qr.BLOCKS[ec][0]) if s)
    check(syn == 0, f"every Reed-Solomon block has zero syndromes ({syn} non-zero)")
    ok = sum(1 for ec in EC_LEVELS for q in PAYLOADS if both(qr.encode(q, ec, segno_mask(q, ec)), q) == {"zbar": 1, "zxing": 1})
    check(ok == 80, f"clean codes: {ok}/80 (20 payloads x 4 EC) read exactly by zbar and zxing-cpp")
    blank = np.full((265, 265), 255, dtype=np.uint8)
    check(all(not D.raw(n, blank) for n in D.NAMES), "blank image: nothing read")
    other = qr.render(qr.encode(PAYLOADS[1], "M", 0))
    check(all(D.read(n, other, p) == -1 for n in D.NAMES), "another payload is reported as a mismatch (-1)")
    for ec in EC_LEVELS:
        mask = segno_mask(p, ec)
        A, ctl, free = art.build(p, ec, mask, "qart")
        cw = qr.read_codewords(A, ec, mask)
        cmap = qr.codeword_map(ec)
        syn = 0
        for b in range(len(qr.BLOCKS[ec][1])):
            blk = [cw[i] for i in sorted(range(len(cw)), key=lambda i: cmap[i][1]) if cmap[i][0] == b]
            syn += sum(1 for s in qr.rs_syndromes(blk, qr.BLOCKS[ec][0]) if s)
        check(ctl == free and syn == 0 and both(A, p) == {"zbar": 1, "zxing": 1},
              f"qart {ec}: {ctl}/{free} free bits steered, valid RS ({syn} bad syndromes), read by both")
    # exactly t wrong codewords in every block must still read
    rng = random.Random(7)
    for ec in EC_LEVELS:
        mask = segno_mask(p, ec)
        base = qr.encode(p, ec, mask)
        cmap = qr.codeword_map(ec)
        M = base.copy()
        for b in range(len(qr.BLOCKS[ec][1])):
            idx = rng.sample([i for i in range(qr.TOTAL_CODEWORDS) if cmap[i][0] == b], T(ec))
            for i in idx:
                r, c = qr.LAYOUT.order[i * 8 + rng.randrange(8)]
                M[r, c] = not M[r, c]
        errs = qr.block_errors(M, base, ec, mask)
        check(errs == [T(ec)] * len(errs) and both(M, p) == {"zbar": 1, "zxing": 1},
              f"{ec}: t={T(ec)} wrong codewords in each of {len(errs)} blocks still read by both")
    if fails:
        print(f"SANITY FAIL ({len(fails)})")
        sys.exit(1)
    print("sanity: OK")


# ------------------------------------------------------------------ regions
REGION_SETS = {
    "finder": ["finder"], "separator": ["separator"], "timing": ["timing"], "alignment": ["alignment"],
    "format-a": ["format-a"], "format-b": ["format-b"], "format-both": ["format-a", "format-b"],
    "version-a": ["version-a"], "version-b": ["version-b"], "version-both": ["version-a", "version-b"],
    "dark": ["dark"],
}
FRACTIONS = [0.1, 0.25, 0.5, 1.0]


def region_cells(name: str, ec: str, used: int) -> list[tuple[int, int]]:
    if name in REGION_SETS:
        return [tuple(rc) for rc in zip(*np.where(np.isin(qr.LAYOUT.region, REGION_SETS[name])))]
    if name == "finder-one":  # the whole top-right finder pattern (7x7)
        return [(r, c) for r in range(7) for c in range(qr.SIZE - 7, qr.SIZE)]
    kind = name.split("-", 1)[1]
    info = qr.module_info(ec, used)
    return [rc for rc, inf in zip(qr.LAYOUT.order, info) if inf[3] == kind]


REGIONS = ["finder", "finder-one", "separator", "timing", "alignment", "format-a", "format-b", "format-both",
           "version-a", "version-b", "version-both", "dark", "data-payload", "data-pad", "data-ec"]


def cmd_regions(out: str, seeds: str):
    seeds = int(seeds)
    p = PAYLOADS[0]
    res = {"payload": p.decode(), "seeds": seeds, "fractions": FRACTIONS, "levels": {}, "whole": {},
           "layout": [[qr.LAYOUT.region[r, c] for c in range(qr.SIZE)] for r in range(qr.SIZE)]}
    _, used = qr.data_codewords(p, "L")  # the data modules of EC L split into payload / pad / ec, for the map
    for rc, inf in zip(qr.LAYOUT.order, qr.module_info("L", used)):
        res["layout"][rc[0]][rc[1]] = "data-" + inf[3]
    print(f"flip a share of one region's modules; {seeds} seeds (which modules); cells = reads/{seeds} zbar|zxing")
    print(f"{'region':13s} {'n':>4s}  " + "  ".join(f"{int(f * 100):>3d}% flipped" for f in FRACTIONS))
    for ec in EC_LEVELS:
        mask = segno_mask(p, ec)
        base = qr.encode(p, ec, mask)
        _, used = qr.data_codewords(p, ec)
        lv = res["levels"][ec] = {"mask": mask, "regions": {}}
        print(f"-- EC {ec} (mask {mask}, t = {T(ec)} codewords per block)")
        for name in REGIONS:
            cells = region_cells(name, ec, used)
            row = {"n": len(cells), "zbar": [], "zxing": []}
            for f in FRACTIONS:
                k = max(1, round(f * len(cells)))
                ok = {"zbar": 0, "zxing": 0}
                runs = 1 if k == len(cells) else seeds
                for s in range(runs):
                    rng = random.Random(f"{ec}-{name}-{f}-{s}")
                    M = base.copy()
                    for rc in rng.sample(cells, k):
                        M[rc] = not M[rc]
                    for n, v in both(M, p).items():
                        ok[n] += v == 1
                for n in D.NAMES:
                    row[n].append(round(100 * ok[n] / runs, 1))
            lv["regions"][name] = row
            print(f"{name:13s} {len(cells):4d}  " + "  ".join(f"{row['zbar'][i]:5.0f}|{row['zxing'][i]:<5.0f}" for i in range(len(FRACTIONS))))
    base = qr.encode(p, "M", segno_mask(p, "M"))
    img = qr.render(base)
    for name, im in [("inverted (light on dark)", 255 - img), ("mirrored", img.T.copy())]:
        r = {n: D.read(n, np.ascontiguousarray(im), p) for n in D.NAMES}
        res["whole"][name] = r
        print(f"whole code, EC M, {name}: zbar {r['zbar']}  zxing {r['zxing']}  (1 = read)")
    save(out, res)


# ------------------------------------------------------------------ Before: logo
def logo_sweep(p: bytes, ec: str, mask: int):
    """Grow the pasted disk; return the last radius both readers still read, and per-reader first fails."""
    base = qr.encode(p, ec, mask)
    first = {}
    last_both = 0.0
    for r in art.RADII:
        res = both(art.logo(base, r), p)
        for n, v in res.items():
            if v != 1 and n not in first:
                first[n] = r
        if len(first) == 2:
            break
        if not first:
            last_both = r
    M = art.logo(base, last_both)
    return dict(mask=mask, radius=last_both, first_fail=first, match_face=art.match_face(M),
                match_all=art.match(M), max_block_errors=max(qr.block_errors(M, base, ec, mask)))


def cmd_logo(out: str):
    res = {"payloads": len(PAYLOADS), "levels": {}}
    print("Before: picture pasted over a centred disk of data modules; largest disk both readers still read")
    print(f"{'EC':3s} {'mask':12s} {'radius (modules)':>20s} {'picture shown':>22s} {'worst block errors':>19s}")
    for ec in EC_LEVELS:
        std, best = [], []
        for p in PAYLOADS:
            std.append(logo_sweep(p, ec, segno_mask(p, ec)))
            best.append(max((logo_sweep(p, ec, m) for m in range(8)), key=lambda d: (d["radius"], d["match_face"])))
        res["levels"][ec] = {"t": T(ec), "standard_mask": std, "best_of_8_masks": best}
        for label, rows in [("usual mask", std), ("best of 8", best)]:
            print(f"{ec:3s} {label:12s} {rng_str([d['radius'] for d in rows]):>20s} "
                  f"{rng_str([100 * d['match_face'] for d in rows]) + ' %':>22s} "
                  f"{rng_str([d['max_block_errors'] for d in rows], '{:.0f}')}/{T(ec)}")
    print(f"codes built: {len(PAYLOADS)} payloads x 4 EC x (1 + 8 masks)")
    save(out, res)


# ------------------------------------------------------------------ After: art
def art_codes(p: bytes, ec: str):
    mask = segno_mask(p, ec)
    t = T(ec)
    pad, _, _ = art.build(p, ec, mask, "pad")
    qa, ctl, free = art.build(p, ec, mask, "qart")
    return mask, free, {"pad": pad, "qart": qa, "qart+ec50": art.spend_ec(qa, ec, mask, t // 2),
                        "qart+ec100": art.spend_ec(qa, ec, mask, t), "control t+1": art.spend_ec(qa, ec, mask, t + 1)}


METHODS = ["pad", "qart", "qart+ec50", "qart+ec100", "control t+1"]


def cmd_art(out: str):
    res = {"payloads": len(PAYLOADS), "levels": {}}
    print("After: free bits after the terminator (pad, qart) and the error-correction budget (ec50 / ec100 = t/2 / t per block)")
    print(f"{'EC':3s} {'method':12s} {'free bits':>9s} {'picture shown':>22s} {'zbar':>6s} {'zxing':>6s} {'misread':>7s} {'block err':>9s}")
    for ec in EC_LEVELS:
        rows = {m: [] for m in METHODS}
        free_bits = []
        for p in PAYLOADS:
            mask, free, codes = art_codes(p, ec)
            free_bits.append(free)
            ref = codes["qart"]
            for m, M in codes.items():
                r = both(M, p)
                rows[m].append(dict(match_face=art.match_face(M), match_all=art.match(M), zbar=r["zbar"], zxing=r["zxing"],
                                    max_block_errors=max(qr.block_errors(M, ref if m.startswith(("qart", "control")) else M, ec, mask))))
        res["levels"][ec] = {"t": T(ec), "free_bits": free_bits, "methods": rows}
        for m in METHODS:
            rs = rows[m]
            print(f"{ec:3s} {m:12s} {med(free_bits):9.0f} {rng_str([100 * d['match_face'] for d in rs]) + ' %':>22s} "
                  f"{sum(d['zbar'] == 1 for d in rs):3d}/20 {sum(d['zxing'] == 1 for d in rs):3d}/20 "
                  f"{sum(d['zbar'] == -1 for d in rs) + sum(d['zxing'] == -1 for d in rs):7d} "
                  f"{max(d['max_block_errors'] for d in rs):5d}/{T(ec)}")
    print(f"codes built: {len(PAYLOADS)} payloads x 4 EC x {len(METHODS)} methods")
    save(out, res)


# ------------------------------------------------------------------ margin
KS = [0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128]


def finished(method: str, p: bytes, ec: str) -> np.ndarray:
    if method == "logo":
        d = logo_sweep(p, ec, segno_mask(p, ec))
        return art.logo(qr.encode(p, ec, d["mask"]), d["radius"])
    if method == "clean":
        return qr.encode(p, ec, segno_mask(p, ec))
    return art_codes(p, ec)[2][method]


def cmd_margin(out: str, *methods: str):
    res = {"ks": KS, "levels": {}}
    print("extra random data-module flips survived (cumulative 0,1,2,3,4,6,...,96,128; 20 seeds), median (min-max)")
    print(f"{'EC':3s} {'method':12s} {'zbar':>16s} {'zxing':>16s}")
    for ec in EC_LEVELS:
        lv = res["levels"][ec] = {}
        for m in methods:
            surv = {n: [] for n in D.NAMES}
            for s, p in enumerate(PAYLOADS):
                M = finished(m, p, ec)
                order = random.Random(f"margin-{ec}-{m}-{s}").sample(qr.LAYOUT.order, KS[-1])
                alive = {n: True for n in D.NAMES}
                best = {n: -1 for n in D.NAMES}
                for k in KS:
                    X = M.copy()
                    for rc in order[:k]:
                        X[rc] = not X[rc]
                    r = both(X, p)
                    for n in D.NAMES:
                        if alive[n]:
                            if r[n] == 1:
                                best[n] = k
                            else:
                                alive[n] = False
                    if not any(alive.values()):
                        break
                for n in D.NAMES:
                    surv[n].append(best[n])
            lv[m] = surv
            print(f"{ec:3s} {m:12s} {rng_str(surv['zbar'], '{:.0f}'):>16s} {rng_str(surv['zxing'], '{:.0f}'):>16s}")
    print("(-1 = not readable even with 0 extra flips)")
    save(out, res)


# ------------------------------------------------------------------ timing
def cmd_timing(out: str, reps: str):
    reps = int(reps)
    p = PAYLOADS[0]
    res = {"reps": reps, "warmup": 5, "rows": []}
    print(f"decode time per image (ms), median of {reps} after 5 warm-up runs; image {qr.render(qr.encode(p, 'L', 0)).shape[0]} px square")
    print(f"{'image':22s} {'zbar':>8s} {'zxing':>8s}")
    for ec in "LH":
        imgs = {f"clean {ec}": qr.render(finished("clean", p, ec)),
                f"logo (max) {ec}": qr.render(finished("logo", p, ec)),
                f"qart+ec100 {ec}": qr.render(finished("qart+ec100", p, ec))}
        for label, img in imgs.items():
            row = {"image": label}
            for n in D.NAMES:
                for _ in range(5):
                    D.raw(n, img)
                ts = []
                for _ in range(reps):
                    t0 = time.perf_counter()
                    D.raw(n, img)
                    ts.append((time.perf_counter() - t0) * 1000)
                row[n] = {"median": st.median(ts), "min": min(ts), "max": max(ts)}
            res["rows"].append(row)
            print(f"{label:22s} {row['zbar']['median']:8.2f} {row['zxing']['median']:8.2f}")
    save(out, res)


# ------------------------------------------------------------------ samples
def png_bytes(img: np.ndarray) -> bytes:
    h, w = img.shape[:2]
    rgb = img if img.ndim == 3 else np.repeat(img[:, :, None], 3, axis=2)
    raw = b"".join(b"\x00" + rgb[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(t, d):
        c = t + d
        return len(d).to_bytes(4, "big") + c + zlib.crc32(c).to_bytes(4, "big")

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0]))
    return data + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def write_png(path: str, img: np.ndarray) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(png_bytes(img))


def cmd_samples(out: str):
    p = PAYLOADS[0]
    cols = ["clean", "logo", "pad", "qart", "qart+ec100"]
    px, quiet, gap = 6, 3, 18
    tile = (qr.SIZE + 2 * quiet) * px
    grid = np.full((4 * tile + 5 * gap, len(cols) * tile + (len(cols) + 1) * gap), 255, dtype=np.uint8)
    meta = {"payload": p.decode(), "cols": cols, "rows": list(EC_LEVELS), "cells": {}}
    for i, ec in enumerate(EC_LEVELS):
        for j, m in enumerate(cols):
            M = finished(m, p, ec)
            img = qr.render(M, px, quiet)
            y, x = gap + i * (tile + gap), gap + j * (tile + gap)
            grid[y:y + tile, x:x + tile] = img
            r = both(M, p)
            meta["cells"][f"{ec}/{m}"] = {"match_face": art.match_face(M), **r,
                                         "png": base64.b64encode(png_bytes(qr.render(M, 3, 2))).decode()}
            if ec in "LH" and m in ("logo", "qart", "qart+ec100"):
                write_png(os.path.join(out, f"code-{ec}-{m.replace('+', '-')}.png"), qr.render(M, 8, 4))
    write_png(os.path.join(out, "grid.png"), grid)
    write_png(os.path.join(out, "picture.png"), qr.render(art.PIC, 8, 4))
    save(os.path.join(out, "samples.json"), meta)
    print(f"thumbnails: {len(EC_LEVELS)} EC levels x {len(cols)} methods -> grid.png ({grid.shape[1]}x{grid.shape[0]} px), plus 6 large codes")
    for ec in EC_LEVELS:
        print(f"  {ec}: " + "  ".join(f"{m} {100 * meta['cells'][f'{ec}/{m}']['match_face']:.0f}%" for m in cols))


# ------------------------------------------------------------------ compare
def cmd_compare(before: str, after: str, *margins: str):
    B = json.loads(Path(before).read_text())
    A = json.loads(Path(after).read_text())
    mg = {}
    for f in margins:
        for ec, d in json.loads(Path(f).read_text())["levels"].items():
            mg.setdefault(ec, {}).update(d)
    print("share of the smiley's data modules shown (median of 20 payloads); both = read by zbar and zxing-cpp")
    print(f"{'EC':3s} {'Before: logo':>13s} {'best mask':>10s} {'pad':>6s} {'qart':>6s} {'+ec t/2':>8s} {'+ec t':>6s} {'t+1 read':>9s}")
    for ec in EC_LEVELS:
        b = B["levels"][ec]
        a = A["levels"][ec]["methods"]

        def m(rows):
            return 100 * med([d["match_face"] for d in rows])

        ctl = a["control t+1"]
        print(f"{ec:3s} {m(b['standard_mask']):12.1f}% {m(b['best_of_8_masks']):9.1f}% {m(a['pad']):5.1f}% {m(a['qart']):5.1f}% "
              f"{m(a['qart+ec50']):7.1f}% {m(a['qart+ec100']):5.1f}% {sum(d['zbar'] == 1 or d['zxing'] == 1 for d in ctl):6d}/20")
    if mg:
        print("\nextra random flips survived (median, worse of the two readers)")
        names = list(next(iter(mg.values())).keys())
        print(f"{'EC':3s} " + " ".join(f"{n:>11s}" for n in names))
        for ec in EC_LEVELS:
            print(f"{ec:3s} " + " ".join(f"{min(med(mg[ec][n]['zbar']), med(mg[ec][n]['zxing'])):11.0f}" for n in names))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    globals()[f"cmd_{cmd}"](*args)
