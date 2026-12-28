"""Run a one-line Lua program through the Moonotype font with HarfBuzz and read the drawn output back.

The released font carries no glyph names (post table format 3), so output is read the way a reader would see it:
glyphs drawn below the line (y_offset = -1320 per output line) are colour glyphs whose one layer is an ordinary
letter of the font; the pen position gives the column. Colour 2 = printed output, colour 3 = an error message.

Two shapers, same HarfBuzz 15.0.0:
    Moonotype().run(prog)                     uharfbuzz 0.57.0 wheel (MemoryError = HarfBuzz gave up)
    Moonotype().run(prog, shaper="bin/x")     lab/hbshape.c builds, which still print what a failed shape left

A shape that HarfBuzz gave up on ("failed") is what the README calls running out of fuel: in HarfBuzz 15.0.0
running past the operation budget marks the buffer as failed (hb-ot-layout-gsubgpos.hh, recurse()).
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from dataclasses import dataclass

import uharfbuzz as hb
from fontTools.ttLib import TTFont

FONT = "/work/cache/font/moonotype.ttf"
LINE = 1320  # font units between output lines (y_offset step)
CELL = 600   # advance of one character (JetBrains Mono)
OUTPUT, ERROR = 2, 3  # CPAL colour index of printed text and of error text


@dataclass
class Result:
    output: str | None   # printed lines joined with "\n", None if nothing was printed
    error: str | None    # text after "error: " drawn by the font; "failed" if HarfBuzz gave up
    glyphs: int          # glyphs HarfBuzz returned (0 from the wheel when it gave up)
    ms: list[float]      # hb_shape() times, one per rep

    @property
    def failed(self) -> bool:
        return self.error == "failed"


class Moonotype:
    def __init__(self, path: str = FONT):
        self.path = path
        tt = TTFont(path, lazy=True)
        order = tt.getGlyphOrder()
        letters = {g: chr(cp) for cp, g in sorted(tt.getBestCmap().items(), reverse=True)}
        # gid -> (char, colour) for every colour glyph whose single layer is a letter of the cmap
        self.cell: dict[int, tuple[str, int | None]] = {}
        for gid, name in enumerate(order):
            layers = tt["COLR"].ColorLayers.get(name)
            if layers and len(layers) == 1 and layers[0].name in letters:
                self.cell[gid] = (letters[layers[0].name], layers[0].colorID)
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))
        self.version = hb.version_string()

    # ---- shaping ----

    def shape_wheel(self, text: str, reps: int) -> tuple[list | None, list[float]]:
        ms, buf = [], None
        for _ in range(reps):
            buf = hb.Buffer()
            buf.add_str(text)
            buf.guess_segment_properties()
            t0 = time.perf_counter()
            try:
                hb.shape(self.font, buf)
            except MemoryError:  # hb_buffer_allocation_successful() == false: HarfBuzz gave up
                buf = None
            ms.append((time.perf_counter() - t0) * 1000)
        if buf is None:
            return None, ms
        return [(i.codepoint, p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)], ms

    def shape_c(self, shaper: str, text: str, reps: int) -> tuple[bool, list, list[float]]:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(text)
        try:
            out = subprocess.run([shaper, self.path, f.name, str(reps)], capture_output=True, text=True, check=True).stdout
        finally:
            os.unlink(f.name)
        lines = out.splitlines()
        ok = lines[0] == "#ok 1"
        ms = [float(x) for x in lines[1].split()[1:]]
        return ok, [tuple(int(v) for v in ln.split()) for ln in lines[2:]], ms

    # ---- reading the screen ----

    def read(self, glyphs) -> tuple[str | None, str | None]:
        rows: dict[int, dict[int, tuple[str, int | None]]] = {}
        x = 0
        for gid, adv, xo, yo in glyphs:
            if yo < 0 and adv > 0:
                rows.setdefault(-yo // LINE, {})[(x + xo) // CELL] = self.cell.get(gid, (" ", None))
            x += adv
        out, err = [], []
        for row in sorted(rows):
            cols = rows[row]
            line = "".join(cols.get(c, (" ", None))[0] for c in range(min(cols), max(cols) + 1))
            colours = {c for _, c in cols.values() if c is not None}
            (err if colours == {ERROR} else out).append(line.rstrip())
        error = "\n".join(err) or None
        if error and error.startswith("error: "):
            error = error[len("error: "):]
        return ("\n".join(out) if out else None), error

    def run(self, program: str, length: int | None = None, reps: int = 1, shaper: str | None = None) -> Result:
        """Shape `program`, padded with trailing spaces (fuel) to `length` characters if given."""
        text = program.ljust(length) if length else program
        if shaper is None:
            glyphs, ms = self.shape_wheel(text, reps)
            if glyphs is None:
                return Result(None, "failed", 0, ms)
        else:
            ok, glyphs, ms = self.shape_c(shaper, text, reps)
            if not ok:
                out, err = self.read(glyphs)
                return Result(out, "failed", len(glyphs), ms)
        output, error = self.read(glyphs)
        return Result(output, error, len(glyphs), ms)


def min_length(m: Moonotype, program: str, want: str, top: int, shaper: str | None = None) -> int | None:
    """Shortest line (program + trailing spaces) that prints `want` with no error; None if even `top` does not.
    Assumes more spaces never hurt (checked on the way: the answer is re-run at +1 and +7)."""
    ok = lambda n: (r := m.run(program, n, shaper=shaper)).output == want and r.error is None  # noqa: E731
    if ok(len(program)):
        return len(program)
    if not ok(top):
        return None
    lo, hi = len(program), top
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    assert ok(hi + 1) and ok(hi + 7), f"not monotone at {hi}: {program}"
    return hi
