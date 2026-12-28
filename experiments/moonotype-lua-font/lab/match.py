"""After, step 1: the 7 programs through the font (HarfBuzz 15.0.0, uharfbuzz wheel), read back and compared with
real Lua line by line.

    python3 lab/match.py /work/out/results/before/lua.json --out results/after/match.json

Each program is shaped at its own length and again with 4,000 characters of line (spaces = fuel), so a program
that needs fuel still gets to finish. The README says print puts a space between values where Lua puts a tab:
that difference is normalised (and counted). Exits 1 if any program prints something else than Lua.
"""
import argparse
import json
from pathlib import Path

from mt import Moonotype
from programs import PROGRAMS

AMPLE = 4000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lua_json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ref = json.loads(Path(a.lua_json).read_text())["programs"]
    m = Moonotype()
    m.run("print(1)")  # first shape loads the tables
    rows, same = [], 0
    for pid, label, prog, _, _ in PROGRAMS:
        lua_out = ref[pid]["output"]
        r0, r = m.run(prog), m.run(prog, AMPLE)
        tabs = "\t" in lua_out
        ok = r.error is None and r.output == lua_out.replace("\t", " ")
        same += ok
        rows.append({"id": pid, "chars": len(prog), "lua": lua_out, "font": r.output, "font_error": r.error,
                     "bare_ok": r0.output == r.output and r0.error is None, "glyphs_bare": r0.glyphs,
                     "tab_normalised": tabs, "match": ok})
        lines = (r.output or r.error or "").split("\n")
        print(f"{pid:11} {len(prog):3d} chars -> {r0.glyphs:3d} glyphs  {'same as Lua' if ok else 'DIFFERENT'}"
              f"{' (tab->space)' if tabs else ''}  {' '.join(lines[:7])}{' ...' if len(lines) > 7 else ''}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"harfbuzz": m.version, "rows": rows}, ensure_ascii=False, indent=1))
    print(f"{same}/{len(PROGRAMS)} programs print exactly what Lua prints -> {a.out}")
    return 0 if same == len(PROGRAMS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
