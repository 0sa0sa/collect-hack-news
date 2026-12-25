"""After 5: one table with the headline numbers, from the four result files.

    python3 -I summary.py results/after results/after/summary.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import write_json  # noqa: E402

d = Path(sys.argv[1])
c, l, t, m = (json.loads((d / f"{n}.json").read_text()) for n in ("cents", "lfsr", "tone", "melody"))
jb, ww = m["Jingle Bells"], m["We Wish You a Merry Christmas"]
fit = l["fits"][0] if l["fits"] else None
rows = [
    ("cents: max |recomputed - claimed|", f"{c['max_abs_diff_cents']:.3f} cents"),
    ("largest deviation (claimed C6 +17.3)", f"{c['worst']['note']} {c['worst']['cents']:+.2f} cents"),
    ("N is the closest integer", f"{c['n_optimal']}/11 notes"),
    ("start column fits one 7-bit LFSR", f"{len(l['fits'])} of {l['configs_tried']} configurations"
     + (f" (period {fit['period']})" if fit else "")),
    ("control: shuffled start columns that fit", f"{l['control_fits_strict']}/{l['control_trials']}"),
    ("FFT - 32768/N, 44.1 kHz WAV", f"max {t['max_diff_wav_hz']:.4f} Hz"),
    ("FFT control (exact ET square wave)", f"max {t['max_control_diff_hz']:.4f} Hz"),
    ("Jingle Bells vs score (pitch / +length)", f"{jb['pitch_rate']:.1%} / {jb['pitch_len_rate']:.1%}"),
    ("We Wish vs score (pitch / +length)", f"{ww['pitch_rate']:.1%} / {ww['pitch_len_rate']:.1%}"),
    ("We Wish 2nd note: ROM vs score", f"{m['wish_second_note']['rom']} vs {m['wish_second_note']['score']}"),
    ("Santa Claus: phrases moved up 1 step", "yes" if m["santa_shape"]["mechanical_sequence"] else "no"),
]
w = max(len(k) for k, _ in rows)
for k, v in rows:
    print(f"{k:<{w}}  {v}")
write_json(sys.argv[2], {"rows": [{"what": k, "value": v} for k, v in rows]})
