"""Delete the oldest log lines step by step and watch the verdict.

A synthetic 28-day log (2026-12-01..28): each day the app starts with its version,
two other helpers log "worker forked", plus filler lines. The module's own
"[umber-finch] worker forked" line is written once, on one of three days (one per
affected version); the seed only varies the filler.
Versions follow the README: 19.39161.x and 20.3155.1 affected, 20.3155.2 removed it.
Two scenarios: the records were deleted (logs only), and the records are kept.
"""
import random
import sys
import tempfile
from pathlib import Path

from common import detect, fail, write
from fixtures import R1, R2, build, line

LEVELS = list(range(0, 101, 5))
EVENTS = {1: 5, 2: 13, 3: 21}  # seed -> event day: 19.39161.4, 19.39161.7, 20.3155.1
SEEDS = tuple(EVENTS)


def version(day: int) -> str:
    return "19.39161.4" if day <= 9 else "19.39161.7" if day <= 14 else "20.3155.1" if day <= 26 else "20.3155.2"


def history(seed: int) -> tuple[list[str], int]:
    rng = random.Random(seed)
    event = EVENTS[seed]
    lines = []
    for day in range(1, 29):
        d = f"2026-12-{day:02d}"
        lines.append(line(d, "09:00:00", "main", f"Starting app {version(day)}"))
        lines.append(line(d, "09:00:02", "heavy-work", "worker forked"))
        lines.append(line(d, "09:00:03", "shell-env", "worker forked"))
        if day == event:
            lines.append(line(d, "09:01:10", "umber-finch", "worker forked"))
        for k in range(20):
            lines.append(line(d, f"{10 + k // 4:02d}:{k % 4 * 15:02d}:00", "main", f"window event {rng.randint(0, 999)}"))
    return lines, event


def verdict_label(r: dict) -> str:
    t = r["result"]
    return ("ran" if "IT RAN" in t else "activated" if "ACTIVATED" in t else "started" if "STARTED" in t
            else "no-trace-covered" if "probably did not run" in t else "no-trace-uncovered" if "NO TRACE" in t
            else "unclear")


def main(out: str) -> None:
    runs = []
    for seed in SEEDS:
        lines, event = history(seed)
        pos = next(i for i, x in enumerate(lines) if "[umber-finch]" in x)
        for scenario in ("logs-only", "records-kept"):
            for p in LEVELS:
                kept = lines[round(len(lines) * p / 100):]
                case = {"logs": {"main.log": "".join(kept)}}
                if scenario == "records-kept":
                    case["records"] = {"umber-finch.json": R1, "umber-finch-2.json": R2}

                with tempfile.TemporaryDirectory() as tmp:
                    r = detect(build(Path(tmp), case))
                first = int(kept[0][8:10]) if kept else None
                runs.append({"seed": seed, "event_day": event, "event_at_pct": round(100 * pos / len(lines), 1),
                             "scenario": scenario, "trim_pct": p, "lines_kept": len(kept), "first_day_kept": first,
                             "verdict": verdict_label(r), "exit": r["exit"], "result": r["result"]})
    for seed in SEEDS:
        rs = [x for x in runs if x["seed"] == seed and x["scenario"] == "logs-only"]
        print(f"seed {seed}: event on 12-{rs[0]['event_day']:02d} ({rs[0]['event_at_pct']}% into the log)")
        cells = {"activated": "A", "no-trace-covered": "c", "no-trace-uncovered": "-"}
        print(f"  {'trim %':13}" + " ".join(f"{p:>3}" for p in LEVELS[::2]))
        for sc in ("logs-only", "records-kept"):
            row = {x["trim_pct"]: x["verdict"] for x in runs if x["seed"] == seed and x["scenario"] == sc}
            print(f"  {sc:13}" + " ".join(f"{cells.get(row[p], '?'):>3}" for p in LEVELS[::2]))
    print("A = IT WAS ACTIVATED, c = NO TRACE ... probably did not run, - = NO TRACE, logs don't cover")
    lo = [x for x in runs if x["scenario"] == "logs-only"]
    reassure = [x for x in lo if x["verdict"] == "no-trace-covered"]
    print(f"logs-only: {len(reassure)}/{len(lo)} runs say 'probably did not run' although the line was there before trimming")
    inside = [x for x in reassure if x["first_day_kept"] <= x["event_day"]]
    print(f"  of those, event day inside the period the kept logs cover: {len(inside)}")
    write(out, {"levels": LEVELS, "seeds": list(SEEDS), "runs": runs})
    # Sanity: untrimmed logs must be detected, fully trimmed must not.
    for seed in SEEDS:
        v = {x["trim_pct"]: x["verdict"] for x in lo if x["seed"] == seed}
        if v[0] != "activated" or v[100] != "no-trace-uncovered":
            fail(f"seed {seed}: untrimmed {v[0]}, fully trimmed {v[100]}")
    if any(x["verdict"] != "activated" for x in runs if x["scenario"] == "records-kept"):
        fail("records-kept should stay ACTIVATED whatever the logs say")


if __name__ == "__main__":
    main(sys.argv[1])
