"""Sanity check before any timing: fails loudly (SANITY-FAIL) on a wrong workload or a dead shim.

    python3 check.py OUT.json

- where the database lives (filesystem type of /tmp)
- the shim is loaded and the delay works: fdatasync latency without and with FSYNC_DELAY_US=2400
- each mode runs the full workload (500 children finished with fibo(1) = 1, parent result 500),
  reads back the synchronous setting it asked for (FULL = 2, NORMAL = 1), and its fsync count
  has the expected shape: commit >= one WAL fsync per logical transaction; group fsyncs far less
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GF = HERE / "bench/target/release/gf"
SHIM = "/tmp/slowfsync.so"
fails = []


def fail(msg: str) -> None:
    fails.append(msg)
    print("  FAIL:", msg)


def gf(args: list[str], delay_us: int, stats: Path | None = None) -> dict:
    env = dict(os.environ, LD_PRELOAD=SHIM, FSYNC_DELAY_US=str(delay_us))
    if stats:
        env["FSYNC_STATS"] = str(stats)
    p = subprocess.run([str(GF), *args], env=env, capture_output=True, text=True)
    if p.returncode:
        print(p.stderr)
        sys.exit("SANITY-FAIL: gf exited with " + str(p.returncode))
    return json.loads(p.stdout)


work = Path("/tmp/gf-check")
work.mkdir(exist_ok=True)
fs = subprocess.run(["stat", "-f", "-c", "%T", "/tmp"], capture_output=True, text=True).stdout.strip()
print(f"/tmp filesystem: {fs}")
out = {"tmp_fs": fs, "probe": {}, "modes": {}}

for d in (0, 2400):
    p = gf(["probe", "--file", str(work / "probe"), "--n", "200"], d)
    out["probe"][str(d)] = p
    print(f"fdatasync of a 4 KiB append, delay {d:>4} us: median {p['fdatasync_ms_median']:.3f} ms "
          f"(min {p['fdatasync_ms_min']:.3f}, p90 {p['fdatasync_ms_p90']:.3f})")
if out["probe"]["2400"]["fdatasync_ms_min"] < 2.4:
    fail("the 2.4 ms delay did not take effect (shim not loaded?)")

want_sync = {"commit": 2, "batch": 2, "group": 1, "nowait": 1}
for mode in ("commit", "batch", "group", "nowait"):
    for f in work.glob("db.sqlite*"):
        f.unlink()
    st = work / "stats.json"
    r = gf(["run", "--mode", mode, "--join", "sequential", "--db", str(work / "db.sqlite")], 0, st)
    s = json.loads(st.read_text())
    r["fsync"] = s
    out["modes"][mode] = r
    print(f"{mode:<7} synchronous={r['synchronous']} parent_result={r['parent_result']} "
          f"logical={r['logical_txns']} physical={r['physical_commits']} WAL fsyncs={s['wal']} other={s['other']}")
    if r["synchronous"] != want_sync[mode]:
        fail(f"{mode}: synchronous is {r['synchronous']}, want {want_sync[mode]}")
    if r["parent_result"] != 500 or r["children"] != 500 or r["joined"] != 500:
        fail(f"{mode}: wrong workload {r}")
    if r["logical_txns"] != 1 + 1 + 500 * 3 + 1:
        fail(f"{mode}: {r['logical_txns']} logical transactions, want 1503")
if out["modes"]["commit"]["fsync"]["wal"] < out["modes"]["commit"]["logical_txns"]:
    fail("commit mode fsynced the WAL less than once per transaction")
if out["modes"]["commit"]["physical_commits"] != out["modes"]["commit"]["logical_txns"]:
    fail("commit mode batched")
if out["modes"]["group"]["fsync"]["wal"] * 10 > out["modes"]["commit"]["fsync"]["wal"]:
    fail("group mode did not cut WAL fsyncs by 10x")

Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n")
if fails:
    sys.exit("SANITY-FAIL: " + "; ".join(fails))
print("SANITY-OK")
