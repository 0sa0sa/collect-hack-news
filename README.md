# Tech Digest

Hacker News / Lobsters の公開データを定期収集し、興味プロファイル（`config/interests.toml`）でランク付けして GitHub Pages にブログとして公開します。手書きの「実験ノート」（`content/posts/`）も同じサイトに載ります。

## セットアップ

1. リポジトリを GitHub に push する。
2. Settings → Pages → Build and deployment の Source を **GitHub Actions** にする。
3. Actions タブから `digest` ワークフローを手動実行（以後 6 時間ごとに自動実行）。

ワークフロー（`.github/workflows/digest.yml`）は `collect` → `data/` に差分があれば main へコミット → `build` → Pages へデプロイ、の順に動きます。`BASE_URL` は `actions/configure-pages` の `base_path`（プロジェクトサイトなら `/<repo名>/`）から自動設定されます。`content/`・`config/`・`src/` への push でも再ビルドされます。

## コマンド

```sh
uv run digest collect   # 全ソース取得 → URL で重複排除 → スコア → data/daily/YYYY-MM-DD.json（日付は日本時間）
uv run digest summarize # 最新日の全項目を読んで日本語の要約 → data/summaries/（この Mac だけ）
uv run digest build     # _site/ を生成（index, daily, archive, posts, picks, feed.xml, media/）
uv run --with pytest pytest
python3 -m http.server -d _site   # ローカル確認
```

- `collect` は冪等です。同じ日に再実行すると既存ファイルとマージされ、同じ記事は points/comments だけ更新されます。
- 取得に失敗したソースはログを出してスキップします（全ソース失敗時のみ終了コード 1）。
- 環境変数: `BASE_URL`（既定 `/`）、`SITE_URL`（フィードの絶対 URL 用、任意）。

## X（ローカルの Chrome で巡回）

X は CI からは取れないので、この Mac で巡回し、結果の `data/x/YYYY-MM-DD.json` だけをコミットします。

**普段使いの Chrome から（標準）**: Claude Code セッションが chrome-live MCP で既存の Chrome に接続し、ブックマーク・いいね・フォロー中タイムラインで `ops/x-snapshot.js` を `evaluate_script` して `private/x-snap/<page>.json` に保存します。スナップショットに残るのは外部リンク（t.co 含む）といいね・リポスト数だけで、本文・名前・ハンドルはページの外に出ません。広告（プロモーション表示、`twclid` 付きリンク）は除外します。`uv run digest x ingest` がそれを `data/x/` に取り込み、成功したらスナップショットを消します。Chrome の新しいリモートデバッグは接続のたびに許可ダイアログを出すため、launchd などの無人ジョブからは既存 Chrome に接続できません（2026-12-14 に確認）。セッション内の定期実行で、毎朝 7:00 に回します。ローカルのジョブはまず CI の収集（`digest` ワークフロー）を起動して終わるのを待つので、その朝に集めた項目まで要約されます。GitHub の定期実行は遅れたり抜けたりするためです。日付は日本時間で区切るので、朝の実行はその日のページを作ります。

**専用プロファイルから（無人で回したい場合）**: `private/x-profile/`（gitignore 済み）に一度ログインしておけば `digest x crawl` が単独で巡回できます。CI の `collect` は `x` ソースとしてこのファイル（直近 48 時間に初めて見たもの）をネットワークなしで読み込みます。

```sh
uv run digest x login     # 専用プロファイルで x.com/login を開き、ログインを待つ（最大 10 分）
uv run digest x crawl     # フォロー中タイムライン・ブックマーク・いいねを各 8〜12 回スクロール → data/x/
ops/install-launchd.sh    # 毎朝 7:00 に ops/x-crawl.sh（crawl → CI に収集させて待つ → pull --rebase → summarize → data/x/ と data/summaries/ だけ commit → push）
ops/uninstall-launchd.sh
```

