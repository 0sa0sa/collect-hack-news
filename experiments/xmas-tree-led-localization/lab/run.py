"""CLI for the experiment. Run from the experiment root inside the sandbox:

    python3 lab/run.py versions
    python3 lab/run.py sanity
    python3 lab/run.py capture results/detections.json         # 10 seeds x 3 noise levels (+ telephoto control)
    python3 lab/run.py club    results/detections.json results/club.json
    python3 lab/run.py pinhole results/detections.json results/pinhole.json
    python3 lab/run.py recheck results/detections.json         # re-render 3 configs, hashes must match
    python3 lab/run.py compare club.json pinhole.json results/compare.json
    python3 lab/run.py pictures results/                       # frames / detections as PNG for the post
"""
from __future__ import annotations

import sys

sys.path.insert(0, "/work/cache/py")

import json
import platform
import struct
import subprocess
import time
import zlib
from pathlib import Path

import numpy as np
import scipy

import scene
from scene import ANGLES, BITS, HEIGHT, N_LEDS, NOISE, Camera
import solve

SEEDS = list(range(10))
VIEW_SETS = {"2": [0, 2], "4": [0, 2, 4, 6], "8": list(range(8))}   # 0/90, 0/90/180/270, every 45 degrees
TELE = Camera(dist=3000.0, cam_z=100.0, f=10000.0)                   # same framing from 10x farther: nearly orthographic
# Control: the turntable angles are off by up to 2.5 degrees and the focal length by 5 %.
# (A wrong camera distance or height alone would only scale / shift the whole result,
# which the alignment removes, so it is not a useful control here.)
WRONG = Camera(f=1050.0)
WRONG_ANGLES = [a + e for a, e in zip(ANGLES, [0.0, 2.0, -1.5, 2.5, -2.0, 1.0, -2.5, 1.5])]


def die(msg: str) -> None:
    print(f"SANITY FAILED: {msg}", flush=True)
    sys.exit(1)


