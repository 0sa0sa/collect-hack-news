"""One query in a fresh process (for peak RSS): python3 one.py --topn on|off --groups G --k K  (K=0: no query)."""
import sys

from common import session, topk_sql, topn_arg

topn = topn_arg()
g = int(sys.argv[sys.argv.index("--groups") + 1])
k = int(sys.argv[sys.argv.index("--k") + 1])
ctx = session(topn)
n = sum(b.num_rows for b in ctx.sql(topk_sql(g, k) if k else "SELECT 1").collect())
print(n)
