"""Shared by both sides: the input files, the article's claims, and how a claim is checked.

A backend is a function find(src, dst) -> list of Row. src/dst are name fragments (None = any).
Before answers it with SQL over a hand-made flat table (naive.py); after asks ipstory (ipst.py).
The claims and the checking code are the same for both, so a difference comes from the data
each side built, not from how we judge it.
"""
from __future__ import annotations

import hashlib
import json
import re
import statistics
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DATA = Path("/work/cache/data")
RIRS = ["arin", "ripencc", "apnic", "lacnic", "afrinic"]
MANIFEST = Path(__file__).resolve().parent.parent / "data-manifest.json"

_EMAIL = re.compile(r"\S+\x40\S+")  # \x40 is the at sign: registry names can hold mail addresses


def clean_name(text) -> str | None:
    """Organization name as published, minus anything that looks like a mail address."""
    if text is None:
        return None
    t = _EMAIL.sub("", str(text)).replace("\x40", " ").strip()
    return t or None


@dataclass
class Row:
    date: str  # YYYY-MM-DD
    family: str  # ipv4 | ipv6 | asn
    start: int
    end: int
    src: str | None
    dst: str | None
    src_registered: str | None

    @property
    def addresses(self) -> int:
        return self.end - self.start + 1 if self.family == "ipv4" else 0

    @property
    def cidr(self) -> str:
        if self.family == "asn":
            return f"AS{self.start}" if self.start == self.end else f"AS{self.start}-AS{self.end}"
        if self.family != "ipv4":
            return "ipv6"
        n = self.addresses
        if n & (n - 1) == 0 and self.start % n == 0:
            return f"{v4(self.start)}/{32 - n.bit_length() + 1}"
        return f"{v4(self.start)}-{v4(self.end)}"


def v4(n: int) -> str:
    return ".".join(str((n >> s) & 255) for s in (24, 16, 8, 0))


def v4int(text: str) -> int:
    """ARIN pads octets with zeros (148.162.000.000); int() of each octet handles that."""
    a, b, c, d = (int(x) for x in text.strip().split("."))
    return (a << 24) | (b << 16) | (c << 8) | d


def days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- the article's claims (https://quin.fyi/posts/skymall.html) ----

def _on(rows, day, fam="ipv4"):
    return [r for r in rows if r.date == day and r.family == fam]


