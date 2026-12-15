"""Shared pieces: the data file, the session (Top-K per group on or off) and the queries."""
import os
import sys

from datafusion import SessionConfig, SessionContext

DATA = "/tmp/topk-data/t.parquet"
ROWS = int(os.environ.get("TOPK_ROWS", 5_000_000))  # the article used 10 M; halved to fit 2 GB (TOPK_ROWS: smoke tests only)
GROUPS = [100, 1_000, 10_000, 100_000, 1_000_000]
KS = [1, 2, 10, 100]                    # K sweep at K_SWEEP_GROUPS groups
K_SWEEP_GROUPS = 10_000
FLAG = "datafusion.optimizer.enable_window_topn"


def session(topn: bool) -> SessionContext:
    cfg = SessionConfig().with_information_schema(True).set(FLAG, "true" if topn else "false")
    ctx = SessionContext(cfg)
    ctx.register_parquet("t", DATA)
    return ctx


def topk_sql(groups: int, k: int, fn: str = "ROW_NUMBER") -> str:
    g = f"g{groups}"
    return (f"SELECT {g} AS g, v, id, rn FROM ("
            f"SELECT {g}, v, id, {fn}() OVER (PARTITION BY {g} ORDER BY v DESC, id) AS rn FROM t"
            f") WHERE rn <= {k}")


def control_sql() -> str:
    """Not a window query: the flag must not change its plan or its speed."""
    return f"SELECT g{K_SWEEP_GROUPS} AS g, max(v) AS v, count(*) AS n FROM t GROUP BY g{K_SWEEP_GROUPS}"


def rows(batches) -> list[tuple]:
    """Small results only (sanity checks)."""
    out = []
    for b in batches:
        cols = [c.to_pylist() for c in b.columns]
        out.extend(zip(*cols))
    return sorted(out)


def fingerprint(ctx: SessionContext, sql: str) -> tuple[int, str]:
    """Row count and md5 of the whole result in a fixed order (g, rn, id), computed by DataFusion."""
    fp = (f"SELECT count(*) AS n, md5(string_agg(concat(g, ':', v, ':', id, ':', rn), ',' ORDER BY g, rn, id)) AS h "
          f"FROM ({sql})")
    n, h = rows(ctx.sql(fp).collect())[0]
    return n, h[:16]


def topn_arg() -> bool:
    if "--topn" not in sys.argv:
        sys.exit("usage: ... --topn on|off")
    v = sys.argv[sys.argv.index("--topn") + 1]
    if v not in ("on", "off"):
        sys.exit(f"--topn must be on or off, got {v!r}")
    return v == "on"


def die(msg: str) -> None:
    print(f"\n!!! SANITY CHECK FAILED: {msg}", flush=True)
    sys.exit(1)


if not os.path.exists(DATA) and os.path.basename(sys.argv[0]) != "gen.py":
    die(f"{DATA} is missing: run gen.py first")
