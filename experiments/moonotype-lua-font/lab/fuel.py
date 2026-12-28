"""After: how much fuel (line length) each program needs, which HarfBuzz limit that is, and how long shaping takes.

    python3 lab/fuel.py /work/out/results/before/lua.json --reps 10 --out results/after/fuel.json

For each program (the 7, then the loop sweeps): the shortest line (program + trailing spaces) that prints Lua's
answer, found by bisection on four shapers built on the same HarfBuzz 15.0.0:
    wheel  uharfbuzz 0.57.0            stock  lab/hbshape.c, HarfBuzz's own limits
    ops    256x operation budget       len    256x room for glyphs
Then, at the wheel's shortest line: hb_shape() time, --reps after one warm-up, median and range; glyphs returned;
the same text shaped with Liberation Mono (an ordinary font, the control); and a fresh process's first shape.
Exits 1 if the wheel and the stock build disagree (they are the same HarfBuzz).
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import uharfbuzz as hb

from mt import Moonotype, min_length
from programs import PROGRAMS, sweep_programs

TOP = 40000  # longest line tried
CONTROL = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"
SHAPERS = {"wheel": None, "stock": "bin/hbshape-stock", "ops": "bin/hbshape-ops", "len": "bin/hbshape-len"}


def stats(ms):
    return {"median": round(statistics.median(ms), 4), "min": round(min(ms), 4), "max": round(max(ms), 4), "n": len(ms)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lua_json")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lua = json.loads(Path(a.lua_json).read_text())
    m = Moonotype()
    control = hb.Font(hb.Face(hb.Blob.from_file_path(CONTROL)))
    m.run("print(1)")
    work = [(pid, "readme", None, prog, lua["programs"][pid]["output"].replace("\t", " ")) for pid, _, prog, _, _ in PROGRAMS]
    work += [(sid, tier, n, prog, lua["sweeps"][sid]["output"]) for sid, tier, n, prog, _ in sweep_programs()]
    rows, disagree = [], 0
    print(f"{'program':14} {'chars':>5} | shortest line: {'wheel':>6} {'stock':>6} {'ops':>6} {'len':>6} | "
          f"{'ms median (min-max)':>24} {'glyphs':>6} {'mono ms':>8} fresh")
    for pid, group, n, prog, want in work:
        need = {k: min_length(m, prog, want, TOP, sh) for k, sh in SHAPERS.items()}
        disagree += need["wheel"] != need["stock"]
        L = need["wheel"] or TOP
        r = m.run(prog, L, reps=a.reps + 1)
        t = stats(r.ms[1:])
        cbuf_ms = []
        for _ in range(a.reps + 1):
            b = hb.Buffer(); b.add_str(prog.ljust(L)); b.guess_segment_properties()
            t0 = time.perf_counter(); hb.shape(control, b); cbuf_ms.append((time.perf_counter() - t0) * 1000)
        fresh = m.run(prog, L, shaper=SHAPERS["stock"])  # a new process: its first and only shape
        fresh_ok = fresh.output == want and fresh.error is None
        rows.append({"id": pid, "group": group, "n": n, "chars": len(prog), "need": need,
                     "extra_spaces": None if need["wheel"] is None else need["wheel"] - len(prog),
                     "line": L, "ms": t, "glyphs": r.glyphs, "control_ms": stats(cbuf_ms[1:]),
                     "fresh_process_ok": fresh_ok, "output_ok": r.output == want and r.error is None})
        f = lambda v: "-" if v is None else str(v)  # noqa: E731
        print(f"{pid:14} {len(prog):5d} | {'':15}{f(need['wheel']):>6} {f(need['stock']):>6} {f(need['ops']):>6} {f(need['len']):>6} | "
              f"{t['median']:9.3f} ({t['min']:.3f}-{t['max']:.3f}) {r.glyphs:6d} {rows[-1]['control_ms']['median']:8.4f} "
              f"{'ok' if fresh_ok else 'WRONG'}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"harfbuzz": m.version, "top": TOP, "reps": a.reps, "rows": rows}, ensure_ascii=False, indent=1))
    ops_bare = sum(1 for r in rows if r["need"]["ops"] == r["chars"])
    print(f"wheel and stock agree on {len(rows) - disagree}/{len(rows)}; with 256x operations {ops_bare}/{len(rows)} "
          f"need no spaces; 256x glyph room changes {sum(r['need']['len'] != r['need']['stock'] for r in rows)} -> {a.out}")
    return 1 if disagree else 0


if __name__ == "__main__":
    raise SystemExit(main())
