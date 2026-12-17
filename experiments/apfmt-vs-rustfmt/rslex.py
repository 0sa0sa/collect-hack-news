"""A small Rust lexer, independent of both formatters: tokens, comments, and the checks built on them."""
import re
from collections import Counter

CODE = re.compile(r"""
    (?P<line>//[^\n]*)
  | (?P<block>/\*)
  | (?P<raw>(?:br|cr|r)(?P<h>\#*)".*?"(?P=h))
  | (?P<str>[bc]?"(?:\\.|[^"\\])*")
  | (?P<char>b?'(?:\\u\{[^}]*\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'\n])')
  | (?P<life>'(?:r\#)?[^\W\d]\w*)
  | (?P<id>(?:r\#)?[^\W\d]\w*)
  | (?P<num>\d\w*(?:\.\d\w*)?(?:(?<=[eE])[+-]\d+)?)
  | (?P<ws>\s+)
  | (?P<p>.)
""", re.X | re.S)


def lex(src: str) -> list[tuple[str, str]]:
    """(kind, text) pairs that join back to src exactly. Punctuation is one character per token."""
    out, i = [], 0
    if src.startswith("#!") and not src.startswith("#!["):
        i = src.index("\n")
        out.append(("shebang", src[:i]))
    while i < len(src):
        m = CODE.match(src, i)
        kind, j = m.lastgroup, m.end()
        if kind == "num" and "." in m[0]:  # `s.0.0` is two field accesses, `0.0` and `..0.5` are numbers
            before = [t for k, t in out[-4:] if k != "ws"]
            if before[-1:] == ["."] and before[-2:] != [".", "."]:
                j = i + m[0].index(".")
        if m["raw"]:
            kind = "raw"
        if kind == "block":  # block comments nest
            depth = 1
            while depth:
                n = re.compile(r"/\*|\*/").search(src, j)
                depth += 1 if n[0] == "/*" else -1
                j = n.end()
        out.append((kind, src[i:j]))
        i = j
    assert "".join(t for _, t in out) == src
    return out


def comments(src: str) -> list[str]:
    """Every comment (doc comments too), compared without whitespace and leading stars of block lines."""
    out = []
    for k, t in lex(src):
        if k == "line":
            out.append(re.sub(r"\s+", "", t))
        elif k == "block":
            out.append(re.sub(r"\s+", "", re.sub(r"\n\s*\*(?!/)", "\n", t)))
    return out


def tokens(src: str) -> list[str]:
    """Everything that is not a comment or whitespace. `\\` + line break + indentation in a string is nothing to Rust."""
    return [re.sub(r"\\\n\s*", "\\\n", t) if k == "str" else t
            for k, t in lex(src) if k not in ("line", "block", "ws")]


def lost(before: list[str], after: list[str]) -> Counter:
    return Counter(before) - Counter(after)


def flatten(src: str) -> str:
    """Destroy the layout, keep tokens and comments: every whitespace run becomes one space, except that a
    comment keeps its line breaks (own-line stays own-line, trailing stays trailing) and a blank line stays."""
    toks = lex(src)
    out = []
    for n, (k, t) in enumerate(toks):
        if k != "ws":
            out.append(t)
            continue
        near = {toks[m][0] for m in (n - 1, n + 1) if 0 <= m < len(toks)} & {"line", "block", "shebang"}
        nl = t.count("\n")
        out.append("\n\n" if nl > 1 else "\n" if nl and (near or n == len(toks) - 1) else " ")
    return "".join(out)
