"""Synthetic table, seeded updates, the server's digest, and a byte-counting relay."""
import hashlib
import json
import os
import random
import socket
import statistics
import sys
import threading
from pathlib import Path

sys.dont_write_bytecode = True
sys.path[:0] = ["/work/cache/py", str(Path(__file__).parent.parent / "before"), str(Path(__file__).parent.parent / "after")]
import psycopg  # noqa: E402

SOCK = "/tmp/lab/sock"
LISTS, ROWS = 100, 1000  # 100 lists of 1,000 rows; the screen shows list 1
SQL = "select id, title, ver from items where list_id = 1 order by id"


def connect(host=SOCK):
    return psycopg.connect(host=host, user="lab", dbname="postgres", autocommit=True, sslmode="disable", gssencmode="disable")


def reset(db):
    db.execute("drop table if exists items")
    db.execute("create table items (id int primary key, list_id int not null, title text not null, ver int not null)")
    db.execute("insert into items select i, (i - 1) %% %s + 1, rpad('task ' || i || ' rev 0 ', 60, 'x'), 0 "
               "from generate_series(1, %s) i", (LISTS, LISTS * ROWS))
    db.execute("create index items_list on items (list_id, id)")
    db.execute("vacuum analyze items")
    db.execute("checkpoint")


def updates(seed, n, related=True):
    """(id, title, ver) of n updates: to list 1, or to the other 99 lists."""
    rng = random.Random(f"{seed}-{related}")
    for k in range(1, n + 1):
        lst = 1 if related else rng.randrange(2, LISTS + 1)
        i = (rng.randrange(ROWS)) * LISTS + lst
        yield i, f"task {i} rev {k} ".ljust(60, "x"), k


def state_hash(rows):
    h = hashlib.sha256()
    for r in rows:
        h.update("\x1f".join(str(v) for v in r).encode() + b"\n")
    return h.hexdigest()[:16]


def digest(rows):
    """docs/protocol.md "Checking each result": count, XOR / first / last of FNV-1a 64 row hashes."""
    def one(row):
        h = 0xCBF29CE484222325
        for v in row:
            raw = str(v).encode()
            for b in len(raw).to_bytes(4, "little") + raw:
                h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
        return h
    hs = [one(r) for r in rows]
    x = 0
    for h in hs:
        x ^= h
    return f"{len(hs)}:{x:016x}:{hs[0]:016x}:{hs[-1]:016x}"


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, -(-len(xs) * p // 100) - 1))]


def summary(xs):
    return {"n": len(xs), "median": statistics.median(xs), "p99": pct(xs, 99), "min": min(xs), "max": max(xs)}


def save(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1) + "\n")


class Relay:
    """Unix-socket relay in front of the server that counts the bytes it passes each way."""

    def __init__(self):
        self.dir = "/tmp/lab/relay"
        os.makedirs(self.dir, exist_ok=True)
        self.down = self.up = 0
        path = f"{self.dir}/.s.PGSQL.5432"
        if os.path.exists(path):
            os.unlink(path)
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(path)
        self.srv.listen()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            c, _ = self.srv.accept()
            s = socket.socket(socket.AF_UNIX)
            s.connect(f"{SOCK}/.s.PGSQL.5432")
            threading.Thread(target=self._pump, args=(s, c, "down"), daemon=True).start()
            threading.Thread(target=self._pump, args=(c, s, "up"), daemon=True).start()

    def _pump(self, a, b, way):
        while data := a.recv(1 << 18):
            setattr(self, way, getattr(self, way) + len(data))  # one thread per direction
            b.sendall(data)
        b.close()
