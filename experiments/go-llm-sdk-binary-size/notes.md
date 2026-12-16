# go-llm-sdk-binary-size: notes

Source item: "The Anthropic and OpenAI SDKs blew up my Go binary size by 75 MB"
(https://jo3-l.dev/posts/chonky-sdk/, HN discussion 50906767, 2026-12-15; fit 1.896,
17th of 106 on the 2026-12-16 digest). Claims: a small Go program that calls LLM APIs
grew past 100 MB, ~75 MB of it from the two official SDKs (Anthropic 25 MB, OpenAI 51 MB);
cause 1: a reflect `MethodByName` with a non-constant name (html/template) turns off the
linker's dead-code elimination of exported methods, ~500 service methods stayed although
one was called; without html/template: Anthropic 8 MB, OpenAI 25 MB (the next sentence
says 12 MB and 29 MB); cause 2: SDK `init` functions register union types. The article
gives no Go version, SDK versions or build flags.

## Security review (before any fetch)

- Builds and measures local binaries only. No program talks to the real Anthropic or
  OpenAI APIs: every client gets `WithBaseURL(http://127.0.0.1:18080)` and a dummy key,
  and talks to `cmd/mock` (stdlib only) inside the container, which has `--network none`
  during every step. No account, API key, paid service or GPU.
- Dependencies: github.com/anthropics/anthropic-sdk-go v1.84.0 and
  github.com/openai/openai-go/v4 v4.9.0 (latest tags on 2026-12-16), with their
  dependencies pinned in app/go.mod + app/go.sum (18 indirect modules: tidwall/*,
  otel, invopop/jsonschema, ...). Public source, built from source; Go module download
  runs no code; `go mod verify` checks hashes. Module cache after fetch: about 43 MB.
- The Anthropic client is built with `option.WithoutEnvironmentDefaults()` so it does
  not look for credentials in env vars or profile files; the OpenAI client needs
  `option.WithUnsafeAllowHTTP()` to send its (dummy) key over plain HTTP to loopback.
- Toolchain: Go 1.27.5 from the existing sandbox image (sha256-checked go.dev tarball).
- Network only in `[fetch]` (`go mod download && go mod verify`).

## Question

With current SDK versions, how much do the two official Go SDKs add to a binary that
makes one call each, compared with the same calls written with net/http? How much of
that comes from reflection turning off dead-code elimination (html/template), and does
it matter whether the client itself is visible to reflect?

## Setup

- `app/` one module, programs in `cmd/`: `sdk-anthropic` (Messages.New),
  `sdk-openai` (Chat.Completions.New), `sdk-both`, `direct` (both requests with
  net/http + encoding/json), `mock` (local stand-in, logs request bodies).
- Three build modes per program, chosen by build tags, same `main.go`:
  - `plain`: the reply is printed with fmt + html.EscapeString (site/plain.go);
  - `tmpl` (`-tags tmpl`): the same line through html/template (site/tmpl.go);
    the template data is `{Name, Reply string}`;
  - `tmplclient` (`-tags tmpl,tmplclient`): the template data also holds the client
    (`Client any`, never printed) — the shape of a web app that keeps its API clients
    in the struct it hands to templates. `direct` passes `http.DefaultClient`.
- Two link settings: default, and `-ldflags='-s -w'` (no symbol table, no DWARF).
- Go 1.27.5 linux/arm64 container, 2 CPUs, 2 GB.

## Method (measure.py)

- build: 4 programs x 3 modes x 2 link settings = 24 binaries; file size in bytes.
- check (fails loudly): every binary prints exactly the expected reply lines; build
  info tags match the mode; html/template linked in exactly in tmpl modes; the mock got
  the expected number of requests; every program sent the identical JSON body per
  endpoint, and the net/http bodies equal the SDK bodies.
- symbols: `go tool nm -size` on default binaries: symbols whose name contains an SDK
  module path (count, summed sizes) and SDK `(*XxxService).Method` symbols.
  Summed nm sizes miss pclntab/funcdata etc., so they understate the SDK's share.
- buildtime: `go build` of sdk-both and direct (plain, default) with a fresh GOCACHE
  that holds only the prebuilt standard library, 1 warm-up + 5 runs; every rebuild must
  be byte-identical to the first build (reproducibility control).
- startup: wall time from spawn to exit and max RSS of each default binary, 3 warm-up +
  50 runs, round-robin over binaries, mock running.
- Control: html/template (+ client) in the `direct` program, i.e. without any SDK.

## Results (run recorded for the post: sandbox/out/go-llm-sdk-binary-size)

Sizes in bytes (results/before/sizes.json, results/after/sizes.json; identical in all 3 runs,
every rebuild sha256-identical). Increment = minus `direct` built the same way.

| program / mode | default | -s -w | increment (default) | service methods | SDK symbols |
|---|---|---|---|---|---|
| direct plain | 9,248,821 | 6,291,719 | 0 | 0 | 0 |
| direct tmpl | 11,975,893 | 8,192,263 | 0 | 0 | 0 |
| direct tmplclient | 11,977,988 | 8,192,263 | 0 | 0 | 0 |
| anthropic plain | 16,490,393 | 11,075,847 | 7,241,572 | 1 | 7,355 |
| anthropic tmpl | 23,282,616 | 15,597,831 | 11,306,723 | 1 | 14,841 |
| anthropic tmplclient | 36,141,043 | 24,510,727 | 24,163,055 | 429 | 31,203 |
| openai plain | 30,503,176 | 20,054,279 | 21,254,355 | 1 | 33,180 |
| openai tmpl | 35,447,519 | 23,331,079 | 23,471,626 | 1 | 37,051 |
| openai tmplclient | 55,269,057 | 37,355,783 | 43,291,069 | 495 | 61,889 |
| both plain | 40,862,537 | 26,804,487 | 31,613,716 | 2 | 48,206 |
| both tmpl | 47,730,591 | 31,326,471 | 35,754,698 | 2 | 54,541 |
| both tmplclient | 79,715,995 | 53,805,319 | 67,738,007 | 924 | 94,550 |

- Article: SDKs 75 MB (Anthropic 25, OpenAI 51), ~500 methods; without html/template 8 (or 12)
  and 25 (or 29) MB. Closest shape here: tmplclient (24.16 / 43.29 / 67.74 MB, 429 / 495 /
  924 methods). tmpl alone (template sees only strings) gives 11.31 / 23.47 / 35.75 MB with
  1 / 1 / 2 service methods.
- Control: html/template costs 2.73 MB in direct; handing http.DefaultClient to it adds
  2,095 bytes (stripped: 0).
- nm symbol bytes for SDK symbols (both): 6.67 / 7.44 / 14.47 MB, well below the size
  increments (pclntab etc. not attributed to named symbols).
- Unexplained: Anthropic symbol count is 7,355 alone but 14,979 in sdk-both plain.

Cache-less build (fresh GOCACHE with prebuilt std, warm-up + 5; results/before/buildtime-*.json,
results/after/buildtime-direct.json), 2 GB / 2 CPU container:

| | median s | min-max s | peak RSS of largest process, median MiB (min-max) |
|---|---|---|---|
| sdk-anthropic | 16.44 | 15.68-21.12 | 2039.5 (2036.9-2043.2) — pinned at the 2 GiB cap |
| sdk-openai | 24.78 | 24.58-25.58 | 2041.8 (2040.9-2044.3) — pinned at the cap |
| direct | 0.24 | 0.23-0.30 | 148.2 (146.3-149.8) |

Supplementary, 6 GB cap (uncapped.sh -> sandbox/out/go-llm-sdk-binary-size/extra/
peak-rss-uncapped.json, 3 builds each, same lock, --network none): peak RSS median
sdk-anthropic 2368.8 (2354.6-2370.0), sdk-openai 2488.6 (2479.8-2498.1), sdk-both 2440.3
(2417.4-2469.6), direct 149.7 MiB. Times there (14.15 / 32.48 / 33.59 / 0.25 s) are not
used: OpenAI was slower than under the 2 GB cap, so host noise dominates. Binary sizes in
that run differ by a few hundred bytes from the term run because the build directory path
(no -trimpath) differs. Note: rerunning `digest term` wipes sandbox/out/<slug>, so run
uncapped.sh after it.

Start-to-exit (3 warm-up + 50 round-robin runs, ms, median (min-max); results/*/startup.json):
direct 1.50 (0.95-3.05) / 1.55 / 1.66; sdk-both 3.24 (2.14-4.43) / 3.07 (2.19-5.59) /
3.62 (2.65-5.54); sdk-anthropic 1.89 / 2.12 / 2.40; sdk-openai 2.22 / 2.38 / 2.77
(single-SDK programs send 1 request, direct and sdk-both send 2).

