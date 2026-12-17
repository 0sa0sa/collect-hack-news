# osc133-command-blocks: notes

Source item: "Termina: a lightweight Warp-style terminal" (2026-12-16), on the 2026-12-17 digest.
The article says its blocks "come from standard shell-integration marks, not from guessing at prompts".
It gives no numbers. This experiment tests that technique only. Termina and Lyra were neither downloaded nor run.

## Security review (before anything ran)

- Read the article. Nothing offensive, no third-party system touched.
- No `[fetch]` phase: only bash 5.2.21 and Python 3.12.3 already in the sandbox image. The triage's pexpect and
  pyte were not needed (`pty` from the standard library). No account, key or download.
- All steps run with `--network none`; commands typed are echo, seq, printf, cat, sh -c, for, true, false.

## Question

Given the raw byte stream of a terminal, how often is each command cut out exactly (text, output, exit status)
by (a) a regex on the prompt's look and (b) OSC 133 marks? What do the marks cost per prompt?

## Setup

- Truth: `lab/workload.py` builds 200 commands whose output and status are known by construction, and checks them
  against a plain `bash -c` run (no pty, no prompt). `lab/session.py` records where each command starts from its own
  send times. Neither uses a parser.
- A command counts as right only if exactly one block starts in its turn and command text and output both match.
- Parsers (`lab/parsers.py`): `regex` (any user@host:path$ at line start, PS2 "> " lines joined), `regex-tuned`
  (this user and host, anywhere in a line), `marks` (A/B/C/D at face value), `marks-strict` (ignore marks with another
  aid=; D without C means the output began after the typed line).
- 10 sessions per shell, commands shuffled with seeds 1-10. The parsers of one side read the same recordings.
- Timing: `true` x 1,000 in one session, 30 sessions per condition, order rotated, one warm-up round.

## Results (sandbox/out/osc133-command-blocks/results/)

| | regex | regex-tuned | marks | marks-strict |
|---|---|---|---|---|
| boundary and text exact | 65 % | 85 % | 90 % | 100 % |
| output exact | 65 % | 85 % | 90 % | 100 % |
| exit status | 0 % | 0 % | 95 % | 100 % |
| blocks found (truth 200) | 260 | 240 | 210 | 200 |

Every kind scored 0 or 100 %, identical in all 10 orders. Timing medians: plain 14.5 us, marks 27.2 us, plain again
14.7 us per command; 46 vs 165 bytes per command.

## Caveats

- The totals follow the mix of kinds we chose. Read the per-kind rows.
- The two strict rules were added after seeing plain marks fail on those two kinds, so 100 % is not a blind result.
- The first draft of the raw-marks files also contained a prompt lookalike, which made the regex fail there for
  another reason. Changed to a bare "$ " prompt so that kind tests marks only.
- Not tested: zsh, line wrapping, pasted multi-line input, full-screen programs, background output, ssh, other prompts.
- Timing is bash plus our reader, not a terminal drawing a screen.
