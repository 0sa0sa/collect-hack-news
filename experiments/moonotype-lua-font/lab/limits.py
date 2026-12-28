"""After: the README's limits, as cases (does the font do what the README says?) and as boundaries (bisection).

    python3 lab/limits.py /work/out/results/before/lua.json --out results/after/limits.json

Every case runs with a 40,000-character line, so fuel is never what stops it. Exits 0 either way: a case that
does not do what the README says is a finding, not a broken run. Exits 1 only if a case prints nothing readable.
"""
import argparse
import json
from pathlib import Path

from mt import Moonotype
from programs import BOUNDS, LIMITS

L = 40000


def answer(kind: str, k: int) -> str:
    return {"tri": str(k * (k + 1) // 2), "k": str(k), "7": "7"}[kind]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lua_json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lua = json.loads(Path(a.lua_json).read_text())["limits"]
    m = Moonotype()
    m.run("print(1)")
    cases, agree, blank = [], 0, 0
    for cid, claim, prog, want_out, want_err in LIMITS:
        r = m.run(prog, L)
        ok = r.output == want_out and r.error == want_err
        agree += ok
        blank += r.output is None and r.error in (None, "failed")
        got = r.error and f"error: {r.error}" or r.output
        want = want_err and f"error: {want_err}" or want_out
        lu = lua[cid]["output"] or (lua[cid]["error"] or "")[:40]
        cases.append({"id": cid, "claim": claim, "program": prog, "want": want, "got": got, "agree": ok, "lua": lu})
        print(f"{cid:20} README: {want:28} font: {got:28} {'as README' if ok else 'NOT AS README'}   (real Lua: {lu})")
    print(f"{agree}/{len(LIMITS)} cases do what the README says")
    bounds = {}
    for name, (tpl, kind, lo, hi) in BOUNDS.items():
        ok = lambda k: (r := m.run(tpl.format(k=k), L)).error is None and r.output == answer(kind, k)  # noqa: E731
        assert ok(lo), name
        if ok(hi):
            bounds[name] = {"last_ok": None, "note": f"ok up to {hi}"}
            print(f"{name:32} ok up to {hi}")
            continue
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        r = m.run(tpl.format(k=hi), L)
        bounds[name] = {"last_ok": lo, "next": hi, "next_prints": r.error and f"error: {r.error}" or r.output}
        print(f"{name:32} last right answer at k = {lo:5d}; k = {hi} prints {bounds[name]['next_prints']}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"line": L, "cases": cases, "agree": agree, "total": len(LIMITS), "bounds": bounds},
                                      ensure_ascii=False, indent=1))
    print(f"-> {a.out}")
    return 1 if blank else 0


if __name__ == "__main__":
    raise SystemExit(main())
