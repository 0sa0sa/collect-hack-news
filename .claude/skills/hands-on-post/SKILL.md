---
name: hands-on-post
description: Write a hands-on post for this tech digest blog end to end - pick a runnable item from the day's HN/Lobsters digest, run a real Before/After experiment in the Docker sandbox (web UI via scenario.py + Playwright, or CLI/Go/Rust via steps.toml + `digest term`), measure honestly, write the Japanese post with newcomer context and figure.compare Split figures, render the Zundamon-narrated explainer and demo videos, pass the privacy gate, build and commit. Use when asked to write, add or redo a hands-on post / 実験ノート / ハンズオン記事 for this repo.
---

# Hands-on post

One post = one experiment that actually runs, shown as Before/After. Everything runs from the repo root. Reference post for each kind: `content/posts/2026-12-13-no-slop-ui.md` (web UI) and `content/posts/2026-12-14-canonical-infohash.md` (Go/Rust CLI).

## 1. Pick the item

```sh
uv run digest collect                      # data/daily/<UTC date>.json, items ranked by fit
python3 -c "import json;d=json.load(open('data/daily/<date>.json'));[print(i['fit'],i['title'],i['url']) for i in d['items'][:30]]"
```

Take the highest-fit item that can be exercised for real in the sandbox in about 10 minutes: a tool, library, spec with test vectors, CLI, or UI technique. Skip papers, news and opinion. If nothing fits today, take the best runnable one and say why in the post's 「なぜ選んだか」 with the fit breakdown (`src/digest/scoring.py`: topic weights + 0.5 × popularity; note which keywords hit, title or URL).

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

## 7. Commit

Small ordered commits, staging only your own paths (`git add <paths>`, never `-A`): experiment → media → post/scripts. Messages `type(scope): subject`, ending with the Co-Authored-By line the session asks for. Videos are not committed (`content/media/*.mp4` is gitignored): run `uv run digest media publish` to upload them to the `media` GitHub release before pushing. Then `uv run digest slides post/<slug>` draws the one-page overview slide that leads the post (look at it: every number must be in the post), and `uv run digest narrate post/<slug>` makes the read-aloud mp3 (Soniox TTS) and uploads it itself; commit `data/slides/` and the `data/narration.json` change with the post. CI runs `digest media check` and refuses to deploy a post whose video is missing from the release. Push only when asked; CI (`.github/workflows/digest.yml`) builds and deploys on push to main.
