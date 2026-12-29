"""Durability check: kill -9 in the middle of the fan-out, then look for every acknowledged reveal.

    python3 crash.py OUT.json --modes group,nowait [--trials 5] [--seed 29]

An "ack" is a line the program writes to a separate file right after a reveal returned (an
activity is about to run, the client was told the workflow exists / has finished): the outside
world has seen it. Each trial runs `gf run --no-checkpoint --join sequential` with a 2.4 ms fsync
delay and sends SIGKILL at a random point of the run. Two recoveries of the same snapshot:

  process crash  db + WAL exactly as the dead process left them in the page cache (real test)
  power loss     WAL cut back to its size when the last completed fsync started (a model: the
                 shim logs that size; with autocheckpoint off the WAL only grows, so the synced
                 data is a prefix). Real power loss can keep more than this, never less, unless
                 the disk lies about flushes -- which a container cannot test.

`gf verify` opens each copy and counts acks whose state is missing. Fails loudly on a trial
that died before any ack (nothing tested) or ran to completion before the kill.
"""
import argparse
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GF = HERE / "bench/target/release/gf"
SHIM = "/tmp/slowfsync.so"
DELAY_US = 2400


def env(work: Path) -> dict:
    return dict(os.environ, LD_PRELOAD=SHIM, FSYNC_DELAY_US=str(DELAY_US), FSYNC_LOG=str(work / "fsync.log"))


def argv(mode: str, work: Path) -> list[str]:
    return [str(GF), "run", "--mode", mode, "--join", "sequential", "--no-checkpoint",
            "--db", str(work / "db.sqlite"), "--ack", str(work / "acks.txt")]


def verify(db_dir: Path, acks: Path) -> dict:
    p = subprocess.run([str(GF), "verify", "--db", str(db_dir / "db.sqlite"), "--ack", str(acks)],
                       capture_output=True, text=True)
    if p.returncode:
        sys.exit(f"CRASH-FAIL verify: {p.stderr}")
    return json.loads(p.stdout)


def calibrate(mode: str) -> float:
    work = Path("/tmp/gf-crash/cal")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    p = subprocess.run(argv(mode, work), env=env(work), capture_output=True, text=True, check=True)
    return json.loads(p.stdout)["wall_s"]


def trial(mode: str, wall: float, rng: random.Random, n: int) -> dict:
    work = Path(f"/tmp/gf-crash/{mode}-{n}")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    acks = work / "acks.txt"
    frac = rng.uniform(0.2, 0.8)
    proc = subprocess.Popen(argv(mode, work), env=env(work), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 30
    while not (acks.exists() and acks.read_text().startswith("parent created")):
        if time.monotonic() > deadline or proc.poll() is not None:
            sys.exit(f"CRASH-FAIL {mode}: no first ack")
        time.sleep(0.0005)
    time.sleep(frac * wall)
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait()
    if proc.returncode != -signal.SIGKILL:
        sys.exit(f"CRASH-FAIL {mode}: run ended before the kill (exit {proc.returncode})")

    snap = work / "process"
    snap.mkdir()
    for f in ("db.sqlite", "db.sqlite-wal"):
        if (work / f).exists():
            shutil.copy(work / f, snap / f)
    acked_lines = acks.read_text().splitlines()
    logged = [l.rsplit(" ", 1) for l in (work / "fsync.log").read_text().splitlines()]
    wal_path = str(work / "db.sqlite-wal")
    synced = [int(size) for path, size in logged if path == wal_path]
    wal_size = (work / "db.sqlite-wal").stat().st_size
    power = work / "power"
    power.mkdir()
    shutil.copy(work / "db.sqlite", power / "db.sqlite")
    keep = synced[-1] if synced else 0
    with open(work / "db.sqlite-wal", "rb") as src, open(power / "db.sqlite-wal", "wb") as dst:
        dst.write(src.read(keep))
    r = {"mode": mode, "trial": n, "kill_at_fraction": round(frac, 3), "acks": len(acked_lines),
         "wal_bytes": wal_size, "wal_bytes_synced": keep, "wal_fsyncs_logged": len(synced),
         "process_crash": verify(snap, acks), "power_loss_model": verify(power, acks)}
    if r["acks"] < 2:
        sys.exit(f"CRASH-FAIL {mode}: killed before any activity was revealed, nothing tested")
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--modes", required=True)
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--seed", type=int, default=29)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    trials = []
    print(f"SIGKILL at 20-80% of the run, fsync delay {DELAY_US} us, {a.trials} trials per mode")
    print(f"{'mode':<8}{'trial':>6}{'acks':>6}  {'process crash: lost':>20}  {'power-loss model: lost':>23}  {'events kept (proc/power)':>25}")
    for mode in a.modes.split(","):
        wall = calibrate(mode)
        for n in range(a.trials):
            r = trial(mode, wall, rng, n)
            trials.append(r)
            pc, pl = r["process_crash"], r["power_loss_model"]
            print(f"{mode:<8}{n:>6}{r['acks']:>6}  {pc['lost']:>20}  {pl['lost']:>23}  {pc['events_in_db']:>12} / {pl['events_in_db']:<9}")
    shutil.rmtree("/tmp/gf-crash", ignore_errors=True)
    out = {"delay_us": DELAY_US, "trials": trials, "totals": {}}
    for mode in a.modes.split(","):
        ts = [t for t in trials if t["mode"] == mode]
        out["totals"][mode] = {
            "trials": len(ts), "acks": sum(t["acks"] for t in ts),
            "lost_process_crash": sum(t["process_crash"]["lost"] for t in ts),
            "lost_power_loss_model": sum(t["power_loss_model"]["lost"] for t in ts),
            "events_rolled_back_power_model": sum(t["process_crash"]["events_in_db"] - t["power_loss_model"]["events_in_db"] for t in ts),
            "integrity_ok": all(t[k]["integrity"] == "ok" for t in ts for k in ("process_crash", "power_loss_model")),
        }
        tt = out["totals"][mode]
        print(f"TOTAL {mode}: {tt['acks']} acks; lost after process crash {tt['lost_process_crash']}, "
              f"after modeled power loss {tt['lost_power_loss_model']}; integrity_check ok: {tt['integrity_ok']}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {Path(a.out).name}")


main()