def check_claims(find) -> list[dict]:
    out = []

    def claim(cid, text, expected, measured):
        out.append({"id": cid, "claim": text, "expected": expected, "measured": measured,
                    "ok": expected == measured})

    enron = _on(find("Enron Gas Services", "Oak Point Partners"), "2018-10-09")
    claim("C01", "Enron Gas Services -> Oak Point, 2018-10-09, 192.189.205.0/24 (256)",
          ["192.189.205.0/24", 256], [enron[0].cidr, enron[0].addresses] if enron else None)
    claim("C02", "that block was first registered 1992-07-30",
          "1992-07-30", (enron[0].src_registered or "")[:10] if enron else None)
    resale = [r for r in find("Oak Point Partners", "22-3791112") if r.family == "ipv4"
              and enron and r.start == enron[0].start]
    claim("C03", "Oak Point resold it 51 days later (to an org named 22-3791112)",
          51, days(enron[0].date, resale[0].date) if enron and resale else None)
    claim("C04", "124 transfers to Oak Point Partners", 124, len(find(None, "Oak Point Partners")))
    sky = _on(find("SKYMALL", "Oak Point Partners"), "2021-05-11")
    claim("C05", "SKYMALL, LLC -> Oak Point, 2021-05-11, 204.48.8.0/21 (2,048)",
          ["204.48.8.0/21", 2048], [sky[0].cidr, sky[0].addresses] if sky else None)
    spx = [r for r in find("Oak Point Partners", "SpaceX Services") if r.family == "ipv4"
           and sky and r.start == sky[0].start and r.end == sky[0].end]
    claim("C06", "Oak Point -> SpaceX Services, 2021-06-28, 48 days later",
          ["2021-06-28", 48], [spx[0].date, days(sky[0].date, spx[0].date)] if sky and spx else None)
    usa = find("US Airways", "American Airlines")
    claim("C07", "US Airways -> American Airlines, 2016-08-22: 162.92.0.0/16 and one AS number",
          [["162.92.0.0/16"], 1], [[r.cidr for r in _on(usa, "2016-08-22")], len(_on(usa, "2016-08-22", "asn"))])
    aa = _on(find("American Airlines", "Sabre"), "2016-05-05")
    claim("C08", "American Airlines -> Sabre, 2016-05-05: 151.193.0.0/16 (before C07)",
          ["151.193.0.0/16"], [r.cidr for r in aa])
    va = find("Virgin America", "Alaska Airlines")
    claim("C09", "Virgin America -> Alaska Airlines: 512 addresses and one AS number",
          [512, 1], [sum(r.addresses for r in va if r.family == "ipv4"), len([r for r in va if r.family == "asn"])])
    toys = _on(find('Toys "R" Us', "Wayne Services Legacy"), "2019-05-08")
    claim("C10", 'Toys "R" Us -> Wayne Services Legacy, 2019-05-08: two /16s',
          2, len([r for r in toys if r.addresses == 65536]))
    wayne = _on(find("Wayne Services Legacy", "Amazon Technologies"), "2019-07-10")
    claim("C11", "Wayne -> Amazon Technologies, 2019-07-10: 162.137.0.0/16 and 206.70.0.0/16",
          ["162.137.0.0/16", "206.70.0.0/16"], sorted(r.cidr for r in wayne))
    tr = [r for r in _on(find(None, "Transform SR Holding"), "2021-02-26")
          if r.src and re.search(r"sears|kmart", r.src, re.I)]
    claim("C12", "Sears/Kmart entities -> Transform SR Holding, 2021-02-26: five /16s",
          5, len([r for r in tr if r.addresses == 65536]))
    tra = _on(find("Transform SR Holding", "Amazon Technologies"), "2021-03-23")
    claim("C13", "Transform -> Amazon Technologies, 2021-03-23: four /16s",
          4, len([r for r in tra if r.addresses == 65536]))
    claim("C14", "Amazon got 393,216 addresses through these two chains",
          393216, sum(r.addresses for r in wayne + tra))
    sr = [r for r in tr if r.cidr == "166.76.0.0/16"]
    claim("C15", "166.76.0.0/16 Sears, Roebuck & Co -> Transform 2021-02-26, registered 1993-11-03",
          ["Sears, Roebuck & Co", "1993-11-03"], [sr[0].src, (sr[0].src_registered or "")[:10]] if sr else None)
    return out


def control(find_range) -> int:
    """192.0.2.0/24 is TEST-NET-1 (RFC 5737), never allocated: any transfer found is a bug."""
    return len(find_range(v4int("192.0.2.0"), v4int("192.0.2.255")))


def holds(find) -> dict:
    """For every IPv4 block Oak Point received: days until Oak Point sent (part of) it on."""
    got = [r for r in find(None, "Oak Point Partners") if r.family == "ipv4"]
    sent = [r for r in find("Oak Point Partners", None) if r.family == "ipv4"]
    held, never = [], 0
    for r in got:
        later = [s for s in sent if s.start <= r.end and s.end >= r.start and s.date >= r.date]
        if later:
            held.append(days(r.date, min(s.date for s in later)))
        else:
            never += 1
    held.sort()
    q = statistics.quantiles(held, n=4) if len(held) >= 2 else [None] * 3
    return {"received_ipv4": len(got), "resold": len(held), "not_resold": never,
            "median_days": statistics.median(held) if held else None, "q1_days": q[0], "q3_days": q[2],
            "min_days": held[0] if held else None, "max_days": held[-1] if held else None,
            "within_60_days": sum(1 for d in held if d <= 60), "days": held}


def summary(xs: list[float]) -> dict:
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs), "n": len(xs), "runs": xs}


def write(path: str, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {path}")


def print_claims(rows: list[dict]) -> None:
    for c in rows:
        print(f"{c['id']} {'OK  ' if c['ok'] else 'DIFF'} {c['claim']}")
        if not c["ok"]:
            print(f"      expected {c['expected']}  measured {c['measured']}")
    print(f"{sum(c['ok'] for c in rows)}/{len(rows)} claims match")
