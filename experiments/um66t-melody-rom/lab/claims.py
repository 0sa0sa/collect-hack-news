"""Before: the post as written. Parse the saved post, check that its labels agree with its own bits,
and print the claims we are going to test.

    python3 -I claims.py results/before/claims.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import decode, die, parse_post, write_json  # noqa: E402

post = parse_post()
words, scale = post["words"], post["scale"]
notes = decode(words, scale)

# Sanity: every word's printed label must be what its bits say (pitch code -> scale ROM row, 2 duration bits).
bad = [n for n in notes if (n["note"], n["dur"]) != (n["label_note"], n["label_dur"])]
if bad:
    die(f"{len(bad)} words whose bits do not match their label, first w{bad[0]['i']:02d}")
if len(notes) != 62:
    die(f"expected 62 note words between the two START codes, got {len(notes)}")

print(f"melody ROM: {len(words)} words of 6 bits = 4-bit pitch code + 2-bit duration")
for song in dict.fromkeys(n["song"] for n in notes):
    ns = [n for n in notes if n["song"] == song]
    print(f"  {song:<31} {len(ns):>2} notes, w{ns[0]['i']:02d}-w{ns[-1]['i']:02d}")
print(f"labels agree with bits: {len(notes)}/{len(notes)} words")
print()
print("scale ROM as printed (claimed):  f = 32768 / N")
print("  note  start     N    f_out   cents off")
for s in scale:
    print(f"  {s['note']:<4}  {s['start']}  {s['n']:>3}  {s['f_out']:>7.1f}  {s['cents']:>+6.1f}")
worst = max(scale, key=lambda s: abs(s["cents"]))
print(f"largest claimed deviation: {worst['note']} {worst['cents']:+.1f} cents")
write_json(sys.argv[1], {"words": words, "scale": scale, "notes": notes,
                         "largest_claimed": {"note": worst["note"], "cents": worst["cents"]}})
