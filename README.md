# Tech Digest

Hacker News / Lobsters の公開データを定期収集し、興味プロファイル（`config/interests.toml`）でランク付けして GitHub Pages にブログとして公開します。手書きの「実験ノート」（`content/posts/`）も同じサイトに載ります。

## セットアップ

1. リポジトリを GitHub に push する。
2. Settings → Pages → Build and deployment の Source を **GitHub Actions** にする。
3. Actions タブから `digest` ワークフローを手動実行（以後 6 時間ごとに自動実行）。

ワークフロー（`.github/workflows/digest.yml`）は `collect` → `data/` に差分があれば main へコミット → `build` → Pages へデプロイ、の順に動きます。`BASE_URL` は `actions/configure-pages` の `base_path`（プロジェクトサイトなら `/<repo名>/`）から自動設定されます。`content/`・`config/`・`src/` への push でも再ビルドされます。

## コマンド

```sh
uv run digest collect   # 全ソース取得 → URL で重複排除 → スコア → data/daily/YYYY-MM-DD.json (UTC)
uv run digest build     # _site/ を生成（index, daily, archive, posts, feed.xml, media/）
uv run --with pytest pytest
python3 -m http.server -d _site   # ローカル確認
```

- `collect` は冪等です。同じ日に再実行すると既存ファイルとマージされ、同じ記事は points/comments だけ更新されます。
- 取得に失敗したソースはログを出してスキップします（全ソース失敗時のみ終了コード 1）。
- 環境変数: `BASE_URL`（既定 `/`）、`SITE_URL`（フィードの絶対 URL 用、任意）。

## ソースの追加

`src/digest/sources.py` の `SOURCES` 辞書に `名前: fetch関数`（`list[Item]` を返す）を追加するだけです。

## スコアリング

`fit = interest + 0.5 × popularity`（`src/digest/scoring.py`、純粋関数）

- **interest**: タイトル + URL のホスト/パスに、トピックのキーワードが 1 つでも含まれれば、そのトピックの `weight` を加算（トピックごとに 1 回）。英数字キーワードは単語境界で照合、日本語などは部分一致。大文字小文字は無視。
- **popularity**: `log1p(points) / log1p(基準値)` を 1 で頭打ち。基準値は HN 500、Lobsters 50（ソース間の規模差をならすため）。

トップページの「あなたへのおすすめ」は最新日の fit 上位 10 件です。`build` 時に現在の `interests.toml` で再スコアするので、プロファイル変更は次のビルドで反映されます。

## 実験ノート

`content/posts/YYYY-MM-DD-slug.md` に TOML フロントマター（`+++` で囲む: `title`, `date`, `tags`, `summary`）と Markdown 本文を書きます。動画などは `content/media/` に置き、本文から `<video controls src="../../media/x.mp4"></video>` のように相対パスで参照します（`/posts/<slug>/` から 2 階層上がサイトルート）。例: `2026-12-13-no-slop-ui.md`。

実験はサンドボックスで動かします。`experiments/<slug>/` に `scenario.py`（`async def run(page, demo)`、任意で `SIZE`）と任意の `setup.sh` を置き、`sandbox/run.sh experiments/<slug>` を実行すると、隔離したコンテナ（Node 24、Chromium、Inter と Noto CJK フォント入り）で録画し、`sandbox/out/<slug>/` に `recording.mp4`・`timeline.json`・`metrics.json` などを、`content/media/<slug>-*.png` にスクリーンショットを出力します。

録画には大きなカーソルとクリック時の波紋が映ります。シナリオでは操作をすべて `demo` 経由で行います（`sandbox/record.py` の `Demo`）。

- `await demo.move_click(locator)`: カーソルを要素まで滑らかに動かし、波紋を出してクリック（iframe 内の要素も可）
- `await demo.scroll(dy, over=locator)`: 100px 刻みのホイールで見える速さでスクロール
- `demo.mark(id, label)`: `timeline.json` に `{id, label, t}`（録画開始からの秒）を追記。解説動画はこのマーカー間を切り出す
- `await demo.toast(text)` / `await demo.shot(name, of=locator)` / `await demo.wait(seconds)`

## プライバシールール

**個人情報は絶対に公開しない。**

- 収集データに投稿者のユーザー名は保存しない（`Item` に author フィールドはない）。
- User-Agent は汎用の `tech-digest-bot/0.1`。個人のメールや名前を入れない。
- `private/`、`.env`、`*.zip` は `.gitignore` 済み。録画や下書きなど個人情報を含みうるものは `private/` に置き、公開前に必ず確認する。
- 実験ノートや動画に、氏名・メール・社内情報・画面に映った通知などが含まれていないか、コミット前に確認する。