def cmd_versions() -> None:
    commit = subprocess.run(["git", "-C", "/work/cache/jelkulator", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    print(f"python {platform.python_version()}  numpy {np.__version__}  scipy {scipy.__version__}  ({platform.machine()})")
    print(f"Jelkulator {commit}  (position_calculator.py unchanged, sha256 checked in fetch)")
    print(f"scene: {N_LEDS} LEDs, tree {HEIGHT:.0f} cm, {len(ANGLES)} views every 45 deg, {BITS}+{BITS} blink frames, "
          f"{scene.W}x{scene.H} px, f={scene.F:.0f} px, camera {scene.DIST:.0f} cm away")


def cmd_sanity() -> None:
    cam = Camera()
    p = scene.tree(99)
    if p.shape != (N_LEDS, 3) or not (0 <= p[:, 2].min() and p[:, 2].max() <= HEIGHT):
        die(f"tree has shape {p.shape}")
    # 1) projection and rays agree: exact pixels from 8 views give the points back
    uvs = [cam.project(p, a)[0] for a in ANGLES]
    est = np.array([solve.intersect(np.array([cam.center(a) for a in ANGLES]),
                                    np.array([cam.ray(uvs[k][i:i + 1], a)[0] for k, a in enumerate(ANGLES)]))
                    for i in range(0, N_LEDS, 50)])
    e = np.abs(est - p[::50]).max()
    print(f"pinhole round trip, exact pixels: max error {e:.2e} cm")
    if e > 1e-6:
        die("projection and back-projection disagree")
    # 2) the club's Smreka, called the way cell 13 calls it, solves exact orthographic data
    from position_calculator import Smreka
    sm = Smreka(0, 200, 0, height=200, width=100)
    for k, a in enumerate(ANGLES):
        q = cam.to_cam(p[:20], a)
        sm.rotate_to(np.radians(a))
        for i in range(20):
            sm.add_line(q[i, 0], q[i, 2], i)
    sm.calculate_lucke()
    e = max(np.abs(sm.lucke[i].x - p[i]).max() for i in range(20))
    print(f"club solver (Smreka), exact orthographic lines: max error {e:.2e} cm")
    if e > 0.05:
        die("Smreka is not being fed in its own convention")
    # 3) the decoder on a clean view: most visible lights decoded, none in the wrong place
    rng = np.random.default_rng(7)
    frames, truth = scene.render_view(p, cam, 0, "low", rng)
    det = scene.decode(frames)
    shown = set(np.flatnonzero(truth["shown"]).tolist())
    good = sum(1 for i in det if i in shown and np.hypot(*(np.array(det[i]) - truth["uv"][i])) <= 4)
    wrong = len(det) - good
    print(f"decoder, low noise, view 0: {len(shown)} lights in view, {len(det)} decoded, {wrong} misplaced")
    if len(det) < 0.8 * len(shown) or wrong:
        die("decoder lost or misplaced lights on a clean frame")
    # 4) an all-dark capture decodes nothing
    if scene.decode(np.zeros((2 * BITS, scene.H, scene.W), np.uint8)):
        die("decoder found lights in black frames")
    print("sanity: OK")


def stats(doc: dict) -> dict:
    """Decode rate per view: decoded / lights actually in view; misplaced = > 4 px from the truth."""
    shown = decoded = misplaced = 0
    for v in doc["views"]:
        uv = np.array(v["uv_true"])
        s = set(v["shown"])
        shown += len(s)
        for i, (x, y) in v["det"].items():
            i = int(i)
            if i in s and np.hypot(x - uv[i, 0], y - uv[i, 1]) <= 4:
                decoded += 1
            else:
                misplaced += 1
    return {"shown": shown, "decoded": decoded, "misplaced": misplaced}


def cmd_capture(out: str) -> None:
    configs = [(s, n, "main") for n in NOISE for s in SEEDS] + [(s, "mid", "tele") for s in SEEDS]
    docs = []
    t0 = time.perf_counter()
    for seed, noise, kind in configs:
        doc = scene.capture(seed, noise, TELE if kind == "tele" else Camera())
        doc["kind"] = kind
        doc["decode"] = stats(doc)
        doc["hash"] = scene.digest(doc)
        for v in doc["views"]:
            del v["uv_true"]
        docs.append(doc)
        d = doc["decode"]
        print(f"{kind:4s} {noise:4s} seed {seed}: decoded {d['decoded']}/{d['shown']} light-views "
              f"({100 * (1 - d['decoded'] / d['shown']):.1f} % lost), misplaced {d['misplaced']}", flush=True)
    for noise in NOISE:
        lost = [100 * (1 - d["decode"]["decoded"] / d["decode"]["shown"]) for d in docs if d["noise"] == noise and d["kind"] == "main"]
        print(f"lost light-views, {noise}: median {np.median(lost):.2f} % (min {min(lost):.2f}, max {max(lost):.2f}, {len(lost)} seeds)")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps({"configs": docs}))
    print(f"wrote {out}: {len(docs)} captures x 8 views in {time.perf_counter() - t0:.0f} s")


def load(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        p = Path("/work/out/before") / path
    docs = json.loads(p.read_text())["configs"]
    if len(docs) != 4 * len(SEEDS) or any(len(d["views"]) != 8 or len(d["truth"]) != N_LEDS for d in docs):
        die(f"{path}: expected {4 * len(SEEDS)} captures of 8 views x {N_LEDS} lights")
    return docs


def runs_for(docs: list[dict]):
    """(label, doc, view set): every view count at mid noise, 8 views at low/high, the telephoto control."""
    for d in docs:
        if d["kind"] == "tele":
            yield "tele-8", d, "8"
        elif d["noise"] == "mid":
            for vs in VIEW_SETS:
                yield f"mid-{vs}", d, vs
        else:
            yield f"{d['noise']}-8", d, "8"


def summarise(rows: list[dict]) -> dict:
    out = {}
    for label in dict.fromkeys(r["label"] for r in rows):
        rs = [r for r in rows if r["label"] == label]
        def agg(key, part="all"):
            xs = [r["score"][part][key] for r in rs if r["score"][part][key] is not None]
            return {"median": float(np.median(xs)), "min": float(min(xs)), "max": float(max(xs))} if xs else None
        out[label] = {"runs": len(rs), "median": agg("median"), "p95": agg("p95"), "max": agg("max"),
                      "ge2_median": agg("median", "views_ge2"), "ge2_p95": agg("p95", "views_ge2"),
                      "v1_median": agg("median", "views_1"), "raw_median": agg("median", "raw_all"),
                      "single_view_lights": float(np.median([r["score"]["nviews_hist"][1] for r in rs])),
                      "unseen_lights": float(np.median([r["score"]["nviews_hist"][0] for r in rs])),
                      "solve_s": {"median": float(np.median([r["solve_s"] for r in rs])),
                                  "min": float(min(r["solve_s"] for r in rs)), "max": float(max(r["solve_s"] for r in rs))}}
    return out


def table(name: str, summ: dict) -> None:
    print(f"{name}: error in % of tree height, median over {SEEDS[-1] + 1} seeds (min-max)")
    for label, s in summ.items():
        print(f"  {label:7s} median {s['median']['median']:.2f} ({s['median']['min']:.2f}-{s['median']['max']:.2f})"
              f"  p95 {s['p95']['median']:.2f} ({s['p95']['min']:.2f}-{s['p95']['max']:.2f})"
              f"  solve {s['solve_s']['median']:.2f} s")


def keep_lights(r: dict, d: dict) -> None:
    if r["label"] == "mid-8" and d["seed"] == 0:
        r["lights"] = {"err": r["score"]["err"], "truth": d["truth"]}


def cmd_club(det: str, out: str) -> None:
    docs = load(det)
    rows = []
    for label, d, vs in runs_for(docs):
        (est, nv, info), dt = solve.timed(solve.club, d, VIEW_SETS[vs])
        sc = solve.score(est, np.array(d["truth"]), nv)
        r = {"label": label, "seed": d["seed"], "hash": d["hash"], "solve_s": dt, "info": info, "score": sc}
        keep_lights(r, d)
        del sc["err"]
        rows.append(r)
        print(f"club    {label:7s} seed {d['seed']}: median {sc['all']['median']:.2f} %  p95 {sc['all']['p95']:.2f} %  "
              f"({dt:.1f} s, scipy said failed for {info['solver_failed']})", flush=True)
    for d in docs:  # control: the same angle errors (the club's model has no focal length)
        if d["kind"] == "main" and d["noise"] == "mid":
            (est, nv, info), dt = solve.timed(solve.club, d, VIEW_SETS["8"], WRONG_ANGLES)
            sc = solve.score(est, np.array(d["truth"]), nv)
            del sc["err"]
            rows.append({"label": "wrongcam-8", "seed": d["seed"], "hash": d["hash"], "solve_s": dt, "info": info, "score": sc})
    summ = summarise(rows)
    table("club (Smreka, orthographic)", summ)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps({"method": "club", "summary": summ, "rows": rows}))
    print(f"wrote {out}")


VARIANTS = {  # cumulative steps from the club's rules to ours
    "pinhole": dict(min_views=1, reject_cm=None, fill="club"),
    "pinhole+2views": dict(min_views=2, reject_cm=None, fill="club"),
    "pinhole+2views+reject": dict(min_views=2, reject_cm=3.0, fill="club"),
    "after": dict(min_views=2, reject_cm=3.0, fill="linear"),
}


def cmd_pinhole(det: str, out: str) -> None:
    docs = load(det)
    result = {}
    for name, kw in VARIANTS.items():
        rows = []
        for label, d, vs in runs_for(docs):
            cam = TELE if d["kind"] == "tele" else Camera()
            (est, nv, info), dt = solve.timed(solve.pinhole, d, VIEW_SETS[vs], cam, **kw)
            sc = solve.score(est, np.array(d["truth"]), nv)
            r = {"label": label, "seed": d["seed"], "hash": d["hash"], "solve_s": dt, "info": info, "score": sc}
            if name == "after":
                keep_lights(r, d)
            del sc["err"]
            rows.append(r)
        if name == "after":  # control: the tape measure was off
            for d in docs:
                if d["kind"] == "main" and d["noise"] == "mid":
                    (est, nv, info), dt = solve.timed(solve.pinhole, d, VIEW_SETS["8"], WRONG, angles=WRONG_ANGLES, **kw)
                    sc = solve.score(est, np.array(d["truth"]), nv)
                    del sc["err"]
                    rows.append({"label": "wrongcam-8", "seed": d["seed"], "hash": d["hash"], "solve_s": dt, "info": info, "score": sc})
        result[name] = {"summary": summarise(rows), "rows": rows}
        table(name, result[name]["summary"])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps({"method": "pinhole", "variants": result}))
    print(f"wrote {out}")