- 投稿ごとに取るのは外部リンクの URL と、いいね数・リポスト数だけ。本文・投稿者名・ハンドルはメモリ上でも捨て、`private/` にも保存しません。
- 各リンクのタイトル（og:title か `<title>`）を取得し、`config/interests.toml` のトピックに 1 つ以上当たり、`config/x_denylist.txt`（SNS・求人・行政・通販・金融・成人向けなど）に入っていないものだけを書きます。個人情報らしい文字列（プライバシーチェックのパターン）を含むものも捨てます。
- 公開データにはブックマーク/いいね/タイムラインの区別はありません（`source` は `x`）。`points` = 共有した投稿のいいね合計、`comments` = 共有した投稿の数。同じ日に再実行すると URL ごとに大きいほうの値でマージします（冪等）。
- ログインが切れると `crawl` は終了コード 2 で止まり、`private/x-crawl.log` に「run `uv run digest x login`」と出ます。

## ピックの要約（ローカルの claude -p）

その日に集めた項目は、リンクを並べるだけでなく、すべてこのブログが記事を読んで日本語の要約ページ `/picks/<id>/` を作ります。一覧のタイトルはこの要約ページへのリンクです。本文・議論・大元の情報源のどれも読めなかった項目（ログイン壁・有料記事・中身のないページ）だけは要約を作らず、元のページへ直接リンクします。要約は 3 件ずつ並列に作ります。`claude -p --model claude-opus-5-5` はこの Mac でしか認証されていないので、CI ではなく launchd のローカルジョブ（`ops/x-crawl.sh`）が CI の収集データを pull した後に実行し、`data/summaries/` をコミットします。X の巡回が失敗しても要約は作ります。

```sh
uv run digest summarize                      # 最新日の全項目（トップページと同じ並びの順に）
uv run digest summarize --date 2026-12-14 --top 5   # 上位 5 件だけ
```

SpeakerDeck のスライドは画像ですが、デッキのページにはスライドごとの文字（Transcript）が載っています。これを「スライド N: …」の本文として読みます。

- 1 件 = `data/summaries/<id>.json`（id は正規化した URL のハッシュ 12 桁）。形は `src/digest/summaries.py` の冒頭にあります。要約・要点・あなたにとって・議論の傾向・図解（自己完結の SVG）と、`status`（`ok` / `unavailable`）、`model`、`prompt_version`。
- 冪等です。同じ URL で現在の `prompt_version` の要約があればスキップします。プロンプト（`src/digest/prompts/pick-summary.v1.md`）の契約を変えたらファイル名と `PROMPT_VERSION` を上げると、次の実行で作り直します。3 件ずつ並列に処理し（それぞれ別のファイルに書くので競合しません）、失敗した記事はログを出して飛ばします。
- 本文は HTML なら trafilatura で本文だけ、PDF なら先頭 15 ページを pypdf で取り出し、4 万字までモデルに渡します。議論は HN（Algolia の items API）/ Lobsters のトップレベルのコメント本文だけで、投稿者名は渡しません。
- 本文が取れない（有料記事・403・本文が短すぎる）ときは `unavailable` として議論だけを要約し、ページに「本文は取得できませんでした」と出します。記事の中身は作りません。
- モデルの出力はここで検証し、不正なら問題点を添えて 1 回だけ再生成します。検証するのは形と長さ、40 字を超える引用、本文から 50 字以上の丸写し、ユーザー名やメールなど個人情報らしい文字列、SVG の外部参照とイベント属性です。
- ページには元記事へのリンクを目立つ位置に置き、「要約: Claude Opus 5.5（自動生成）」と自動生成である旨を書きます。トップと日別ページでは要約のある記事に 2〜3 行の抜粋が付き、タイトルが要約ページへ、ホスト名が元記事へリンクします。フィードにも載ります。


### 大元の情報源までたどる

ピックの記事が別のものを紹介・報道・書き起こした記事の場合は、大元の情報源も読んでから要約します。大元の情報源の種類は 4 つです。動画（講演・対談）、論文（arXiv・学会・DOI）、公式発表（当事者のブログ・プレスリリース・リリースノート・アドバイザリ）、調査報告（調査を実際に行った側の元記事やレポート）。

