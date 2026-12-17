"""measure.py bytes|stream --client poll|kyber [--interval ms] --out file.json

bytes : one update at a time, 1,000 per set. Poll side refetches exactly once per update (its best case).
        Counts what the server sent, on the wire, through a relay.
stream: a separate writer process commits every 5-15 ms: 1,000 updates to list 1, then 1,000 to other lists.
        Latency = first moment the reader holds that version (or a newer one of the same row) minus the moment
        the writer sent the UPDATE, and minus the moment its commit was acknowledged.
Every set ends by comparing the reader's rows with a fresh SELECT; a mismatch exits 1.
"""
import argparse
import json
import multiprocessing as mp
import random
import sys
import time

from common import SQL, Relay, connect, digest, reset, save, state_hash, summary, updates
from live import Live
from poll import Poll

UPD = "update items set title = %s, ver = %s where id = %s"


def server_stats(db):
    return json.loads(db.execute("select kyber.server()").fetchone()[0])


def check(db, reader, rows, label):
    truth = db.execute(SQL).fetchall()
    want, got = state_hash(truth), state_hash(rows)
    ok = want == got and len(truth) == 1000
    if isinstance(reader, Live):
        ok = ok and reader.digest == digest(reader.rows)
    if not ok:
        sys.exit(f"MISMATCH in {label}: table {want}, client {got}")
    return want


def make(a, host=None):
    conn = connect(host) if host else connect()
    return Live(conn, SQL) if a.client == "kyber" else Poll(conn, SQL, a.interval / 1000)


def run_bytes(a):
    sets, relay = [], Relay()
    with connect() as db:
        for s in range(1, a.sets + 1):
            reset(db)
            r = make(a, relay.dir)
            rows = list(r.first())
            time.sleep(0.2)
            first = relay.down
            for i, title, k in updates(s, a.n):
                db.execute(UPD, (title, k, i))
                if a.client == "poll":
                    rows = r.refetch()
                else:
                    while not any(int(x[0]) == i and int(x[2]) == k for x in r.wait()):
                        pass
                    rows = r.rows
            time.sleep(0.05)
            h = check(db, r, rows, f"bytes set {s}")
            sets.append({"set": s, "updates": a.n, "down_bytes": relay.down - first,
                         "bytes_per_update": (relay.down - first) / a.n, "hash": h})
            print(f"set {s}: {sets[-1]['bytes_per_update'] / 1000:8.3f} KB/update   rows match {h}", flush=True)
            if a.client == "kyber":
                r.close()
            r.conn.close()
            relay.down = 0
    save(a.out, {"client": a.client, "sets": sets, "kb_per_update": summary([x["bytes_per_update"] / 1000 for x in sets])})


def writer(seed, n, related, pipe):
    pace = random.Random(f"pace-{seed}-{related}")
    log = []
    with connect() as db:
        db.execute("select 1")
        pipe.recv()
        at = time.monotonic()
        for i, title, k in updates(seed, n, related):
            at += pace.uniform(0.005, 0.015)
            time.sleep(max(0, at - time.monotonic()))
            t0 = time.monotonic()
            db.execute(UPD, (title, k, i))
            log.append((i, k, t0, time.monotonic()))
    pipe.send(log)


def phase(r, seed, n, related, seen):
    """Run one writer; return (writer log, first-seen time per (id, ver), refetches finished and
    deliveries received between the first and the last write)."""
    here, there = mp.Pipe()
    p = mp.Process(target=writer, args=(seed, n, related, there))
    p.start()
    time.sleep(0.3)
    arrivals, log, t_end, stamps = [], None, None, []
    body0 = getattr(r, "bodies", 0)
    here.send("go")
    while True:
        got = r.wait()
        t = time.monotonic()
        stamps.append((t, getattr(r, "bodies", 0)))
        for x in got:
            i, v = int(x[0]), int(x[2])
            if seen.get(i, 0) != v:
                seen[i] = v
                arrivals.append((i, v, t))
        if log is None and here.poll():
            log = here.recv()
            t_end = t
        elif log is not None and t - t_end > 0.35:  # two more ticks of the slowest poll, or a quiet Kyber
            break
    p.join()
    inside = [x for x in stamps if log[0][2] <= x[0] <= log[-1][3]]
    reads = len(inside) if isinstance(r, Poll) else 0
    return log, arrivals, reads, stamps[-1][1] - body0


