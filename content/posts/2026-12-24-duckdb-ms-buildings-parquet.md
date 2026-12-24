+++
title = "マイクロソフトの建物データ 391 万棟を DuckDB で Parquet 1 ファイルにまとめたら、集計は 14〜1,777 倍速く、サイズは 0.72 倍になった"
date = 2026-12-24
tags = ["duckdb", "parquet", "sql", "geodata", "benchmark", "hands-on"]
summary = "Microsoft の建物フットプリント（エストニア・ラトビア・リトアニアの 144 ファイル、391 万 5,065 棟）を、DuckDB 2.0.1 で圧縮 CSV のまま集計する場合と、ZSTD レベル 22 の Parquet 1 ファイルに変換してから集計する場合で比べた。4 つの集計は 14〜1,777 倍速くなり、ディスク上は 350.1 MB から 252.2 MB（0.72 倍）になった。変換には 24.0 秒かかり、元が取れるのは集計 13 回目。レベル 3 なら 4.2 秒・302.4 MB で、2.3 回目で元が取れる。答えは 4 つとも一致した。"
video = "duckdb-ms-buildings-parquet-explainer.mp4"
poster = "duckdb-ms-buildings-parquet-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:duckdb-ms-buildings-parquet-fig-pre-row-col.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-pre-row-col.svg" alt="行で並べるか列で並べるか"><figcaption>CSV は行ごと、Parquet は列ごとに保存する</figcaption></figure>
<!-- /fig -->

<!-- fig:duckdb-ms-buildings-parquet-fig-pre-gzip-json.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-pre-gzip-json.svg" alt="今回のファイルの中身"><figcaption>中身は gzip で圧縮した GeoJSON の行</figcaption></figure>
<!-- /fig -->

この記事は、SQL は少し書けるけれど、データ分析用のファイル形式やツールにはあまり触れたことがない、という人に向けて書いています。

**建物フットプリント。** 地図の上で、建物 1 棟の輪郭を多角形（ポリゴン）で表したデータです。Microsoft は衛星写真や航空写真に機械学習をかけて輪郭を推定し、「GlobalMLBuildingFootprints」として誰でもダウンロードできる形で公開しています。1 棟ごとに、推定した高さ（height）と、推定の確からしさ（confidence、0〜1）が付くことがあります。値がない建物も多くあります。

**GeoJSON と GeoJSON 行。** GeoJSON は、地図上の形を JSON で書く決まりです。`{"type": "Feature", "properties": {...}, "geometry": {"type": "Polygon", "coordinates": [[[経度, 緯度], ...]]}}` のように、1 つの建物が 1 つの JSON になります。今回のデータは、この JSON を 1 行に 1 つずつ並べたテキストを gzip で圧縮したファイルです。拡張子は `.csv.gz` ですが、中身はカンマ区切りの表ではなく、1 列だけの JSON の行です。

**gzip。** よく使われる圧縮形式です。ファイル全体を先頭から順に展開しないと中身が読めません。

**DuckDB。** 手元のパソコンの中で動く、分析用の SQL データベースです。サーバーを立てる必要はなく、Python のパッケージとして `pip install duckdb` で入ります。中身は C++ で書かれていて、あらかじめ機械語にコンパイルされた形（wheel）で配られています。CSV・JSON・Parquet のファイルを、取り込まずにそのまま `SELECT` できます。

**Parquet。** 表データを保存するファイル形式です。CSV が「1 行ずつ」並べるのに対し、Parquet は「列ごと」にまとめて圧縮します。高さの列だけ必要なら、高さの列だけを読めます。さらに、行をいくつかの塊（行グループ）に分け、塊ごとの件数や最小値・最大値をファイルの末尾に書いておきます。`count(*)` のように件数だけ知りたいときは、この末尾の情報（メタデータ）を読むだけで答えが出ます。

**ZSTD と圧縮レベル。** ZSTD（Zstandard）は圧縮方式の 1 つで、レベルを 1〜22 で選べます。レベルが高いほど小さくなりますが、圧縮に時間がかかります。展開の速さはレベルにあまり左右されません。

**WKB。** 形を表すバイナリ形式です。座標 1 つ（経度と緯度）を 8 バイトの浮動小数点数 2 つ、つまり 16 バイトで持ちます。DuckDB 2.0 は、GeoJSON を読んで WKB の形（GEOMETRY 型）に変える関数 `ST_GeomFromGeoJSON` を、追加の拡張機能なしで持っています。

