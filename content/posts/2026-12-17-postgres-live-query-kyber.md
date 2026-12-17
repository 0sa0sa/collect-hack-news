+++
title = "Postgres の一覧をポーリングせずに追う: 拡張 Kyber の差分配信を、受信量・遅れ・書き込み性能で測った"
date = 2026-12-17
tags = ["postgres", "database", "realtime", "c", "benchmark", "hands-on"]
summary = "SELECT の結果を自動で最新に保つ Postgres 拡張 Kyber をソースからビルドし、定期的な取り直し（ポーリング）と比べた。1,000 行の一覧が 1 行変わるたびの受信量は 85.67 KB → 0.327 KB。UPDATE を送ってから届くまでの中央値は、100 ms 間隔のポーリングで 52.18 ms、10 ms 間隔で 7.79 ms、Kyber で 1.17 ms。無関係な更新 1,000 回の間のクエリ実行は約 100 回・約 1,000 回に対して 0 回だった。一方、購読を 1 つ動かすと pgbench の TPS は 6.0% 下がった（fsync = off）。"
video = "postgres-live-query-kyber-explainer.mp4"
poster = "postgres-live-query-kyber-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:postgres-live-query-kyber-fig-postgres-extension.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-postgres-extension.svg" alt="Postgres と拡張"><figcaption>拡張はビルドして Postgres に読み込ませる</figcaption></figure>
<!-- /fig -->

<!-- fig:postgres-live-query-kyber-fig-polling-vs-live.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-polling-vs-live.svg" alt="取り直しと購読の違い"><figcaption>ポーリングは毎回全行、ライブクエリは変化だけ</figcaption></figure>
<!-- /fig -->

この記事は、データベースを「SQL を送ると結果が返ってくるもの」として使ったことがあれば読めるように書いています。

**PostgreSQL（Postgres）と拡張。** Postgres は広く使われているオープンソースのデータベースです。本体を書き換えずに機能を足せる「拡張」という仕組みがあり、`CREATE EXTENSION` で有効にします。今回の Kyber は C 言語で書かれた拡張です。C はコンパイル言語なので、使う前にソースコードを機械語のファイル（`kyber.so`）に変換し、Postgres に読み込ませます。読み込まれたコードは**データベースサーバーと同じ権限**で動きます。

**ポーリング。** 画面に出した一覧を最新に保つ、いちばん簡単な方法です。「100 ミリ秒ごとに同じ SELECT をもう一度送る」ように、一定間隔で全部を取り直します。仕組みは単純ですが、何も変わっていなくても毎回問い合わせが走り、変わったのが 1 行でも全行が送られてきます。間隔を短くすれば早く気づけますが、そのぶん無駄も増えます。

**ライブクエリ。** 「この SELECT の結果が変わったら教えて」と 1 回だけ頼んでおき、以後は変化のほうから届けてもらう方式です。頼むことを「購読」と呼びます。

**コミットと WAL。** 書き込みが確定することをコミットと言います。Postgres は変更を、まず WAL（Write-Ahead Log、変更の記録）に書いてから確定します。Kyber はこの WAL を読んで「どの行が変わったか」を知ります。行の中身まで読めるようにするには、設定 `wal_level` を `logical` にする必要があります（Postgres 18 までは変更に再起動が必要）。

**中央値と p99。** 中央値は、全部を小さい順に並べた真ん中の値です。p99 は「100 回のうち 99 回はこれ以下」という値で、たまに起きる遅さを表します。

**TPS と pgbench。** TPS は 1 秒間に処理できたトランザクション（ひとまとまりの書き込み）の数です。pgbench は Postgres に付属する負荷測定の道具です。

## 何を試したか

<!-- fig:postgres-live-query-kyber-fig-how-kyber-knows.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-how-kyber-knows.svg" alt="変わった行を知る仕組み"><figcaption>Kyber は WAL と読んだ範囲を照合し、差分だけ送る</figcaption></figure>
<!-- /fig -->

