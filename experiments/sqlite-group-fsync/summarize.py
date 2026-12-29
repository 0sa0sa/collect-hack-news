"""Headline numbers from both sides' results.

    python3 summarize.py AFTER_RESULTS BEFORE_RESULTS OUT.json
"""
import json
import sys
from pathlib import Path

after, before, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
load = lambda p: json.loads(p.read_text())
s = {"speed": {}, "control_batch_drift": {}, "crash": {}}
for d in (0, 2400):
    b, a = load(before / f"bench-before-d{d}.json"), load(after / f"bench-after-d{d}.json")
    for join in ("sequential", "none"):
        med = lambda src, m: src["conditions"][f"{join}/{m}"]["wall_ms"]["median"]
        fs = lambda src, m: src["conditions"][f"{join}/{m}"]["fsync_total"]["median"]
        row = {
            "wall_ms_median": {"commit": med(b, "commit"), "batch": med(a, "batch"), "group": med(a, "group"), "nowait": med(a, "nowait")},
            "fsyncs_median": {"commit": fs(b, "commit"), "batch": fs(a, "batch"), "group": fs(a, "group"), "nowait": fs(a, "nowait")},
            "batch_over_group": med(a, "batch") / med(a, "group"),
            "commit_over_group": med(b, "commit") / med(a, "group"),
            "commit_over_batch": med(b, "commit") / med(b, "batch"),
            "group_over_nowait": med(a, "group") / med(a, "nowait"),
        }
        s["speed"][f"d{d}/{join}"] = row
        s["control_batch_drift"][f"d{d}/{join}"] = {"before_ms": med(b, "batch"), "after_ms": med(a, "batch"),
                                                     "after_over_before": med(a, "batch") / med(b, "batch")}
for side, p in (("before", before / "crash-before.json"), ("after", after / "crash-after.json")):
    s["crash"].update(load(p)["totals"])
check = load(before / "check.json")
s["fdatasync_probe_ms_median"] = {d: check["probe"][d]["fdatasync_ms_median"] for d in check["probe"]}
s["tmp_fs"] = check["tmp_fs"]

print(f"fdatasync of 4 KiB here: {s['fdatasync_probe_ms_median']['0']:.2f} ms, with the shim's 2.4 ms delay "
      f"{s['fdatasync_probe_ms_median']['2400']:.2f} ms (medians)")
print(f"{'condition':<24}{'commit':>9}{'batch':>9}{'group':>9}{'nowait':>9}  batch/group  commit/group")
for k, r in s["speed"].items():
    w = r["wall_ms_median"]
    print(f"{k + ' ms':<24}{w['commit']:>9.1f}{w['batch']:>9.1f}{w['group']:>9.1f}{w['nowait']:>9.1f}"
          f"  {r['batch_over_group']:>10.2f}x  {r['commit_over_group']:>11.1f}x")
    f = r["fsyncs_median"]
    print(f"{k + ' fsyncs':<24}{f['commit']:>9.0f}{f['batch']:>9.0f}{f['group']:>9.0f}{f['nowait']:>9.0f}")
for k, r in s["control_batch_drift"].items():
    print(f"control: batch {k} before {r['before_ms']:.1f} ms, after {r['after_ms']:.1f} ms ({r['after_over_before']:.2f}x)")
for m, t in s["crash"].items():
    print(f"crash {m}: acks {t['acks']}, lost (process crash) {t['lost_process_crash']}, lost (power-loss model) {t['lost_power_loss_model']}")
out.write_text(json.dumps(s, indent=1) + "\n")
print("SUMMARY written")
