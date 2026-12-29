"""Copy the pinned detector out of the fetch cache and check it is the file we read.

Fails loudly (exit 3) on a different commit or different bytes: every later step
would otherwise measure some other script.
"""
import hashlib
import shutil
import subprocess
from pathlib import Path

from common import fail

REPO = Path("/work/cache/src/repo")
COMMIT = "392bc77671558c58614b27eb19f73c4738fb2244"
SHA256 = {"umber_finch_check.py": "9df0133d6ce2a5fb278e43bf4fdc4b3d10764de51f3c161f7e1ac18c43a816e8",
          "test_umber_finch_check.py": "cd37faf334c8dfd013ded5c74eae127a39947b9d5dd1a3021032584be7984e6f"}

head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
if head != COMMIT:
    fail(f"repository is at {head!r}, expected {COMMIT}")
dst = Path("upstream")
dst.mkdir(exist_ok=True)
for name, want in SHA256.items():
    data = (REPO / name).read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        fail(f"{name} sha256 {got}, expected {want}")
    (dst / name).write_bytes(data)
    print(f"{name:28} {len(data):5} bytes  sha256 {got[:16]}…  OK")
print(f"commit {COMMIT[:12]} (Umber-Finch-check)")