題材は、Kyber の作者による解説 [Kyber — a reactivity engine for live queries in Postgres](https://kybersql.com/whitepaper) です（[Hacker News の議論](https://news.ycombinator.com/item?id=50907117)）。Kyber は、クエリが実際に読んだ索引の範囲と行のキーを記録しておき、コミットのたびに WAL と照らし合わせます。関係のある変更なら、変わった行だけを調べ直し、差分だけをクライアントに送ります。別のサーバーは要りません。

記事には「1,000 行の一覧で、更新 1 回あたりの通信量が 75.2 KB から 0.40 KB になる」「コミットから通知までの中央値は 0.3〜0.4 ミリ秒」とあります。これを自分たちの条件で確かめました。

- **Before**: 1,000 行の一覧を返す SELECT を、一定間隔で取り直す（**100 ms 間隔**と**10 ms 間隔**）。
- **After**: 同じ SELECT を Kyber で 1 回だけ購読し、届いた差分を手元の一覧に当てる。

指標は 4 つです。

1. 一覧の行が 1 行変わるたびに、クライアントが受け取るデータ量（KB）。1,000 回 × 5 セット。
2. UPDATE を送ってから、その変更が読み手に届くまでの時間（ミリ秒）。1,000 回 × 5 セットの中央値と p99。
3. **無関係な**行を 1,000 回更新する間に、一覧のクエリが丸ごと実行された回数。5 セット。
4. 拡張の有無による書き込み性能の差（pgbench の TPS）。8 秒 × 5 回ずつ。

## なぜ選んだか

- 外部サービスもアカウントも要らず、1 つのコンテナの中で完結する。ライセンスは MIT で、ソースからビルドして測ることに問題がない。
- 「差分だけ送れば軽い」のは当然に聞こえますが、代わりにデータベースの中で仕事が増えます。受け取る側の得（指標 1〜3）と、書き込む側の損（指標 4）を並べないと判断できません。
- 速くても結果が間違っていたら意味がありません。どの方式も最後の一覧が表の中身と一致するかを、毎セット機械的に確かめられます。

## 環境（サンドボックス）

すべて、`uv run digest term postgres-live-query-kyber` が起動する Docker コンテナの中で動かしました（追試 1 本だけは別のスクリプト。後述）。

- **隔離**: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**。Postgres は一般ユーザーで動かし、TCP では待ち受けず（`listen_addresses = ''`）、本人しか入れないディレクトリの Unix ソケットだけで接続します。データは合成した 10 万行で、最後に消します。
- **ネットワーク**: 取得の段階だけ有効。Kyber のビルドと計測は `--network none` です。
- **PostgreSQL 18.7**: 公式のソースを SHA-256 で照合してコンパイル。クライアントは Python 3.12 と psycopg 3.3.10（ハッシュ固定）。
- **Kyber**: コミット `b5e547eb` に固定（拡張が名乗る版は 0.2.0）。配布されている Docker イメージやパッケージは使わず、ソースの `extension/` だけをビルドしました。
- **ビルド前の確認**: サーバーの権限で動くコードなので、先にソースを見ました。ビルド手順に外部からの取得はなく、`src/` 全体を検索して、外部への通信・別プロセスの起動・追加のライブラリ読み込みがないことを確かめています。ただし約 5 万 4 千行を 1 行ずつ精読したわけではありません。

表 `items` は 10 万行で、1,000 行ずつ 100 個のリストに分かれています。画面に出すのはリスト 1 だけ、という想定です。

```sql
select id, title, ver from items where list_id = 1 order by id
```

## コードの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">"""Before: ask for the whole list again, every `interval` seconds."""
import time


class Poll:
    def __init__(self, conn, sql, interval):
        self.conn, self.sql, self.interval = conn, sql, interval
        self.queries = 0
        self.next_at = time.monotonic()

    def first(self):
        return self.refetch()

    def refetch(self):
        self.queries += 1
        return self.conn.execute(self.sql).fetchall()

    def wait(self):
        """Sleep to the next tick, then return every row."""
        self.next_at = max(self.next_at + self.interval, time.monotonic())
        time.sleep(max(0, self.next_at - time.monotonic()))
        return self.refetch()</code></pre></div>
<div class="compare-after"><pre><code class="language-python">"""After: subscribe once, then apply the row edits Kyber pushes."""
import json
import random


class Live:
    def __init__(self, conn, sql):
        self.conn, self.sql = conn, sql
        self.channel = random.randrange(1, 2**62)
        self.after, self.n, self.bodies, self.rows = 0, 0, 0, []

    def first(self):
        self.sub, self.epoch, _ = self.conn.execute(
            "select id, epoch, lease from kyber.subscribe(%s, %s)", (self.channel, self.sql)).fetchone()
        while not self.rows:
            self.wait(2000)
        return self.rows

    def wait(self, ms=200):
        """Block until Postgres has edits (or `ms` passes); return the rows added."""
        added = []
        for seq, sub, body in self.conn.execute(
                "select seq, sub, body from kyber.next(%s, %s, %s, %s)",
                (self.channel, self.after, ms, self.epoch), prepare=True).fetchall():
            self.after = max(self.after, seq)
            body = json.loads(body)
            if sub != self.sub or "n" not in body or "error" in body:
                raise RuntimeError(f"unexpected message: {body}")  # reset, lost lease, refusal
            self.bodies += 1
            self.n += 1
            assert body["n"] == self.n, "a delivery is missing"
            if "rows" in body:
                self.rows = added = body["rows"]
            for op, i, *rest in body.get("edits", []):
                if op == "r":
                    del self.rows[i]
                elif op == "a":
                    self.rows.insert(i, rest[0])
                    added.append(rest[0])
                else:
                    self.rows.insert(rest[0], self.rows.pop(i))
            self.digest = body["digest"]
        return added

    def close(self):
        self.conn.execute("select kyber.unsubscribe(%s)", (self.sub,))</code></pre></div>
<figcaption>読み手のコード（before/poll.py / after/live.py）。Before は毎回全行を受け取り、After は r（削除）・a（追加）・m（移動）の差分を手元の一覧に当てる</figcaption>
</figure>

After のほうが長いのは、差分を自分で当てているからです。Kyber には公式の TypeScript ドライバーと Python クライアントがあり、普通はこの部分を任せられます。今回は受信量と時間をそのまま測るため、[公開されている通信の決まり](https://github.com/reylosql/kyber/blob/main/docs/protocol.md)に沿って最小限の読み手を自作しました。

## ターミナルの Before / After

コンテナの中で実際に打ったコマンドと出力を、録画で再生したものです。長い待ち時間は早送りし、画面に実時間を出しています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/postgres-live-query-kyber-term-before.mp4" poster="../../media/postgres-live-query-kyber-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/postgres-live-query-kyber-term-after.mp4" poster="../../media/postgres-live-query-kyber-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>Before はポーリングの 5 手順、After は Kyber のビルドから pgbench、最後の突き合わせまでの 8 手順</figcaption>
</figure>

次の動画は、同じ録画にずんだもんの解説を重ねたものです。どの出力のどこを見ればよいかを順に説明しています。

<video controls preload="metadata" src="../../media/postgres-live-query-kyber-demo.mp4" poster="../../media/postgres-live-query-kyber-demo.jpg" width="100%"></video>

## 結果の Before / After

### 1 行変わるたびの受信量

<!-- fig:postgres-live-query-kyber-fig-result-bytes.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-result-bytes.svg" alt="受信量の結果"><figcaption>更新 1 回の受信量は約 262 分の 1 になった</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/postgres-live-query-kyber-chart-work.svg" alt="受信量と、無関係な更新中のクエリ実行回数"><figcaption>上: 1 行の更新ごとに受け取る量。下: 無関係な更新 1,000 回の間にクエリを丸ごと実行した回数</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/measure.py bytes --client poll --out results/before/bytes.json
set 1:   85.661 KB/update   rows match c3f141e3dbe6fbe0
set 2:   85.679 KB/update   rows match 5476bfacb657480d
set 3:   85.661 KB/update   rows match 8bb8cedae459056d
set 4:   85.677 KB/update   rows match b29ee3d214158a13
set 5:   85.671 KB/update   rows match c043bb13f318567f</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/measure.py bytes --client kyber --out results/after/bytes.json
set 1:    0.323 KB/update   rows match c3f141e3dbe6fbe0
set 2:    0.327 KB/update   rows match 5476bfacb657480d
set 3:    0.327 KB/update   rows match 8bb8cedae459056d
set 4:    0.327 KB/update   rows match b29ee3d214158a13
set 5:    0.327 KB/update   rows match c043bb13f318567f</code></pre></div>
<figcaption>更新 1 回あたりの受信量。rows match の後ろは、最後の一覧のハッシュ値</figcaption>
</figure>

全件の取り直しは **85.67 KB**、Kyber の差分は **0.327 KB** で、約 262 分の 1 でした（5 セットの中央値）。Before は「更新 1 回につき、ちょうど 1 回だけ取り直す」という、ポーリングにとっていちばん有利な数え方です。記事の 75.2 KB → 0.40 KB（約 186 分の 1）とは行の中身が違うので値は一致しませんが、桁は同じです。

### 変更が届くまでの時間

<!-- fig:postgres-live-query-kyber-fig-result-latency.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-result-latency.svg" alt="届くまでの時間"><figcaption>届くまでの中央値を同じ目盛りに並べた図</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/postgres-live-query-kyber-chart-latency.svg" alt="更新が届くまでの時間の累積分布"><figcaption>左にあるほど早く届いている。10 ms 間隔のポーリングより Kyber のほうが早い</figcaption></figure>

| 方式 | UPDATE 送信 → 届く（中央値 / p99） | コミット完了の返事 → 届く（中央値 / p99） |
|---|---|---|
| 100 ms 間隔のポーリング | 52.18 ms / 103.09 ms | 51.05 ms / 101.66 ms |
| 10 ms 間隔のポーリング | 7.79 ms / 15.30 ms | 6.34 ms / 12.72 ms |
| Kyber | **1.17 ms / 4.29 ms** | **0.07 ms / 0.57 ms** |

100 ms 間隔の遅れは、ほぼ「間隔の半分」です。10 ms 間隔では、半分の 5 ms に書き込みと取り直しの時間が乗っています。Kyber の 1.17 ms は、大半が UPDATE とコミットそのものにかかる時間です。書き込んだ側に「コミットした」と返事が届いた時点から数えると 0.07 ms で、5,000 回のうち 18% では、書き込んだ本人が返事を受け取るより先に読み手へ差分が届いていました。記事の 0.3〜0.4 ms より短く見えますが、時計の起点もクライアントも違うので、記事より速いとは言えません。

Kyber でも遅い回はあり、最大は 41.32 ms でした。

### 無関係な更新の間の仕事

<!-- fig:postgres-live-query-kyber-fig-work-inside.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-work-inside.svg" alt="裏に残る仕事"><figcaption>無関係な更新の実行は 0 回、自己点検は裏に残る</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/measure.py stream --client poll --interval 10 --out results/before/stream-10.json
set 1: median    7.80 ms  p99   14.21 ms | 1,000 unrelated -&gt; 1004 full runs, 0 deliveries | match c3f141e3dbe6fbe0
set 2: median    7.72 ms  p99   14.68 ms | 1,000 unrelated -&gt; 1002 full runs, 0 deliveries | match 5476bfacb657480d
set 3: median    7.69 ms  p99   14.52 ms | 1,000 unrelated -&gt; 1012 full runs, 0 deliveries | match 8bb8cedae459056d
set 4: median    8.12 ms  p99   18.45 ms | 1,000 unrelated -&gt; 997 full runs, 0 deliveries | match b29ee3d214158a13
set 5: median    7.57 ms  p99   14.68 ms | 1,000 unrelated -&gt; 1006 full runs, 0 deliveries | match c043bb13f318567f
all 5000: median 7.79 ms, p99 15.30 ms</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/measure.py stream --client kyber --out results/after/stream.json
set 1: median    1.18 ms  p99    5.41 ms | 1,000 unrelated -&gt; 0 full runs, 0 deliveries | match c3f141e3dbe6fbe0
set 2: median    1.16 ms  p99    3.55 ms | 1,000 unrelated -&gt; 0 full runs, 0 deliveries | match 5476bfacb657480d
set 3: median    1.15 ms  p99    3.69 ms | 1,000 unrelated -&gt; 0 full runs, 0 deliveries | match 8bb8cedae459056d
set 4: median    1.05 ms  p99    4.18 ms | 1,000 unrelated -&gt; 0 full runs, 0 deliveries | match b29ee3d214158a13
set 5: median    1.94 ms  p99    4.32 ms | 1,000 unrelated -&gt; 0 full runs, 0 deliveries | match c043bb13f318567f
all 5000: median 1.17 ms, p99 4.29 ms</code></pre></div>
<figcaption>10 ms 間隔のポーリングと Kyber。どちらも同じ乱数の種で同じ更新を流し、最後のハッシュ値が一致している</figcaption>
</figure>

リスト 1 と関係ない行を 1,000 回（約 10 秒間）更新すると、一覧のクエリは 100 ms 間隔で 99〜101 回、10 ms 間隔で 997〜1,012 回実行されました。結果は 1 行も変わっていないので、すべて無駄です。Kyber では **0 回**、クライアントに届いた差分も 0 件でした。

ただし、**関係のある**更新のときに Kyber が何もしないわけではありません。更新 1,000 回につき、変わった行だけを調べる処理が 1,000 回走りました。さらに、差分で作った結果が正しいかを確かめるため、手の空いた時間にクエリを丸ごと実行する自己点検が、セットごとに **94〜353 回**ありました。食い違いは 0 件です。「取り直しが完全になくなる」のではなく、「通信と待ち時間からは消え、一部はサーバーの中に残る」というのが正確です。

### 書き込み性能への影響

<!-- fig:postgres-live-query-kyber-fig-result-write.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-result-write.svg" alt="書き込み側の代償"><figcaption>購読を 1 つ動かすと TPS が 6.0% 下がった</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/postgres-live-query-kyber-chart-pgbench.svg" alt="pgbench の TPS"><figcaption>左は既定の設定、右はディスクへの書き込み完了を待たない設定</figcaption></figure>

| 構成 | fsync = off の TPS（中央値） | 1 トランザクションの WAL |
|---|---|---|
| 素の Postgres | 15,513 | 1,525 バイト |
| 素の Postgres（対照、同じものをもう一度） | 15,438 | 1,552 バイト |
| `wal_level = logical` にしただけ | 15,329 | 1,674 バイト |
| Kyber を読み込み、購読なし | 15,215 | 1,676 バイト |
| Kyber で購読を 1 つ動かす | **14,576** | 1,794 バイト |

`fsync` は、書き込みが本当にディスクに届くまで待つ設定です。本番で切ってはいけませんが、切るとディスクの揺れが消え、CPU の負担の差が見えます。この条件では、購読を 1 つ動かしたときだけ **6.0% 低下**しました。5 回の範囲（14,363〜14,599）は、ほかのどの構成とも重なりません。購読なしの中央値は 1.9% 低いものの、測定の範囲（14,770〜16,120）が素の Postgres と大きく重なるので、差があるとは言えません。2 個の CPU をサーバーと読み手で分け合っているので、CPU に余裕がある環境なら差は変わりえます。

**既定の `fsync = on` では、結論を出せませんでした。** 最初の計測では「Kyber あり・購読なし」が 1,497 TPS と、素の 3,825 TPS を大きく下回りました。ところが対照にも 934 TPS まで落ちた回があり、ディスクの揺れが疑われました。そこで、素の Postgres と「Kyber あり・購読なし」だけを、順番を混ぜて 12 回ずつ測り直しました。結果は素が 3,296 TPS（948〜4,054）、Kyber ありが 3,826 TPS（919〜4,101）で、低下は再現しませんでした。直前にデータベース抜きで測った fsync の時間は普段約 0.4 ms ですが、1,000 TPS 前後まで落ちた回の直前には、どちらの構成でも 0.86〜1.40 ms に延びていました。最初の差を Kyber のせいとは言えない、というのがここまでの判断です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:postgres-live-query-kyber-fig-method.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-method.svg" alt="同じ更新で四つを測る"><figcaption>3 つの読み手を同じ更新で比べ、4 つの指標を測る</figcaption></figure>
<!-- /fig -->

<!-- fig:postgres-live-query-kyber-fig-what-it-shows.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-what-it-shows.svg" alt="数字が示さないこと"><figcaption>今回の計測で確かめた範囲と、残った疑問</figcaption></figure>
<!-- /fig -->

- **正しさの確認**: 毎セットの最後に、手元の一覧と、その場で取り直した表の中身を比べました。さらに 3 方式の最終結果が 5 セットとも同じハッシュ値になることを確かめています。違えば計測全体が失敗で終わります。届かなかった更新は 0 件でした。
- **時間の測り方**: 書き込みは別プロセスから、5〜15 ms のばらつきを付けて 1 回ずつ（平均で毎秒約 100 回）。短時間に同じ行が 2 回変わった場合、新しい版が見えた時点で古い版も「届いた」と数えています。3 方式とも同じ数え方です。
- **受信量の測り方**: サーバーとの間に中継を挟み、サーバーから来たバイト数を数えました。中継は遅れの原因になるので、時間の計測では外しています。
- **自己申告の数字**: クエリの再実行や自己点検の回数は、Kyber 自身の統計 `kyber.server()` の値です。外から確かめたのは「無関係な更新では差分が 1 件も届かなかった」ことまでです。
- **試していないこと**: 購読者が多い場合、JOIN や集計、行単位のアクセス制御、毎秒数千回の書き込み、ネットワーク越しの遅延、拡張が異常終了したときの挙動は測っていません。今回は、Kyber が得意とする「1 つの表の単純な一覧」です。
- **導入の条件**: C の拡張を入れられる Postgres が必要で、マネージドサービスでは使えないことがあります。拡張が異常終了すると、サーバーの全接続が切れて復旧処理が走ると作者自身が説明しています。プロジェクトはまだプレビュー版の位置づけです。

## まとめ

<!-- fig:postgres-live-query-kyber-fig-summary.svg -->
<figure class="diagram"><img src="../../media/postgres-live-query-kyber-fig-summary.svg" alt="まとめ"><figcaption>遅れの許容度で選ぶ、ポーリングとライブクエリ</figcaption></figure>
<!-- /fig -->

- 1,000 行の一覧が 1 行変わるたびの受信量は 85.67 KB から 0.327 KB に減り、記事の主張と同じ桁の差を確認できた。
- 変更が届くまでの中央値は、100 ms 間隔のポーリングで 52.18 ms、10 ms 間隔で 7.79 ms、Kyber で 1.17 ms。無関係な更新の間のクエリ実行は 0 回だった。
- 代わりにサーバーの中の仕事が増える。購読 1 つで pgbench は 6.0% 低下し（fsync = off）、裏では自己点検の全件実行も走っていた。既定の fsync = on での影響は、ディスクの揺れが大きく判断できなかった。
- 数秒遅れてもよい画面なら、ポーリングで足りる。Kyber の作者も、そういう場合はポーリングを勧めている。

## 再現方法

```sh
uv run digest term postgres-live-query-kyber   # 取得（ネットワークあり）→ ビルドと計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/postgres-live-query-kyber/results/after/summary.json   # 3 方式の比較
ls sandbox/out/postgres-live-query-kyber/results/{before,after}/       # 1 回ごとの時間、pgbench の各回

# fsync = on の追試（12 回ずつ）。結果は指定したフォルダーの idle-check.json
mkdir -p /tmp/kyber-idle && chmod 777 /tmp/kyber-idle
bash experiments/postgres-live-query-kyber/idle_check.sh /tmp/kyber-idle
```

実験のコードは `experiments/postgres-live-query-kyber/` にあります（`fetch.sh` が取得、`lab/measure.py` が受信量と時間、`lab/pgbench.py` が書き込み性能、`lab/compare.py` が突き合わせ）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
