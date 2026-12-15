"""Run the compiled test binaries many times and write the raw numbers.

    python3 ../measure.py before   # plain stress test (go test -race), results/before/before.json
    python3 ../measure.py after    # detest exploration + replay, results/after/after.json

Every launch is a fresh process. Exits non-zero, loudly, when an output
cannot be parsed or a sanity condition fails (a harness bug, not a result).
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time

BIN = "../bin"


def launch(binary: str, test: str, env: dict) -> tuple[int, str, float]:
    t0 = time.perf_counter()
    p = subprocess.run([f"{BIN}/{binary}", "-test.run", f"^{test}$", "-test.v", "-test.count", "1"],
                       env={**os.environ, **env}, capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr, (time.perf_counter() - t0) * 1000


def result_line(out: str) -> dict:
    m = re.search(r"^RESULT (\{.*\})$", out, re.M)
    if not m:
        sys.exit(f"FATAL: no RESULT line in output:\n{out}")
    return json.loads(m.group(1))


def spread(xs: list[float]) -> dict:
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs), "n": len(xs)}


def before() -> dict:
    res = {}
    for impl in ("racy", "locked"):
        for trials in (1000, 100000):
            runs = []
            for _ in range(10):
                code, out, wall = launch("plain.test", "TestPlainStress", {"IMPL": impl, "TRIALS": str(trials)})
                r = result_line(out)
                if r["trials"] != trials or (code != 0) != (r["oversold"] > 0):
                    sys.exit(f"FATAL: exit {code} does not match {r}")
                if "DATA RACE" in out:
                    r["data_race"] = True
                runs.append({**r, "exit": code, "wall_ms": wall})
            key = f"{impl}-{trials}"
            res[key] = {"launches": runs,
                        "launches_failed": sum(r["exit"] != 0 for r in runs),
                        "oversold_total": sum(r["oversold"] for r in runs),
                        "trials_total": sum(r["trials"] for r in runs),
                        "oversold_per_launch": spread([r["oversold"] for r in runs]),
                        "ms_per_launch": spread([r["ms"] for r in runs])}
            hit = [r for r in runs if r["oversold"]]
            if hit:
                res[key]["first_trial"] = spread([r["first_trial"] for r in hit])
                res[key]["first_ms"] = spread([r["first_ms"] for r in hit])
            print(f"{key:>14}: {res[key]['oversold_total']} oversold in {res[key]['trials_total']} trials, "
                  f"{res[key]['launches_failed']}/10 launches failed, median {res[key]['ms_per_launch']['median']:.1f} ms")
    if res["locked-1000"]["oversold_total"] or res["locked-100000"]["oversold_total"]:
        sys.exit("FATAL: the locked version oversold; the control is broken")
    # Re-running the same test: 100 fresh launches of a single trial each.
    rer = []
    for _ in range(100):
        code, out, _ = launch("plain.test", "TestPlainStress", {"IMPL": "racy", "TRIALS": "1"})
        rer.append(result_line(out)["oversold"])
    res["rerun-racy-1"] = {"launches": 100, "failed": sum(rer)}
    print(f"  rerun x100 (1 trial each, racy): {sum(rer)} failed")
    return res


VIOL = re.compile(r"quiescence invariant violated: (.*)\n\s*run (\d+), schedule \((\d+) choices\): DETEST_REPLAY=(\S+)")
DONE = re.compile(r"explored (\d+) runs \(max depth (\d+), complete=(\w+)[^)]*\) in (\S+)")
REPLAY_OK = re.compile(r"quiescence invariant violated: 2 reservations of 1 item")


def explore(binary: str, test: str, impl: str) -> dict:
    code, out, wall = launch(binary, test, {"IMPL": impl})
    r = result_line(out)
    v, d = VIOL.search(out), DONE.search(out)
    if v:
        if "harness broken" in v.group(1):
            sys.exit(f"FATAL: {v.group(1)}")
        return {"found": True, "what": v.group(1), "run": int(v.group(2)), "choices": int(v.group(3)),
                "replay": v.group(4), "ms": r["ms"], "wall_ms": wall, "exit": code}
    if d:
        return {"found": False, "runs": int(d.group(1)), "depth": int(d.group(2)), "complete": d.group(3) == "true",
                "ms": r["ms"], "wall_ms": wall, "exit": code}
    sys.exit(f"FATAL: neither a violation nor a summary in:\n{out}")


def after() -> dict:
    res = {}
    for binary, test, impls in (("mutex.test", "TestDetestMutex", ("racy", "locked")),
                                ("sql.test", "TestDetestSQL", ("racy", "forupdate"))):
        for impl in impls:
            runs = [explore(binary, test, impl) for _ in range(20)]
            key = f"{test.removeprefix('TestDetest').lower()}-{impl}"
            found = [r for r in runs if r["found"]]
            entry = {"launches": runs, "found": len(found), "ms": spread([r["ms"] for r in runs])}
            if found:
                entry["replays_seen"] = sorted({r["replay"] for r in found})
                entry["run_of_violation"] = spread([r["run"] for r in found])
            else:
                entry["runs_explored"] = spread([r["runs"] for r in runs])
                entry["complete"] = all(r["complete"] for r in runs)
            res[key] = entry
            print(f"{key:>16}: found in {len(found)}/20, median {entry['ms']['median']:.1f} ms"
                  + (f", run {entry['run_of_violation']['median']:g}, DETEST_REPLAY={entry['replays_seen']}" if found
                     else f", {entry['runs_explored']['median']:g} runs explored, complete={entry['complete']}"))
            if impl == "racy" and not found:
                print(f"  note: {key} found nothing in 20 launches")
            if impl != "racy" and found:
                sys.exit(f"FATAL: the fixed version {key} reported a violation: {found[0]['what']}")
    # Replay the first schedule printed, 100 fresh launches each.
    for binary, test, key in (("mutex.test", "TestDetestMutex", "mutex-racy"), ("sql.test", "TestDetestSQL", "sql-racy")):
        sched = res[key].get("replays_seen", [None])[0]
        if not sched:
            continue
        ok = 0
        for _ in range(100):
            code, out, _ = launch(binary, test, {"IMPL": "racy", "DETEST_REPLAY": sched})
            ok += bool(REPLAY_OK.search(out)) and code != 0
        res[key]["replay"] = {"schedule": sched, "launches": 100, "reproduced": ok}
        print(f"  replay {key} DETEST_REPLAY={sched} x100: reproduced {ok}")
    return res


def main() -> None:
    side = sys.argv[1]
    os.makedirs(f"results/{side}", exist_ok=True)
    res = before() if side == "before" else after()
    with open(f"results/{side}/{side}.json", "w") as f:
        json.dump(res, f, indent=1)
    print(f"wrote results/{side}/{side}.json")


main()
