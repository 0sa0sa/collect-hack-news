"""Side-by-side medians (min-max) of the egui and BamboUI runs, plus the control.

    python3 bench/compare.py egui.json bamboui.json bamboui-icd0.json bamboui-rebuild.json compare.json
"""
import json
import sys

ROWS = [("rss_max_mib", "RSS max (MiB)"), ("pss_mib", "PSS (MiB)"), ("rss_anon_mib", "RssAnon (MiB)"),
        ("rss_lavapipe_llvm_mib", "  of RSS: lavapipe+LLVM"),
        ("rss_device_memfd_mib", "  of RSS: lavapipe memfd"), ("rss_app_mib", "  of RSS: app code"),
        ("cpu_pct", "CPU (% of 1 core)"), ("fps", "frames/s presented"), ("frame_ms_median", "frame p50 (ms)"),
        ("frame_ms_p99", "frame p99 (ms)"), ("first_render_ms", "first render (ms)"), ("visible_ms", "window visible (ms)"),
        ("threads", "threads")]
CLAIM_MIB = 40.0


def main() -> None:
    egui, bam, ctl, reb = (json.load(open(p)) for p in sys.argv[1:5])
    if len(egui["runs"]) != 10 or len(bam["runs"]) != 10:
        print("COMPARE FAIL: expected 10 counted runs per app")
        sys.exit(1)
    fmt = lambda s, k: f"{s[k]['median']:g} ({s[k]['min']:g}-{s[k]['max']:g})"
    print(f"{'metric':<26}{'egui (before)':>22}{'BamboUI (after)':>22}{'ratio':>7}")
    rows = []
    for k, label in ROWS:
        e, b = egui["summary"][k], bam["summary"][k]
        ratio = round(e["median"] / b["median"], 2) if b["median"] else None
        rows.append({"key": k, "label": label, "egui": e, "bamboui": b, "egui_over_bamboui": ratio})
        print(f"{label:<26}{fmt(egui['summary'], k):>22}{fmt(bam['summary'], k):>22}{ratio if ratio is not None else '-':>7}")
    c = ctl["summary"]["rss_max_mib"]["median"]
    m = bam["summary"]["rss_max_mib"]["median"]
    drift = round((c - m) / m * 100, 1)
    print(f"control BAMBOO_VULKAN_ICD=0: RSS max {c} MiB vs {m} MiB ({drift:+}%)")
    rs = reb["summary"]
    print(f"BamboUI BENCH_LEGACY_REBUILD=1 (tree rebuilt every tick): CPU {rs['cpu_pct']['median']}% "
          f"({rs['cpu_pct']['min']}-{rs['cpu_pct']['max']}), RSS max {rs['rss_max_mib']['median']} MiB, {rs['fps']['median']} fps")
    claim = bam["summary"]["rss_max_mib"]["max"] < CLAIM_MIB
    print(f"site claim 'animated memory under {CLAIM_MIB:g} MiB' on lavapipe: {'holds' if claim else 'does not hold'} "
          f"(max over 10 runs {bam['summary']['rss_max_mib']['max']} MiB; minus lavapipe+LLVM code and memfd "
          f"{round(m - bam['summary']['rss_lavapipe_llvm_mib']['median'] - bam['summary']['rss_device_memfd_mib']['median'], 1)} MiB)")
    json.dump({"rows": rows, "control_rss_max_mib": c, "control_drift_pct": drift, "claim_mib": CLAIM_MIB,
               "claim_holds_on_lavapipe": claim,
               "rebuild": {k: rs[k] for k in ("cpu_pct", "rss_max_mib", "fps", "frame_ms_median", "frame_ms_p99")}},
              open(sys.argv[5], "w"), indent=1)
    print("COMPARE OK")


main()
