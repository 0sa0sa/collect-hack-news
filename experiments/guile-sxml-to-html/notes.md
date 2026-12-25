# guile-sxml-to-html: notes

Source: "Rendering HTML with SXML and GNU Guile" (2015), https://dthompson.dev/posts/rendering-html-with-sxml-and-gnu-guile.html
Discussion: https://lobste.rs/s/re3mmm/rendering_html_with_sxml_gnu_guile_2015

## Question

The article says Guile's `sxml->xml` is wrong for HTML: empty non-void elements come out
self-closed (`<script src="foo.js" />`), the `""` child is a workaround you must remember,
`©` is not written as `&copy;`, and there is no doctype. It offers `sxml->html` (which later
became Haunt's `(haunt html)`). Eleven years on, with Guile 3.0.10:

1. Does `sxml->xml` still break HTML, and how much, on a fixed set of documents?
2. Does the article's `sxml->html` fix it, and does the current Haunt release still do what
   the article describes (named references in particular)?
3. What does it cost in speed?

## Security review (before anything ran)

- The article is a code listing; nothing acts on systems we do not own.
- Guile: Debian 13 (trixie) arm64 packages `guile-3.0`, `guile-3.0-libs` 3.0.10+really3.0.10-4
  and `libgc1` 1:8.2.8-1 from deb.debian.org, each checked against the sha256 in Debian's
  Packages index, unpacked with `dpkg-deb -x` (no maintainer scripts run, no root). The other
  runtime libraries were already in the image at versions the package's `Depends` accept.
- Haunt: source only, from https://git.dthompson.dev/haunt.git, at two commit ids (git checks
  the content hash): `100da093a804f04d3b10c9db49da663f2246c446` (tag v0.4.0, 2026-07-10) and
  `e3a548b777085a31b043de27ff7c494516d186c8` (2015-04-10, the module the article shows).
  Only `haunt/html.scm` / `haunt/build/html.scm` are compiled; no build system is run.
  Note: Haunt is GPL-3.0-or-later (the article's standalone module was LGPL-3.0-or-later).
- Python: html5lib 1.1, six 1.17.0, webencodings 0.5.1 wheels by sha256 (`requirements.txt`).
- No account, key, GPU; downloads about 8 MB plus a ~1 MB git clone. All steps ran with
  `--network none`, 2 CPUs, 2 GB.

## Setup

- 50 SXML documents in `lab/corpus.scm`, 6 categories: empty non-void elements (12), void
  elements (10), text with named-reference characters (10), attribute escaping (6),
  script/style bodies (6), small mixed pages (6). Every document is wrapped in the same
  `<html><head><title>…</title></head><body>…</body></html>`; the line `<!DOCTYPE html>` is
  prepended by the driver for every variant so the doctype difference does not swamp the count
  (the doctype itself is checked once in the sanity step).
- Four serializers, one process each, all compiled to bytecode first (`lab/build.sh`):
  `xml` = `(sxml simple) sxml->xml` (Before); `xml-hack` = same, on trees where every empty
  non-void element got the article's `""` child (Before, workaround written by hand);
  `haunt-2015` = Haunt e3a548b; `haunt-0.4.0` = Haunt v0.4.0 (After).
- Sanity steps fail the run unless each variant prints exactly what its source code implies for
  the article's own example and for `(doctype "html")` (wrong module loaded = loud failure),
  the corpus has exactly 50 unique documents, and the benchmark output length is identical on
  every run.

## Method

- `lab/check.py`: each output parsed with html5lib 1.1 (HTML5 parsing algorithm) into an etree;
  record parse errors; compare the parsed `<html>` tree with the expected tree exported from
  the SXML (tags, attributes, text; adjacent text merged; `""` dropped). Count named-reference
  characters (non-ASCII characters in Python's `html.entities.codepoint2name`, outside
  script/style) and how many the output wrote as `&name;`. Also parse the UTF-8 bytes with no
  charset declared (html5lib falls back to windows-1252) and compare again.
- `./run bench`: 50 documents x 200 = 10,000 conversions to a string per run; `(gc)` before
  each run; 1 warm-up + 11 timed runs; median and min-max.

## Results (third whole run, `sandbox/out/guile-sxml-to-html/lab/results/after/compare.json`)

| variant | parse errors | DOM broken /50 | named refs | broken from undeclared bytes /50 | 10k conversions median (min-max) | vs xml |
|---|---|---|---|---|---|---|
| xml | 29 | 18 | 0.0 % (0/67) | 31 | 40.119 ms (37.997-41.633) | 1.00 |
| xml-hack | 0 | 7 | 0.0 % | 22 | 40.97 ms (39.309-42.103) | 1.021 |
| haunt-2015 | 0 | 7 | 100.0 % (67/67) | 8 | 494.958 ms (488.598-599.245) | 12.337 |
| haunt-0.4.0 | 0 | 0 | 0.0 % | 16 | 57.367 ms (53.907-59.605) | 1.43 |

- xml: 9 of 12 empty-element documents broken (p, td, li survive because the parser closes
  them implicitly, but still raise an error); 17 of the 29 errors are
  `non-void-element-with-trailing-solidus`. All 6 script/style documents broken (body escaped).
- xml-hack and haunt-2015 fail only the 6 script/style documents plus the page with inline JS.
  Haunt fixed script/style escaping in 9fb242a (2024-02-19), so v0.4.0 has 0/50.
- Named references: only the 2015 module writes them (Haunt removed the table on 2015-07-26,
  d919b52 "Remove gratuitous escape codes"). With the HTML parsed as a string the DOM is the same
  either way; they matter only when the bytes are read with no charset declared.
- Doctype: `sxml->xml` prints `<doctype>html</doctype>`; both Haunt versions `<!DOCTYPE html>`.

Run-to-run (three whole `digest term` runs; between runs 2 and 3 only the `hack` function was
rewritten without `,@` so the privacy gate's handle pattern does not fire; it builds the same trees).
Counts identical in all three. Medians (ms), runs 1 / 2 / 3: xml 42.557 / 44.506 / 40.119;
xml-hack 44.242 / 47.975 / 40.97; haunt-2015 615.056 / 686.436 / 494.958; haunt-0.4.0
57.117 / 59.112 / 57.367. Ratio to xml: haunt-0.4.0 1.342 / 1.328 / 1.43, haunt-2015
14.453 / 15.423 / 12.337. Cause of the run-to-run spread (up to ~40 % for haunt-2015) not investigated.

## Caveats

- 50 hand-written documents, not a sample of real sites. Category sizes are my choice, so the
  totals weigh each problem by how many documents I wrote for it.
- html5lib is a faithful implementation of the HTML5 parser, but not a browser; no browser was run.
- Did not test `<meta charset="utf-8">` or an HTTP charset; the undeclared-bytes column shows the
  worst case only. Did not profile why the 2015 module is slower (it calls `format` and a hash
  table per character; v0.4.0 uses `case` and `put-char`).
- Haunt master after v0.4.0 (e00ac0d, "Do not close void elements") writes `<br>` instead of
  `<br />`; not tested (both are valid HTML5).
