"""Show the physical plan of the top-2-per-group query and check which operator runs it."""
from common import FLAG, die, rows, session, topk_sql, topn_arg

topn = topn_arg()
ctx = session(topn)
for name, value in rows(ctx.sql("SELECT name, value FROM information_schema.df_settings WHERE name IN "
                             f"('{FLAG}', 'datafusion.execution.target_partitions')").collect()):
    print(f"{name} = {value}")
plan = ctx.sql("EXPLAIN " + topk_sql(10_000, 2)).collect()[0]
text = plan.column(1).to_pylist()[-1]
for line in text.splitlines():
    print(line[:118] + (" ..." if len(line) > 118 else ""))
has_topk, has_sort = "PartitionedTopKExec" in text, "SortExec" in text
print(f"\nPartitionedTopKExec: {'yes' if has_topk else 'no'}   SortExec: {'yes' if has_sort else 'no'}")
if topn and (not has_topk or has_sort):
    die("the flag is on but the plan does not use PartitionedTopKExec without a sort")
if not topn and (has_topk or not has_sort):
    die("the flag is off but the plan is not the sort-based one")
