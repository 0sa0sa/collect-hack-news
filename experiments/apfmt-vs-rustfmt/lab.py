"""apfmt vs rustfmt on the same pinned crates. Sub-commands are the steps of steps.toml.

  prep                     /tmp/lab/in/{orig,flat}/<crate>: the files as published, and with the layout destroyed
  cases <tool>             the 50 hand-written comment positions (cases.rs)
  format <tool>            every .rs file through the tool, twice: lines, over-wide lines, warnings, stability
  check <tool>             code and comments against the input, with our own lexer (rslex.py)
  compiles <tool>          `cargo check` of the formatted crates
  time <side> <arm> ...    wall time of the cargo commands, interleaved
  compare                  the two tools' outputs against each other
"""
import difflib
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rslex import comments, flatten, lex, lost, tokens

HERE = Path(__file__).resolve().parent
SRC, LAB = Path("/work/cache/src"), Path("/tmp/lab")
CRATES = ["ripgrep", "serde", "tokio"]
EDITION = {"ripgrep": "2024", "serde": "2021", "tokio": "2021"}  # from each Cargo.toml
CHECK = {"ripgrep": ["--workspace", "--lib", "--bins", "--tests"],
         "serde": ["-p", "serde", "-p", "serde_core", "-p", "serde_derive"],
         "tokio": ["-p", "tokio", "--features", "full", "--all-targets"]}
WIDTH = 100
QUIET = dict(os.environ, CARGO_TERM_COLOR="never", CLICOLOR_FORCE="0")


def save(tool: str, name: str, obj) -> None:
    p = HERE / "results" / tool / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): p.read_bytes().decode() for p in sorted(root.rglob("*.rs"))}


def sources(crate: str) -> dict[str, str]:
    """Every .rs file of the repository once (two directories of serde are symlinks to others)."""
    root = SRC / crate
    return {f"{crate}/{p.relative_to(root)}": p.read_bytes().decode()
            for p in sorted(root.rglob("*.rs")) if ".git/" not in str(p) and not p.is_symlink()
            and p.resolve() == p.absolute()}


def prep() -> None:
    """Write both inputs: the files as published (orig) and with their layout destroyed (flat)."""
    for crate in CRATES:
        o = sources(crate)
        f = {p: flatten(s) for p, s in o.items()}
        for p in o:
            assert tokens(o[p]) == tokens(f[p]) and comments(o[p]) == comments(f[p]), p
        for kind, files in (("orig", o), ("flat", f)):
            for p, s in files.items():
                dst = LAB / "in" / kind / p
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(s.encode())
        print(f"{crate:8} {len(o):4} files  orig {nl(o):7,} lines  -> flat {nl(f):7,}"
              f"  comments {sum(len(comments(s)) for s in o.values()):6,}")


def nl(files: dict[str, str]) -> int:
    return sum(s.count("\n") for s in files.values())


def one(tool: str, edition: str, src: str) -> tuple[int, str, str]:
    """One file through stdin, so that neither tool follows `mod` and both see the same config."""
    cmd = {"rustfmt": ["rustfmt", "--edition", edition, "--config-path", str(HERE / "rustfmt.toml")],
           "apfmt": ["apfmt", "--edition", edition, "--config-path", str(HERE / "rustfmt.toml")]}[tool]
    r = subprocess.run(cmd, input=src.encode(), env=QUIET, capture_output=True, timeout=120)
    return r.returncode, r.stdout.decode(), r.stderr.decode()


def code_wide(src: str) -> int:
    """Over-wide lines without any string or comment: a formatter had a place to break them."""
    n, line, has = 0, "", False
    for k, t in lex(src) + [("ws", "\n")]:
        sticky = k in ("line", "block", "raw", "str")
        has = has or sticky
        for i, part in enumerate(t.split("\n")):
            if i:
                n += len(line) > WIDTH and not has
                line, has = "", sticky
            line += part
    return n