def cmd_recheck(det: str) -> None:
    """Determinism control: re-render three captures here; their detections must hash the same."""
    docs = load(det)
    for d in [docs[0], docs[len(SEEDS) + 3], docs[-1]]:
        cam = TELE if d["kind"] == "tele" else Camera()
        h = scene.digest(scene.capture(d["seed"], d["noise"], cam))
        ok = h == d["hash"]
        print(f"{d['kind']} {d['noise']} seed {d['seed']}: {h} {'== ' if ok else '!= '}{d['hash']}")
        if not ok:
            die("re-rendered detections differ from the Before side's")
    print("same detections on both sides")


def cmd_compare(club_path: str, pin_path: str, out: str) -> None:
    c = json.loads(Path(club_path).read_text())
    p = json.loads(Path(pin_path).read_text())
    hc = {(r["label"], r["seed"]): r["hash"] for r in c["rows"]}
    hp = {(r["label"], r["seed"]): r["hash"] for r in p["variants"]["after"]["rows"]}
    if hc != hp:
        die("Before and After did not solve the same detections")
    cs, ps = c["summary"], p["variants"]["after"]["summary"]
    print(f"same detections for all {len(hc)} solves")
    print(f"{'condition':10s} {'Before median':>15s} {'After median':>14s} {'Before p95':>12s} {'After p95':>11s}  (% of 200 cm)")
    rows = {}
    for label in cs:
        if label == "wrongcam-8":
            continue
        b, a = cs[label], ps[label]
        rows[label] = {"before": b, "after": a}
        print(f"{label:10s} {b['median']['median']:15.2f} {a['median']['median']:14.2f} {b['p95']['median']:12.2f} {a['p95']['median']:11.2f}")
    print("decomposition, mid noise, 8 views (median error / p95, % of height):")
    print(f"  club as published        {cs['mid-8']['median']['median']:.2f} / {cs['mid-8']['p95']['median']:.2f}")
    for name in p["variants"]:
        s = p["variants"][name]["summary"]["mid-8"]
        print(f"  {name:24s} {s['median']['median']:.2f} / {s['p95']['median']:.2f}")
    w = ps["wrongcam-8"]
    print(f"control, turntable angles off by up to 2.5 deg (and f +5 % for After): club {cs['wrongcam-8']['median']['median']:.2f} / "
          f"{cs['wrongcam-8']['p95']['median']:.2f}, after {w['median']['median']:.2f} / {w['p95']['median']:.2f}")
    t = cs["tele-8"]
    print(f"control, telephoto (10x farther): club {t['median']['median']:.2f} / {t['p95']['median']:.2f}, "
          f"after {ps['tele-8']['median']['median']:.2f} / {ps['tele-8']['p95']['median']:.2f}")
    Path(out).write_text(json.dumps({"rows": rows, "decomp": {n: p["variants"][n]["summary"]["mid-8"] for n in p["variants"]},
                                     "wrongcam": {"club": cs["wrongcam-8"], "after": w},
                                     "solve_s": {"club": cs["mid-8"]["solve_s"], "after": ps["mid-8"]["solve_s"]}}, indent=1))
    print(f"solve time for 1000 lights, 8 views, mid noise (median of 10): club {cs['mid-8']['solve_s']['median']:.2f} s, "
          f"after {ps['mid-8']['solve_s']['median']:.3f} s")
    print(f"wrote {out}")


