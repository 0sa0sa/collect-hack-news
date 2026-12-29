"""One table for the post: Before (espeak-ng, Piper) from /work/out, After (Kanti) from this side.

    python3 -I summary.py BEFORE_DIR AFTER_DIR OUT.json"""
import json
import os
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import write_json  # noqa: E402


def load(d: Path, name: str) -> dict:
    return json.loads((d / name).read_text())


def main(before: str, after: str, out: str) -> None:
    b, a = Path(before), Path(after)
    rows = {}
    for e, d in (("espeak", b), ("piper", b), ("kanti", a)):
        bench = load(d, f"bench-{e}.json")
        cli = load(d, "cli.json")["engines"][e]
        asr = load(d, "asr.json")
        size = load(d, "sizes.json")[e]
        rtf = bench["rtf_per_round"]
        rows[e] = {
            "label": bench["label"], "rate_hz": bench["rate"], "audio_s": bench["audio_s"],
            "rtf_median": st.median(rtf), "rtf_min": min(rtf), "rtf_max": max(rtf), "rounds": bench["rounds"],
            "identical_lines": bench["identical_lines"],
            "harness_maxrss_kb_median": st.median(r["maxrss_kb"] for r in bench["runs"]),
            "cli_peak_kb_median": st.median(cli["peak_kb_per_rep"]), "cli_peak_kb_reps": cli["peak_kb_per_rep"],
            "cli_wall_median_s": cli["wall_median_s"],
            "wer": {m: asr[m][e]["wer"] for m in asr}, "perfect_lines": {m: asr[m][e]["perfect_lines"] for m in asr},
            "wer_shifted_control": {m: asr[m][e]["wer_shifted_control"] for m in asr},
            "disk_bytes": size["total_bytes"],
        }
    ck, cp = (load(a, f"control/bench-{e}.json")["rtf_per_round"] for e in ("kanti", "piper"))
    drift = {"kanti_rtf_control": ck, "piper_rtf_control": cp, "piper_over_kanti_control": [p / k for k, p in zip(ck, cp)],
             "piper_over_kanti_main": rows["piper"]["rtf_median"] / rows["kanti"]["rtf_median"]}
    floors = {k: st.median(load(d, "cli.json")["engines"][k]["peak_kb_per_rep"]) for d in (b,) for k in ("python", "true")}
    write_json(out, {"engines": rows, "drift_control": drift, "rss_floors_kb": floors})
    m0 = next(iter(rows["kanti"]["wer"]))
    print(f"{'':18s} {'RTF (1 core)':>22s} {'same WAV':>9s} {'peak RSS':>9s} {'WER ' + m0:>13s} {'on disk':>10s}")
    for e, r in rows.items():
        print(f"{r['label']:18s} {r['rtf_median']:.4f} ({r['rtf_min']:.4f}-{r['rtf_max']:.4f}) "
              f"{r['identical_lines']:>5d}/100 {r['cli_peak_kb_median'] / 1024:7.1f}MB {r['wer'][m0]['all100']:12.1%} "
              f"{r['disk_bytes'] / 1e6:8.2f}MB")
    print(f"Piper / Kanti time ratio: main runs {drift['piper_over_kanti_main']:.2f}, "
          f"interleaved control {', '.join(f'{x:.2f}' for x in drift['piper_over_kanti_control'])}")


if __name__ == "__main__":
    main(*sys.argv[1:])