見つけ方は 2 段階です（`src/digest/origins.py`）。

1. **URL だけで決まるもの（`find`）**：ページそのものが arXiv の論文や YouTube の動画である場合と、記事の URL に動画の ID が入っている場合です。
2. **モデルが選ぶもの（`choose`）**：それ以外のときは、記事本文の外部リンクに、ページ内のどこかにある論文リンク（DOI・arXiv・Nature など。本文の外の「DOI: …」行に置かれることが多い）と埋め込み動画を加えた一覧を、Opus（プロンプト `origin-select.v1.md`）に見せます。モデルは、記事が主に伝えている一次情報を 1 つ選ぶか、何も選びません。参考リンク、関連記事、公式発表に添えられた紹介動画、記事そのものが一次情報の場合は選びません。選ばれた番号は、モデルに見せた一覧と照合してから使います。

取得の方法は種類ごとに決まっています（`FETCHERS`）。動画は、動画の言語の字幕を 1 本だけ取ります（YouTube は複数の言語を取りに行くと 429 を返すため）。arXiv の論文は、API で取ったタイトル・要旨と、PDF の先頭 15 ページを使います。そのほかの論文・公式発表・調査報告は、ページ本文を取ります。

要約するモデルには、記事と大元の情報源の両方を渡します。モデルは `origin_is_basis` で、記事がそれを主に伝えたものかをもう一度判定します。true なら、大元の情報源を一次情報として要約し、ピックのページに「大元の情報源」としてリンクを出します。書き方は種類ごとに分けます。論文なら、著者の結果と記事の解釈を分けます。公式発表なら「〜社は〜としている」と書きます。自動字幕は引用せず、誤認識と確信できる語だけを直します。

2026-12-14 のピックと報道記事、計 19 件で試した結果です。一次情報が選ばれたのは 4 件で、対談の書き起こし記事 → YouTube 動画、スキルの記事 → その元になった調査記事、Ars Technica の報道 → STAT の調査と Nature の論文でした。独自の記事（開発記録や解説）と、それ自体が公式発表の記事（Google の公式ブログなど）では、何も選ばれませんでした。

## ページ先頭のスライドと図解

記事とピックの要約は、先頭にまず「ペライチのスライド」（16:9 の SVG 1 枚）を置き、次に図解を置きます。

- `uv run digest slides`：スライドがまだないページについて、`claude -p`（Opus 5.5、プロンプト `src/digest/prompts/overview-slide.v1.md`）で `data/slides/<post|pick>-<id>.svg` を作ります。`--force` で描き直し、`post/<slug>` のようにキーを渡すとそのページだけを処理します。
- 受け取ったスライドは検査してから保存します。viewBox が 1280×720 であること、外部参照・`<script>`・イベント属性がないこと、個人情報のパターンがないことを確かめ、通らなければ理由を伝えて 1 回だけ描き直させます。プライバシーゲートも `data/slides` を検査します。
- 手を動かした記事は、本文中のすべての図を先頭の「図解」の列にも並べます。押すと本文中のその図へ移動します。ピックの要約は図解が 1 枚なので、それをスライドの下に置きます。
- 定期ジョブは、要約のあとにスライドを作ります。

## 読み上げ音声（Soniox TTS）

記事とピックの要約には、ページ上部に「耳で聞く」プレイヤーが付きます。音声は Soniox の TTS（`tts-rt-v2`、日本語ネイティブの声 Kenji、速度 0.9）で作ります。

```bash
uv run digest narrate                    # 言葉が変わったページだけ読み上げ → リリース media へアップロード → data/narration.json に記録
uv run digest narrate post/<slug> --force # 1 ページだけ作り直す
uv run digest narrate --voice Haruto      # 声を変える（全ページが作り直しになる）
uv run digest narrate --speed 1.0 --force # 音声そのものの話す速さを変える（0.7〜1.3、全ページ作り直し）
```

