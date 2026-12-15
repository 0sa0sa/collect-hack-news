+++
title = "DataFusion の「グループごとの上位 K 件」最適化を、2 CPU・2 GB の箱でオン・オフして測った"
date = 2026-12-15
tags = ["sql", "datafusion", "rust", "benchmark", "hands-on"]
summary = "Apache DataFusion の新しい演算子 PartitionedTopKExec（各グループの上位 K 件だけを残す）を、いま PyPI で入る DataFusion 55 で設定のオン・オフだけ変えて比べた。500 万行・上位 2 件では、100 グループで 6.34 倍、1,000 グループで 4.06 倍速くなった一方、10 万グループでは 0.42 倍、100 万グループでは 0.05 倍と逆に遅くなり、メモリも 2 GB の上限に達した。答えは 10 条件すべてで一致した。"
video = "datafusion-topk-per-group-explainer.mp4"
poster = "datafusion-topk-per-group-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:datafusion-topk-per-group-fig-what-is-datafusion.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-what-is-datafusion.svg" alt="DataFusion とは"><figcaption>Python は SQL を渡し、計算は Rust 製の DataFusion がする</figcaption></figure>
<!-- /fig -->

<!-- fig:datafusion-topk-per-group-fig-topk-per-group.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-topk-per-group.svg" alt="グループごとの上位K件"><figcaption>グループ内で番号を振り、上位 K 件だけ残す例（K = 2）</figcaption></figure>
<!-- /fig -->

この記事は、SQL は少し書けるけれどデータベースの中身は知らない、という人に向けて書いています。

**Apache DataFusion。** Rust で書かれた、組み込んで使う SQL のクエリエンジンです。データベースのサーバーではなく、プログラムの中に部品として入れて使います。Rust はコンパイル言語なので、DataFusion 本体はあらかじめ機械語にコンパイルされています。今回は、それを Python から呼べるようにした公式の Python パッケージ `datafusion`（PyPI で配られているビルド済みの wheel）を使いました。Python 側は SQL 文を渡すだけで、計算は全部コンパイル済みの Rust のコードがします。

**Parquet。** 表データを列ごとに圧縮して保存するファイル形式です。分析用のデータでよく使われます。

**ウィンドウ関数と ROW_NUMBER()。** `ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC)` は、行を `category` ごとのグループ（記事の言葉では「ウィンドウパーティション」）に分け、各グループの中で `revenue` の大きい順に 1, 2, 3, … と番号を振る関数です。外側で `WHERE rn <= 3` と書けば「カテゴリごとの売上上位 3 件」が取れます。これが記事の言う **Top-K per group（グループごとの上位 K 件）** のクエリです。`RANK()` と `DENSE_RANK()` は、同じ値に同じ順位を付ける版です。

**実行計画と EXPLAIN。** SQL エンジンは、SQL を「演算子」をつないだ木（実行計画）に変えてから動かします。`EXPLAIN` を付けると、その木が見えます。今回出てくる演算子は次のとおりです。

- `DataSourceExec`: Parquet ファイルを読む。
- `RepartitionExec`: グループのキーのハッシュ値で行を振り分け、同じグループの行が同じ「実行パーティション」（並列に動く処理の流れ）に集まるようにする。
- `SortExec`: 行を並べ替える。
- `BoundedWindowAggExec`: 並んだ行に番号を振る（ウィンドウ関数を計算する）。
- `FilterExec`: `rn <= K` で行を捨てる。
- `PartitionedTopKExec`: 今回の新しい演算子。グループごとに上位 K 件だけを「ヒープ」に持ち、それより小さい行はその場で捨てる。

**ヒープと計算量。** ヒープは、いちばん小さい値をすぐ取り出せるデータ構造です。上位 K 件を覚えておくヒープなら、新しい行が来たとき「ヒープの中の最小値より小さいか」を見るだけで捨てられます。全体の行数を N、グループ数を P とすると、全部を並べ替えるやり方は時間 O(N log N)・メモリは N 行ぶん、ヒープのやり方は時間 O(N log K)・メモリは K × P 行ぶん、というのが記事の説明です。グループ数 P が大きいと、ヒープのほうも持つものが増えます。

