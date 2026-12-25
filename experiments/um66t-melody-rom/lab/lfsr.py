"""After 2: is the post's "start" column consistent with one 7-bit LFSR?

Scheme tested (the usual way such a divider works): load the note's 7-bit start value, shift once
per clock tick, and when the register reaches one fixed end state, reload. If that is how the
chip works, every row's start value must reach the same end state after exactly N shifts (and
not earlier). We try every 7-bit LFSR of four common shapes (Fibonacci / Galois, shifting right
/ left), all 127 tap masks, XOR and XNOR feedback, and both bit orders of the printed start
value: 4 * 127 * 2 * 2 = 2032 configurations.

Control: keep the same 11 start values but hand them to the wrong notes (10000 random
permutations, fixed seed). If a fit were easy to get by chance, shuffled tables would fit too.

    python3 -I lfsr.py results/after/lfsr.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/work/cache/py")
import numpy as np  # noqa: E402

from common import die, nxt, parse_post, rev7, write_json  # noqa: E402

MODELS = {"fib-right": "Fibonacci, shift right", "fib-left": "Fibonacci, shift left",
          "gal-right": "Galois, shift right", "gal-left": "Galois, shift left"}


scale = parse_post()["scale"]
ns = [s["n"] for s in scale]
starts = [int(s["start"], 2) for s in scale]
configs = [(m, t, x) for m in MODELS for t in range(1, 128) for x in (0, 1)]
table = np.array([[nxt(m, t, x, s) for s in range(128)] for m, t, x in configs], dtype=np.int16)

# powers[n][c, s] = state after n shifts from s under config c; also remember the first time each
# (config, start) path reaches each state, to reject "reached the end state earlier".
rows = np.arange(len(configs))[:, None]
state = np.tile(np.arange(128, dtype=np.int16), (len(configs), 1))
powers = {}
for step in range(1, max(ns) + 1):
    state = table[rows, state]
    if step in ns:
        powers[step] = state.copy()


def fits(order_starts: list, first_hit: bool) -> list:
    ends = np.stack([powers[n][:, s] for n, s in zip(ns, order_starts)], axis=1)  # (configs, 11)
    same = np.all(ends == ends[:, :1], axis=1)
    out = []
    for c in np.nonzero(same)[0]:
        m, t, x = configs[c]
        end = int(ends[c, 0])
        if first_hit:
            ok = True
            for n, s in zip(ns, order_starts):
                v = s
                for k in range(1, n):
                    v = nxt(m, t, x, v)
                    if v == end:
                        ok = False
                if not ok:
                    break
            if not ok:
                continue
        out.append({"model": m, "taps": t, "xnor": x, "end": end})
    return out


found = []
for order, st in (("msb-first", starts), ("lsb-first", [rev7(s) for s in starts])):
    for f in fits(st, first_hit=True):
        found.append({**f, "bit_order": order})

print(f"configurations tried: {len(configs)} x 2 bit orders = {2 * len(configs)}")
for f in found:
    m, t, x = f["model"], f["taps"], f["xnor"]
    period, v = 0, 1
    while True:
        v, period = nxt(m, t, x, v), period + 1
        if v == 1:
            break
    f["period"] = period
    print(f"FIT: {MODELS[m]}, taps {t:07b}, {'XNOR' if x else 'XOR'}, start read {f['bit_order']}, "
          f"end state {f['end']:07b}, period {period}")
if not found:
    print("no 7-bit LFSR of these shapes takes all 11 start values to one end state in exactly N shifts")

# Control: shuffled start columns, judged two ways: strict (the same test as above) and loose
# (same end state after N shifts, without the "not earlier" check), which can only find more.
rng = np.random.default_rng(20261225)
loose = strict = 0
trials = 10000
for _ in range(trials):
    p = rng.permutation(11)
    while (p == np.arange(11)).all():
        p = rng.permutation(11)
    st = [starts[i] for i in p]
    rs = [rev7(s) for s in st]
    if fits(st, False) or fits(rs, False):
        loose += 1
        if fits(st, True) or fits(rs, True):
            strict += 1
print(f"control: {strict} of {trials} shuffled start columns fit (strict), {loose} (loose)")

# Simulate the fitted register tick by tick and check the period really is N for every note.
check = []
if found:
    f = next(f for f in found if f["bit_order"] == "msb-first") if any(
        f["bit_order"] == "msb-first" for f in found) else found[0]
    for s in scale:
        v = int(s["start"], 2) if f["bit_order"] == "msb-first" else rev7(int(s["start"], 2))
        k = 0
        while True:
            v, k = nxt(f["model"], f["taps"], f["xnor"], v), k + 1
            if v == f["end"] or k > 200:
                break
        check.append({"note": s["note"], "n": s["n"], "shifts": k})
        if k != s["n"]:
            die(f"{s['note']}: simulated {k} shifts, table says N={s['n']}")
    print("simulated shifts to the end state = N for all 11 notes: "
          + " ".join(f"{c['note']}:{c['shifts']}" for c in check))
write_json(sys.argv[1], {"configs_tried": 2 * len(configs), "fits": found, "control_trials": trials,
                         "control_fits_strict": strict, "control_fits_loose": loose, "check": check})