- 聞く人はプレイヤーの下のボタン（0.8×〜3×）で再生速度を変えられます。選んだ速度はブラウザに保存され、ほかのページでも同じ速度で再生されます。音程は変わりません。
- **文字を追う**（既定でオン）：読んでいる文に薄く色を付け、いま発音している単語に下線を引きます。下線は単語ごとに、読み上げと同じ時刻で進みます。文が画面の外に出たら自動でスクロールします（自分でスクロールした直後の 4 秒は追いかけません）。再生中に文をタップすると、そこから読み直します。ボタンでオフにでき、その選択も保存されます。
- キー操作：`←` 今の文の頭へ（文の頭なら一つ前の文へ）、`→` 次の文へ、`K`（再生が始まったあとは `Space` も）再生・停止、`<` `>` 速度を一段階ずつ変更。
- API キーは環境変数 `SONIOX_API_KEY` か、gitignore 済みの `.env`（`SONIOX_API_KEY=...`）から読みます。CI には渡していません。音声はこの Mac で作ります。
- 読み上げるのは見出し・本文・箇条書きだけです。コード・図・表・動画は飛ばします。URL は読みません。「1280×800」は「1280かける800」、「1.8×」は「1.8倍」と読ませます。
- 文ごとに Soniox の WebSocket API を呼び（3 並列、`return_timestamps`）、音声と「各文字を発音し始めた時刻」を受け取ります。PCM のまま文間 0.45 秒・段落間 0.8 秒の無音を挟んでつなぎ、最後に 1 回だけ mp3 にするので、文の開始時刻はサンプル数から正確に決まります。`data/narration.json` の `cues` は `[開始秒, 発話の終わり秒, ページに表示されている形の文, 文字ごとの開始時刻（文頭からの 1/100 秒）]` です。読み方を変えた箇所（「1280×800」→「1280かける800」）や読まない箇所（URL）は差分で対応付けます。ページ側は文を本文から探し、`Intl.Segmenter` で単語に分けて下線を引きます（CSS Custom Highlight API。DOM は書き換えません）。
- 単語の時刻の精度（2026-12-14 実測）：ピック 1 本の音声を Soniox の文字起こし（`stt-async-v6`）にかけ、各単語の発話開始と比べました。ずれは中央値 0.03 秒、9 割が 0.08 秒以内（991 か所）。文字数で比例配分する推定だと中央値 0.30 秒・9 割 0.75 秒だったので、エンジンが返す時刻を使っています。
- 間の長さは実測で決めました（2026-12-14）。1 文ずつ作った音声は頭に約 0.1 秒の無音があり、末尾にはありません。まとめて読ませると Kenji は文の間で 0.4〜0.8 秒置きます。
- mp3 のファイル名には「読み上げ文と声のハッシュ」が入ります。文が変わらなければ作り直さず、変われば別名の新しいファイルになります。`data/narration.json` にはリリースへのアップロードが成功したものだけを書くので、プレイヤーの音声が見つからないことはありません。CI の `digest media check` もこれを確かめます。
- 声の選び方（2026-12-14）：日本語の声 6 人に同じ段落を読ませ、Soniox の文字起こし（`stt-async-v6`）で読み戻して元の文と比べました。表記ゆれを揃えると Kenji と Haruto は誤りなしでした。Yuki と Sakura は「ピース」を「path」と聞き取られました。TTS は毎回少し違う音声を返すので、同じ声でも実行ごとに 0〜10% ほど揺れます。
- 定期ジョブ（`ops/x-crawl.sh`）は、要約のあとに `digest narrate` を実行します。

## ソースの追加

`src/digest/sources.py` の `SOURCES` 辞書に `名前: fetch関数`（`list[Item]` を返す）を追加するだけです。

## スコアリング

`fit = interest + 0.5 × popularity`（`src/digest/scoring.py`、純粋関数）

- **interest**: タイトル + URL のホスト/パスに、トピックのキーワードが 1 つでも含まれれば、そのトピックの `weight` を加算（トピックごとに 1 回）。英数字キーワードは単語境界で照合、日本語などは部分一致。大文字小文字は無視。
- **popularity**: `log1p(points) / log1p(基準値)` を 1 で頭打ち。基準値は HN 500、Lobsters 50、X 1000（いいね合計。ソース間の規模差をならすため）。

