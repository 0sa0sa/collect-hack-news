---
name: hands-on-post
description: Write a hands-on post for this tech digest blog end to end - pick a runnable item from the day's HN/Lobsters digest, run a real Before/After experiment in the Docker sandbox (web UI via scenario.py + Playwright, or CLI/Go/Rust via steps.toml + `digest term`), measure honestly, write the Japanese post with newcomer context and figure.compare Split figures, render the Zundamon-narrated explainer and demo videos, pass the privacy gate, build and commit. Use when asked to write, add or redo a hands-on post / 実験ノート / ハンズオン記事 for this repo.
---

# Hands-on post

One post = one experiment that actually runs, shown as Before/After. Everything runs from the repo root. Reference post for each kind: `content/posts/2026-12-13-no-slop-ui.md` (web UI) and `content/posts/2026-12-14-canonical-infohash.md` (Go/Rust CLI).

## 1. Pick the item

```sh
uv run digest handson                      # claude -p triages the latest day's summaries -> data/handson/<day>.json
python3 -c "import json;d=json.load(open('data/handson/<day>.json'));[print(v['slug'],v['effort'],v['title']) for v in d['items'] if v['verdict']=='run']"
```

Each `run` item carries a slug, an experiment plan (Before/After, old vs new release, claimed vs measured, or two tools side by side), 2–4 metrics of our own, what to fetch, and a first safety note. Take one whose post does not exist yet (`content/posts/*-<slug>.md`). The plan is a starting point: improve the metrics if a better measure of the article's claim exists, and say in 「なぜ選んだか」 why this item and these metrics.

## 1.5. Security review (before anything runs)

The triage read only our summary. Read the source itself before the first fetch, and stop (write `experiments/<slug>/SKIPPED.md` with the reason, no post) if any of these holds:

- It acts on systems we do not own: scanning, exploitation, scraping, load tests, other people's credentials.
- Install or build runs code fetched at install time (`curl | sh`, postinstall scripts that download, prebuilt binaries of unknown origin) and cannot be built from source instead.
- It is malware, credential theft, auth bypass, surveillance or personal-data collection, or the post would amount to a working exploit beyond the public advisory.
- It needs an account, API key, paid service, GPU, real device or more than ~2 GB of downloads.
- The experiment would execute known-malicious code (a backdoored release, a malware sample). Checking a fix or a detector is fine; running the payload is not.
- Something on the measured path phones home (telemetry, auto-update, model auto-download) and does not work with the network off.

Since triage v2 the first pass leans toward `run` on feasibility and stays strict on safety, so expect more items that turn out not to fit: this review is where they stop. Feasibility doubts (a missing patch, a setup that will not fit 60 minutes) end in `SKIPPED.md` with what you tried; safety doubts end in `SKIPPED.md` before any fetch. Everything runs inside the Docker sandbox, never on the host.

Pin every dependency to a version or commit, fetch only in `[fetch]`, and keep every step at `--network none`. Note what you checked in `notes.md` and in the post's 「環境（サンドボックス）」.

## 2. Build the experiment: `experiments/<slug>/`

Before = the usual/old way, After = the article's technique. Same input data, same task, same machine for both.

- **Web UI**: `scenario.py` (`async def run(page, demo)`, all actions through `demo`, `demo.mark(id, label)` before each step), optional `setup.sh`, then `sandbox/run.sh experiments/<slug>`. See README 「実験ノート」.
- **CLI / Go / Rust**: `steps.toml` (shape at the top of `src/digest/term.py`) with `[[side]]` before/after and `[[side.step]]` `title`/`cmd`/`expect`/`exit`; downloads only in `[fetch]` (steps run with `--network none`); commit lockfiles. Then:
  ```sh
  uv run digest term <slug>            # run.json, recording.mp4, timeline.json, content/media/<slug>-term-{before,after}.mp4
  uv run digest term <slug> --no-run   # re-record only
  ```
  Put measurement in a step that writes JSON listed in `artifacts`; `charts.py` (`charts(run, out_dir) -> {name: svg}`) turns it into `content/media/<slug>-chart-<name>.svg`. Use the `dataviz` skill for charts.
- Write `notes.md`: question, setup, method, results table, caveats.

## 3. Measure honestly

- Repeat (≥10 runs per condition, warm-up first) and report median and min–max, not one number.
- Add a control when you can (a variant that changes nothing that matters should not move).
- State what the number does and does not show, run-to-run variance across whole runs, and what you did not test. Never invent or round away numbers; copy them from run.json / metrics.json.

## 4. Write the post: `content/posts/YYYY-MM-DD-<slug>.md`

TOML front matter (`title`, `date`, `tags`, `summary`; `video`/`poster` are set by embed). Japanese. Sections, in order:

