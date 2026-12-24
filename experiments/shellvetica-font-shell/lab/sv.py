"""Shellvetica as a library: type a session into the font, shape it with HarfBuzz, read the screen back.

A session is the text a person would type in an editor set in Shellvetica: "$ " once, then each command
followed by " \\" (space, backslash = enter). Shaping replaces those characters with glyphs: the typed text
(glyph names ending in ".on") and, drawn below it by GPOS offsets, the shell's output. Output glyphs are
named S<colour>.<char> (S w.h = white "h", S w.x20 = white space), "prow" starts a prompt line, "row" an
output line. Nothing here knows any command: the output is only what the font's lookups produced.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field

import uharfbuzz as hb

FONT = os.environ.get("SHELLVETICA_FONT", "/work/cache/font/Shellvetica.ttf")
CELL = 150  # advance of one character cell, font units


def session_text(cmds: list[str]) -> str:
    for c in cmds:
        if " \\" in c or "\n" in c:
            raise ValueError(f"a command cannot contain ' \\' or a newline: {c!r}")
    return "$ " + "".join(c + " \\" for c in cmds)


def char_of(base: str) -> str | None:
    if base == "space":
        return " "
    if m := re.fullmatch(r"x([0-9A-F]{2})", base):
        return chr(int(m.group(1), 16))
    if m := re.fullmatch(r"u([0-9A-F]{4})", base):
        return chr(int(m.group(1), 16))
    if len(base) == 1:
        return base
    return None


@dataclass
class Screen:
    blocks: list[list[str]]  # per prompt line: [prompt text, output line, ...]
    glyphs: int
    unknown: set = field(default_factory=set)
    raw_from: int | None = None  # first input character the shell left as plain text (not consumed)

    def output(self, k: int) -> list[str]:
        """Output lines of command k (0-based), the screen's padding rows at the end removed."""
        lines = list(self.blocks[k][1:])
        while lines and lines[-1] == "":
            lines.pop()
        return lines


class Shell:
    def __init__(self, path: str = FONT):
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))
        self.names: dict[int, str] = {}

    def name(self, gid: int) -> str:
        n = self.names.get(gid)
        if n is None:
            n = self.names[gid] = self.font.get_glyph_name(gid) or f"gid{gid}"
        return n

    def shape(self, text: str) -> tuple[hb.Buffer, float]:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        t = time.perf_counter()
        hb.shape(self.font, buf, {})
        return buf, time.perf_counter() - t

    def screen(self, buf: hb.Buffer) -> Screen:
        return read_screen([(self.name(i.codepoint), i.cluster, p.x_offset)
                            for i, p in zip(buf.glyph_infos, buf.glyph_positions)])

    def run(self, cmds: list[str]) -> tuple[Screen, float]:
        buf, dt = self.shape(session_text(cmds))
        return self.screen(buf), dt


def read_screen(glyphs: list[tuple[str, int, int]]) -> Screen:
    """Screen text from the shaped glyph stream: (glyph name, cluster, x_offset) per glyph."""
    blocks: list[list[dict]] = []
    unknown, raw = set(), []
    for n, cluster, x_off in glyphs:
        if n.endswith(".on"):
            continue
        if n in ("prow", "row"):
            if n == "prow" or not blocks:
                blocks.append([{}])
            if n == "row":
                blocks[-1].append({})
            continue
        m = re.match(r"^S[a-z]\.(.+)$", n)
        c = char_of(m.group(1)) if m else None
        if c is None:
            if cluster > 0 and char_of(n) is not None:  # a plain glyph of typed text: the shell stopped there
                raw.append(cluster)
            elif n not in ("DEL", "more"):
                unknown.add(n)
            continue
        blocks[-1][-1][round(x_off / CELL)] = c
    text = [["".join(cells.get(i, " ") for i in range(max(cells) + 1)) if cells else "" for cells in b]
            for b in blocks]
    return Screen(blocks=text, glyphs=len(glyphs), unknown=unknown, raw_from=min(raw) if raw else None)


def run_c(binary: str, cmds: list[str], reps: int = 1, font: str = FONT, tmp: str = "/tmp/sv-session.txt"):
    """The same session through lab/hbshape.c (HarfBuzz C API): (Screen, [ms per rep])."""
    import subprocess
    with open(tmp, "w") as f:
        f.write(session_text(cmds))
    out = subprocess.run([binary, font, tmp, str(reps)], capture_output=True, text=True, check=True).stdout.split("\n")
    ms = [float(x) for x in out[0].split()[1:]]
    glyphs = []
    for line in out[1:]:
        if line:
            n, cl, x, _y = line.split(" ")
            glyphs.append((n, int(cl), int(x)))
    return read_screen(glyphs), ms


def broken(screen: Screen, n_cmds: int) -> str | None:
    """Why a session of n_cmds did not run to the end, or None."""
    for b in screen.blocks:
        for line in b:
            if "Out of memory" in line or "Kernel panic" in line:
                return f"the font printed {line.strip()!r}"
    if screen.raw_from is not None:
        return f"typed text left unshaped from character {screen.raw_from}"
    if len(screen.blocks) != n_cmds + 1:
        return f"{len(screen.blocks)} prompt lines for {n_cmds} commands (want {n_cmds + 1})"
    if not screen.blocks[-1][0].startswith("$ type a command"):
        return f"last prompt line is {screen.blocks[-1][0]!r}"
    return None