日ごとのページに載せるのは、前の日までのページに載せていない項目だけで、fit の高い順に 1 日最大 30 件です（`src/digest/store.py` の `published`）。`data/daily/` には集めた項目をすべて残すので、その日に 30 件から漏れた項目は、次の日以降のページに載ることがあります。要約（`digest summarize`）と手を動かす記事の候補選び（`digest handson`）も、同じ 30 件を対象にします。

トップページの「あなたへのおすすめ」は最新日の fit 上位 10 件です。`build` 時に現在の `interests.toml` で再スコアするので、プロファイル変更は次のビルドで反映されます。

## 実験ノート

記事を選ぶところからコミットまでの手順は Claude Code のスキル `.claude/skills/hands-on-post/SKILL.md` にまとめてあります。

手を動かす記事の候補は `uv run digest handson` が選びます。その日の要約を `claude -p` に読ませ、項目ごとに `run`（サンドボックスで安全に動かせて、数字で確かめる価値がある）か `skip` かを判定させます。`run` の項目には、Before/After の実験の案、独自の評価指標 2〜4 個、取得するもの、安全上の確認点が付きます。結果は `data/handson/<日付>.json` です。判定済みの項目はもう一度は聞かないので、何度実行しても同じ結果に落ち着きます。この判定は要約だけを読んだ一次判定です。記事を書くエージェントは、実行の前にソースそのものを読んで安全確認をします（第三者への攻撃・スキャン、インストール時に取ってくるスクリプト、悪用手順の公開、アカウントや GPU が要るものは中止）。

複数の記事を並行して作るときは、計測だけを 1 つずつ走らせます。`digest term` と `sandbox/run.sh` は同じロック（`.cache/sandbox-measure.lock`）を取るので、他の実験が CPU を使って時間の計測がずれることはありません。ビルド・取得・動画づくりは並行します。

`content/posts/YYYY-MM-DD-slug.md` に TOML フロントマター（`+++` で囲む: `title`, `date`, `tags`, `summary`）と Markdown 本文を書きます。動画などは `content/media/` に置き、本文から `<video controls src="../../media/x.mp4"></video>` のように相対パスで参照します（`/posts/<slug>/` から 2 階層上がサイトルート）。例: `2026-12-13-no-slop-ui.md`。

実験はサンドボックスで動かします。`experiments/<slug>/` に `scenario.py`（`async def run(page, demo)`、任意で `SIZE`）と任意の `setup.sh` を置き、`sandbox/run.sh experiments/<slug>` を実行すると、隔離したコンテナ（Node 24、Chromium、Inter と Noto CJK フォント入り）で録画し、`sandbox/out/<slug>/` に `recording.mp4`・`timeline.json`・`metrics.json` などを、`content/media/<slug>-*.png` にスクリーンショットを出力します。

録画には大きなカーソルとクリック時の波紋が映ります。シナリオでは操作をすべて `demo` 経由で行います（`sandbox/record.py` の `Demo`）。

- `await demo.move_click(locator)`: カーソルを要素まで滑らかに動かし、波紋を出してクリック（iframe 内の要素も可）
- `await demo.scroll(dy, over=locator)`: 100px 刻みのホイールで見える速さでスクロール
- `demo.mark(id, label)`: `timeline.json` に `{id, label, t}`（録画開始からの秒）を追記。解説動画はこのマーカー間を切り出す
- `await demo.toast(text)` / `await demo.shot(name, of=locator)` / `await demo.wait(seconds)`

### ターミナルの実験（CLI・Go・Rust）

サンドボックスのイメージには Go（1.27.5）と Rust（rustup minimal、1.100.1）も入っています。コマンドを打つ実験は `experiments/<slug>/steps.toml` に before / after の手順を書き、次を実行します。

```sh
uv run digest term <slug>            # 実行 → 録画 → 切り出し → グラフ
uv run digest term <slug> --no-run   # run.json を使い回して録画と切り出しだけやり直す
```

