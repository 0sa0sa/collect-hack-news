"""Read every rendered document back with html5lib (the HTML5 parsing algorithm, as browsers
use it) and compare what the parser built with the tree the SXML meant.

    python3 check.py <render-dir> <out.json>

<render-dir> holds NN-name.html, NN-name.json (expected tree) and manifest.json from
`./run render`. Per document it records:
  errors     html5lib's parse errors (strict mode would stop at the first; we collect all)
  dom_ok     the parsed <html> tree equals the expected tree (tags, attributes, text)
  named      characters with an HTML named reference (&copy; ...) in text and attributes,
             and how many of them the output wrote as that reference
  bytes_ok   the same check when the UTF-8 bytes are parsed with no charset declared,
             so html5lib has to guess the encoding (as a browser would)
"""
import collections
import html.entities
import json
import sys
from pathlib import Path

sys.path.insert(0, "/work/cache/py")  # html5lib 1.1 + six + webencodings, pinned in ../requirements.txt
import html5lib  # noqa: E402

RAW = {"script", "style"}


def parse(data):
    p = html5lib.HTMLParser(tree=html5lib.getTreeBuilder("etree"), namespaceHTMLElements=False)
    root = p.parse(data)
    enc = p.tokenizer.stream.charEncoding[0].name if isinstance(data, bytes) else "str"
    html = root if root.tag == "html" else next(e for e in root.iter() if e.tag == "html")
    return html, p.errors, enc


def canon(el):
    """etree element -> ["tag", {attrs}, child...] with adjacent text merged."""
    kids = []

    def text(s):
        if not s:
            return
        if kids and isinstance(kids[-1], str):
            kids[-1] += s
        else:
            kids.append(s)

    text(el.text)
    for c in el:
        if isinstance(c.tag, str):
            kids.append(canon(c))
        text(c.tail)
    return [el.tag, dict(el.attrib), *kids]


def merge(node):
    if isinstance(node, str):
        return node
    tag, attrs, *kids = node
    out = []
    for k in map(merge, kids):
        if isinstance(k, str) and out and isinstance(out[-1], str):
            out[-1] += k
        else:
            out.append(k)
    return [tag, attrs, *out]


def first_diff(want, got, path="html"):
    if isinstance(want, str) or isinstance(got, str):
        return None if want == got else f"{path}: want {short(want)}, got {short(got)}"
    if want[0] != got[0]:
        return f"{path}: want <{want[0]}>, got <{got[0]}>"
    if want[1] != got[1]:
        return f"{path}: attributes {want[1]} != {got[1]}"
    for i, (w, g) in enumerate(zip(want[2:], got[2:])):
        tag = w[0] if isinstance(w, list) else "text"
        if d := first_diff(w, g, f"{path}>{tag}[{i}]"):
            return d
    if len(want) != len(got):
        extra = got[len(want):] if len(got) > len(want) else want[len(got):]
        side = "extra" if len(got) > len(want) else "missing"
        return f"{path}: {side} children {short(extra)}"
    return None


def short(x, n=70):
    s = json.dumps(x, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 1] + "…"


def named_chars(node, acc, raw=False):
    if isinstance(node, str):
        if not raw:
            acc.update(c for c in node if ord(c) > 127 and ord(c) in html.entities.codepoint2name)
        return
    tag, attrs, *kids = node
    for v in attrs.values():
        named_chars(v, acc)
    for k in kids:
        named_chars(k, acc, raw or tag in RAW)


def check_doc(html_text, want):
    got_tree, errors, _ = parse(html_text)
    got = merge(canon(got_tree))
    chars = collections.Counter()
    named_chars(want, chars)
    as_ref = sum(min(html_text.count(f"&{html.entities.codepoint2name[ord(c)]};"), n) for c, n in chars.items())
    btree, _, enc = parse(html_text.encode("utf-8"))
    return {
        "errors": [e[1] for e in errors],
        "dom_ok": got == want,
        "diff": first_diff(want, got),
        "named_total": sum(chars.values()),
        "named_as_ref": as_ref,
        "bytes_ok": merge(canon(btree)) == want,
        "bytes_encoding": enc,
    }


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    manifest = json.loads((src / "manifest.json").read_text())
    docs = manifest["docs"]
    if len(docs) != 50:
        sys.exit(f"FAIL: manifest lists {len(docs)} documents, want 50")
    rows = []
    for d in docs:
        stem = src / f"{d['n']:02d}-{d['name']}"
        text = stem.with_suffix(".html").read_text()
        want = merge(json.loads(stem.with_suffix(".json").read_text()))
        if not text.startswith("<!DOCTYPE html><html"):
            sys.exit(f"FAIL: {stem.name}.html does not start with the doctype and <html>")
        rows.append({**d, **check_doc(text, want)})

    by_cat = collections.OrderedDict()
    for r in rows:
        c = by_cat.setdefault(r["category"], {"docs": 0, "errors": 0, "dom_broken": 0, "bytes_broken": 0})
        c["docs"] += 1
        c["errors"] += len(r["errors"])
        c["dom_broken"] += not r["dom_ok"]
        c["bytes_broken"] += not r["bytes_ok"]
    named_total = sum(r["named_total"] for r in rows)
    named_ref = sum(r["named_as_ref"] for r in rows)
    summary = {
        "variant": manifest["variant"],
        "docs": len(rows),
        "parse_errors": sum(len(r["errors"]) for r in rows),
        "docs_with_errors": sum(bool(r["errors"]) for r in rows),
        "dom_broken": sum(not r["dom_ok"] for r in rows),
        "error_codes": dict(collections.Counter(e for r in rows for e in r["errors"]).most_common()),
        "named_chars": named_total,
        "named_as_ref": named_ref,
        "named_ref_pct": round(100 * named_ref / named_total, 1) if named_total else 0.0,
        "bytes_broken": sum(not r["bytes_ok"] for r in rows),
        "mojibake_only": sum(r["dom_ok"] and not r["bytes_ok"] for r in rows),
        "bytes_encoding": sorted({r["bytes_encoding"] for r in rows}),
        "by_category": by_cat,
        "html5lib": html5lib.__version__,
    }
    out.write_text(json.dumps({"summary": summary, "docs": rows}, ensure_ascii=False, indent=1) + "\n")

    v = summary["variant"]
    print(f"{v}: {summary['docs']} documents read back with html5lib {html5lib.__version__}")
    print(f"  {'category':<8} {'docs':>4} {'errors':>6} {'DOM broken':>10} {'bytes, no charset':>18}")
    for cat, c in by_cat.items():
        print(f"  {cat:<8} {c['docs']:>4} {c['errors']:>6} {c['dom_broken']:>10} {c['bytes_broken']:>18}")
    print(f"  {'total':<8} {summary['docs']:>4} {summary['parse_errors']:>6} {summary['dom_broken']:>10} {summary['bytes_broken']:>18}")
    print(f"  DOM right from the string but wrong from undeclared UTF-8 bytes: {summary['mojibake_only']}")
    print(f"  named references: {named_ref}/{named_total} characters ({summary['named_ref_pct']} %)")
    for code, n in summary["error_codes"].items():
        print(f"  error {code}: {n}")
    broken = [r for r in rows if not r["dom_ok"]][:3]
    for r in broken:
        print(f"  e.g. {r['name']}: {r['diff']}")
    print(f"wrote {out}")


main()
