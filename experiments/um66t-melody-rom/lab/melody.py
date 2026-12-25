"""After 4: compare the decoded melodies with the public-domain tunes.

References (both public domain, written out by hand in the ROM's key and octave):
  Jingle Bells (J. Pierpont, 1857), refrain, the common modern form in C major:
    E E E- | E E E- | E G C. D | E-- | F F F. F | F E E E E | E D D E | D- G-
  We Wish You a Merry Christmas (traditional English carol), first three phrases in F major:
    C | F F G F E | D D D | G G A G F | E C C | A A Bb A G | F D
Song 2 (Santa Claus Is Coming to Town, 1934) is still in copyright in many places, so we do not
write out its score; we only check the ROM's own notes for the repeated-pattern shape a
discussion comment described.

Distance: Levenshtein (insert / delete / substitute = 1) between note sequences, divided by the
reference length. "pitch" compares note names only; "pitch+length" compares (note, length) with
dotted eighths and sixteenths counted as eighths, because the ROM has only eighth, quarter and
half notes.

    python3 -I melody.py results/after/melody.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import decode, die, parse_post, write_json  # noqa: E402

E, Q, H, DE, S = "eighth", "quarter", "half", "dotted-eighth", "sixteenth"
JINGLE = [("E5", E), ("E5", E), ("E5", Q), ("E5", E), ("E5", E), ("E5", Q), ("E5", E), ("G5", E), ("C5", DE),
          ("D5", S), ("E5", H), ("F5", E), ("F5", E), ("F5", DE), ("F5", S), ("F5", E), ("E5", E), ("E5", E),
          ("E5", S), ("E5", S), ("E5", E), ("D5", E), ("D5", E), ("E5", E), ("D5", Q), ("G5", Q)]
WISH = [("C5", Q), ("F5", Q), ("F5", E), ("G5", E), ("F5", E), ("E5", E), ("D5", Q), ("D5", Q),
        ("D5", Q), ("G5", Q), ("G5", E), ("A5", E), ("G5", E), ("F5", E), ("E5", Q), ("C5", Q),
        ("C5", Q), ("A5", Q), ("A5", E), ("Bb5", E), ("A5", E), ("G5", E), ("F5", Q), ("D5", Q)]
QUANT = {DE: E, S: E}


def lev(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def fmt(seq: list) -> str:
    short = {E: "8", Q: "4", H: "2", DE: "8.", S: "16"}
    return " ".join(f"{n}/{short[d]}" for n, d in seq)


post = parse_post()
notes = decode(post["words"], post["scale"])
scale_notes = {s["note"] for s in post["scale"]}
result = {}
for song, ref in (("Jingle Bells", JINGLE), ("We Wish You a Merry Christmas", WISH)):
    rom = [(n["note"], n["dur"]) for n in notes if n["song"] == song]
    if len(rom) < 10:
        die(f"{song}: only {len(rom)} notes decoded")
    refq = [(n, QUANT.get(d, d)) for n, d in ref]
    dp = lev([n for n, _ in rom], [n for n, _ in ref])
    dpl = lev(rom, refq)
    missing = sorted({n for n, _ in ref} - scale_notes)
    result[song] = {"rom_notes": len(rom), "ref_notes": len(ref), "pitch_edits": dp, "pitch_rate": round(dp / len(ref), 4),
                    "pitch_len_edits": dpl, "pitch_len_rate": round(dpl / len(ref), 4),
                    "ref_notes_not_in_scale_rom": missing, "rom": fmt(rom), "ref": fmt(ref)}
    print(f"{song}: ROM {len(rom)} notes, score {len(ref)} notes")
    print(f"  ROM:   {fmt(rom)}")
    print(f"  score: {fmt(ref)}")
    print(f"  edit distance  pitch: {dp} ({dp / len(ref):.1%})   pitch+length: {dpl} ({dpl / len(ref):.1%})")
    if missing:
        print(f"  notes in the score that the scale ROM cannot play: {', '.join(missing)}")

# The discussion's claim about song 3: the second note has the wrong length.
w = [n for n in notes if n["song"] == "We Wish You a Merry Christmas"]
second = {"rom": w[1]["dur"], "score": WISH[1][1], "word": f"w{w[1]['i']:02d}"}
print(f"We Wish, 2nd note ({second['word']}): ROM {second['rom']}, score {second['score']}")

# Song 2, shape only (no score): split at the quarter/half notes and compare pitch codes.
s2 = [n for n in notes if n["song"] == "Santa Claus Is Coming to Town"]
groups, cur = [], []
for n in s2:
    cur.append(n)
    if n["dur"] != "eighth":
        groups.append(cur)
        cur = []
if cur:
    groups.append(cur)
phrases = [g for g in groups if len(g) >= 3]
tail = [n["dur"] for g in groups if len(g) < 3 for n in g]
codes = [[n["code"] for n in g] for g in phrases]
shifts = [[b - a for a, b in zip(codes[i], codes[i + 1])] for i in range(len(codes) - 1)]
mech = len(codes) >= 2 and len({len(c) for c in codes}) == 1 and all(set(s) == {1} for s in shifts)
print(f"Santa Claus (ROM only, {len(s2)} notes): {len(phrases)} phrases of {[len(g) for g in phrases]} notes"
      f" + {len(tail)} closing note ({', '.join(tail)}); pitch-code shift between phrases {shifts}")
print("  -> each phrase is the previous one moved up one scale step" if mech else "  -> not a plain sequence")
result["santa_shape"] = {"notes": len(s2), "phrase_lengths": [len(g) for g in phrases], "closing": tail, "code_shifts": shifts,
                         "mechanical_sequence": mech}
result["wish_second_note"] = second
write_json(sys.argv[1], result)
