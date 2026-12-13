"""Put a script's figures and videos into its post, idempotently.

Each figure is a block fenced by marker comments right after its heading;
a rerun removes every block for the slug and inserts them again, so edits
to the script replace figures instead of duplicating them.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

from digest.script import Script, find_post, load_script


def figure_file(slug: str, scene_id: str) -> str:
    return f"{slug}-fig-{scene_id}.svg"


def figure_block(slug: str, scene_id: str, alt: str, caption: str) -> str:
    name = figure_file(slug, scene_id)
    return (f"<!-- fig:{name} -->\n"
            f'<figure class="diagram"><img src="../../media/{name}" alt="{html.escape(alt)}">'
            f"<figcaption>{html.escape(caption, quote=False)}</figcaption></figure>\n"
            f"<!-- /fig -->")


def strip_figures(markdown: str, slug: str) -> str:
    return re.sub(rf"\n\n<!-- fig:{re.escape(slug)}-fig-[a-z0-9-]+\.svg -->\n.*?\n<!-- /fig -->(?=\n|$)",
                  "", markdown, flags=re.S)


def embed_figures(markdown: str, slug: str, figures: list[tuple[str, str, str, str]]) -> str:
    """figures: (scene id, alt, caption, after_heading), in display order."""
    out = strip_figures(markdown, slug)
    by_heading: dict[str, list[str]] = {}
    for sid, alt, caption, heading in figures:
        by_heading.setdefault(heading, []).append(figure_block(slug, sid, alt, caption))
    for heading, blocks in by_heading.items():
        m = re.search(rf"^#{{2,4}}\s+{re.escape(heading)}[ \t]*$", out, re.M)
        if not m:
            raise ValueError(f"heading not found in post: {heading!r}")
        out = out[:m.end()] + "".join(f"\n\n{b}" for b in blocks) + out[m.end():]
    return out


def set_front_matter(markdown: str, key: str, value: str) -> str:
    """Set `key = "value"` in the TOML front matter (+++ fenced)."""
    m = re.match(r"\+\+\+\n(.*?\n)\+\+\+\n", markdown, re.S)
    if not m:
        raise ValueError("post has no +++ front matter")
    fm = m.group(1)
    line = f'{key} = "{value}"\n'
    fm, n = re.subn(rf"^{re.escape(key)}\s*=.*\n", line, fm, flags=re.M)
    if not n:
        fm += line
    return f"+++\n{fm}+++\n" + markdown[m.end():]


def embed(root: Path, slug: str) -> Path:
    """Write the explainer's figure SVGs to content/media, insert them into the
    post, and point the front matter at the explainer video and poster."""
    script: Script = load_script(root, slug, "explainer")
    media = root / "content/media"
    for old in media.glob(f"{slug}-fig-*.svg"):
        old.unlink()
    figures = []
    for s in script.scenes:
        if s.figure:
            (media / figure_file(slug, s.id)).write_text(s.svg.strip() + "\n")
            figures.append((s.id, s.heading, s.figure["caption"], s.figure["after_heading"]))
    post = find_post(root, slug)
    text = embed_figures(post.read_text(), slug, figures)
    for key, name in (("video", f"{slug}-explainer.mp4"), ("poster", f"{slug}-explainer.jpg")):
        if (media / name).exists():
            text = set_front_matter(text, key, name)
    post.write_text(text)
    return post