def png(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def cmd_pictures(outdir: str) -> None:
    """Seed 0, mid noise, view 0: four blink frames side by side, then the decoded lights."""
    doc, (frames, truth) = scene.capture(0, "mid", Camera(), keep_frames=True)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    gray = lambda f: np.repeat(f[:, :, None], 3, 2)
    tiles = [gray(frames[k]) for k in (0, 1, BITS, BITS + 1)]
    sep = np.full((scene.H, 8, 3), 255, np.uint8)
    png(out / "frames.png", np.concatenate([tiles[0], sep, tiles[1], sep, tiles[2], sep, tiles[3]], 1))
    allon = frames.max(0)
    img = gray(allon // 2)
    det = scene.decode(frames)
    shown = np.flatnonzero(truth["shown"])
    miss = [i for i in shown if i not in det]
    for i, col in [(i, (60, 200, 90)) for i in det] + [(i, (240, 80, 60)) for i in miss]:
        x, y = (det[i] if i in det else truth["uv"][i].astype(int))
        for dx in range(-4, 5):
            for dy in (-4, 4):
                for xx, yy in ((x + dx, y + dy), (x + dy, y + dx)):
                    if 0 <= xx < scene.W and 0 <= yy < scene.H:
                        img[yy, xx] = col
    png(out / "decoded.png", img)
    print(f"view 0: {len(shown)} lights in view, {len(det)} decoded (green), {len(miss)} lost (red)")
    print(f"wrote {out}/frames.png and {out}/decoded.png")


def main() -> None:
    cmd, *args = sys.argv[1:]
    {"versions": cmd_versions, "sanity": cmd_sanity, "capture": cmd_capture, "club": cmd_club,
     "pinhole": cmd_pinhole, "recheck": cmd_recheck, "compare": cmd_compare, "pictures": cmd_pictures}[cmd](*args)


if __name__ == "__main__":
    main()
