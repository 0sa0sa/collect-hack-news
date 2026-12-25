"""Before: the usual way. Read the five JSON files, flatten every published record into one
SQLite table (one row per transferred range), and answer questions with LIKE and range SQL.
No reconciliation: a transfer between two registries is reported by both and stays two rows.
Only names, countries, dates and ranges are kept; mail-address-like text is dropped.
"""
from __future__ import annotations

import ipaddress
import json
import sqlite3

from common import DATA, RIRS, Row, clean_name, v4int

FAM = {"ip4nets": "ipv4", "ip6nets": "ipv6", "asns": "asn"}
SCHEMA = """CREATE TABLE t (rir TEXT, date TEXT, type TEXT, family TEXT, start INTEGER, end INTEGER,
  v6 TEXT, src TEXT, dst TEXT, src_rir TEXT, dst_rir TEXT, src_cc TEXT, dst_cc TEXT, src_registered TEXT);"""


def _items(groups):
    for g in groups if isinstance(groups, list) else [groups]:
        yield from (g or {}).get("transfer_set") or ()


def build(path: str) -> int:
    con = sqlite3.connect(path)
    con.executescript("DROP TABLE IF EXISTS t;" + SCHEMA)
    rows = []
    for rir in RIRS:
        doc = json.loads((DATA / f"{rir}.json").read_bytes().decode("utf-8-sig"))
        for rec in doc["transfers"]:
            src, dst = rec.get("source_organization") or {}, rec.get("recipient_organization") or {}
            base = (rir, rec["transfer_date"][:10], str(rec["type"]))
            tail = (clean_name(src.get("name")), clean_name(dst.get("name")), rec.get("source_rir"),
                    rec.get("recipient_rir"), src.get("country_code"), dst.get("country_code"),
                    (rec.get("source_registration_date") or "")[:10] or None)
            for key, fam in FAM.items():
                for it in _items(rec.get(key) or []):
                    a, b = it.get("start_address", it.get("start")), it.get("end_address", it.get("end"))
                    if a in (None, "") or b in (None, ""):
                        continue
                    if fam == "ipv4":
                        rows.append(base + (fam, v4int(a), v4int(b), None) + tail)
                    elif fam == "asn":
                        rows.append(base + (fam, int(a), int(b), None) + tail)
                    else:
                        rows.append(base + (fam, None, None, f"{ipaddress.ip_address(a)}-{ipaddress.ip_address(b)}") + tail)
    con.executemany("INSERT INTO t VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.execute("CREATE INDEX t_range ON t (family, start)")
    con.commit()
    con.close()
    return len(rows)


def open_db(path: str):
    return sqlite3.connect(path)


COLS = "date, family, start, end, src, dst, src_registered"


def _rows(cur) -> list[Row]:
    return [Row(*r) for r in cur]


def find(con, src, dst) -> list[Row]:
    sql, args = f"SELECT {COLS} FROM t WHERE family != 'ipv6'", []
    for col, val in (("src", src), ("dst", dst)):
        if val:
            sql += f" AND {col} LIKE ?"
            args.append(f"%{val}%")
    return _rows(con.execute(sql, args))


def find_range(con, start, end) -> list[Row]:
    return _rows(con.execute(f"SELECT {COLS} FROM t WHERE family = 'ipv4' AND start <= ? AND end >= ? ORDER BY date",
                             (end, start)))


def totals(con) -> dict:
    n, v4n, addr, inter = con.execute(
        "SELECT count(*), sum(family='ipv4'), sum(CASE WHEN family='ipv4' THEN end-start+1 END),"
        " sum(upper(replace(replace(src_rir,' ',''),'_','')) != upper(replace(replace(dst_rir,' ',''),'_','')))"
        " FROM t").fetchone()
    return {"rows": n, "ipv4_rows": v4n, "ipv4_addresses": addr, "inter_rir_rows": inter}