- `steps.toml` の形は `src/digest/term.py` の冒頭にあります。`[[side]]`（`name = "before"|"after"`、任意で `dir`・`show`・`artifacts`）ごとに `[[side.step]]`（`title`・`cmd`、任意で `expect` = 出力に含まれるべき文字列、`exit` = 期待する終了コード）を並べます。
- ネットワークが使えるのは `[fetch]` の `cmd`（`cargo fetch` など）だけです。取得物は `.cache/term/<slug>/` に残り、手順本体は `--network none` のコンテナで、側ごとに実験フォルダの新しいコピーと空の Go ビルドキャッシュから動きます。
- 各手順は pty の中で動くので、stdout と stderr が混ざった順序と色がそのまま残ります。結果は `sandbox/out/<slug>/run.json`（手順ごとの `cast` = `{t, stream, data}` の列、終了コード、壁時計時間、`show` で指定したコード片）と、`artifacts` で指定したファイルです。
- 録画は、記録した出力を再生するページ（1 文字ずつ入力、出力は元のタイミング。0.7 秒を超える待ちは早送りし「実行中… 実時間 N 秒」を表示）を Playwright で撮ります。マーカーは `<side>`・`<side>-<n>`（手順）・`<side>-sum`（まとめ）で、デモ台本の `clip` に使えます。
- 出力: `sandbox/out/<slug>/recording.mp4` と `timeline.json`、`content/media/<slug>-term-{before,after}.mp4`（+ `.jpg`）。`experiments/<slug>/charts.py` に `charts(run, out_dir) -> {名前: SVG}` があれば `content/media/<slug>-chart-<名前>.svg` も書きます。

## 解説動画（ずんだもんナレーション）

ハンズオン記事には、冒頭の解説動画（背景と図解 → 録画 → まとめ）と、録画に解説を重ねたデモ動画を付けます。録画（`sandbox/run.sh`）の後に、VOICEVOX エンジン（`http://127.0.0.1:50021`、ずんだもん ノーマル = speaker 3）を起動した状態で実行します。

```sh
docker run -d --name voicevox -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-arm64-latest
uv run digest video script no-slop-ui   # claude -p --model claude-opus-5-5 → content/scripts/<slug>-{explainer,demo}.json
uv run digest video render no-slop-ui   # → content/media/<slug>-{explainer,demo}.mp4 と .jpg（ポスター）
uv run digest video embed no-slop-ui    # 図を本文へ挿入、front matter に video / poster を設定
```

- 台本 `content/scripts/<slug>-<kind>.json` の形は `src/digest/script.py` の冒頭に書いてあります。場面は `title` / `diagram`（自己完結の SVG）/ `demo`（`timeline.json` のマーカー間を切り出す）で、`lines` がナレーション兼字幕です。LLM の出力はここで検証し、不正なら問題点を添えて 1 回だけ再生成します。プロンプトは `src/digest/prompts/video-script.v2.md`（解説動画は初めての人向けの前提から始める）。台本は手で直してから `render` してもかまいません。
- `render` は行ごとに音声（`.cache/voicevox/` にテキストのハッシュでキャッシュ）と 1280×720 の字幕付きフレーム（サンドボックスのイメージ内の Chromium、ネットワークなし）を作り、ffmpeg で H.264 + AAC に結合します。デモ場面はナレーションが録画区間より長ければ最後のフレームで止めて待ちます。
- `embed` は `figure` 付きの図を `content/media/<slug>-fig-<id>.svg` に書き出し、記事の指定見出しの直後に `<figure class="diagram">` をマーカーコメントで囲んで入れます。再実行すると置き換わり、重複しません。
- 動画と記事には「VOICEVOX:ずんだもん」のクレジットを入れます。

## 表示（UI）

`src/digest/site.py` が HTML を組み立て、`src/digest/style.css` をページに埋め込みます（`BASE_URL` に依存しない）。見出しだけ Google Fonts の Zen Maru Gothic、本文はシステムのゴシック体です。配色は `prefers-color-scheme` でライト/ダークを切り替えます。