def fmt(tool: str) -> None:
    rows = []
    for kind in ("orig", "flat"):
        for crate in CRATES:
            files = {str(p.relative_to(LAB / "in" / kind)): p.read_bytes().decode()
                     for p in sorted((LAB / "in" / kind / crate).rglob("*.rs"))}
            with ThreadPoolExecutor(2) as pool:
                r1 = dict(zip(files, pool.map(lambda s: one(tool, EDITION[crate], s), files.values())))
                ok = {p: r[1] for p, r in r1.items() if r[0] == 0}
                r2 = dict(zip(ok, pool.map(lambda s: one(tool, EDITION[crate], s), ok.values())))
            for p, s in ok.items():
                dst = LAB / tool / kind / p
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(s.encode())
            long = [l for s in ok.values() for l in s.split("\n") if len(l) > WIDTH]
            row = {"set": kind, "crate": crate, "files": len(files), "failed": {p: r[2][:300] for p, r in r1.items() if r[0]},
                   "changed": sum(ok[p] != files[p] for p in ok), "lines_in": nl(files), "lines": nl(ok),
                   "wide_in": sum(len(l) > WIDTH for s in files.values() for l in s.split("\n")),
                   "wide": len(long), "wide_code": sum(map(code_wide, ok.values())), "wide_chars": sum(map(len, long)),
                   "warnings": [f"{p}:{l}" for p, r in r1.items() if r[0] == 0 for l in r[2].splitlines() if l.strip()],
                   "unstable": [p for p in ok if r2[p][1] != ok[p]]}
            rows.append(row)
            print(f"{kind} {crate:8} lines {row['lines']:7,}  over {WIDTH} cols {row['wide']:4}"
                  f"  warnings {len(row['warnings']):2}  failed {len(row['failed'])}  2nd run changed {len(row['unstable'])}", flush=True)
    for crate in CRATES:  # does the result depend on how the input was laid out?
        a, b = ({p.relative_to(LAB / tool / kind): p.read_bytes() for p in (LAB / tool / kind / crate).rglob("*.rs")}
                for kind in ("orig", "flat"))
        same = sum(a[p] == b[p] for p in a)
        next(r for r in rows if r["set"] == "flat" and r["crate"] == crate)["same_as_orig"] = same
        print(f"{crate:8} same output from orig and flat input: {same}/{len(a)} files")
    save(tool, "format", rows)
    if any(r["failed"] for r in rows):
        sys.exit("FORMAT FAILED on some files")


def load_cases() -> list[dict]:
    out = []
    for part in (HERE / "cases.rs").read_text().split("//# ")[1:]:
        head, code = part.split("\n", 1)
        group, n, title = head.split(" ", 2)
        out.append({"id": f"{group}-{n}", "group": group, "title": title, "code": code})
    return out


def sloppy(src: str) -> bool:
    """A comma glued to the next token: the input has one in every case, formatted code has none."""
    ks = [(k, t) for k, t in lex(src)]
    return any(t == "," and n[0] != "ws" and n[1] not in ")]}>|" for (_, t), n in zip(ks, ks[1:]))


def cases(tool: str) -> None:
    rows = []
    for c in load_cases():
        assert sloppy(c["code"]), c["id"]
        code, out, err = one(tool, "2024", c["code"])
        want = comments(c["code"])
        gone = sum(lost(want, comments(out)).values()) if code == 0 else None
        code2, out2, _ = one(tool, "2024", out) if code == 0 else (1, "", "")
        rows.append({**c, "exit": code, "out": out, "stderr": err, "comments": len(want), "lost": gone,
                     "unformatted": code == 0 and sloppy(out), "warned": bool(err.strip()), "stable": out2 == out,
                     "same_code": code == 0 and canon(out) == canon(c["code"])})
    assert len(rows) == 50
    for group in dict.fromkeys(r["group"] for r in rows):
        g = [r for r in rows if r["group"] == group]
        marks = " ".join("DROP" if r["lost"] else "fail" if r["exit"] else "asis" if r["unformatted"] else " ok " for r in g)
        print(f"{group:12} {marks}")
    total = sum(r["comments"] for r in rows)
    print("(ok = formatted, all comments kept / DROP = a comment is gone / asis = code copied unformatted)")
    print(f"{tool}: comments kept {total - sum(r['lost'] or 0 for r in rows)}/{total}")
    print(f"  cases that lost a comment {sum(bool(r['lost']) for r in rows)}/50")
    print(f"  cases left unformatted    {sum(r['unformatted'] for r in rows)}/50"
          f"  (with a warning: {sum(r['unformatted'] and r['warned'] for r in rows)})")
    print(f"  errors {sum(r['exit'] != 0 for r in rows)}")
    save(tool, "cases", rows)