**設定フラグ。** DataFusion では `SET datafusion.optimizer.enable_window_topn = true;` のような設定で、最適化の有無を切り替えられます。今回の Before と After の違いはこの 1 行だけです。

**中央値と最大 RSS。** 同じクエリを 10 回流し、真ん中の値（中央値）と最小〜最大を出します。最大 RSS は、プロセスがいちばん多く使った物理メモリの量です。

## 何を試したか

<!-- fig:datafusion-topk-per-group-fig-why-tried.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-why-tried.svg" alt="元の記事の主張"><figcaption>元の記事が示した速さの比。グループが増えると縮む</figcaption></figure>
<!-- /fig -->

2026-12-14 に Lobsters に投稿された [Optimizing Top-K Per Group Queries in Apache DataFusion](https://datafusion.apache.org/blog/2026/12/11/topk-per-partition/)（[Lobsters のスレッド](https://lobste.rs/s/y2qd5m/optimizing_top_k_per_group_queries_apache)、投稿時点でコメントなし）は、DataFusion の開発者による記事です。主張は次のとおりです。

- 「グループごとの上位 K 件」のクエリは、これまで全行を並べ替えてから番号を振り、大半を捨てていた。新しい `PartitionedTopKExec` は並べ替えをせず、グループごとのヒープで上位 K 件だけを残す。
- 1,000 万行の Parquet で各グループの上位 2 件を取るベンチマーク（M4 Max、5 回の中央値）で、グループ数 100・1,000・1 万・10 万に対して 5.32 倍・4.86 倍・4.54 倍・3.08 倍速い。グループ数が増えると効果は小さくなる。
- DataFusion 57 では既定で有効。55 と 56 では `datafusion.optimizer.enable_window_topn = true` で有効にできる（脚注によると、55 と 56 で既定がオフなのは「クエリによっては遅くなることがあるため」）。記事の最後では、56 でこの設定を試して結果を知らせてほしいと呼びかけています。

これを、CPU 2 個・メモリ 2 GB のコンテナで、記事と同じ形のクエリを自分で書いて確かめました。Before は設定オフ（従来の、並べ替えを使う計画）、After は設定オン（`PartitionedTopKExec`）です。DataFusion の版、データ、SQL、コンテナは同じで、変えたのは設定 1 つだけです。

- データ: 500 万行（記事の半分）。列は `id`（重複なし）、`v`（並べる値）、グループ番号の列 `g100`・`g1000`・`g10000`・`g100000`・`g1000000`（それぞれ 100〜100 万種類）。
- クエリ: `ROW_NUMBER() OVER (PARTITION BY g ORDER BY v DESC, id)` で番号を振り、`rn <= K` を残す。同じ `v` があっても答えが 1 つに決まるよう、`id` を 2 番目の並べ替えキーにしています（記事の付録と同じ形）。
- 条件: K = 2 でグループ数 100・1,000・1 万・10 万・100 万の 5 つ。1 万グループで K = 1・10・100 の 3 つ。合わせて 8 条件と、下の対照 1 つ。
- 指標: (1) クエリの時間（各条件 10 回の中央値と最小〜最大）、(2) 新しいプロセスで 1 回流したときの最大 RSS（5 回）、(3) 設定オフとオンで返る行が同じか（片方にしかない行の数）。
- 対照: 設定と関係のない `GROUP BY` のクエリも両方で測りました。ここが動いたら、それは設定の効果ではなく実行ごとの揺れです。

## なぜ選んだか

この日の収集データでの fit スコアは 0.264 で、104 件中 95 位でした（Lobsters の 7 points、興味トピックの加点なし）。スコアの上では目立たない記事ですが、手を動かす記事の候補として残しました。理由は 3 つです。

- 同じ版のまま、設定 1 行のオン・オフで Before と After を作れる。比べる条件をそろえやすい。
- 記事自体が「グループ数が増えると効果が小さくなる」と書いていて、その境目を自分で探せる。2 CPU・2 GB という、記事の M4 Max より小さい機械での振る舞いも見られる。
- 公式のビルド済みパッケージがあり、外部のサービスにつながらず、合成したデータだけで試せる。

指標は、記事の主張（速くなる、グループ数で効果が縮む、メモリが K × P 行ぶんで済む）をそのまま測れるように選びました。速さだけでなく、最適化が答えを変えていないかも確かめています。

## 環境（サンドボックス）

<!-- fig:datafusion-topk-per-group-fig-experiment-setup.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-experiment-setup.svg" alt="試した手順"><figcaption>同じデータと SQL で、設定のオフとオンを比べる流れ</figcaption></figure>
<!-- /fig -->

すべて `uv run digest term datafusion-topk-per-group` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）の Python 3.12.3。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、**メモリ 2 GB、CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。DataFusion は CPU の上限を読み取り、実行パーティション数（`target_partitions`）を 2 にしました。
- 使った DataFusion: PyPI の公式 wheel `datafusion` 55.0.0（DataFusion 本体 55 を Rust でビルドしたものに Python から呼ぶ層を付けたもの）。依存の pyarrow 26.0.1、cloudpickle 3.1.3、typing-extensions 4.16.0 と合わせて、`requirements.txt` で版と sha256 を固定し、`pip install --require-hashes --no-index` で入れています。
- なぜビルド済みの wheel か: DataFusion は大きな Rust のプロジェクトで、CPU 2 個・メモリ 2 GB のコンテナでソースからビルドすると時間がかかり、リンクの段階でメモリが足りなくなるおそれがあります。また、記事で既定オンになる DataFusion 57 は、この記事を書いた 2026-12-15 の時点ではまだ公開されていません（crates.io の最新は 56.0.0、PyPI の Python 版の最新は 55.0.0）。そこで、いま `pip install` で入る 55 で、記事が案内している設定を使ってオンにしました。**つまり After は 57 ではなく 55 の実装です。**
- ネットワーク: wheel の取得（合わせて約 92 MB）の段階だけ開け、インストール・データ作成・計測の手順はすべて `--network none` で動かしました。wheel はインストール時に何かを実行する仕組みを持たず、ファイルを展開するだけです。
- 安全面の確認: 記事はクエリエンジンの最適化の説明で、外部のシステムには触れません。データはコンテナの中で合成した数字だけです。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業が動いていることがあり、完全に静かな機械ではありません。

## コードの Before / After

<!-- fig:datafusion-topk-per-group-fig-plan-change.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-plan-change.svg" alt="実行計画の違い"><figcaption>After では SortExec と FilterExec が消える</figcaption></figure>
<!-- /fig -->

Before と After で動かすのは同じ Python のコードで、違うのは `session(topn)` に渡す真偽値だけです。それが `datafusion.optimizer.enable_window_topn` の値になります（`bench/common.py`）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python"># Before: python3 explain.py --topn off / timing.py --topn off
ctx = session(topn=False)

def session(topn: bool) -&gt; SessionContext:
    cfg = SessionConfig().with_information_schema(True).set(FLAG, &quot;true&quot; if topn else &quot;false&quot;)
    ctx = SessionContext(cfg)
    ctx.register_parquet(&quot;t&quot;, DATA)
    return ctx


def topk_sql(groups: int, k: int, fn: str = &quot;ROW_NUMBER&quot;) -&gt; str:
    g = f&quot;g{groups}&quot;
    return (f&quot;SELECT {g} AS g, v, id, rn FROM (&quot;
            f&quot;SELECT {g}, v, id, {fn}() OVER (PARTITION BY {g} ORDER BY v DESC, id) AS rn FROM t&quot;
            f&quot;) WHERE rn &lt;= {k}&quot;)</code></pre></div>
<div class="compare-after"><pre><code class="language-python"># After: python3 explain.py --topn on / timing.py --topn on
ctx = session(topn=True)

def session(topn: bool) -&gt; SessionContext:
    cfg = SessionConfig().with_information_schema(True).set(FLAG, &quot;true&quot; if topn else &quot;false&quot;)
    ctx = SessionContext(cfg)
    ctx.register_parquet(&quot;t&quot;, DATA)
    return ctx


def topk_sql(groups: int, k: int, fn: str = &quot;ROW_NUMBER&quot;) -&gt; str:
    g = f&quot;g{groups}&quot;
    return (f&quot;SELECT {g} AS g, v, id, rn FROM (&quot;
            f&quot;SELECT {g}, v, id, {fn}() OVER (PARTITION BY {g} ORDER BY v DESC, id) AS rn FROM t&quot;
            f&quot;) WHERE rn &lt;= {k}&quot;)</code></pre></div>
<figcaption>同じ関数を、Before は topn=False、After は topn=True で呼ぶ（bench/common.py 15〜26 行）</figcaption>
</figure>

この設定で、実行計画（`EXPLAIN` の出力）が変わることを、計る前に確かめました。Before には `SortExec`（全行の並べ替え）と `FilterExec` があり、After ではそれが消えて `PartitionedTopKExec: fn=row_number, fetch=2` が入ります。スクリプトは、期待どおりの計画でなければ終了コード 1 で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 explain.py --topn off
datafusion.execution.target_partitions = 2
datafusion.optimizer.enable_window_topn = false
ProjectionExec: expr=[g10000@2 as g, v@1 as v, id@0 as id, row_number() PARTITION BY [t.g10000] ORDER BY [t.v DESC NUL ...
  FilterExec: row_number() PARTITION BY [t.g10000] ORDER BY [t.v DESC NULLS FIRST, t.id ASC NULLS LAST] RANGE BETWEEN  ...
    BoundedWindowAggExec: wdw=[row_number() PARTITION BY [t.g10000] ORDER BY [t.v DESC NULLS FIRST, t.id ASC NULLS LAS ...
      SortExec: expr=[g10000@2 ASC NULLS LAST, v@1 DESC, id@0 ASC NULLS LAST], preserve_partitioning=[true]
        RepartitionExec: partitioning=Hash([g10000@2], 2), input_partitions=2
          DataSourceExec: file_groups={2 groups: [[tmp/topk-data/t.parquet:0..25944221], [tmp/topk-data/t.parquet:2594 ...

PartitionedTopKExec: no   SortExec: yes
[exit 0 · 0.07 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 explain.py --topn on
datafusion.execution.target_partitions = 2
datafusion.optimizer.enable_window_topn = true
ProjectionExec: expr=[g10000@2 as g, v@1 as v, id@0 as id, row_number() PARTITION BY [t.g10000] ORDER BY [t.v DESC NUL ...
  BoundedWindowAggExec: wdw=[row_number() PARTITION BY [t.g10000] ORDER BY [t.v DESC NULLS FIRST, t.id ASC NULLS LAST] ...
    PartitionedTopKExec: fn=row_number, fetch=2, partition=[g10000@2], order=[v@1 DESC, id@0 ASC NULLS LAST]
      RepartitionExec: partitioning=Hash([g10000@2], 2), input_partitions=2
        DataSourceExec: file_groups={2 groups: [[tmp/topk-data/t.parquet:0..25944221], [tmp/topk-data/t.parquet:259442 ...

PartitionedTopKExec: yes   SortExec: no
[exit 0 · 0.08 s]</code></pre></div>
<figcaption>実行計画。Before は SortExec → BoundedWindowAggExec → FilterExec、After は PartitionedTopKExec（1 万グループ、K = 2。長い行は 118 文字で切っている）</figcaption>
</figure>

記事に載っている DataFusion 57 の計画では、`PartitionedTopKExec` が行番号も出すので `BoundedWindowAggExec` は残りません。55 の計画では、`PartitionedTopKExec` の上に `BoundedWindowAggExec` が残っていて、残った行に改めて番号を振っているように読めます（中のコードは確かめていません）。ここにも 55 と 57 の違いが見えます。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 5 手順（版の確認 → データ作成 → 実行計画 → 時間の計測（実時間 68.68 秒）→ メモリ）、After は同じ流れに「答えの突き合わせ」と「まとめ」を足した 7 手順で、After の時間の計測は実時間 333.53 秒かかりました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/datafusion-topk-per-group-term-before.mp4" poster="../../media/datafusion-topk-per-group-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/datafusion-topk-per-group-term-after.mp4" poster="../../media/datafusion-topk-per-group-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（設定オフ）、右が After（設定オン）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 17 秒）。同じ録画を手順ごとに区切って、版の確認、データ作成、実行計画のどの行を見ればよいか、時間の表の median 列、メモリの表、答えの突き合わせの mismatched 列、最後の比較表の speedup 列までを順に説明しています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/datafusion-topk-per-group-demo.mp4" poster="../../media/datafusion-topk-per-group-demo.jpg" width="100%"></video>

## 結果の Before / After

### 答えは同じか

設定オフとオンで、同じクエリが同じ行を返すかを 10 条件で突き合わせました（After の 4 番目の手順）。2 つの結果をすべての列で `FULL OUTER JOIN` し、片方にしかない行を数えています。あわせて、返るべき行数を別のクエリ（グループごとの行数と K の小さいほうの合計）で計算し、両方と比べました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 gen.py
wrote /tmp/topk-data/t.parquet: 51.9 MB in 0.4 s
rows=5,000,000  distinct id=5,000,000
  g100      distinct groups=      100  rows/group~50,000
  g1000     distinct groups=    1,000  rows/group~5,000
  g10000    distinct groups=   10,000  rows/group~500
  g100000   distinct groups=  100,000  rows/group~50
  g1000000  distinct groups=1,000,000  rows/group~5
data fingerprint (md5 of the first 100,000 rows): 29f35cad2b745f02
[exit 0 · 1.91 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 check.py
function       groups    K  rows off   rows on  expected mismatched
ROW_NUMBER        100    2       200       200       200          0
ROW_NUMBER      1,000    2     2,000     2,000     2,000          0
ROW_NUMBER     10,000    2    20,000    20,000    20,000          0
ROW_NUMBER    100,000    2   200,000   200,000   200,000          0
ROW_NUMBER  1,000,000    2 2,000,000 2,000,000 2,000,000          0
ROW_NUMBER     10,000    1    10,000    10,000    10,000          0
ROW_NUMBER     10,000   10   100,000   100,000   100,000          0
ROW_NUMBER     10,000  100 1,000,000 1,000,000 1,000,000          0
RANK           10,000    2    20,000    20,000    20,000          0
DENSE_RANK     10,000    2    20,000    20,000    20,000          0

all 10 conditions: identical rows with the flag off and on (0 mismatched rows)
[exit 0 · 33.40 s]</code></pre></div>
<figcaption>左: Before で作ったデータ（After でも同じ指紋 29f35cad2b745f02 になる）。右: 設定オフとオンの結果の突き合わせ（After の 4 番目の手順）</figcaption>
</figure>

10 条件すべてで、片方にしかない行は 0 行、行数も期待どおりでした。時間を測った 8 条件では、結果全体の指紋（並べた結果の md5）も Before と After で一致しています（まとめの手順の `identical results: 8/8`）。

### クエリの時間

<!-- fig:datafusion-topk-per-group-fig-result-groups.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-result-groups.svg" alt="グループ数で逆転"><figcaption>グループ数ごとの速さの比。10 万以上で逆に遅くなる</figcaption></figure>
<!-- /fig -->

<!-- fig:datafusion-topk-per-group-fig-result-k.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-result-k.svg" alt="Kを増やすと遅くなる"><figcaption>1 万グループで K を増やすと、After だけ時間が伸びる</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ mkdir -p results/before &amp;&amp; python3 timing.py --topn off --out results/before/timing.json
Top-K per group OFF: 5,000,000 rows, 1 warm-up + 10 runs each (ms)
query       groups    K    median       min       max  rows out fingerprint      2GB-hits
control     10,000    -      40.7      38.5      53.2         0 -                0
topk        10,000    1     589.3     556.5     611.7    10,000 110c1f36df5d1a6b 0
topk        10,000   10     598.5     579.2     624.4   100,000 88f80fbfe4818843 0
topk        10,000  100     595.8     568.6     628.7 1,000,000 9b1565b208693ca0 0
topk           100    2     741.7     678.7     779.9       200 e96178dc82c3bc6d 0
topk         1,000    2     649.6     629.5     700.3     2,000 ef9c425c4e335769 0
topk        10,000    2     553.4     534.9     606.3    20,000 10fd934b9e2d01f1 0
topk       100,000    2     672.0     638.3     719.4   200,000 d1237b8a69163288 0
topk     1,000,000    2     961.8     924.3    1011.8 2,000,000 d50cad6093ad871d 0
wrote results/before/timing.json
[exit 0 · 68.68 s]</code></pre></div>
<div class="compare-after"><pre><code>$ mkdir -p results/after &amp;&amp; python3 timing.py --topn on --out results/after/timing.json
Top-K per group ON: 5,000,000 rows, 1 warm-up + 10 runs each (ms)
query       groups    K    median       min       max  rows out fingerprint      2GB-hits
control     10,000    -      42.4      40.0      55.6         0 -                0
topk        10,000    1     379.9     370.0     401.1    10,000 110c1f36df5d1a6b 0
topk        10,000   10    1025.2    1003.5    1054.3   100,000 88f80fbfe4818843 0
topk        10,000  100    3999.4    3886.6    4217.9 1,000,000 9b1565b208693ca0 0
topk           100    2     116.9     111.0     128.0       200 e96178dc82c3bc6d 0
topk         1,000    2     160.0     153.5     164.1     2,000 ef9c425c4e335769 0
topk        10,000    2     467.2     452.4     501.9    20,000 10fd934b9e2d01f1 0
topk       100,000    2    1604.2    1494.7    1687.1   200,000 d1237b8a69163288 0
topk     1,000,000    2   19594.1   16340.5   26109.0 2,000,000 d50cad6093ad871d 434296
wrote results/after/timing.json
[exit 0 · 333.53 s]</code></pre></div>
<figcaption>9 条件 × 10 回（ms）。fingerprint は結果全体の md5 の先頭、2GB-hits は 10 回のうちにコンテナが 2 GB の上限に達した回数</figcaption>
</figure>

<figure class="diagram"><img src="../../media/datafusion-topk-per-group-chart-groups.svg" alt="グループ数ごとのクエリ時間。100 と 1,000 グループでは After が速く、10 万と 100 万グループでは After が遅い"><figcaption>グループ数ごとのクエリ時間（上位 2 件、対数目盛）。100 グループで 6.34 倍速く、100 万グループで 0.05 倍（約 20 倍遅い）</figcaption></figure>

- **グループが少ないと、記事どおり大きく速くなりました。** 100 グループで 741.7 ms → 116.9 ms（6.34 倍）、1,000 グループで 649.6 ms → 160.0 ms（4.06 倍）。記事の 5.32 倍・4.86 倍と同じくらいの大きさです。
- **グループが多いと、逆に遅くなりました。** 1 万グループで 1.18 倍（ほぼ同じ）、10 万グループで 0.42 倍、100 万グループで 0.05 倍です。記事では 10 万グループでも 3.08 倍速かったので、ここは記事と食い違います。
- Before（並べ替え）の時間は、グループ数によらず 553.4〜741.7 ms とほぼ一定でした。全行を並べ替える手間は、グループの数ではあまり変わらないからです。After はグループ数とともに伸びます。
- 100 万グループの After は、10 回のうちに 2 GB の上限に 434,296 回達していました（cgroup の `memory.events` の `max`）。上限に達すると、カーネルがメモリを回収したりスワップに書き出したりするので、この 19594.1 ms は「メモリが足りない状態」の時間です。最小〜最大も 16340.5〜26109.0 ms と大きく揺れています。

<figure class="diagram"><img src="../../media/datafusion-topk-per-group-chart-k.svg" alt="1 万グループで K を変えたときのクエリ時間。K が大きいほど After が遅い"><figcaption>1 万グループで K を 1・2・10・100 と変えたとき。K = 1 では After が速く、K = 10 以上では遅い</figcaption></figure>

K を変えると、1 万グループで K = 1 は 1.55 倍、K = 2 は 1.18 倍、K = 10 は 0.58 倍、K = 100 は 0.15 倍でした。Before は K によらず 553.4〜598.5 ms です。After は K とともに大きく伸び、K = 100 では 3999.4 ms かかりました。理屈の上では手間は log K でしか増えないはずですが、55 の実装では K の影響がそれよりずっと大きく出ています。

**対照（設定と関係のない GROUP BY）** は Before 40.7 ms、After 42.4 ms、比は 0.96 倍でした。差は 1 割以内で、上の 6 倍や 0.05 倍は設定の効果と言えます。

**実行ごとの揺れ。** 録画した実行の前に、同じスクリプト・同じデータで一度通しで計っています（`experiments/datafusion-topk-per-group/trial-run.log`）。そこでの比は、100 グループ 4.99 倍、1,000 グループ 3.06 倍、1 万グループ 0.90 倍、10 万グループ 0.33 倍、100 万グループ 0.05 倍、K = 1 で 1.14 倍、K = 10 で 0.44 倍、K = 100 で 0.11 倍、対照 0.88 倍でした。大きさは 2 割ほど動きますが、「少ないグループでは速い、10 万グループ以上では遅い、K が大きいと遅い」という向きはどちらの実行でも同じです。1 万グループ・K = 2 は 1.18 倍と 0.90 倍で、どちらが速いとは言えない境目でした。

### メモリ

<!-- fig:datafusion-topk-per-group-fig-result-memory.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-result-memory.svg" alt="メモリも逆転する"><figcaption>100 万グループの After は、2 GB の上限近くまで増える</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 rss.py --topn off --out results/before/rss.json
peak RSS (MB) of a fresh process, Top-K per group OFF, 5 runs each
query         groups   median      min      max
baseline           -    122.6    122.0    124.8
top2             100    540.7    535.8    548.8
top2           10000    517.1    511.5    536.9
top2         1000000    584.7    582.4    587.8
wrote results/before/rss.json
[exit 0 · 13.10 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 rss.py --topn on --out results/after/rss.json
peak RSS (MB) of a fresh process, Top-K per group ON, 5 runs each
query         groups   median      min      max
baseline           -    104.0    104.0    104.1
top2             100    166.6    164.5    166.9
top2           10000    192.2    188.2    192.3
top2         1000000   2009.0   1981.2   2021.1
wrote results/after/rss.json
[exit 0 · 97.58 s]</code></pre></div>
<figcaption>新しいプロセスで 1 回だけクエリを流したときの最大 RSS（MB、5 回）。baseline はクエリなし</figcaption>
</figure>

<figure class="diagram"><img src="../../media/datafusion-topk-per-group-chart-memory.svg" alt="1 回のクエリでの最大メモリ。100 と 1 万グループでは After が小さく、100 万グループでは After が 2 GB 近くまで増える"><figcaption>新しいプロセスで 1 回だけクエリを流したときの最大 RSS（5 回の中央値）。100 万グループの After は 2 GB の上限近く</figcaption></figure>

- 100 グループと 1 万グループでは、After の最大メモリは Before の 3 分の 1 ほどでした（100 グループで 540.7 MB → 166.6 MB、10,000 グループで 517.1 MB → 192.2 MB）。全行を並べ替えるために全行を持つ必要がなくなるので、記事の「メモリは K × P 行ぶん」に合う結果です。
- 100 万グループでは逆に、After が 2009.0 MB と、Before の 584.7 MB の約 3.4 倍になり、コンテナの上限 2,048 MB の近くまで達しました。土台（クエリなし）を引いて 100 万グループで割ると、1 グループあたり約 2 KB です。上位 2 件ぶんの行（3 列の 64 ビット整数で 48 バイト程度）よりずっと大きく、グループごとに決まった大きさの入れ物を用意しているように見えます（中身は調べていません）。
- 土台（クエリなしのプロセス）も Before 122.6 MB、After 104.0 MB と少し違いました。設定はクエリを流さなければ効かないので、この差は計測の揺れと見ています。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:datafusion-topk-per-group-fig-what-numbers-mean.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-what-numbers-mean.svg" alt="数字が示さないこと"><figcaption>版 55 での計測が示すことと、示さないこと</figcaption></figure>
<!-- /fig -->

- 方法: 時間は、1 つの Python プロセスの中で `ctx.sql(q).collect()`（計画の作成と実行、結果の受け取りまで）を、条件ごとに 1 回の空回し（Parquet ファイルをページキャッシュに載せる）の後 10 回測り、中央値と最小〜最大を出しました。メモリは、条件ごとに新しいプロセスでクエリを 1 回だけ流し、終了時の最大 RSS（`wait4` の `ru_maxrss`）を 5 回取りました。Before 側と After 側はそれぞれ別のプロセスで、続けて動かしています。
- データの規模: 記事の 1,000 万行を 500 万行に減らしました。2 GB のコンテナで、Before の並べ替え（最大 RSS 約 517〜585 MB）と Python 自身に余裕を持たせるためです。それでも、100 万グループの After は上限に届きました。
- 示すこと: DataFusion 55 で `enable_window_topn` をオンにすると、グループが少ない（1 グループあたりの行が多い）クエリでは、記事と同じくらい速くなり、メモリも減る。答えは変わらない。一方、この 2 CPU・2 GB の環境では、10 万グループ以上や K = 10 以上では逆に遅くなり、100 万グループではメモリが 2 GB の上限に達した。55 と 56 でこの最適化が既定でオフになっている理由（「クエリによっては遅くなることがある」）を、自分の手元で確かめた形です。
- 示さないこと: **DataFusion 57 での結果ではありません。** 記事の数字は 57 に向けた開発中のコード（PR #27197）で計ったもので、記事の謝辞にはメモリ使用量の改善への言及もあります。55 の wheel にその改善のどこまでが入っているかは確かめていません。記事の 10 万グループで 3.08 倍という結果と、ここでの 0.42 倍の食い違いが、版の違いによるものか、CPU 2 個という並列度の低さによるものか、データの違いによるものかは切り分けていません。記事のベンチマーク（H2O のウィンドウクエリ）そのものは動かしておらず、データと SQL は自分で作ったものです。ほかに、数値以外のキー（文字列のグループ）、偏りのあるグループの大きさ、ディスクから溢れる規模のデータ、3 CPU 以上は試していません。
- 時間の中身: 計測した時間には Parquet の読み込みと、結果を Python に渡す時間も入っています。対照の `GROUP BY` は約 40 ms なので、読み込みだけで数百 ms かかっているわけではありません。

## まとめ

<!-- fig:datafusion-topk-per-group-fig-summary.svg -->
<figure class="diagram"><img src="../../media/datafusion-topk-per-group-fig-summary.svg" alt="まとめ"><figcaption>版 55 では、グループ数によって得な設定が変わる</figcaption></figure>
<!-- /fig -->

- DataFusion 55 の `datafusion.optimizer.enable_window_topn` を、同じ wheel・同じデータで、オフ（並べ替え）とオン（`PartitionedTopKExec`）にして比べた。答えは 10 条件すべてで一致した。
- 500 万行・上位 2 件で、100 グループは 6.34 倍、1,000 グループは 4.06 倍速く、最大メモリも約 3 分の 1 になった。記事の主張どおりの効果が、2 CPU の箱でも出た。
- ただし 55 の実装では、10 万グループで 0.42 倍、100 万グループで 0.05 倍と逆に遅くなり、100 万グループではメモリが 2 GB の上限に達した。K を 10、100 と増やしても遅くなった。55 と 56 で既定がオフなのには理由がある、というのが手元での結論で、57 で既定オンになったときにこの境目がどう動くかは、57 が出てから確かめる価値がある。

## 再現方法

```sh
uv run digest term datafusion-topk-per-group   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/datafusion-topk-per-group/run.json                                   # 手順ごとの出力・終了コード・時間
cat sandbox/out/datafusion-topk-per-group/bench/results/after/compare.json           # 速さの比・対照・メモリ・答えの一致
```

計測のコードは `experiments/datafusion-topk-per-group/bench/`、wheel の版とハッシュは `experiments/datafusion-topk-per-group/requirements.txt` にあります。データの行数は `bench/common.py` の `ROWS` で変えられます。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