1. `## はじめに読む前提` – for first-time readers: what the language/tool is, compile vs interpret where relevant (「Go はコンパイル言語なので、実行前に go build で機械語のバイナリを作る」), every term used later, why the problem matters.
2. `## 何を試したか` (link the article and the discussion), `## なぜ選んだか`, `## 環境（サンドボックス）` (versions, isolation, when network was on).
3. Code, terminal recording and results Before/After, every pair as a Split figure:
   ```html
   <figure class="compare" data-labels="Before,After">
   <div class="compare-before"><pre><code class="language-go">…escaped…</code></pre></div>
   <div class="compare-after">…same kind: <pre>, <img>, or <video muted playsinline controls src="../../media/<slug>-term-before.mp4"></div>
   <figcaption>…</figcaption>
   </figure>
   ```
   Escape code/terminal text as HTML (markdown is not processed inside). Pull snippets and outputs from `sandbox/out/<slug>/run.json` (`sides[].files`, `steps[].output`) instead of retyping. Optional `data-variants` + per-pane `data-variant` for several pairs in one figure. Charts go in `<figure class="diagram"><img src="../../media/…svg" alt="…"><figcaption>…</figcaption></figure>`.
4. `## 計測の方法と、数字が示すこと・示さないこと`, `## まとめ`, `## 再現方法` (commands), and the credit line 「VOICEVOX:ずんだもん」.

## 5. Videos and diagrams

VOICEVOX must be up (`docker start voicevox`; `curl -s 127.0.0.1:50021/version`).

```sh
uv run digest video script <slug>   # claude -p --model claude-opus-5-5, prompt src/digest/prompts/video-script.v2.md
uv run digest video render <slug>   # content/media/<slug>-{explainer,demo}.mp4 + .jpg
uv run digest video embed <slug>    # ≥6 explainer diagrams into the post + front matter video/poster
```

The explainer opens with newcomer-context diagrams (prompt v2). Read the scripts in `content/scripts/` and fix facts by hand before rendering. Add the demo video to the post with a sentence on what it shows. The post needs ≥6 diagrams in total (explainer figures + charts).

## 6. Verify

- Inspect frames of every video with the Read tool (`ffmpeg -ss <t> -i x.mp4 -frames:v 1 f.png`): typing visible, output readable, subtitles in Japanese, diagrams legible, each demo clip shows its own step (clips stop `MARK_LEAD` = 0.3 s before the next mark, `src/digest/video.py`). `ffprobe` the durations.
- `uv run --with pytest pytest` and `uv run digest build` (the privacy gate scans posts, scripts, config, sandbox/out; it refuses to build on emails, handles, home paths, tokens). Look at `_site/posts/<slug>/` in a browser.
- No personal info anywhere: names, handles of private people, emails, home paths, notifications in recordings. Mask repo owner handles of individuals (see `experiments/no-slop-ui/setup.sh`).

## Running several posts at once

When the operator fans out one agent per slug, each agent owns only its own paths: `experiments/<slug>/`, `sandbox/out/<slug>/`, `content/posts/YYYY-MM-DD-<slug>.md`, `content/scripts/<slug>-*`, `content/media/<slug>-*`. It does not commit, push, run `digest slides`, `digest narrate` or `digest media publish` (they write shared files: the operator runs them once at the end), and builds into its own folder (`uv run digest build --out .cache/site-<slug>`). Measurements take a machine-wide lock (`digest term` and `sandbox/run.sh` wait for each other), so timings are not skewed by the other agents; building, fetching and video work run in parallel.

## Daily batch (the 7:00 run)

After `ops/x-crawl.sh` has summarized the day:

1. `uv run digest handson` (latest day; only the day's published items, which never repeat an earlier day).
2. Take up to 4 `run` items whose post does not exist yet (`content/posts/*-<slug>.md`, `experiments/<slug>/SKIPPED.md`), smallest `effort` first.
3. One fresh agent per item, all at once. Brief: this skill, the item's slug and day, and the parallel rules above. Lessons that cost a rerun before: no `@` in result file names; keep the `digest term` run under ~15 minutes; a sanity-check step that fails loudly on a wrong workload or wrong output.
4. When all are back, the operator alone: check each post's headline numbers against `sandbox/out/<slug>/` and look at a frame of every video; then, holding `private/local-job.lock`, `digest media publish`, `digest slides post/<date>-<slug> …`, `digest narrate post/<date>-<slug> …` (pass each key as its own argument); then commit per post (experiment, images, post, scripts, slide), then `data/narration.json` and `data/slides/index.json`; `ops/push.sh` (rebase, gitleaks, authors, privacy gate, media check; it pushes only if all pass); check every image and one video on the live pages.

## 7. Commit

Small ordered commits, staging only your own paths (`git add <paths>`, never `-A`): experiment → media → post/scripts. Media means every image the post uses (`content/media/<slug>-*.svg|jpg|png`): they are committed, only `.mp4`/`.mp3` live in the release. `digest media check` refuses a post whose image is not committed (a local build still shows it, the live page would not). Messages `type(scope): subject`, ending with the Co-Authored-By line the session asks for. Videos are not committed (`content/media/*.mp4` is gitignored): run `uv run digest media publish` to upload them to the `media` GitHub release before pushing. Then `uv run digest slides post/<slug>` draws the one-page overview slide that leads the post (look at it: every number must be in the post), and `uv run digest narrate post/<slug>` makes the read-aloud mp3 (Soniox TTS) and uploads it itself; commit `data/slides/` and the `data/narration.json` change with the post. CI runs `digest media check` and refuses to deploy a post whose video is missing from the release. Push only when asked; CI (`.github/workflows/digest.yml`) builds and deploys on push to main.
