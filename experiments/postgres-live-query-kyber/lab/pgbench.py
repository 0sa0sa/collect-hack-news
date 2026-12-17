"""pgbench.py <seconds> <rounds> on|off <out.json>      (on|off = fsync)

pgbench (TPC-B-like, scale 10, 4 clients) under five server setups, order rotated each round.

plain / plain-again : stock PostgreSQL, wal_level = replica (the second one is the noise control)
logical             : only wal_level = logical
kyber-idle          : logical + kyber preloaded and created, no live query
kyber-live          : the same + one live query on 1,000 rows of the table pgbench updates, with a reader
"""
import os
import re
import subprocess
import sys
import threading

from common import connect, save
from live import Live

ARMS = ["plain", "plain-again", "logical", "kyber-idle", "kyber-live"]
SECS, ROUNDS, FSYNC, OUT = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
BENCH = ["/tmp/pg/bin/pgbench", "-h", "/tmp/lab/sock", "-U", "lab"]
LIVE = "select aid, abalance from pgbench_accounts where aid <= 1000 order by aid"


def server(mode):
    subprocess.run(["bash", "lab/server.sh", "restart", mode], check=True, env={**os.environ, "FSYNC": FSYNC})


server("kyber")
subprocess.run([*BENCH, "-i", "-q", "-s", "10", "postgres"], check=True, capture_output=True)
res = {k: [] for k in ARMS}
for rnd in range(ROUNDS):
    for arm in ARMS[rnd % 5:] + ARMS[:rnd % 5]:
        server({"plain": "plain", "plain-again": "plain", "logical": "logical"}.get(arm, "kyber"))
        db = connect()
        db.execute("vacuum pgbench_accounts, pgbench_branches, pgbench_tellers")
        db.execute("truncate pgbench_history")
        db.execute("select sum(abalance) from pgbench_accounts")
        stop, live, t = threading.Event(), None, None
        if arm == "kyber-live":
            live = Live(connect(), LIVE)
            live.first()
            t = threading.Thread(target=lambda: [live.wait() for _ in iter(stop.is_set, True)])
            t.start()
        db.execute("checkpoint")
        lsn = db.execute("select pg_current_wal_lsn()").fetchone()[0]
        out = subprocess.run([*BENCH, "-n", "-c", "4", "-j", "1", "-T", str(SECS), "--random-seed", str(rnd + 1), "postgres"],
                             check=True, capture_output=True, text=True).stdout
        tps = float(re.search(r"tps = ([\d.]+)", out)[1])
        tx = int(re.search(r"actually processed: (\d+)", out)[1])
        wal = int(db.execute("select pg_wal_lsn_diff(pg_current_wal_lsn(), %s)::bigint", (lsn,)).fetchone()[0])
        row = {"round": rnd + 1, "tps": tps, "tx": tx, "wal_bytes_per_tx": wal / tx}
        if live:
            stop.set()
            t.join()
            live.wait(500)
            truth = [tuple(map(str, r)) for r in db.execute(LIVE).fetchall()]
            if [tuple(r) for r in live.rows] != truth:
                sys.exit("MISMATCH: live rows differ from the table after pgbench")
            row["bodies"] = live.bodies
            live.close()
            live.conn.close()
        db.close()
        res[arm].append(row)
    print(f"round {rnd + 1}: " + "  ".join(f"{k} {res[k][-1]['tps']:.0f}" for k in ARMS), flush=True)
save(OUT, {"seconds": SECS, "fsync": FSYNC, "arms": res})
for k in ARMS:
    v = sorted(x["tps"] for x in res[k])
    print(f"{k:12} median {v[len(v) // 2]:7.0f} TPS  ({v[0]:.0f}-{v[-1]:.0f})")
