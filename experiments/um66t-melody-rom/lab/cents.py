"""After 1: recompute f = 32768/N and the deviation from equal temperament (A4 = 440 Hz) for each
scale ROM row, compare with the post's printed numbers, and check whether each N is the integer
that gets closest to the target note.

    python3 -I cents.py results/after/cents.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CLOCK, cents, die, et_freq, parse_post, write_json  # noqa: E402

rows = []
for s in parse_post()["scale"]:
    target = et_freq(s["note"])
    f = CLOCK / s["n"]
    c = cents(f, target)
    best = min(range(2, 200), key=lambda n: abs(cents(CLOCK / n, target)))
    rows.append({"note": s["note"], "n": s["n"], "target_hz": round(target, 3), "f_hz": round(f, 3),
                 "cents": round(c, 3), "claimed_f": s["f_out"], "claimed_cents": s["cents"],
                 "diff_f": round(f - s["f_out"], 3), "diff_cents": round(c - s["cents"], 3),
                 "best_n": best, "best_cents": round(cents(CLOCK / best, target), 3),
                 "next_n_cents": round(cents(CLOCK / (best + (1 if c > 0 else -1)), target), 3)})

print("note    N   target Hz   32768/N   cents  claimed   diff   best N")
for r in rows:
    print(f"{r['note']:<4} {r['n']:>4}  {r['target_hz']:>9.2f}  {r['f_hz']:>8.2f}  {r['cents']:>+6.2f}"
          f"  {r['claimed_cents']:>+6.1f}  {r['diff_cents']:>+5.2f}   {r['best_n']}{' ok' if r['best_n'] == r['n'] else ' NO'}")
max_diff = max(abs(r["diff_cents"]) for r in rows)
max_fdiff = max(abs(r["diff_f"]) for r in rows)
worst = max(rows, key=lambda r: abs(r["cents"]))
c6 = next(r for r in rows if r["note"] == "C6")
# Wrong workload guard: the numbers must at least be in the same ballpark as the post's.
if max_diff > 1.0:
    die(f"recomputed cents differ from the post by {max_diff:.2f} cents: wrong formula or wrong table")
print(f"max |recomputed - claimed|: {max_diff:.3f} cents, {max_fdiff:.3f} Hz (the post prints 0.1 cent / 0.1 Hz)")
print(f"largest deviation: {worst['note']} {worst['cents']:+.2f} cents (claimed {worst['claimed_cents']:+.1f})")
print(f"C6: N=31 gives {c6['cents']:+.2f} cents, N=32 would give {c6['next_n_cents']:+.2f}")
print(f"N is the closest integer for {sum(r['best_n'] == r['n'] for r in rows)}/{len(rows)} notes")
write_json(sys.argv[1], {"rows": rows, "max_abs_diff_cents": max_diff, "max_abs_diff_hz": max_fdiff,
                         "worst": {"note": worst["note"], "cents": worst["cents"]},
                         "n_optimal": sum(r["best_n"] == r["n"] for r in rows)})
