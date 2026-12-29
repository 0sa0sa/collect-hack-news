"""Join the before (VM) and after (compiled) results into results/after/summary.json and print the table.

usage: python3 compare.py <before-results-dir> <after-results-dir>
Fails if any implementation is missing a program or printed a different result line.
"""
import json
import sys
from pathlib import Path

ORDER = ["vm", "dither-js", "dither-c", "js", "c", "c-default"]
LABEL = {"vm": "Dither VM", "dither-js": "Dither->JS", "dither-c": "Dither->C", "js": "hand JS", "c": "hand C",
         "c-default": "C (contract)"}
PROGS = ["empty", "mandel", "particles", "life"]


def main() -> None:
    before, after = Path(sys.argv[1]), Path(sys.argv[2])
    impls = {}
    for f in (before / "bench-vm.json", after / "bench-compiled.json"):
        impls.update(json.loads(f.read_text())["impls"])
    compile_ = {}
    for f in sorted([*before.glob("compile-*.json"), *after.glob("compile-*.json")]):
        d = json.loads(f.read_text())
        compile_[d["backend"]] = d["programs"]
    outputs = {p: {impls[n]["programs"][p]["output"] for n in impls} for p in PROGS}
    agree = all(len(v) == 1 for v in outputs.values())
    names = [n for n in ORDER if n in impls]
    summary = {"programs": {}, "compile": compile_, "outputs": {p: sorted(v) for p, v in outputs.items()}, "all_agree": agree}
    print("median wall time per run, ms (1 warm-up + 10 runs each)")
    print(f"{'':10s}" + "".join(f"{LABEL[n]:>13s}" for n in names))
    for p in PROGS:
        row = {n: impls[n]["programs"][p] for n in names}
        c = row["c"]["median_s"]
        summary["programs"][p] = {n: {**{k: v for k, v in r.items() if k != "runs_s"}, "runs_s": r["runs_s"],
                                      "x_vs_hand_c": round(r["median_s"] / c, 2)} for n, r in row.items()}
        print(f"{p:10s}" + "".join(f"{row[n]['median_s']*1000:13.1f}" for n in names))
    print("\nVM / Dither->C and VM / Dither->JS (ratio of medians)")
    for p in PROGS[1:]:
        r = summary["programs"][p]
        vm_c = r["vm"]["median_s"] / r["dither-c"]["median_s"]
        vm_j = r["vm"]["median_s"] / r["dither-js"]["median_s"]
        dc_c = r["dither-c"]["median_s"] / r["c"]["median_s"]
        dj_j = r["dither-js"]["median_s"] / r["js"]["median_s"]
        summary["programs"][p]["ratios"] = {"vm_over_dither_c": round(vm_c, 1), "vm_over_dither_js": round(vm_j, 2),
                                            "dither_c_over_c": round(dc_c, 2), "dither_js_over_js": round(dj_j, 1)}
        print(f"{p:10s} VM/D->C {vm_c:7.1f}x   VM/D->JS {vm_j:5.2f}x   D->C/C {dc_c:5.2f}x   D->JS/JS {dj_j:5.1f}x")
    (after / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    if not agree:
        for p, v in outputs.items():
            if len(v) > 1:
                print(f"DISAGREE {p}: {sorted(v)}")
        sys.exit(1)
    print(f"\nchecksums: all {len(names)} implementations agree on all {len(PROGS)} programs")


main()