**中央値と最大 RSS。** 同じ処理を 10 回流し、真ん中の値（中央値）と最小〜最大を出します。最大 RSS は、プロセスがいちばん多く使った物理メモリの量です。

## 何を試したか

<!-- fig:duckdb-ms-buildings-parquet-fig-setup.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-setup.svg" alt="比べ方"><figcaption>同じ144ファイルと同じSQLで、読み方だけを変える</figcaption></figure>
<!-- /fig -->

2026-12-23 に Hacker News に投稿された [Microsoft's 1.4B Buildings](https://tech.marksblogg.com/ms-buildings-2026-11.html)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51019777)、取得時点で 121 ポイント・コメント 22 件）は、Microsoft の建物データの 2026-11-12 版を手元に落として調べた記事です。データ処理の部分の要点は次のとおりです。

- データは 30,108 個の gzip ファイル（合計約 113.67 GiB）に分かれている。いちばん大きいものは数百 MB、いちばん小さいものは 200 バイト未満で、1 万バイト未満のファイルが 5,453 個ある。
- 筆者は DuckDB でファイルごとに Parquet へ変換し、高さと信頼度の `-1.0` を NULL にし、ZSTD のレベル 22、行グループ 15,000 行で書き出した。さらに、建物の中心の位置で並べ替え（Hilbert 曲線の順）、16 個のファイルにまとめた。結果は 108 GB・13 億 9,721 万 9,933 棟。
- ただし記事には、変換や集計にかかった時間の数字は載っていません。

そこで、小さな地域で同じ変換をして、**変換の前後で何がどれだけ変わるか**を測りました。

- データ: 2026-11-12 版の目録（`dataset-links.csv`）に載っている、エストニア・ラトビア・リトアニアの全ファイル。144 ファイル、gzip のまま 350.1 MB、展開すると 1,470.1 MB、391 万 5,065 棟。
- Before: ダウンロードしたままの 144 ファイルに、DuckDB で直接 SQL を流す。毎回、gzip を展開して JSON を読み直します。
- After: 同じ 144 ファイルを `COPY` で ZSTD の Parquet 1 ファイルに一度だけ変換し、その Parquet に同じ SQL を流す。設定は記事と同じレベル 22・行グループ 15,000 行。対照として、レベル 3 でも変換しました。
- 集計（4 種類）: (1) 件数、(2) 高さ・信頼度の値がある件数、(3) 信頼度の分布（0.1 刻み）、(4) 全建物の形を WKB にしたときのバイト数の合計。(1)〜(3) は記事が数えていたもので、(4) は形の列そのものを読む集計として足しました。
- 指標: ディスク上のサイズとファイル数、4 つの集計の時間（各 10 回の中央値と最小〜最大）、変換の時間と最大メモリ（各レベル 3 回）、両方式で答えが一致するか。

## なぜ選んだか

<!-- fig:duckdb-ms-buildings-parquet-fig-why-no-timing.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-why-no-timing.svg" alt="元記事に時間がない"><figcaption>元記事は手順が詳しいが、時間の数字がない</figcaption></figure>
<!-- /fig -->

細かく分かれた圧縮ファイルを、分析しやすい形にまとめ直すのは、公開データを扱うとよく出てくる作業です。ただ、「Parquet にすると速い・小さい」と言われても、**どれくらいか、変換の手間はいつ取り返せるか**は、データと集計によって違います。元の記事は手順を細かく書いている一方で、時間の数字がありませんでした。データは公開されていてアカウントは要らず、DuckDB は `pip` で入るので、同じ機械・同じデータ・同じ SQL で Before と After を並べられます。

指標は、triage が出した案（サイズ、3 つの集計の時間、変換の時間とメモリ、件数の一致）に 2 つ足しました。1 つは形の列を読む 4 つ目の集計です。(1)〜(3) は Parquet なら小さな列しか読まないので、形まで読むと差がどう変わるかを見ないと、速さを大きく見積もりすぎます。もう 1 つは、変換の時間を、集計 1 回あたりに縮んだ時間で割った「元が取れる回数」です。

## 環境（サンドボックス）

すべて `uv run digest term duckdb-ms-buildings-parquet` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）の Python 3.12.3。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、**メモリ 2 GB、CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。DuckDB は CPU の上限を読み取り、スレッド数を 2 にしました。
- 使った DuckDB: PyPI の公式 wheel `duckdb` 2.0.1。`requirements.txt` で版と sha256 を固定し、`pip install --require-hashes --no-index` で入れています。依存するパッケージはありません。この wheel には JSON・Parquet の読み書きと GEOMETRY 型が最初から入っているので、DuckDB の拡張機能（`INSTALL spatial` など、別のバイナリをダウンロードする仕組み）は使っていません。
- ネットワーク: wheel とデータを取る段階（`[fetch]`）だけ開け、インストール・変換・集計・答え合わせはすべて `--network none` で動かしました。データは `fetch.py` が Microsoft の公開ストレージから取り、コードとは別のディレクトリ（`.cache/term/duckdb-ms-buildings-parquet/data/`）に置きます。合計で 1 GB を超えそうなら止まるようにしてあり、実際の取得は目録 6.3 MB とデータ 350.1 MB でした。
- 安全面の確認: 元の記事を読み、扱うのが公開データのダウンロードと手元での変換だけで、他人のシステムに何かをする手順がないことを確かめました。記事は DuckDB の CLI を GitHub から `wget` で取り、拡張機能を `INSTALL` していますが、ここでは PyPI の wheel をハッシュ付きで固定し、拡張機能は使わない形に置き換えました。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業が動いていることがあり、完全に静かな機械ではありません。

## コードの Before / After

Before と After で流す 4 つの SQL は同じ文字列で、`{src}` に入るものだけが違います。Before では、gzip ファイルを「1 行 = 1 つの文字列」として読み、そこから JSON の値を取り出す副問い合わせが入ります。After では `read_parquet('/tmp/baltics.parquet')` が入ります（`bench/common.py`）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python"># A line is one JSON object with commas inside, so read it as one VARCHAR column:
# a delimiter that never occurs, no quoting, no type sniffing.
RAW = (f&quot;read_csv(&#x27;{GLOB}&#x27;, header=false, columns={{&#x27;line&#x27;: &#x27;VARCHAR&#x27;}}, delim=&#x27;\\x01&#x27;, &quot;
       &quot;quote=&#x27;&#x27;, escape=&#x27;&#x27;, auto_detect=false, filename=true)&quot;)
HEIGHT = &quot;nullif(json_extract(line, &#x27;$.properties.height&#x27;)::DOUBLE, -1)&quot;
CONF = &quot;nullif(json_extract(line, &#x27;$.properties.confidence&#x27;)::DOUBLE, -1)&quot;

GEOM = &quot;ST_GeomFromGeoJSON(json_extract(line, &#x27;$.geometry&#x27;))&quot;

# Before: the same columns, computed from the raw lines on every query.
# (DuckDB drops the columns a query does not use, so only geometry_bytes parses the shapes.)
CSV = f&quot;(SELECT {HEIGHT} AS height, {CONF} AS confidence, {GEOM} AS geometry FROM {RAW})&quot;
PQ = f&quot;read_parquet(&#x27;{PARQUET}&#x27;)&quot;
SOURCES = {&quot;csv&quot;: CSV, &quot;parquet&quot;: PQ}

QUERIES = {
    &quot;count&quot;: &quot;SELECT count(*) AS buildings FROM {src}&quot;,
    &quot;has_values&quot;: &quot;SELECT count(*) AS buildings, count(height) AS with_height, &quot;
                  &quot;count(confidence) AS with_confidence FROM {src}&quot;,
    &quot;confidence_bins&quot;: &quot;SELECT floor(confidence * 10) / 10 AS bin, count(*) AS n FROM {src} &quot;
                       &quot;GROUP BY ALL ORDER BY bin NULLS FIRST&quot;,
    # Touches the big column: total size of every shape as WKB (= 9 bytes + per ring 4 + 16 per vertex).
    &quot;geometry_bytes&quot;: &quot;SELECT sum(octet_length(ST_AsWKB(geometry)))::BIGINT AS wkb_bytes FROM {src}&quot;,
}</code></pre></div>
<div class="compare-after"><pre><code class="language-python"># After: the conversion, the article&#x27;s writer settings (ZSTD level 22, 15,000-row groups),
# without its Hilbert sort, which needs the spatial extension (not in the offline wheel).
CONVERT = &quot;&quot;&quot;COPY (
  SELECT regexp_extract(filename, &#x27;data/([^/]+)/&#x27;, 1) AS region,
         {height} AS height,
         {conf} AS confidence,
         {geom} AS geometry
  FROM {raw}
) TO &#x27;{out}&#x27; (FORMAT &#x27;PARQUET&#x27;, CODEC &#x27;ZSTD&#x27;, COMPRESSION_LEVEL {level}, ROW_GROUP_SIZE 15000)&quot;&quot;&quot;</code></pre></div>
<figcaption>左: Before の読み方と 4 つの集計。毎回 gzip を展開して JSON を読み直す。右: After の変換。記事と同じ ZSTD レベル 22・行グループ 15,000 行で、1 回だけ書き出す（Hilbert 順の並べ替えは、spatial 拡張が要るので外した）</figcaption>
</figure>

1 行が JSON で、中にカンマを含むので、`read_csv` には「現れない区切り文字（`\x01`）」「引用符なし」「型の推測なし」を指定し、1 行をそのまま 1 つの文字列として読ませています。高さと信頼度は、記事と同じく `-1` を NULL にします。今回の 3 か国には `-1` の値はなく、値のない建物はもともと `null` でした。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/duckdb-ms-buildings-parquet-term-before.mp4" poster="../../media/duckdb-ms-buildings-parquet-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/duckdb-ms-buildings-parquet-term-after.mp4" poster="../../media/duckdb-ms-buildings-parquet-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>左: ファイルを数え、圧縮 CSV に 4 つの集計を 1+10 回ずつ流す。右: Parquet に変換し、答え合わせをしてから、同じ集計を流す（実際の実行を再生したもの）</figcaption>
</figure>

次の動画は、同じ実行を手順ごとに区切り、ずんだもんの声で各行の読みどころ（144 ファイル・391 万 5,065 行の確認、圧縮 CSV での 1.3〜2.5 秒、変換 6 回の時間とメモリ、`0 mismatches`、Parquet での 0.7〜184.9 ミリ秒）を説明したものです。

<video controls preload="metadata" src="../../media/duckdb-ms-buildings-parquet-demo.mp4" poster="../../media/duckdb-ms-buildings-parquet-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:duckdb-ms-buildings-parquet-fig-result-queries.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-result-queries.svg" alt="4つの集計の速さ"><figcaption>速さの比。形の列を読む集計だけ14倍に縮む</figcaption></figure>
<!-- /fig -->

<!-- fig:duckdb-ms-buildings-parquet-fig-result-size-convert.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-result-size-convert.svg" alt="サイズと元が取れる回数"><figcaption>サイズは0.72倍。変換の元が取れるのは13回目</figcaption></figure>
<!-- /fig -->

まず、作業量と答えが正しいことを確かめました。Before では Python の `gzip` モジュールで行を数え（DuckDB とは別の数え方）、After ではその数と、DuckDB で圧縮 CSV を数えた数、Parquet の件数を突き合わせます。4 つの集計の答えも、両方式で 1 行ずつ比べます。1 つでも違えば `MISMATCH` と出して止まる作りです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>144 files in 3 regions, 350.1 MB gzipped (1470.1 MB uncompressed)
file sizes: smallest 0.2 KB, median 1.55 MB, largest 15.1 MB; 10 files under 100 KB
lines counted with Python gzip: 3,915,065 {&#x27;Estonia&#x27;: 725941, &#x27;Latvia&#x27;: 1141816, &#x27;Lithuania&#x27;: 2047308}
wrote results/before/inventory.json</code></pre></div>
<div class="compare-after"><pre><code>ok       count (gz CSV = Parquet): [(3915065,)]
ok       has_values (gz CSV = Parquet): [(3915065, 297998, 314524)]
ok       confidence_bins (gz CSV = Parquet): 9 rows, sum 3,915,065
ok       geometry_bytes (gz CSV = Parquet): [(435239573,)]
ok       rows (Python gzip lines = Parquet): 3915065
ok       rows per region (Python gzip = Parquet): {&#x27;Estonia&#x27;: 725941, &#x27;Latvia&#x27;: 1141816, &#x27;Lithuania&#x27;: 2047308}
ok       Parquet codecs: [&#x27;ZSTD&#x27;]
ok       NULL geometries in Parquet: 0
0 mismatches</code></pre></div>
<figcaption>左: Before の作業量。144 ファイル、最小 0.2 KB〜最大 15.1 MB、391 万 5,065 行。右: After の答え合わせ。行数・地域別の行数・4 つの集計がすべて一致（0 mismatches）</figcaption>
</figure>

次に、4 つの集計の時間です。どちらも、1 回空打ちしてから 10 回計りました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>count            median    1299.2 ms  (min 1267.8, max 1345.3, 10 runs)  -&gt; [(3915065,)]
has_values       median    2082.7 ms  (min 2052.9, max 2121.1, 10 runs)  -&gt; [(3915065, 297998, 314524)]
confidence_bins  median    1680.7 ms  (min 1665.4, max 1781.6, 10 runs)  -&gt; [(None, 3600541), (0.3, 1)] …
geometry_bytes   median    2549.1 ms  (min 2535.2, max 2627.3, 10 runs)  -&gt; [(435239573,)]
wrote results/before/timing.json</code></pre></div>
<div class="compare-after"><pre><code>count            median       0.7 ms  (min 0.6, max 1.3, 10 runs)  -&gt; [(3915065,)]
has_values       median       6.4 ms  (min 5.9, max 7.1, 10 runs)  -&gt; [(3915065, 297998, 314524)]
confidence_bins  median       9.1 ms  (min 8.7, max 22.8, 10 runs)  -&gt; [(None, 3600541), (0.3, 1)] …
geometry_bytes   median     184.9 ms  (min 175.2, max 195.0, 10 runs)  -&gt; [(435239573,)]
wrote results/after/timing.json</code></pre></div>
<figcaption>左: 圧縮 CSV に直接流した時間。どの集計も 1.3〜2.5 秒。右: Parquet に流した時間。0.7 ミリ秒〜184.9 ミリ秒</figcaption>
</figure>

<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-chart-queries.svg" alt="4 つの集計の時間。Before はすべて 1 秒台から 2 秒台、After は 0.7 ミリ秒から 184.9 ミリ秒。比は 1,777 倍、323 倍、184 倍、14 倍"><figcaption>4 つの集計の時間（対数目盛）。形の列を読む集計だけ、差が 14 倍まで縮む</figcaption></figure>

| 集計 | Before（圧縮 CSV） | After（Parquet） | Before ÷ After |
|---|---|---|---|
| 件数 `count(*)` | 1,299.2 ms（1,267.8〜1,345.3） | 0.7 ms（0.6〜1.3） | 1,777 倍 |
| 高さ・信頼度がある件数 | 2,082.7 ms（2,052.9〜2,121.1） | 6.4 ms（5.9〜7.1） | 323 倍 |
| 信頼度の分布（0.1 刻み） | 1,680.7 ms（1,665.4〜1,781.6） | 9.1 ms（8.7〜22.8） | 184 倍 |
| 形の WKB バイト数の合計 | 2,549.1 ms（2,535.2〜2,627.3） | 184.9 ms（175.2〜195.0） | 14 倍 |

（中央値。かっこ内は 10 回の最小〜最大。比は中央値どうしの比を整数に丸めたもの）

391 万棟のうち、高さがあるのは 29 万 7,998 棟（7.6%）、信頼度があるのは 31 万 4,524 棟（8.0%）でした。信頼度がある建物では、0.9〜1.0 未満の区間が 30 万 4,112 棟と大半を占めます。記事が世界全体について書いている「高さや信頼度が付いているのは一部で、付いている場合は多くが 0.9 以上」という傾向は、この 3 か国でも同じでした。

最後に、変換の手間です。Parquet への変換を、レベル 22 とレベル 3 で交互に 3 回ずつ、毎回新しいプロセスで流しました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>run 1 level 22:  23.99 s, peak 593 MB, 252.2 MB written
run 1 level  3:   4.25 s, peak 584 MB, 302.3 MB written
run 2 level 22:  23.93 s, peak 601 MB, 252.2 MB written
run 2 level  3:   4.23 s, peak 536 MB, 302.4 MB written
run 3 level 22:  24.83 s, peak 615 MB, 252.2 MB written
run 3 level  3:   4.42 s, peak 546 MB, 302.4 MB written
wrote results/after/convert.json</code></pre></div>
<div class="compare-after"><pre><code>on disk: 144 gz files 350.1 MB -&gt; 1 Parquet file 252.2 MB at level 22 (0.72x), 302.4 MB at level 3 (0.86x); geometry is 99.2%
count              1299.2 ms -&gt;     0.7 ms  (1777x)
has_values         2082.7 ms -&gt;     6.4 ms  (323x)
confidence_bins    1680.7 ms -&gt;     9.1 ms  (184x)
geometry_bytes     2549.1 ms -&gt;   184.9 ms  (14x)
convert level 22: median 24.0 s (min 23.9, max 24.8), peak RSS 601 MB; pays off after 13.0 queries
convert level 3 : median 4.2 s (min 4.2, max 4.4), peak RSS 546 MB; pays off after 2.3 queries
wrote results/after/compare.json</code></pre></div>
<figcaption>左: 変換 6 回の時間・最大メモリ・書き出したサイズ。右: まとめ。レベル 22 は 24.0 秒で、元が取れるのは集計 13.0 回目。レベル 3 は 4.2 秒で 2.3 回目</figcaption>
</figure>

<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-chart-convert.svg" alt="変換の時間。レベル 22 が 24.0 秒、レベル 3 が 4.2 秒、参考の Before の集計 1 回は 1.90 秒"><figcaption>変換の時間（3 回の中央値）。レベル 22 はレベル 3 の約 5.7 倍かかり、サイズは 50.2 MB 小さい</figcaption></figure>

<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-chart-size.svg" alt="ディスク上のサイズ。圧縮 CSV 144 ファイルが 350.1 MB、Parquet ZSTD レベル 22 が 252.2 MB、レベル 3 が 302.4 MB"><figcaption>ディスク上のサイズ。Parquet のバイト数の 99.2% は形（geometry）の列</figcaption></figure>

- **サイズ**: 350.1 MB（144 ファイル）が、レベル 22 で 252.2 MB（1 ファイル、0.72 倍）、レベル 3 で 302.4 MB（0.86 倍）になりました。Parquet のバイト数の 99.2% は形の列です。gzip の GeoJSON の文字列を、座標 1 つ 16 バイトの WKB に置き換えたものを ZSTD で縮めた結果で、「Parquet にすれば何分の 1 にもなる」というほどは縮みませんでした。
- **変換の時間とメモリ**: レベル 22 は中央値 24.0 秒（23.9〜24.8）、最大メモリは中央値 601 MB（最大 615 MB）。レベル 3 は 4.2 秒（4.2〜4.4）、546 MB（最大 584 MB）。どちらも 2 GB の上限には余裕がありました。
- **元が取れる回数**: 変換の時間を、4 つの集計で縮んだ時間の平均（1 回あたり約 1.85 秒）で割ると、レベル 22 は 13.0 回、レベル 3 は 2.3 回です。同じデータに集計を何度も流すなら、どちらでも早めに取り返せます。1〜2 回しか流さないなら、圧縮 CSV のまま読むほうが早く終わります。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:duckdb-ms-buildings-parquet-fig-what-numbers-mean.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-what-numbers-mean.svg" alt="数字が示さないこと"><figcaption>比の大きさの中身と、今回測っていないこと</figcaption></figure>
<!-- /fig -->

**示すこと。** 同じ DuckDB 2.0.1、同じ 144 ファイル、同じ SQL、同じコンテナ（CPU 2 個・メモリ 2 GB）で、ダウンロードしたままの gzip ファイルを毎回読むより、一度 Parquet にしたほうが、高さや信頼度のような小さな列だけを使う集計は 2 桁〜3 桁速く、形の列を全部読む集計でも 14 倍速かった、ということです。答えは、Python で数えた行数も含めてすべて一致しました。

**速さの中身。** 差のほとんどは「毎回 gzip を展開し、1,470 MB の JSON の文字列を読み直すかどうか」から来ています。`count(*)` は Parquet ではファイル末尾のメタデータを読むだけなので、1,777 倍という数字は「件数を知るのに中身を読まずに済む」ことの効果で、データを読む速さの比ではありません。いちばん公平に近いのは、両方とも全部の形を読む 4 つ目の集計（14 倍）です。

**ばらつき。** 計測の 1 回前に、集計を 3 つにしていた版で全体を一度流しています（`experiments/duckdb-ms-buildings-parquet/trial-run.log`）。そのときの Before は 1,239.3 / 1,982.3 / 1,630.3 ms、After は 0.6 / 5.5 / 8.2 ms、変換はレベル 22 が 22.7 秒、レベル 3 が 4.1 秒（1 回だけ 9.09 秒の外れ値）でした。今回の数字との差は数 % から十数 % で、比の大きさの桁は変わりません。サイズと答えは 2 回とも同じでした。

**示さないこと。**

- **記事の並べ替えは試していない。** 記事は建物の中心の位置で並べ替え（Hilbert 順）てから書き出しています。これには DuckDB の spatial 拡張（別のバイナリのダウンロード）が要るので外しました。近い建物が並ぶと形の列がもっと縮む可能性があり、今回の 0.72 倍は並べ替えなしの数字です。
- **型も少し違う。** 記事は信頼度を FLOAT（4 バイト）に変換してから丸めていますが、ここでは両方式の答えを 1 行ずつ一致させるために、高さも信頼度も DOUBLE（8 バイト）のまま持ちました。この 2 列は Parquet の中で合わせて 1.9 MB で、全体のサイズにはほとんど効きません。なお、記事の信頼度のまとめ方 `(confidence::FLOAT * 10)::INT / 10` について、DuckDB の `::INT` は切り捨てではなく四捨五入です（DuckDB 2.0.1 で `(0.97*10)::INT` は 10）。ここでは区間がはっきりするよう `floor` を使いました。
- **行グループは指定どおりではない。** `ROW_GROUP_SIZE 15000` を指定しても、いちばん大きい行グループは 17,043 行でした（245 個）。DuckDB はこの値を目安として扱います。
- **ディスクの速さは測っていない。** 空打ちのあとは、gzip ファイルも Parquet も OS のキャッシュに載っています。冷えたディスクやネットワーク越しのストレージでは、ファイル数やサイズの差がもっと効くはずですが、測っていません。
- **CPU 2 個・小さな地域だけ。** 記事の 16 コアの機械や、30,108 ファイル・113 GiB 全体では、比も変換時間も違うはずです。特に、200 バイトのファイルが何千個もあるような「小さなファイルの多さ」の影響は、144 ファイルではほとんど出ていません（100 KB 未満は 10 個）。
- **ホストは完全に静かではない。** 他の計測とは排他ロックで重ならないようにしていますが、Mac ではほかの作業が動いていることがあります。

## まとめ

<!-- fig:duckdb-ms-buildings-parquet-fig-summary.svg -->
<figure class="diagram"><img src="../../media/duckdb-ms-buildings-parquet-fig-summary.svg" alt="まとめ"><figcaption>速さ・サイズ・元が取れる回数と、今回の限界</figcaption></figure>
<!-- /fig -->

- 391 万棟（3 か国、144 ファイル）で、DuckDB 2.0.1 の `COPY` で Parquet 1 ファイルにまとめると、4 つの集計は 14〜1,777 倍速くなりました。大きな比は「小さな列だけ読む」「件数はメタデータで済む」ことから来ていて、形の列を全部読む集計では 14 倍です。
- サイズは 350.1 MB → 252.2 MB（0.72 倍、ZSTD レベル 22）。レベル 3 なら 302.4 MB（0.86 倍）です。
- レベル 22 の変換は 24.0 秒で、レベル 3 の約 5.7 倍かかります。元が取れるのは集計 13 回目（レベル 3 なら 2.3 回目）。何度も集計するデータなら変換する価値があり、ファイルの小ささを優先するならレベル 22、手早さならレベル 3、という選び方になります。
- 答えは、Python で数えた行数・地域別の行数・4 つの集計とも、両方式ですべて一致しました。

## 再現方法

```sh
uv run digest term duckdb-ms-buildings-parquet   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/duckdb-ms-buildings-parquet/run.json                                 # 手順ごとの出力・終了コード・時間
cat sandbox/out/duckdb-ms-buildings-parquet/bench/results/after/compare.json         # サイズ・速さの比・変換・元が取れる回数
```

計測のコードは `experiments/duckdb-ms-buildings-parquet/bench/`、DuckDB の版とハッシュは `requirements.txt`、取得する地域は `fetch.py` の `REGIONS` にあります（地域を変えると、`bench/inventory.py` の作業量の確認で止まるので、そちらの期待値も合わせて変えてください）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
