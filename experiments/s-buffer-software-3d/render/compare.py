"""Put the Before and After results side by side and write compare.json.

    python3 compare.py /work/out/render/results/before results/after
Exits 1 if the timed renderers did not draw the same frames.
"""
import json
import sys
from pathlib import Path

bdir, adir = Path(sys.argv[1]), Path(sys.argv[2])
before = json.loads((bdir / "timing.json").read_text())
after = json.loads((adir / "timing.json").read_text())
sbuf = json.loads((adir / "timing-sbuf.json").read_text())
control = json.loads((adir / "timing-before-again.json").read_text())
sweep = json.loads((adir / "sweep.json").read_text())
prof = json.loads((adir / "profile.json").read_text())

out = {"sizes": {}, "ablation": {}, "control": {}, "profile": {}}
bad = []
print(f"{'rooms':>5} {'faces':>5} | {'before ms':>9} {'after ms':>9} {'x faster':>8} | {'overdraw b':>10} {'a':>5} | same frames")
for n, b in before["sizes"].items():
    a = after["sizes"][n]
    s = sweep["sizes"][n]
    same = a["frames_sha256"] == b["frames_sha256"]
    bad += [] if same else [n]
    row = {"rooms": b["rooms"], "faces": b["faces"],
           "before_ms": {k: b[k] for k in ("median_ms", "min_ms", "max_ms")},
           "after_ms": {k: a[k] for k in ("median_ms", "min_ms", "max_ms")},
           "speedup_median": b["median_ms"] / a["median_ms"],
           "overdraw_before": s["overdraw"]["before"], "overdraw_after": s["overdraw"]["after"],
           "diff_percent_after": s["diff_percent"]["after"], "same_frames_hash": same}
    out["sizes"][n] = row
    print(f"{b['rooms']:5d} {b['faces']:5d} | {b['median_ms']:9.2f} {a['median_ms']:9.2f} {row['speedup_median']:8.2f} | "
          f"{s['overdraw']['before']['median']:10.2f} {s['overdraw']['after']['median']:5.2f} | {'yes' if same else 'NO'}")
big = max(before["sizes"], key=int)
for name, d in (("sbuf", sbuf), ("before-again", control)):
    v = d["sizes"][big]
    tgt = out["ablation"] if name == "sbuf" else out["control"]
    tgt[name] = {"rooms": v["rooms"], **{k: v[k] for k in ("median_ms", "min_ms", "max_ms")}}
    print(f"{name:12s} rooms {v['rooms']}: median {v['median_ms']:.2f} ms (min {v['min_ms']:.2f}, max {v['max_ms']:.2f})")
cb, bb = control["sizes"][big]["median_ms"], before["sizes"][big]["median_ms"]
out["control"]["drift_percent"] = 100 * (cb - bb) / bb
print(f"control: Before timed again on the After side differs by {out['control']['drift_percent']:+.1f}% from the Before side")
for m, p in prof["methods"].items():
    out["profile"][m] = p["share_median"]
    print(f"profile {m:6s}: " + ", ".join(f"{k} {v:.1f}%" for k, v in p["share_median"].items()))
Path(adir / "compare.json").write_text(json.dumps(out, indent=1) + "\n")
if bad:
    print(f"MISMATCH: timed frames differ for sizes {bad}")
    sys.exit(1)
print(f"wrote {adir / 'compare.json'}")
