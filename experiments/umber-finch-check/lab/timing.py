"""Wall time of one detector run (process start to exit), 1 warm-up + 10 runs each.

Folders: the small "ran" case, the 28-day log (~650 lines), and a 20 MB log made of
filler lines with the event near the start. Control: `python3 -I -c pass`, the
interpreter alone, which no detector change could make faster.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common import ENV, detect, fail, stats, write
from fixtures import CASES, build, line
from trim import history

REPS = 10


def big_log(mb: int) -> str:
    head = "".join(history(1)[0])
    filler = line("2026-12-27", "12:00:00", "main", "window event 123 " + "x" * 20)
    return head + filler * (mb * 1_000_000 // len(filler))


def main(out: str) -> None:
    folders = [("small: records 1+2+3", CASES[16][2]),
               ("28-day log", {"logs": {"main.log": "".join(history(1)[0])}}),
               ("20 MB log", {"logs": {"main.log": big_log(20)}})]
    res = []
    for label, case in folders:
        with tempfile.TemporaryDirectory() as tmp:
            args = build(Path(tmp), case)
            size = sum(p.stat().st_size for p in Path(tmp).rglob("*") if p.is_file())
            first = detect(args)  # warm-up, also the sanity check of the workload
            if first["exit"] != 0 or not any(w in first["result"] for w in ("IT RAN", "ACTIVATED")):
                fail(f"{label}: expected a trace, got exit {first['exit']} {first['result'][:60]}")
            ms = [detect(args)["ms"] for _ in range(REPS)]
        res.append({"label": label, "bytes": size, "verdict": first["result"][:40], "ms": stats(ms), "reps": ms})
    base = []
    for i in range(REPS + 1):
        t0 = time.perf_counter()
        subprocess.run([sys.executable, "-I", "-c", "pass"], env=ENV, check=True)
        base.append((time.perf_counter() - t0) * 1000)
    res.append({"label": "control: python3 -I -c pass", "bytes": 0, "verdict": "-", "ms": stats(base[1:]),
                "reps": [round(x, 2) for x in base[1:]]})
    print(f"{'folder':30}{'size':>12}  median ms (min-max), n={REPS}")
    for r in res:
        m = r["ms"]
        print(f"{r['label']:30}{r['bytes']:>12,}  {m['median']:8.1f} ({m['min']:.1f}-{m['max']:.1f})")
    write(out, {"reps": REPS, "runs": res})


if __name__ == "__main__":
    main(sys.argv[1])
