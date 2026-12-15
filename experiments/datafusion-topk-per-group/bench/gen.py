"""Write the synthetic table with DataFusion itself: ROWS rows, one group column per group count.

id   1..ROWS (unique; also the tie-breaker in ORDER BY v DESC, id)
v    a pseudo-random value from id (the "revenue" to rank by)
gN   a pseudo-random group in [0, N) for N in GROUPS
"""
import os
import time

from common import DATA, GROUPS, ROWS, die, rows, session
from datafusion import SessionContext

os.makedirs(os.path.dirname(DATA), exist_ok=True)
gcols = ", ".join(f"((value * 40503 + 12345) % 2147483647) % {n} AS g{n}" for n in GROUPS)
t0 = time.perf_counter()
SessionContext().sql(
    f"COPY (SELECT value AS id, (value * 2654435761) % 4294967291 AS v, {gcols} "
    f"FROM generate_series(1, {ROWS})) TO '{DATA}' STORED AS PARQUET").collect()
print(f"wrote {DATA}: {os.path.getsize(DATA) / 1e6:.1f} MB in {time.perf_counter() - t0:.1f} s")

ctx = session(topn=False)
counts = ", ".join(f"count(DISTINCT g{n})" for n in GROUPS)
got = rows(ctx.sql(f"SELECT count(*), count(DISTINCT id), {counts} FROM t").collect())[0]
print(f"rows={got[0]:,}  distinct id={got[1]:,}")
for n, d in zip(GROUPS, got[2:]):
    print(f"  g{n:<8} distinct groups={d:>9,}  rows/group~{ROWS // n:,}")
if got[0] != ROWS or got[1] != ROWS:
    die(f"expected {ROWS} unique rows, got {got[:2]}")
if list(got[2:]) != GROUPS:
    die(f"distinct groups {list(got[2:])} != {GROUPS}")
h = rows(ctx.sql("SELECT md5(string_agg(concat(id, ':', v, ':', g100), ',' ORDER BY id)) FROM t WHERE id <= 100000").collect())[0][0]
print(f"data fingerprint (md5 of the first 100,000 rows): {h[:16]}")