def latencies(log, arrivals):
    by_id = {}
    for i, v, t in arrivals:
        by_id.setdefault(i, []).append((v, t))
    send, ack = [], []
    for i, k, t0, t1 in log:
        t = min((t for v, t in by_id.get(i, []) if v >= k), default=None)
        if t is None:
            sys.exit(f"LOST UPDATE: row {i} version {k} never reached the client")
        send.append((t - t0) * 1000)
        ack.append((t - t1) * 1000)
    return send, ack


def run_stream(a):
    sets = []
    with connect() as db:
        for s in range(1, a.sets + 1):
            reset(db)
            r = make(a)
            rows = r.first()
            seen = {int(x[0]): int(x[2]) for x in rows}
            s0 = server_stats(db) if a.client == "kyber" else None
            r.next_at = time.monotonic()
            log, arr, reads, bodies = phase(r, s, a.n, True, seen)
            send, ack = latencies(log, arr)
            h1 = check(db, r, r.rows if a.client == "kyber" else r.refetch(), f"set {s} related")
            s1 = server_stats(db) if a.client == "kyber" else None
            r.next_at = time.monotonic()
            _, arr2, reads2, bodies2 = phase(r, s, a.n, False, seen)
            if arr2:
                sys.exit("unrelated updates changed the list")
            h2 = check(db, r, r.rows if a.client == "kyber" else r.refetch(), f"set {s} unrelated")
            s2 = server_stats(db) if a.client == "kyber" else None
            row = {"set": s, "updates": a.n, "send_ms": send, "ack_ms": ack, "send": summary(send), "ack": summary(ack),
                   "write_ms": summary([(t1 - t0) * 1000 for _, _, t0, t1 in log]),
                   "reads_related": reads, "reads_unrelated": reads2, "bodies_related": bodies, "bodies_unrelated": bodies2,
                   "hash_related": h1, "hash_final": h2}
            if a.client == "kyber":
                keys = ("reruns", "probes", "deltas", "delta_checks", "checks", "scrubs", "delta_mismatches", "batches")
                row["server_related"] = {k: s1[k] - s0[k] for k in keys if k in s0}
                row["server_unrelated"] = {k: s2[k] - s1[k] for k in keys if k in s0}
                r.close()
            r.conn.close()
            sets.append(row)
            runs = row["server_unrelated"]["reruns"] if a.client == "kyber" else reads2
            print(f"set {s}: median {row['send']['median']:7.2f} ms  p99 {row['send']['p99']:7.2f} ms | "
                  f"1,000 unrelated -> {runs} full runs, {bodies2} deliveries | match {h2}", flush=True)
    allv = [v for x in sets for v in x["send_ms"]]
    save(a.out, {"client": a.client, "interval_ms": a.interval, "sets": sets, "pooled_send": summary(allv),
                 "pooled_ack": summary([v for x in sets for v in x["ack_ms"]])})
    print(f"all {len(allv)}: median {summary(allv)['median']:.2f} ms, p99 {summary(allv)['p99']:.2f} ms")


p = argparse.ArgumentParser()
p.add_argument("what", choices=["bytes", "stream"])
p.add_argument("--client", choices=["poll", "kyber"], required=True)
p.add_argument("--interval", type=float, default=100)
p.add_argument("--sets", type=int, default=5)
p.add_argument("-n", type=int, default=1000)
p.add_argument("--out", required=True)
a = p.parse_args()
(run_bytes if a.what == "bytes" else run_stream)(a)