def groups(toks: list[str]) -> list:
    """Tokens as nested lists: ["{", ...]."""
    root, stack = [""], []
    cur = root
    for t in toks:
        if t in ("(", "[", "{"):
            new = [t]
            cur.append(new)
            stack.append(cur)
            cur = new
        elif t in (")", "]", "}"):
            cur = stack.pop()
        else:
            cur.append(t)
    return root


def canon_use(seq: list) -> list:
    """use a::{b, a}: the names sorted, a single name without braces."""
    out = []
    for x in seq:
        if isinstance(x, list):
            parts, cur = [], []
            for y in x[1:] + [","]:
                if y == ",":
                    if cur:
                        parts.append(canon_use(cur))
                    cur = []
                else:
                    cur.append(y)
            parts.sort(key=repr)
            out += parts[0] if len(parts) == 1 and parts[0] != ["self"] else [["{", *parts]]
        else:
            out.append(x)
    return out


def canon_seq(seq: list) -> list:
    """What both formatters are allowed to change, put into one form: see canon()."""
    out = [seq[0]]
    body = seq[1:]
    for i, x in enumerate(body):
        prev = out[-1]
        nxt = body[i + 1] if i + 1 < len(body) else None
        if isinstance(x, list):
            y = canon_seq(x)
            arm = len(out) > 1 and prev == ">" and out[-2] == "="
            if x[0] == "{" and (arm or prev == "|") and len(y) > 1 and ";" not in y:
                out += y[1:]  # `|x| { e }` and `=> { e }` are `|x| e` and `=> e,`
            else:
                out.append(y)
            if arm and nxt not in (None, ",", ";", ".", "?"):
                out.append(",")
        elif x == "," and (nxt is None or nxt in (">", "|") or isinstance(nxt, list) and nxt[0] == "{" and "where" in out):
            continue
        else:
            out.append(x)
    # runs of `use ...;` / `mod x;` / `extern crate x;` are sorted
    stmts, cur = [], []
    for x in out[1:]:
        cur.append(x)
        if x == ";" or isinstance(x, list) and (x[0] == "{" and "use" not in cur or cur[:2] == ["#", "!"]):
            stmts.append(cur)
            cur = []
    stmts.append(cur)
    flat, run = [], []

    def movable(st):
        words = [x for x in st if isinstance(x, str)]
        return words[-1:] == [";"] and ("use" in words or "mod" in words or words[:2] == ["extern", "crate"])
    for st in stmts + [None]:
        if st is not None and movable(st):
            run.append(canon_use(st) if "use" in st else st)
            continue
        for r in sorted(run, key=repr):
            flat += r
        run = []
        flat += st or []
    while flat and flat[-1] in (";", ","):
        flat.pop()
    return [seq[0], *flat]


def canon(src: str) -> list:
    """Token tree with the allowed differences removed: trailing commas, `;` before `}`, the braces around a
    single-expression closure body or match arm, and the order inside a run of use/mod declarations."""
    return canon_seq(groups(tokens(src)))


def flat_tokens(node: list) -> list[str]:
    out = [node[0]]
    for x in node[1:]:
        out += flat_tokens(x) if isinstance(x, list) else [x]
    return out + [{"(": ")", "[": "]", "{": "}"}.get(node[0], "")]


def first_diff(a: list, b: list) -> str:
    fa, fb = flat_tokens(a), flat_tokens(b)
    i = next((i for i, (x, y) in enumerate(zip(fa, fb)) if x != y), min(len(fa), len(fb)))
    return f"{' '.join(fa[max(0, i - 12):i + 8])!r} => {' '.join(fb[max(0, i - 12):i + 8])!r}"


