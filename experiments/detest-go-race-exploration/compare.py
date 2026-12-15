"""Put the before and after numbers side by side: results/after/summary.json.

    python3 ../compare.py <before.json> <after.json>
"""
import json
import sys
from pathlib import Path


def pct(a: int, b: int) -> float:
    return 100.0 * a / b


def main() -> None:
    before = json.loads(Path(sys.argv[1]).read_text())
    after = json.loads(Path(sys.argv[2]).read_text())
    s = {"before": {}, "after": {}}
    for key in ("racy-1000", "racy-100000", "locked-1000", "locked-100000"):
        b = before[key]
        s["before"][key] = {
            "trials_total": b["trials_total"], "oversold_total": b["oversold_total"],
            "oversell_rate_pct": pct(b["oversold_total"], b["trials_total"]),
            "launches_failed": b["launches_failed"], "launches": len(b["launches"]),
            "oversold_per_launch": b["oversold_per_launch"], "ms_per_launch": b["ms_per_launch"],
            "data_race_reports": sum(bool(r.get("data_race")) for r in b["launches"]),
        }
        for k in ("first_trial", "first_ms"):
            if k in b:
                s["before"][key][k] = b[k]
    s["before"]["rerun-racy-1"] = before["rerun-racy-1"]
    for key, a in after.items():
        e = {"launches": len(a["launches"]), "found": a["found"], "ms": a["ms"]}
        for k in ("replays_seen", "run_of_violation", "runs_explored", "complete", "replay"):
            if k in a:
                e[k] = a[k]
        s["after"][key] = e
    Path("results/after/summary.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n")

    print("summary (Before = go test -race stress, After = detest v0.14.0)")
    print(f"{'condition':<28}{'detected':>22}{'time per launch (median, min-max)':>40}")
    for key in ("racy-1000", "racy-100000", "locked-1000", "locked-100000"):
        b = s["before"][key]
        m = b["ms_per_launch"]
        print(f"{'before ' + key:<28}{b['oversold_total']:>9} / {b['trials_total']:<10}"
              f"{m['median']:>18.1f} ms ({m['min']:.1f}-{m['max']:.1f})")
    r = s["before"]["rerun-racy-1"]
    print(f"{'before rerun x100':<28}{r['failed']:>9} / {r['launches']:<10}")
    for key, a in s["after"].items():
        m = a["ms"]
        extra = (f"  replay {a['replay']['reproduced']}/{a['replay']['launches']}" if "replay" in a else
                 f"  {a['runs_explored']['median']:g} runs, complete={a['complete']}" if "runs_explored" in a else "")
        print(f"{'after ' + key:<28}{a['found']:>9} / {a['launches']:<10}"
              f"{m['median']:>18.1f} ms ({m['min']:.1f}-{m['max']:.1f}){extra}")
    print("control: the fixed versions must show 0 detected; wrote results/after/summary.json")


main()
