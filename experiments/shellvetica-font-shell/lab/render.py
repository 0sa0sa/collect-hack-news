"""Draw what an editor set in Shellvetica would show, as SVG: shape with HarfBuzz, draw each glyph's
COLR colour layers with fontTools, wrap the typed line like an editor 60 cells wide.

    python3 lab/render.py <out.svg> <command> [<command> ...]
"""
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

from sv import FONT, Shell, session_text

WRAP = 60 * 150  # editor width, font units
LINE = 792  # hhea ascender + line gap: the editor's line height


def main() -> int:
    out, cmds = sys.argv[1], sys.argv[2:]
    tt = TTFont(FONT, lazy=True)
    gs, layers, pal = tt.getGlyphSet(), tt["COLR"].ColorLayers, tt["CPAL"].palettes[0]
    sh = Shell()
    buf, _ = sh.shape(session_text(cmds))
    defs, uses, ids = [], [], {}
    x = y = 0
    top, bottom = 0, 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = sh.name(info.codepoint)
        gx, gy = x + pos.x_offset, y + pos.y_offset
        for gname, cid in [(l.name, l.colorID) for l in layers.get(name, [])] or [(name, None)]:
            if gname not in ids:
                pen = SVGPathPen(gs)
                gs[gname].draw(pen)
                d = pen.getCommands()
                ids[gname] = len(defs) if d else None
                if d:
                    defs.append(f'<path id="g{len(defs)}" d="{d}"/>')
            gid = ids[gname]
            if gid is None:
                continue
            c = pal[cid] if cid is not None and cid != 0xFFFF else None
            fill = f"#{c.red:02x}{c.green:02x}{c.blue:02x}" if c else "#d8d8d8"
            uses.append(f'<use href="#g{gid}" transform="translate({gx},{-gy}) scale(1,-1)" fill="{fill}"/>')
        top, bottom = min(top, -gy - 264), max(bottom, -gy + 120)
        x += pos.x_advance
        y += pos.y_advance
        if x > WRAP:  # the editor wraps the line here
            x, y = 0, y - LINE
    pad = 80
    vb = f"{-pad} {top - pad} {WRAP + 2 * pad} {bottom - top + 2 * pad}"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" role="img">'
           f'<rect x="{-pad}" y="{top - pad}" width="{WRAP + 2 * pad}" height="{bottom - top + 2 * pad}" fill="#141414"/>'
           f'<defs>{"".join(defs)}</defs>{"".join(uses)}</svg>')
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(svg)
    print(f"{out}: {len(cmds)} commands, {len(buf.glyph_infos)} glyphs, {len(svg) // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