- 記事のフロントマターに `video = "x.mp4"`（`content/media/` のファイル名）があると、本文より前に解説動画を置き、キャプションに `VOICEVOX:ずんだもん` のクレジットを出します（音声ライセンスの条件）。`poster = "x.jpg"` は動画のポスターと、トップ・アーカイブの記事カードのサムネイルになります。
- 本文の図は `<figure class="diagram"><img src="../../media/x.svg" alt="..."><figcaption>...</figcaption></figure>`（インライン `<svg>` も可）。白地の枠に入れ、PC では本文より広く表示し、キャプションに「図1」から番号が付きます。
- Markdown の表は横スクロールできる枠で包みます。

### Split 比較の書き方

Before/After は `figure.compare` で書くと、2 枚を重ねて境界線をドラッグで動かせる比較になります（`Before | Split | After` のボタンで境界を 100/50/0 % に移動）。本文に生の HTML として書きます（中身は Markdown として解釈されません）。

```html
<figure class="compare" data-variants="desktop,phone" data-labels="Go 1.21,Go 1.22">
  <div class="compare-before" data-variant="desktop"><img src="../../media/x-before.png" alt="..." width="1280" height="800"></div>
  <div class="compare-after" data-variant="desktop"><img src="../../media/x-after.png" alt="..." width="1280" height="800"></div>
  <div class="compare-before" data-variant="phone">...</div>
  <div class="compare-after" data-variant="phone">...</div>
  <figcaption>...</figcaption>
</figure>
```

- 中身は何でも可: `<img>`（PNG/SVG）、インライン `<svg>`、`<video>`、`<pre><code>…</code></pre>`（端末出力も）。高さが違えば高いほうに合わせて上揃え、コードは両側を同じ大きさの枠にそろえ、横スクロールも連動します。
- `data-variants` / `data-variant` は任意。あれば `Desktop | Phone` のような切り替えボタンが出ます（値の先頭を大文字にして表示）。無ければ 1 組だけ書きます。`data-labels` は任意で、Before/After の表示名を変えます。
- PNG/JPG だけの比較は、画像の `width` 属性（無ければ実寸）より大きく引き伸ばしません。スマホのスクリーンショットは `width="371"` のように実寸を書いておくと、読み込み前から枠の幅が決まります。
- 両側が動画なら、1 つの再生ボタンとシークバーで両方を同期して動かします（両方ミュート）。
- スクリプトは `figure.compare` があるページにだけ埋め込みます。JavaScript が無いときは、PC では左右に、スマホでは縦に並べて「Before · Desktop」のようなラベルを付けます。`<figure>` の中に `<figure>` は入れないでください。

## プライバシールール

**個人情報は絶対に公開しない。**

- 収集データに投稿者のユーザー名は保存しない（`Item` に author フィールドはない）。
- User-Agent は汎用の `tech-digest-bot/0.1`。個人のメールや名前を入れない。
- `private/`、`.env`、`*.zip` は `.gitignore` 済み。公開前チェック（`build` 時）は `content/posts`・`content/scripts`・`config`・`sandbox/out`・`data/x`・`data/summaries` を走査します。録画や下書きなど個人情報を含みうるものは `private/` に置き、公開前に必ず確認する。
- 実験ノートや動画に、氏名・メール・社内情報・画面に映った通知などが含まれていないか、コミット前に確認する。

## 動画の置き場所（GitHub Releases）

動画（`content/media/*.mp4`）は git に入れず、GitHub Release `media` のアセットとして置きます。記事からは今までどおり `../../media/x.mp4` や front matter の `video = "x.mp4"` で参照します。CI はビルド時に `VIDEO_BASE_URL` を設定し、これらをリリースの URL に書き換えます。ローカルでは書き換えないので、手元の mp4 でプレビューできます。

```sh
uv run digest media publish   # content/media/*.mp4 をリリース media へアップロード（同名は置き換え）し、check も実行
uv run digest media check     # 記事が参照する mp4 がすべてリリースにあるか確認（CI でも実行）
```
