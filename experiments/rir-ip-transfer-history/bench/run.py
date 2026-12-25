"""Driver for both sides: python3 run.py <naive|ipstory> <command> [out.json]

  sanity   check the five input files are the ones in data-manifest.json (SHA-256, record count)
  load     build the database 1 warm-up + RUNS times, each in a fresh process; keep the last one
  claims   TEST-NET control, then the article's 15 claims
  holds    days Oak Point held each IPv4 block before passing it on
  queries  four questions, 1 warm-up + RUNS each, in one process (ms)
  totals   what the whole table adds up to
Exits non-zero, loudly, when the workload or the output is not what it should be.
"""
from __future__ import annotations

import importlib
import json
import os
import platform
import resource
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import common
from common import DATA, MANIFEST, RIRS, summary, write

RUNS = int(os.environ.get("RUNS", "10"))
HERE = Path(__file__).resolve().parent


def die(msg: str) -> None:
    print(f"SANITY FAIL: {msg}")
    sys.exit(3)


def main() -> int:
    side, cmd = sys.argv[1], sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else None
    mod = importlib.import_module({"naive": "naive", "ipstory": "ipst"}[side])
    dbp = f"/tmp/{side}.db"

    if cmd == "build":  # one timed unit, run by `load` in a child process
        n = mod.build(dbp)
        print(json.dumps({"rows": n, "maxrss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
        return 0

    if cmd == "sanity":
        man = json.loads(MANIFEST.read_text())
        info = {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "files": {}}
        for rir in RIRS:
            f = DATA / f"{rir}.json"
            if not f.exists():
                die(f"{f} missing: run the fetch phase")
            got = common.sha256(f)
            if got != man[rir]["sha256"]:
                die(f"{rir}: sha256 {got[:16]} is not the recorded {man[rir]['sha256'][:16]}")
            n = len(json.loads(f.read_bytes().decode("utf-8-sig"))["transfers"])
            if n != man[rir]["records"] or n < 100:
                die(f"{rir}: {n} records, manifest says {man[rir]['records']}")
            info["files"][rir] = {k: man[rir][k] for k in ("url", "fetched_utc", "sha256", "bytes", "records")}
            print(f"{rir:8} {n:>6} records  sha256 {got[:12]}  fetched {man[rir]['fetched_utc'][:10]}  OK")
        if side == "ipstory":
            head = subprocess.run(["git", "-C", "/work/cache/ipstory", "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
            want = (HERE.parent / "IPSTORY_COMMIT").read_text().strip()
            if head != want:
                die(f"ipstory at {head[:12]}, expected {want[:12]}")
            info["ipstory_commit"] = head
            print(f"ipstory commit {head[:12]} OK")
        print(f"python {info['python']}  sqlite {info['sqlite']}  sides read the same 5 files")
        write(out, info)
        return 0

    if cmd == "load":
        times, rows, rss = [], None, []
        for i in range(RUNS + 1):
            t0 = time.perf_counter()
            r = subprocess.run([sys.executable, str(HERE / "run.py"), side, "build"], capture_output=True,
                               text=True, cwd=HERE, env={**os.environ, "PYTHONPATH": str(HERE)})
            dt = time.perf_counter() - t0
            if r.returncode != 0:
                die(f"build failed: {r.stderr.strip()[-300:]}")
            res = json.loads(r.stdout.strip().splitlines()[-1])
            if rows is not None and res["rows"] != rows:
                die(f"run {i} built {res['rows']} rows, run 0 built {rows}")
            rows = res["rows"]
            if i:
                times.append(round(dt, 3))
                rss.append(res["maxrss_kb"])
            print(f"{'warm-up' if i == 0 else f'run {i:2}'}: {dt:6.2f} s  {rows:,} rows")
        s = summary(times)
        size = sum(Path(p).stat().st_size for p in (dbp, dbp + "-wal") if Path(p).exists())
        print(f"median {s['median']:.2f} s (min {s['min']:.2f}, max {s['max']:.2f}), db {size / 1e6:.0f} MB")
        write(out, {"seconds": s, "rows": rows, "db_bytes": size, "maxrss_kb_median": sorted(rss)[len(rss) // 2]})
        return 0

    con = mod.open_db(dbp)
    find = lambda s, d: mod.find(con, s, d)  # noqa: E731

    if cmd == "claims":
        ctl = common.control(lambda a, b: mod.find_range(con, a, b))
        print(f"control: transfers inside TEST-NET-1 192.0.2.0/24 = {ctl} (must be 0)")
        if ctl:
            die("found transfers of a never-allocated block")
        sky = mod.find_range(con, common.v4int("204.48.8.0"), common.v4int("204.48.15.255"))
        if not sky:
            die("no record at all for 204.48.8.0/21: wrong or empty data")
        rows = common.check_claims(find)
        common.print_claims(rows)
        write(out, {"control_testnet": ctl, "claims": rows, "matched": sum(c["ok"] for c in rows), "total": len(rows)})
        return 0

    if cmd == "holds":
        h = common.holds(find)
        if h["received_ipv4"] < 50:
            die(f"only {h['received_ipv4']} blocks to Oak Point: wrong workload")
        print(f"Oak Point received {h['received_ipv4']} IPv4 blocks; passed on {h['resold']}, kept {h['not_resold']}")
        print(f"days held: median {h['median_days']}, quartiles {h['q1_days']}-{h['q3_days']}, "
              f"min {h['min_days']}, max {h['max_days']}; within 60 days: {h['within_60_days']}")
        write(out, h)
        return 0

    if cmd == "queries":
        v = common.v4int
        qs = {
            "skymall_block_history": lambda: mod.find_range(con, v("204.48.8.0"), v("204.48.15.255")),
            "to_oak_point": lambda: find(None, "Oak Point Partners"),
            "wayne_to_amazon": lambda: find("Wayne Services Legacy", "Amazon Technologies"),
            "enron_to_oak_point": lambda: find("Enron Gas Services", "Oak Point Partners"),
        }
        res = {}
        for name, q in qs.items():
            n = len(q())  # warm-up
            ms = []
            for _ in range(RUNS):
                t0 = time.perf_counter()
                q()
                ms.append(round((time.perf_counter() - t0) * 1000, 3))
            res[name] = {**summary(ms), "results": n}
            print(f"{name:22} {n:4} rows  median {res[name]['median']:8.2f} ms "
                  f"(min {min(ms):.2f}, max {max(ms):.2f})")
        write(out, res)
        return 0

    if cmd == "totals":
        t = mod.totals(con)
        print("  ".join(f"{k} {v:,}" for k, v in t.items()))
        write(out, t)
        return 0

    die(f"unknown command {cmd}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
