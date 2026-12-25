"""Shared parsing for the UM66T experiment.

The only input is the saved copy of the Hacker News post (fetched once in [fetch],
sha256-checked there). parse_post() turns its text into
  words:  64 melody ROM words {i, bits, label_note, label_dur, song}
  scale:  11 scale ROM rows {code, note, start, n, f_out, cents}
and fails loudly (SystemExit with a reason) if the layout is not the one we expect.
"""
import html
import json
import math
import os
import re
import sys
from pathlib import Path

# UM66T_POST lets the sanity step feed a deliberately broken copy.
POST = Path(os.environ.get("UM66T_POST", "/work/cache/hn-51039205.json"))
CLOCK = 32768  # Hz, from the post: f = 32768 / N
A4 = 440.0
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
DUR = {"00": "eighth", "01": "quarter", "10": "half"}
SONGS = ["Jingle Bells", "Santa Claus Is Coming to Town", "We Wish You a Merry Christmas"]


def die(msg: str) -> None:
    print(f"SANITY FAIL: {msg}", flush=True)
    sys.exit(1)


def post_text() -> str:
    d = json.loads(POST.read_text())
    if d.get("id") != 51039205 or d.get("type") != "story":
        die("saved file is not HN item 51039205")
    t = re.sub(r"<p>", "\n", d["text"])
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t)


WORD = re.compile(r"^\s*w(\d\d):\s+([01]{6})\s+(START/loop code|([A-G]b?\d)\s+(eighth|quarter|half))\s*(.*?)\s*$")
SCALE = re.compile(r"^\s*([01]{6})\s+([A-G]b?\d)\s+([01]{7})\s+(\d+)\s+([\d.]+)\s+([+-][\d.]+)\s*$")


def parse_post() -> dict:
    words, scale, song = [], [], None
    for line in post_text().splitlines():
        if m := WORD.match(line):
            if m.group(6) in SONGS:
                song = m.group(6)
            start = m.group(3).startswith("START")
            words.append({"i": int(m.group(1)), "bits": m.group(2), "start": start,
                          "label_note": None if start else m.group(4),
                          "label_dur": None if start else m.group(5),
                          "song": None if start else song})
        elif m := SCALE.match(line):
            scale.append({"code": m.group(1), "note": m.group(2), "start": m.group(3), "n": int(m.group(4)),
                          "f_out": float(m.group(5)), "cents": float(m.group(6))})
    # The layout we rely on; anything else means the post changed or we parsed the wrong thing.
    if [w["i"] for w in words] != list(range(64)):
        die(f"expected words w00..w63, got {len(words)}")
    if len(scale) != 11:
        die(f"expected 11 scale ROM rows, got {len(scale)}")
    if not (words[0]["start"] and words[63]["start"]) or sum(w["start"] for w in words) != 2:
        die("START/loop code must be exactly w00 and w63")
    if [s for s in SONGS if not any(w["song"] == s for w in words)]:
        die("a song label is missing")
    return {"words": words, "scale": scale}


def et_freq(note: str) -> float:
    """Equal temperament, A4 = 440 Hz. note like 'C6' or 'Bb5'."""
    m = re.fullmatch(r"([A-G]b?)(\d)", note)
    midi = 12 * (int(m.group(2)) + 1) + NAMES.index(m.group(1))
    return A4 * 2 ** ((midi - 69) / 12)


def cents(f: float, ref: float) -> float:
    return 1200 * math.log2(f / ref)


def decode(words: list, scale: list) -> list:
    """Melody words -> notes, using only the bits: pitch code = top 4 bits, looked up in the
    scale ROM by its code; duration = low 2 bits."""
    by_code = {int(s["code"], 2): s for s in scale}
    out = []
    for w in words:
        if w["start"]:
            continue
        p, d = int(w["bits"][:4], 2), w["bits"][4:]
        if p not in by_code:
            die(f"w{w['i']:02d}: pitch code {p} is not in the scale ROM")
        if d not in DUR:
            die(f"w{w['i']:02d}: duration bits {d} are not 00/01/10")
        out.append({"i": w["i"], "song": w["song"], "code": p, "note": by_code[p]["note"], "dur": DUR[d],
                    "n": by_code[p]["n"], "start": by_code[p]["start"],
                    "label_note": w["label_note"], "label_dur": w["label_dur"]})
    return out


# 7-bit LFSR step, shared by lfsr.py (search) and tone.py (tick simulation).
def par(x: int) -> int:
    return bin(x).count("1") & 1


def nxt(model: str, taps: int, xnor: int, s: int) -> int:
    if model == "fib-right":
        return (s >> 1) | ((par(s & taps) ^ xnor) << 6)
    if model == "fib-left":
        return ((s << 1) & 127) | (par(s & taps) ^ xnor)
    if model == "gal-right":
        return ((s >> 1) ^ taps) if (s & 1) ^ xnor else s >> 1
    hi, s = (s >> 6) & 1, (s << 1) & 127
    return s ^ taps if hi ^ xnor else s


def rev7(x: int) -> int:
    return int(format(x, "07b")[::-1], 2)


def write_json(path: str, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {path}")
