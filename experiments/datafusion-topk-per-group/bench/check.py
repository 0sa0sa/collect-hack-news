"""Same answer with the flag off and on? For every condition, run the query in both sessions and count
the rows that appear in only one of the two results (FULL OUTER JOIN on every column), and compare the
row count with one computed independently (sum over groups of min(group size, K)). Fails loudly."""
import sys

from common import GROUPS, K_SWEEP_GROUPS, KS, rows, session, topk_sql

off, on = session(topn=False), session(topn=True)
conds = [("ROW_NUMBER", g, 2) for g in GROUPS] + [("ROW_NUMBER", K_SWEEP_GROUPS, k) for k in KS if k != 2]
conds += [("RANK", K_SWEEP_GROUPS, 2), ("DENSE_RANK", K_SWEEP_GROUPS, 2)]
bad = 0
print(f"{'function':11} {'groups':>9} {'K':>4} {'rows off':>9} {'rows on':>9} {'expected':>9} {'mismatched':>10}")
for fn, g, k in conds:
    sql = topk_sql(g, k, fn)
    on.register_record_batches("off_result", [off.sql(sql).collect()])
    n_off = rows(on.sql("SELECT count(*) FROM off_result").collect())[0][0]
    on.register_record_batches("on_result", [on.sql(sql).collect()])
    n_on = rows(on.sql("SELECT count(*) FROM on_result").collect())[0][0]
    diff = rows(on.sql(
        "SELECT count(*) FROM off_result a FULL OUTER JOIN on_result b "
        "ON a.g = b.g AND a.v = b.v AND a.id = b.id AND a.rn = b.rn WHERE a.id IS NULL OR b.id IS NULL").collect())[0][0]
    # Expected size: ROW_NUMBER keeps min(n, K) rows per group; with unique (v, id) RANK and DENSE_RANK do the same.
    want = rows(on.sql(f"SELECT sum(least(n, {k})) FROM (SELECT count(*) AS n FROM t GROUP BY g{g})").collect())[0][0]
    ok = diff == 0 and n_off == n_on == want
    bad += not ok
    print(f"{fn:11} {g:>9,} {k:>4} {n_off:>9,} {n_on:>9,} {want:>9,} {diff:>10,}{'' if ok else '   <-- MISMATCH'}", flush=True)
    on.deregister_table("off_result")
    on.deregister_table("on_result")
if bad:
    print(f"\n!!! SANITY CHECK FAILED: {bad} condition(s) differ between flag off and on")
    sys.exit(1)
print(f"\nall {len(conds)} conditions: identical rows with the flag off and on (0 mismatched rows)")