def last_semis(src: str) -> int:
    t = tokens(src)
    return sum(x == ";" and y == "}" for x, y in zip(t, t[1:]))


def check(tool: str) -> None:
    rng, rows, bad = random.Random(1), [], 0
    for kind in ("orig", "flat"):
        for crate in CRATES:
            row = {"set": kind, "crate": crate, "files": 0, "comments": 0, "comments_lost": 0, "comments_added": 0,
                   "tokens": 0, "same_tokens": 0, "same_code": 0, "semis_added": 0, "differ": {}, "mutants": 0, "mutants_caught": 0}
            for p in sorted((LAB / tool / kind / crate).rglob("*.rs")):
                rel = str(p.relative_to(LAB / tool / kind))
                a, b = (LAB / "in" / kind / rel).read_bytes().decode(), p.read_bytes().decode()
                ca, cb, ta, tb = comments(a), comments(b), tokens(a), tokens(b)
                row["files"] += 1
                row["comments"] += len(ca)
                row["comments_lost"] += sum(lost(ca, cb).values())
                row["comments_added"] += sum(lost(cb, ca).values())
                row["tokens"] += len(ta)
                row["same_tokens"] += ta == tb
                row["semis_added"] += last_semis(b) - last_semis(a)
                ka, kb = canon(a), canon(b)
                if ka == kb:
                    row["same_code"] += 1
                else:
                    row["differ"][rel] = first_diff(ka, kb)
                # Does the check notice a real change? Drop one random token (not , ; or a bracket).
                at = [i for i, t in enumerate(tb) if t not in (",", ";", "(", ")", "[", "]", "{", "}")]
                if at:
                    i = rng.choice(at)
                    row["mutants"] += 1
                    row["mutants_caught"] += canon_seq(groups(tb[:i] + tb[i + 1:])) != kb
            rows.append(row)
            print(f"{kind} {crate:8} comments {row['comments']:6,} lost {row['comments_lost']}"
                  f"  same code {row['same_code']:3}/{row['files']:3} files"
                  f"  (control: {row['mutants_caught']:3}/{row['mutants']:3} edits caught)", flush=True)
            for f, d in list(row["differ"].items())[:12]:
                print("   differs:", f, d[:260])
    save(tool, "check", rows)
    if any(r["same_code"] != r["files"] or r["mutants_caught"] != r["mutants"] or r["comments_lost"] for r in rows):
        sys.exit("CHECK FAILED: code or comments changed, or the control was missed")


