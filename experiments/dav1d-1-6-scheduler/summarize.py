"""Headline table: 1.6.0 vs 1.5.5 from the interleaved runs, plus the A/A control.

    python3 summarize.py PAIR_DIR SOLO_DIR OUT.json

speedup = median fps(1.6.0) / median fps(1.5.5) - 1, same clip, same thread count,
runs interleaved. Control (A/A): in the before side 1.5.5 was interleaved with a byte-identical
copy of itself, the same way; that gap is what the method shows when nothing changed.
"""
import json
import sys
from pathlib import Path

pair_dir, solo_dir, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
rows = []
print(f"{'clip':<6} {'thr':>3} {'1.5.5 fps':>10} {'1.6.0 fps':>10} {'speed':>7} {'ctx-sw 1.5.5→1.6.0':>20} "
      f"{'RSS MB':>11} {'A/A':>6}")
for bd in ("8bit", "10bit"):
    pair = json.loads((pair_dir / f"bench-pair-{bd}.json").read_text())["builds"]
    aa = json.loads((solo_dir / f"bench-aa-1.5.5-{bd}.json").read_text())["builds"]
    for t in ("1", "2", "4", "8"):
        old, new = pair["1.5.5"][t], pair["1.6.0"][t]
        a1, a2 = aa["1.5.5"][t], aa["copy"][t]
        r = {"clip": bd, "threads": int(t),
             "fps_155": old["fps"], "fps_160": new["fps"],
             "speedup_pct": round((new["fps"]["median"] / old["fps"]["median"] - 1) * 100, 1),
             "csw_155": old["csw"]["median"], "csw_160": new["csw"]["median"],
             "csw_ratio": round(old["csw"]["median"] / max(new["csw"]["median"], 1), 2),
             "rss_155": old["maxrss_mb"]["median"], "rss_160": new["maxrss_mb"]["median"],
             "rss_change_pct": round((new["maxrss_mb"]["median"] / old["maxrss_mb"]["median"] - 1) * 100, 1),
             "control_aa_pct": round((a2["fps"]["median"] / a1["fps"]["median"] - 1) * 100, 1)}
        rows.append(r)
        print(f"{bd:<6} {t:>3} {old['fps']['median']:>10.1f} {new['fps']['median']:>10.1f} {r['speedup_pct']:>+6.1f}% "
              f"{old['csw']['median']:>9.0f} → {new['csw']['median']:<8.0f} "
              f"{old['maxrss_mb']['median']:>4.0f}→{new['maxrss_mb']['median']:<4.0f} "
              f"{r['control_aa_pct']:>+5.1f}%")
json.dump({"rows": rows}, open(out, "w"), indent=2)
print("SUMMARY written: summary.json (speed = 1.6.0 vs 1.5.5 median fps; A/A = copy of 1.5.5 vs 1.5.5)")
