# static-git-dumb-http: notes

Source item: "Publishing Git repos with a static site generator" (alexwlchan, 2026-12),
on the 2026-12-27 digest. The author renders public repos to static HTML with their own
generator (inspired by Stagit), uploads the pages and the `.git` directory, and serves
them with Caddy. "Git's dumb protocol" lets readers `git clone` the URL with no
Git-specific code on the server. The article gives no clone numbers and does not name
the files dumb HTTP needs.

## Security review (before anything ran)

- The article: publishing one's own repositories. No third-party system, no exploit.
- Nothing is downloaded. Git 2.43.0 (Ubuntu package already in the sandbox image) is the
  client and, via `git http-backend`, the smart server. The static server, the CGI glue
  and the delay proxy are ~150 lines of Python stdlib in `lab/lab.py`. So there is no
  `[fetch]` phase, and every step runs with `--network none` on 127.0.0.1.
- Triage listed Caddy (prebuilt binary) and Stagit (+ libgit2). Not used: the question
  is the protocol, so one Python server serving both ways holds the server code fixed,
  and HTML generation is not on the clone path. This also avoids a prebuilt binary.
- The repository is synthetic (fixed seed, author `lab <>`, fixed dates), built with
  `git fast-import`: no personal data, same hashes on every run (HEAD 25b7cdd93265).

## Question

How does cloning a repository served as plain static files (dumb HTTP) compare with the
usual smart HTTP (`git http-backend`): time, requests and bytes, at RTT 0 and 20 ms?
Which extra files and server-side steps does the static way need, and what happens to
updates (fetch after a push)?

## Setup

- Repository: 1000 commits, 240 files in 12 directories (60-140 lines of pseudo-code
  each); each commit edits 1-3 files. 7168 objects.
  - `repo-packed.git`: one pack, deltas recomputed (`git repack -a -d -f`, then `gc`):
    1.19 MB, 26 files on disk.
  - `repo-loose.git`: the same 7168 objects as separate loose files: 4.45 MB, 7190 files.
  - `repo-noinfo.git`: packed, with `info/refs` and `objects/info/packs` deleted.
- Server: one Python `ThreadingHTTPServer`, HTTP/1.1 keep-alive, `TCP_NODELAY` (as Go's
  net/http, i.e. Caddy, does). `/<repo>.git/...` = static files; `/smart/<repo>.git/...`
  = CGI to `git http-backend`. Each request is one JSON log line (path, status, bytes
  in/out incl. headers, connection id, server time).
- Delay proxy on :8099 holds each chunk 10 ms each way (RTT 20 ms). Latency only.
- Client: `git clone -q` / `git fetch -q`, HOME empty, no system config, defaults
  (protocol v2 for smart, `http.maxRequests` 5).
- Incremental: server repo reset to `repo-packed`, then a real `git push` of 5 commits
  (37 objects; receive-pack keeps <100 objects loose), then a server policy, then a
  fetch from a client that has the 1000 commits. Policies: none ("push"),
  `update-server-info` (what `hooks/post-update.sample` runs), `repack -d`
  (new objects into a small pack), `repack -a -d` (everything into one new pack).

## Checks (each fails the step with SANITY FAIL)

HEAD hash and commit count after every clone/fetch; `git fsck` + clean worktree on the
first and last rep; the protocol seen in the server log is the one asked for (no
upload-pack in dumb runs, nothing but upload-pack in smart runs); the push left loose
objects; dumb without info/refs must fail; dumb `--depth 1` must fail and smart must
work; dumb byte counts must be identical across reps, smart within 1 %.

An early run caught two setup artefacts, both fixed before the final run:
1. Without `TCP_NODELAY` the Python server's header and body writes hit Nagle's
   algorithm: dumb loose clone took 62 s at RTT 0 with only 1.3 s of server time.
2. Without `repack -f` the pack kept fast-import's weak deltas (3.28 MB). The control
   (smart from the loose repo sent 0.83 MB vs 2.92 MB from the "packed" one) exposed it.

## Results (sandbox/out/static-git-dumb-http/results/summary.json)

Clone (10 reps + 1 warm-up, except dumb loose RTT 20: 3 reps, no warm-up, 49 s each):

| condition | median s | min-max s | requests | bytes to client |
|---|---|---|---|---|
| smart packed RTT 0 | 0.065 | 0.061-0.071 | 3 | 830,356 |
| smart packed RTT 20 | 0.141 | 0.136-0.144 | 3 | ~830 k |
| smart loose RTT 0 (control) | 0.414 | 0.404-0.455 | 3 | 829,042 |
| dumb packed RTT 0 | 0.079 | 0.068-0.165 | 8 | 1,032,306 |
| dumb packed RTT 20 | 0.283 | 0.267-0.302 | 8 | 1,032,306 |
| dumb loose RTT 0 | 1.386 | 1.095-1.747 | 7170 | 5,800,323 |
| dumb loose RTT 20 | 49.348 | 48.142-50.418 | 7170 | 5,800,323 |

Fetch after a 5-commit push (10 reps + 1 warm-up each):

| condition | RTT 0 median s | RTT 20 median s | requests | bytes |
|---|---|---|---|---|
| smart | 0.019 | 0.091 | 3 | 20,234 |
| dumb, push only | 0.004 | - | 2 | 478 (client stays on old HEAD) |
| dumb, update-server-info | 0.011 | 0.389 | 39 | 31,519 |
| dumb, repack -d | 0.012 | 0.239 | 8 | 23,189 |
| dumb, repack -a -d | 0.064 | 0.296 | 8 | 1,036,198 |

Shallow: dumb `clone --depth 1` exits 128 ("dumb http transport does not support
shallow capabilities"); smart sends 284,914 bytes.

## Caveats

- Python server, not Caddy: absolute times are not Caddy's. Server time per request is
  logged; for dumb loose at RTT 0 it is 1.08-1.56 s per clone against 1.10-1.75 s wall (threads overlap), so
  part of that figure is our server. The RTT 20 figure is dominated by round trips.
- One synthetic repo shape (small text files, 1000 commits). Bigger repos, binary files,
  and real network bandwidth/loss were not tested.
- A real bare repo does not stay all-loose: `receive.autogc` runs `git gc --auto` after a
  push once ~6700 loose objects pile up. The loose case is the worst case.
- Smart pack bytes vary by a few hundred bytes between reps (threaded delta search).
- The dumb packed clone's extra 202 kB over smart is the pack `.idx` file; the 5 extra
  requests are HEAD, objects/info/packs, a 404 for the head commit as a loose object,
  and two 404s for `objects/info/(http-)alternates`.