## Caveats

- The article has no code; "client handed to the template" is one shape that reproduces
  its size, not necessarily the author's. Other paths (clients in `any` for loggers, debug
  dumps, reflection in other deps) not tried. The `init` union registration (cause 2) not
  measured separately. arm64 only.

## Earlier runs (discarded) and what they still tell

- run1-discarded.log: two measurement bugs. (1) buildtime reused one output path, so from
  the 2nd rep `go build` found an up-to-date binary and skipped the link (direct: 0.06 s).
  (2) max RSS from wait4 of the started program reported ~22 MB for every binary: Linux
  keeps ru_maxrss across exec, so it was the forked Python parent's RSS. Fixed: a fresh
  output path per rep; startup RSS dropped. Sizes, symbols and checks of that run are
  identical to the final run (builds are reproducible).
- run2-oom.log: cache-less `go build ./cmd/sdk-both` in the 2 GB container: warm-up
  82.87 s, reps 56.23 / 59.64 / 63.06 s, then rep 4 failed with
  `github.com/anthropics/anthropic-sdk-go: .../compile: signal: killed` (OOM: the
  Anthropic and OpenAI packages compile in parallel on 2 CPUs). Build time is therefore
  measured per SDK (sdk-anthropic, sdk-openai), with the peak RSS of the largest build
  process recorded, instead of sdk-both. The replay recording of this run also failed
  (scenario.py not found in the stage mount), so it was rerun anyway.
