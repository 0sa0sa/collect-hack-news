"""Two ways to cut a terminal byte stream into (command, output, status) blocks.

Both get the same treatment first: escape sequences are dropped and CR LF becomes LF,
while every kept character remembers its byte offset in the stream.
"""
import re
from dataclasses import dataclass

ESC = re.compile(
    r"\x1b\](?P<osc>[^\x07\x1b]*)(?:\x07|\x1b\\)"  # OSC ... BEL | ST
    r"|\x1b\[\?2004l\r"  # readline turns bracketed paste off after Enter
    r"|\x1b\[[0-?]*[ -/]*[@-~]"  # CSI
    r"|\r(?=\n)")


@dataclass
class Block:
    start: int  # byte offset where the command text starts
    command: str | None
    output: str
    status: int | None


def tokens(stream: bytes):
    """Yields ("text", offset, str) and ("osc", offset, body)."""
    s = stream.decode("latin-1")  # 1 char = 1 byte, so offsets stay byte offsets
    pos = 0
    for m in ESC.finditer(s):
        if m.start() > pos:
            yield "text", pos, s[pos:m.start()]
        if m["osc"] is not None:
            yield "osc", m.start(), m["osc"]
        pos = m.end()
    if pos < len(s):
        yield "text", pos, s[pos:]


def utf8(s: str) -> str:
    return s.encode("latin-1").decode("utf-8", "replace")


# ---- Before: guess from what the prompt looks like ----

# user@host:path$ at the start of a line: the shape of Debian's default prompt, any user, any host.
GENERIC = r"^[\w.-]+@[\w.-]+:[^\s$#]*[$#] "


def tuned(user: str, host: str) -> str:
    """Knows this machine's user and host, so it need not start a line."""
    return rf"{re.escape(user)}@{re.escape(host)}:[^\s$#]*[$#] "


def by_regex(stream: bytes, prompt: str) -> list[Block]:
    text, where = [], []
    for kind, off, s in tokens(stream):
        if kind == "text":
            text.append(s)
            where.extend(range(off, off + len(s)))
    text = "".join(text)
    where.append(len(stream))
    hits = list(re.finditer(prompt, text, re.M))
    blocks = []
    for i, m in enumerate(hits):
        body = text[m.end():hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        command, _, rest = body.partition("\n")
        while rest.startswith("> "):  # PS2: the command goes on
            line, _, rest = rest[2:].partition("\n")
            command += "\n" + line
        if command:  # the last prompt has nothing typed after it
            blocks.append(Block(where[m.end()], utf8(command), utf8(rest), None))
    return blocks


# ---- After: read the marks ----

def by_marks(stream: bytes, strict: bool = False) -> list[Block]:
    """Plain: A/B/C/D taken at face value. strict adds two rules:
    1. ignore marks whose aid= is not the one on the session's first mark;
    2. D without C (bash never started the command): the output began after the typed line."""
    blocks: list[Block] = []
    state, aid, typed = None, None, 0
    cur: Block | None = None
    for kind, off, s in tokens(stream):
        if kind == "text":
            if state == "command":
                if cur is None:
                    cur = Block(off, "", "", None)
                cur.command += s
            elif state == "output" and cur:
                cur.output += s
            continue
        if not s.startswith("133;"):
            continue
        mark, *opts = s[4:].split(";")
        if strict:
            tag = next((o for o in opts if o.startswith("aid=")), None)
            aid = aid or tag
            if tag is None or tag != aid:
                continue
        if mark == "A":
            state = "prompt"
            if "k=s" not in opts:
                cur = None
        elif mark == "B":
            state = "command"
            typed = len(cur.command) if cur else 0
        elif mark == "C":
            state = "output"
        elif mark == "D":
            if cur:
                if strict and state == "command":
                    line, _, rest = cur.command[typed:].partition("\n")
                    cur.command, cur.output = cur.command[:typed] + line, rest
                cur.status = int(opts[0]) if opts and opts[0].isdigit() else None
                blocks.append(cur)
            state, cur = None, None
    for b in blocks:
        b.command, b.output = utf8(b.command).removesuffix("\n"), utf8(b.output)
    return blocks
