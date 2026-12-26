"""Lines of Go in the supplicant (the article: about 13k lines of code and 14k of tests)."""
import json
import sys
from pathlib import Path

root, out = Path(sys.argv[1]), Path(sys.argv[2])
code = tests = files = 0
for p in root.rglob("*.go"):
    if "zz_ext_" in p.name:  # never count the experiment's own files
        continue
    n = len(p.read_text().splitlines())
    files += 1
    if p.name.endswith("_test.go"):
        tests += n
    else:
        code += n
print(f"{files} .go files: code {code:,} lines, tests {tests:,} lines, total {code + tests:,}")
if files < 50 or code < 5000:
    sys.exit("SANITY FAILED: this does not look like the vibe-supplicant tree")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"go_files": files, "code_lines": code, "test_lines": tests}, indent=1))
