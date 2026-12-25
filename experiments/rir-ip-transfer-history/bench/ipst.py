"""After: ipstory (github.com/trypsynth/ipstory, pinned commit, standard library only), fed the
same five files from disk instead of its own downloader: ingest.import_snapshot per file, then
`ipstory rebuild` (reconciles the two reports of an inter-registry transfer into one).
Questions go through its CLI (`transfers --from/--to --match words --json`, `history --json`),
called in-process so the timing is the query, not Python start-up.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, "/work/cache/ipstory/src")
from ipstory import cli, db, ingest, sources  # noqa: E402
from ipstory.resources import parse_resource  # noqa: E402

from common import DATA, RIRS, Row, clean_name  # noqa: E402


def build(path: str) -> int:
    p = Path(path)
    for f in (p, Path(path + "-wal"), Path(path + "-shm")):
        f.unlink(missing_ok=True)
    con = db.connect(p)
    for rir in RIRS:
        body = (DATA / f"{rir}.json").read_bytes()
        produced, _ = sources.load_transfer_file(body)
        ingest.import_snapshot(con, rir, body, sources.TRANSFER_URLS[rir], produced.isoformat())
    con.close()
    with contextlib.redirect_stderr(io.StringIO()):
        if cli.main(["rebuild", "--db", path]) != 0:
            raise SystemExit("ipstory rebuild failed")
    con = db.connect(p)
    n = con.execute("SELECT count(*) FROM transfers").fetchone()[0]
    con.close()
    return n


def open_db(path: str):
    return path


def call(path: str, *argv: str) -> dict:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main([*argv, "--json", "--db", path])
    if rc != 0:
        if "No published organization name matches" in err.getvalue():
            return {"transfers": []}
        raise SystemExit(f"ipstory {argv[0]} failed: {err.getvalue().strip()[:200]}")
    return json.loads(out.getvalue())


def _row(t: dict) -> Row:
    res = parse_resource(t["resource"])
    return Row(t["date"], t["family"], res.start, res.end, clean_name(t.get("source")), clean_name(t.get("recipient")),
               t.get("source_registered"))


def find(path, src, dst) -> list[Row]:
    argv = ["transfers", "--match", "words", "--limit", "100000"]
    if src:
        argv += ["--from", src]
    if dst:
        argv += ["--to", dst]
    return [_row(t) for t in call(path, *argv)["transfers"] if t["family"] != "ipv6"]


def find_range(path, start, end) -> list[Row]:
    from common import v4
    d = call(path, "transfers", "--within", f"{v4(start)}-{v4(end)}", "--limit", "100000")
    return [_row(t) for t in d["transfers"]]


def totals(path) -> dict:
    con = db.connect(Path(path))
    n, v4n, addr, inter = con.execute(
        "SELECT count(*), sum(family=4), sum(addresses), sum(inter_rir) FROM transfers").fetchone()
    both = con.execute("SELECT count(*) FROM transfers WHERE reported_by='both'").fetchone()[0]
    claims = con.execute("SELECT count(*) FROM claims WHERE current=1").fetchone()[0]
    con.close()
    return {"rows": n, "ipv4_rows": v4n, "ipv4_addresses": addr, "inter_rir_rows": inter,
            "reported_by_both": both, "registry_claims": claims}
