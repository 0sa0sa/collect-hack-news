"""Follow-up to pgbench.py: is the durable (fsync = on) gap of kyber-idle real or disk noise?

12 rounds of stock PostgreSQL vs Kyber preloaded with no live query, order shuffled per round, 6 s each.
Before each run it times 200 fsyncs of an 8 KB write on the same disk, with no database involved.
"""
import os
import random
import re
import statistics
import subprocess
import sys
import time

from common import connect, save, summary

BENCH = ["/tmp/pg/bin/pgbench", "-h", "/tmp/lab/sock", "-U", "lab"]


def fsync_ms():
    fd, out = os.open("/tmp/lab/fsync.bin", os.O_CREAT | os.O_WRONLY), []
    for k in range(200):
        os.pwrite(fd, b"x" * 8192, (k % 64) * 8192)
        t = time.perf_counter()
        os.fsync(fd)
        out.append((time.perf_counter() - t) * 1000)
    os.close(fd)
    return statistics.median(out)


def restart(mode):
    subprocess.run(["bash", "lab/server.sh", "restart", mode], check=True)


restart("kyber")
subprocess.run([*BENCH, "-i", "-q", "-s", "10", "postgres"], check=True, capture_output=True)
rng, rows = random.Random(7), []
for rnd in range(1, 13):
    arms = ["plain", "kyber"]
    rng.shuffle(arms)
    for arm in arms:
        restart(arm)
        with connect() as db:
            db.execute("vacuum pgbench_accounts, pgbench_branches, pgbench_tellers")
            db.execute("truncate pgbench_history")
            db.execute("select sum(abalance) from pgbench_accounts")
            db.execute("checkpoint")
        f = fsync_ms()
        out = subprocess.run([*BENCH, "-n", "-c", "4", "-j", "1", "-T", "6", "--random-seed", str(rnd), "postgres"],
                             check=True, capture_output=True, text=True).stdout
        rows.append({"round": rnd, "arm": arm, "fsync_ms": f, "tps": float(re.search(r"tps = ([\d.]+)", out)[1])})
    print("round", rnd, "  ".join(f"{r['arm']} {r['tps']:.0f} TPS (fsync {r['fsync_ms']:.2f} ms)" for r in rows[-2:]), flush=True)
s = {k: summary([r["tps"] for r in rows if r["arm"] == k]) for k in ("plain", "kyber")}
save(sys.argv[1], {"seconds": 6, "rows": rows, "summary": s})
for k, v in s.items():
    print(f"{k:6} median {v['median']:.0f} TPS ({v['min']:.0f}-{v['max']:.0f})")