def compiles(tool: str) -> None:
    """`cargo check` of the repositories with every .rs file replaced by its formatted version."""
    rows = []
    for crate in CRATES:
        dst = Path(f"/tmp/compile-{tool}") / crate
        shutil.copytree(SRC / crate, dst, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        for p in (LAB / tool / "orig" / crate).rglob("*.rs"):
            (dst / p.relative_to(LAB / tool / "orig" / crate)).write_bytes(p.read_bytes())
        t0 = time.monotonic()
        r = subprocess.run(["cargo", "check", "--locked", "--offline", *CHECK[crate]], cwd=dst, capture_output=True,
                           text=True, env=dict(QUIET, CARGO_TARGET_DIR=f"/tmp/target-{crate}"))
        errors = [l for l in r.stderr.splitlines() if l.startswith("error")]
        rows.append({"crate": crate, "args": CHECK[crate], "exit": r.returncode, "errors": errors[:20], "s": time.monotonic() - t0})
        print(f"{crate:8} cargo check {' '.join(CHECK[crate])}: exit {r.returncode}, {len(errors)} errors", flush=True)
        if r.returncode:
            print(r.stderr[-1500:])
    save(tool, "compiles", rows)
    if any(r["exit"] for r in rows):
        sys.exit(1)


ARMS = {"rustfmt": ("rustfmt", ["cargo", "fmt", "--all"]),
        "rustfmt-again": ("rustfmt", ["cargo", "fmt", "--all"]),  # control: the same command twice
        "apfmt": ("apfmt", ["cargo", "apfmt", "--all", "--quiet"]),
        "apfmt-j1": ("apfmt", ["cargo", "apfmt", "--all", "--quiet", "-j", "1"]),
        "metadata": ("rustfmt", ["cargo", "metadata", "--no-deps", "--format-version", "1"])}  # both tools start with this
ROUNDS = 20


def timing(side: str, arms: list[str]) -> None:
    """Whole commands on trees that are already formatted (the everyday case: nothing is written)."""
    rng, rows = random.Random(7), []
    reached = {}
    for crate in CRATES:
        for tool in sorted({ARMS[a][0] for a in arms}):
            dst = Path(f"/tmp/time-{side}-{tool}") / crate
            shutil.copytree(SRC / crate, dst, symlinks=True, ignore=shutil.ignore_patterns(".git", "rustfmt.toml", ".rustfmt.toml"))
            shutil.copy(HERE / "rustfmt.toml", dst / "rustfmt.toml")
            verbose = {"rustfmt": ["cargo", "fmt", "--all", "--", "-v"], "apfmt": ["cargo", "apfmt", "--all", "-v"]}[tool]
            log = subprocess.run(verbose, cwd=dst, env=QUIET, capture_output=True, text=True)
            log = log.stdout + log.stderr
            if tool == "rustfmt":
                names = {str(Path(m).resolve()) for m in re.findall(r"^Formatting (/.*)$", log, re.M)}
            else:
                names = {str((dst / m).resolve()) for m in re.findall(r"^ +(\S+\.rs)$", log, re.M)}
            reached[f"{crate}/{tool}"] = len(names)
            print(f"{crate:8} {tool:8} reaches {len(names)} files", flush=True)
        walls = {a: [] for a in arms}
        for n in range(-2, ROUNDS):  # two warm-up rounds
            for a in rng.sample(arms, len(arms)):
                tool, cmd = ARMS[a]
                t0 = time.perf_counter()
                r = subprocess.run(cmd, cwd=Path(f"/tmp/time-{side}-{tool}") / crate, env=QUIET, capture_output=True)
                dt = (time.perf_counter() - t0) * 1000
                assert r.returncode == 0, r.stderr.decode()[-500:]
                if n >= 0:
                    walls[a].append(round(dt, 2))
        for a in arms:
            w = walls[a]
            rows.append({"crate": crate, "arm": a, "cmd": " ".join(ARMS[a][1]), "n": len(w), "median": statistics.median(w),
                         "min": min(w), "max": max(w), "ms": w})
            print(f"{crate:8} {a:13} median {statistics.median(w):7.1f} ms  ({min(w):.1f}-{max(w):.1f}, n={len(w)})", flush=True)
    save(side, "time", {"reached": reached, "rows": rows})


def compare() -> None:
    """The two tools against each other (the before side ran earlier in the same container)."""
    rows = []
    for kind in ("orig", "flat"):
        for crate in CRATES:
            r, a = ({p.relative_to(LAB / t / kind): p.read_text() for p in (LAB / t / kind / crate).rglob("*.rs")}
                    for t in ("rustfmt", "apfmt"))
            assert r.keys() == a.keys()
            changed = sum(max(i2 - i1, j2 - j1) for p in r if r[p] != a[p]
                          for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, r[p].split("\n"), a[p].split("\n"), False).get_opcodes()
                          if op != "equal")
            rows.append({"set": kind, "crate": crate, "files": len(r), "identical": sum(r[p] == a[p] for p in r),
                         "lines": nl(r), "lines_differ": changed})
            print(f"{kind} {crate:8} identical output {rows[-1]['identical']:4}/{len(r):4} files,"
                  f" {changed:5,} of {nl(r):7,} lines differ", flush=True)
    save("apfmt", "compare", rows)


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "time":
        timing(args[0], args[1:])
    else:
        {"prep": prep, "format": fmt, "check": check, "cases": cases, "compiles": compiles, "compare": compare}[cmd](*args)
