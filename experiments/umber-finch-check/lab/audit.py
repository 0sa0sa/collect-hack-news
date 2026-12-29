"""Read the detector's source as a syntax tree and list what it could touch.

Prints every import, every call that opens a file (with its mode), and any use of
a name that would mean network, processes, writes or running other code.
"""
import ast
import sys
from pathlib import Path

from common import fail, write

SRC = Path("upstream/umber_finch_check.py")
RISKY = {"socket", "subprocess", "urllib", "http", "requests", "ftplib", "ssl", "ctypes", "shutil", "tempfile",
         "system", "popen", "spawn", "execv", "exec", "eval", "compile", "__import__", "remove", "unlink",
         "rename", "replace", "rmdir", "makedirs", "mkdir", "write", "write_text", "write_bytes", "chmod",
         "truncate", "importlib", "pickle", "marshal"}
ALLOW = {"re.compile"}  # compiles a regular expression, not code

tree = ast.parse(SRC.read_text())
imports = sorted({a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                  for a in (n.names if isinstance(n, ast.Import) else [ast.alias(n.module)])})
opens, risky = [], []
for n in ast.walk(tree):
    if isinstance(n, ast.Call):
        f = ast.unparse(n.func)
        if f in ("open", "opener", "gzip.open", "mmap.mmap"):
            mode = next((ast.unparse(a) for a in n.args[1:2]), None)
            mode = mode or next((ast.unparse(k.value) for k in n.keywords if k.arg in ("mode", "access")), "'r'")
            opens.append({"line": n.lineno, "call": f, "mode": mode})
    name = n.attr if isinstance(n, ast.Attribute) else n.id if isinstance(n, ast.Name) else None
    if name in RISKY and ast.unparse(n) not in ALLOW:
        risky.append({"line": n.lineno, "name": name})
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        for a in n.names:
            if a.name.split(".")[0] in RISKY or (getattr(n, "module", None) or "").split(".")[0] in RISKY:
                risky.append({"line": n.lineno, "name": a.name})

print(f"{SRC}  {len(SRC.read_text().splitlines())} lines")
print("imports:", " ".join(imports))
for o in sorted(opens, key=lambda o: o["line"]):
    print(f"  L{o['line']:<4} {o['call']:10} mode {o['mode']}")
print(f"network / process / write / exec names: {len(risky)}")
for r in risky:
    print(f"  L{r['line']}: {r['name']}")
write("results/before/audit.json", {"imports": imports, "opens": opens, "risky": risky})
writes = [o for o in opens if any(c in o["mode"] for c in "wax+")]
if risky or writes:
    fail("the detector can do more than read files; stop and write SKIPPED.md")
print("static check: opens files for reading only, no network/process/write calls")
