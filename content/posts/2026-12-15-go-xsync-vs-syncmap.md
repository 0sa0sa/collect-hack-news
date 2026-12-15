+++
title = "新しい sync.Map と xsync.Map を 2 CPU の箱で比べ直した"
date = 2026-12-15
tags = ["go", "concurrency", "benchmark", "hands-on"]
summary = "Go 1.24 で作り直された sync.Map と、外部ライブラリの xsync.Map。xsync 作者の比較記事の主張を、CPU 2 個のサンドボックスで、自分で書いたベンチマーク（36 条件 × 10 回、対照付き）で確かめた。36 条件すべてで xsync.Map が速く、1,000 件では整数キー 2.12 倍・文字列キー 1.66 倍。メモリは空・16 件なら sync.Map、1,000 件からは xsync.Map が 2.24〜3.24 倍小さく、記事とほぼ同じ数字になった。"
video = "go-xsync-vs-syncmap-explainer.mp4"
poster = "go-xsync-vs-syncmap-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:go-xsync-vs-syncmap-fig-go-compiles.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-go-compiles.svg" alt="Goはコンパイル言語"><figcaption>Go はソースコードを機械語のバイナリに変換してから動かす</figcaption></figure>
<!-- /fig -->

<!-- fig:go-xsync-vs-syncmap-fig-three-maps.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-three-maps.svg" alt="3つのやり方"><figcaption>RWMutex + map、sync.Map、xsync.Map の作りの違い</figcaption></figure>
<!-- /fig -->

この記事は、Go を書いたことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Go はコンパイル言語。** Go は、実行する前に `go build`（テストなら `go test`）がソースコードを機械語のバイナリに変換し、そのバイナリを動かします。この記事の録画でも、まず `go test -c` でベンチマーク用のバイナリ `bench.test` を作り、それを実行しています。外部の部品（モジュール）は `go.mod` に版を書き、`go.sum` にハッシュを記録して固定します。

**ゴルーチンと GOMAXPROCS。** ゴルーチンは Go の軽いスレッドで、`go f()` と書くだけで関数を並行に動かせます。同時に CPU の上で動けるゴルーチンの数の上限が `GOMAXPROCS` です。ベンチマークの `-cpu 1,2` は、この値を 1 と 2 に変えて同じ計測を繰り返す指定です。今回のコンテナには CPU が 2 個しかないので、並列度は 2 までしか試せません。

**並行マップ。** Go の組み込みの `map` は、複数のゴルーチンから同時に書き込むと壊れます（実行時にエラーで止まります）。そこで次のどれかを使います。

- **`sync.RWMutex` + `map`**: 読み書きロックで普通のマップを守る。読むときは共有ロック（何人でも同時に読める）、書くときは排他ロック（1 人だけ）。いちばん素朴なやり方です。
- **`sync.Map`**: 標準ライブラリにある、同時に使ってよいマップ。キーも値も `any` 型（何でも入る型）なので、取り出したら `v.(int)` のように型を確かめる「型アサーション」が要ります。整数や文字列を `any` に入れるときには、小さな箱をヒープに作る（割り当てる）ことがあります。Go 1.24 で中身が **HashTrieMap**（キーのハッシュ値を少しずつ使って木を下にたどる構造）に入れ替わり、書き込みが混じっても遅くなりにくくなりました。
- **`xsync.Map`**: 外部ライブラリ `github.com/puzpuzpuz/xsync/v4` のマップ。ジェネリクス（型を引数として受け取る仕組み）で `Map[string, int]` のように型を決めるので、`any` の箱も型アサーションも要りません。中身は、CPU が一度に読むキャッシュライン（64 バイト）ほどの平らな「バケット」に複数のキーを詰める作りです。

**ns/op・割り当て・GC。** `go test -bench` は、1 操作あたりの時間（ns/op、ナノ秒）を出します。小さいほど速い。ヒープへの割り当て（malloc）が多いと、後でガベージコレクタ（GC。使われなくなったメモリを自動で回収する仕組み）の仕事が増えます。

**中央値・幾何平均・p 値。** 同じ計測を 10 回繰り返し、真ん中の値（中央値）と最小〜最大を出します。いくつもの条件の「何倍」をまとめるときは、掛け算の平均である幾何平均を使います（2 倍と 0.5 倍の平均が 1 倍になる）。benchstat という道具は、「本当は差がない」としたときに、これだけの差が偶然出る確率（p 値）を出します。小さいほど偶然では説明しにくい差です。

## 何を試したか

<!-- fig:go-xsync-vs-syncmap-fig-why-retest.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-why-retest.svg" alt="なぜ比べ直すのか"><figcaption>元の記事と今回の計測の条件の違い</figcaption></figure>
<!-- /fig -->

<!-- fig:go-xsync-vs-syncmap-fig-conditions.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-conditions.svg" alt="36条件の作り方"><figcaption>キー・件数・読み取り割合・ゴルーチン数で 36 条件</figcaption></figure>
<!-- /fig -->

2026-12-13 に Lobsters に投稿された [Is xsync.Map Still Worth It After Go's sync.Map Rewrite?](https://puzpuzpuz.dev/is-xsync-map-still-worth-it-after-go-s-sync-map-rewrite)（[Lobsters のスレッド](https://lobste.rs/s/cqd9nn/is_xsync_map_still_worth_it_after_go_s_sync)）は、xsync の作者が、Go 1.24 で作り直された `sync.Map` と自分の `xsync.Map` を比べ直した記事です。12 コア 24 スレッドの CPU（AMD Ryzen 9 7900）、Go 1.27.5 で、主張は次のとおりです。

- 新しい `sync.Map` は以前より大きく良くなったが、件数の入ったマップでは `xsync.Map` のほうが速い。1,000 件・全 42 ケースの幾何平均で、文字列キー 1.57 倍、整数キー 1.89 倍。
- `xsync.Map` は書き込みでの割り当てが少ない（読み取り 75% で、文字列キー 2〜3 B/op 対 約 10 B/op）。
- メモリは、1,000 件以上なら `xsync.Map` が 2.2〜3.2 倍少ない。一方、空や 16 件では `sync.Map` のほうがずっと小さい（空で 48 B 対 約 3.0 KB）。

これを、作者と違う機械（CPU 2 個のコンテナ、arm64）で、自分で書いたベンチマークで確かめました。Before は標準ライブラリだけのやり方（`sync.Map` と `RWMutex` + `map`）、After は `xsync.Map`（v4.5.2）です。

- 負荷: マップを最初に全件埋めてから、各ゴルーチンが一様乱数でキーを選び、決めた割合（100%・99%・75%）で読み取り（`Load`）、残りを半々で `Store` と `Delete`（記事と同じ分け方）。
- 条件: キーは整数と文字列、件数は 16・1,000・10 万、ゴルーチンは 1 個と 2 個。マップごとに 2 × 3 × 3 × 2 = 36 条件、それぞれ 10 回。
- メモリ: 空・16・1,000・10 万件のマップを作り、GC の後に増えたヒープを 1 個あたりに割って、10 回。
- 対照: After の実行でも `sync.Map` をもう一度計り、Before の `sync.Map` と比べました。同じコードなので、この比が 1 から離れていれば、それは実行ごとの揺れです。

## なぜ選んだか

この日の収集データでの fit スコアは 0.316 で、98 件中 85 位でした（興味トピックの加点なし、Lobsters の 11 points による人気度だけ）。スコアの上では目立たない記事ですが、手を動かす記事の候補を選ぶ段階で残しました。理由は 3 つです。

- CPU だけで動き、外部のサービスにもつながらない。部品は公開された Go モジュール 2 つで、版を固定できる。
- 数字の出どころが、比べられる側のライブラリの作者自身である。別の機械・別のベンチマークで同じ傾向が出るかには、確かめる価値がある。
- 主張が「何倍」「何バイト」と数字で書かれていて、そのまま測る指標にできる。

指標は、記事の主張に合わせて 4 つにしました。(1) 1 操作あたりの時間（ns/op、10 回の中央値と最小〜最大、benchstat の p 値）、(2) ゴルーチンを 1 個から 2 個にしたときの処理量の伸び、(3) 1 操作あたりの割り当て（回数とバイト数）、(4) マップ 1 個が GC 後に持つメモリ。

## 環境（サンドボックス）

すべて `uv run digest term go-xsync-vs-syncmap` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）に入っている Go 1.27.5（go.dev の配布物をチェックサム確認して展開したもの）。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- 部品: `github.com/puzpuzpuz/xsync/v4` v4.5.2 と、benchstat の入った `golang.org/x/perf`（v0.0.0-20261209194708-331cfee220ce）。どちらも `go.mod` と `go.sum` で版とハッシュを固定し、`go tool benchstat` で使います（Go 1.24 からの `tool` 指定）。
- ネットワーク: `go mod download && go mod verify`（モジュールの取得とハッシュの照合）の段階だけ開け、テスト・ビルド・計測の手順はすべて `--network none` で動かしました。Go のモジュールは取得時にコードを実行しません（npm の postinstall のような仕組みがない）。
- 安全面の確認: 記事は手元のマップの性能比較で、外部のシステムには触れません。ライブラリのソースは公開されていて、ダウンロードは合わせて約 3.3 MB（xsync が約 0.2 MB、x/perf とその依存が約 3.1 MB）です。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業（動画の書き出しなど）が動いていることがあり、完全に静かな機械ではありません。

## コードの Before / After

<!-- fig:go-xsync-vs-syncmap-fig-code-change.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-code-change.svg" alt="コードの違いは値の扱い"><figcaption>sync.Map は any を通し、xsync.Map は型が決まっている</figcaption></figure>
<!-- /fig -->

ベンチマークの中心は、マップごとに 1 つの関数です。どれも同じ形をしていて、違うのはマップの作り方と、読み取った値の扱いだけです。`sync.Map` は値が `any` で返ってくるので `v.(int)` の型アサーションが要り、`Store` のたびにキーと値を `any` に入れます。`xsync.Map` は `NewMap[K, int]()` で型を決めるので、どちらも要りません（RWMutex 版は `RLock`/`Lock` で同じ操作を包んだもの。`bench/rwmutex_test.go`）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-go">func benchSyncMap[K comparable](b *testing.B, keys []K, reads uint64) {
	var m sync.Map
	for i, k := range keys {
		m.Store(k, i)
	}
	n := uint64(len(keys))
	b.ResetTimer()
	defer allocsPerOp(b)()
	b.RunParallel(func(pb *testing.PB) {
		r, sum := newRNG(), 0
		for pb.Next() {
			x := r.next()
			k := keys[x%n]
			switch op := (x &gt;&gt; 40) % 100; {
			case op &lt; reads:
				if v, ok := m.Load(k); ok {
					sum += v.(int)
				}
			case r.next()&amp;1 == 0: // a fresh coin: Store or Delete, 50/50
				m.Store(k, int(x&gt;&gt;1))
			default:
				m.Delete(k)
			}
		}
		sink.Add(int64(sum))
	})
}</code></pre></div>
<div class="compare-after"><pre><code class="language-go">func benchXsync[K comparable](b *testing.B, keys []K, reads uint64) {
	m := xsync.NewMap[K, int]()
	for i, k := range keys {
		m.Store(k, i)
	}
	n := uint64(len(keys))
	b.ResetTimer()
	defer allocsPerOp(b)()
	b.RunParallel(func(pb *testing.PB) {
		r, sum := newRNG(), 0
		for pb.Next() {
			x := r.next()
			k := keys[x%n]
			switch op := (x &gt;&gt; 40) % 100; {
			case op &lt; reads:
				if v, ok := m.Load(k); ok {
					sum += v
				}
			case r.next()&amp;1 == 0: // a fresh coin: Store or Delete, 50/50
				m.Store(k, int(x&gt;&gt;1))
			default:
				m.Delete(k)
			}
		}
		sink.Add(int64(sum))
	})
}</code></pre></div>
<figcaption>Before は sync.Map、After は xsync.Map。負荷の作り方は同じ（bench/syncmap_test.go 10〜36 行 / bench/xsync_test.go 11〜37 行）</figcaption>
</figure>

計る前に、3 つのマップが同じ答えを返すことを確かめています（`TestSameContents`: 2 つのゴルーチンが別々のキーの半分に 10 万回ずつ書き込み・削除し、最後の中身が普通のマップで同じ操作をした結果と一致するか）。3 つとも 6051 件で一致しました。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 5 手順（版の確認 → 同じ答えかのテスト → コンパイル → 36 条件 × 10 回の計測（実時間 87.66 秒）→ メモリ）、After は同じ 5 手順に benchstat と比較の 2 手順を足した 7 手順です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/go-xsync-vs-syncmap-term-before.mp4" poster="../../media/go-xsync-vs-syncmap-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/go-xsync-vs-syncmap-term-after.mp4" poster="../../media/go-xsync-vs-syncmap-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（sync.Map と RWMutex+map）、右が After（xsync.Map と、対照の sync.Map）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 23 秒）。同じ録画を手順ごとに区切って、版の確認、同じ答えかのテスト、計測の表（どの行・どの列を見ればよいか）、メモリの表、benchstat、最後の比較までを順に説明しています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/go-xsync-vs-syncmap-demo.mp4" poster="../../media/go-xsync-vs-syncmap-demo.jpg" width="100%"></video>

## 結果の Before / After

### 1 操作あたりの時間

<!-- fig:go-xsync-vs-syncmap-fig-speed-result.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-speed-result.svg" alt="速さは記事に近い結果"><figcaption>1,000 件での速さの比。今回と記事の幾何平均</figcaption></figure>
<!-- /fig -->

<!-- fig:go-xsync-vs-syncmap-fig-control.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-control.svg" alt="同じコードでも揺れる"><figcaption>同じ sync.Map を 2 回計った比の範囲。10 万件は揺れが大きい</figcaption></figure>
<!-- /fig -->

36 条件 × 10 回の中央値（ns/op、小さいほど速い）です。列の `1cpu`・`2cpu` はゴルーチンの数です。Before の表は RWMutex+map と sync.Map、After の表は sync.Map（2 回目）と xsync.Map です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ mkdir -p results/before &amp;&amp; ../bin/bench.test -test.run &#x27;^$&#x27; -test.bench &#x27;Map/.*/.*/.*/impl=(rwmutex|syncmap)$&#x27; -test.cpu 1,2 -test.count 10 -test.benchtime 50ms &gt; results/before/bench.txt &amp;&amp; python3 ../summarize.py results/before/bench.txt
median ns/op of 10 runs each  (cpu = goroutines = GOMAXPROCS, container has 2 CPUs)
keys     size read%  rwmutex/1cpu  rwmutex/2cpu  syncmap/1cpu  syncmap/2cpu
int        16   100          6.13         34.86         15.46          8.32
int        16    99         14.29         14.20         20.45         15.81
int        16    75         18.41         22.13         30.88         35.89
int      1000   100          6.81         38.38         15.00          7.70
int      1000    99         16.55         16.46         21.73         12.25
int      1000    75         20.51         24.58         32.85         29.40
int    100000   100         14.17         50.72        160.95         49.76
int    100000    99         18.89         18.51        181.40         50.95
int    100000    75         38.03         46.00        258.05         69.30
string     16   100          7.68         37.92         18.04          9.66
string     16    99         15.52         16.41         22.76         16.88
string     16    75         20.96         24.62         32.82         39.72
string   1000   100          8.81         42.44         18.17          9.91
string   1000    99         18.31         18.90         25.10         14.27
string   1000    75         22.66         27.16         38.47         32.31
string 100000   100         49.31         60.09        236.10         77.14
string 100000    99         48.39         52.09        246.85         82.06
string 100000    75         81.97        100.35        391.20        104.85
[exit 0 · 87.66 s]</code></pre></div>
<div class="compare-after"><pre><code>$ mkdir -p results/after &amp;&amp; ../bin/bench.test -test.run &#x27;^$&#x27; -test.bench &#x27;Map/.*/.*/.*/impl=(syncmap|xsync)$&#x27; -test.cpu 1,2 -test.count 10 -test.benchtime 50ms &gt; results/after/bench.txt &amp;&amp; python3 ../summarize.py results/after/bench.txt
median ns/op of 10 runs each  (cpu = goroutines = GOMAXPROCS, container has 2 CPUs)
keys     size read%  syncmap/1cpu  syncmap/2cpu    xsync/1cpu    xsync/2cpu
int        16   100         17.07          9.42          5.05          2.46
int        16    99         21.52         16.56         11.91          7.00
int        16    75         30.44         34.45         16.39         17.40
int      1000   100         18.23          9.89          6.51          3.21
int      1000    99         25.10         15.04         14.66          8.78
int      1000    75         37.46         36.12         20.95         18.11
int    100000   100        304.25         43.47         13.90          6.24
int    100000    99        133.30         43.39         16.95          8.36
int    100000    75        194.45         60.09         33.22         16.61
string     16   100         18.66          9.48          7.63          4.22
string     16    99         22.79         17.12         15.60          9.09
string     16    75         31.84         37.48         21.20         22.16
string   1000   100         16.95          9.18          8.23          4.43
string   1000    99         24.33         13.52         17.49         10.29
string   1000    75         36.00         30.18         23.16         17.25
string 100000   100        191.45         62.91         34.12         14.48
string 100000    99        191.45         62.78         36.62         15.58
string 100000    75        291.15         91.84         70.27         31.53
[exit 0 · 83.47 s]</code></pre></div>
<figcaption>36 条件 × 10 回の中央値（ns/op）</figcaption>
</figure>

<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-chart-nsop.svg" alt="ゴルーチン 2 個での 1 操作あたりの時間。18 条件それぞれに 3 つのマップの中央値と最小〜最大"><figcaption>ゴルーチン 2 個での 1 操作あたりの時間（対数目盛）。xsync.Map（ひし形）が 18 条件すべてで sync.Map（丸）より左</figcaption></figure>

同じ After の実行の中で、隣どうしで計った sync.Map と xsync.Map の比（sync.Map の時間 ÷ xsync.Map の時間）を条件ごとに並べたのが次の図です。

<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-chart-speedup.svg" alt="条件ごとの sync.Map ÷ xsync.Map の時間の比と、対照の比"><figcaption>sync.Map ÷ xsync.Map の時間の比（ひし形）と、対照（輪）。36 条件すべてで 1 より右</figcaption></figure>

- **36 条件すべてで xsync.Map が速かった。** benchstat（各 10 回）の p 値は 36 条件すべてで p=0.000 と表示されました（10 回対 10 回で出せるいちばん小さい値の丸め）。36 条件の幾何平均は sync.Map 35.81 ns、xsync.Map 12.80 ns で、benchstat の表示では −64.26%（約 2.80 倍）です。
- キーの種類とゴルーチン数で分けた幾何平均（各 9 条件、かっこ内は条件ごとの最小〜最大）は、整数キーが 1 個で 3.59 倍（1.71〜21.89）・2 個で 3.08 倍（1.71〜6.96）、文字列キーが 1 個で 2.43 倍（1.39〜5.61）・2 個で 2.29 倍（1.31〜4.34）でした。記事と同じく、整数キーのほうが差が大きく出ています。
- **記事に近い 1,000 件だけに絞る**と、整数キー 2.12 倍（1.71〜3.08）、文字列キー 1.66 倍（1.31〜2.07）でした（各 6 条件の幾何平均）。記事の 1.89 倍・1.57 倍（42 ケース、1〜24 CPU）とほぼ同じ大きさです。
- 差がいちばん大きいのは 10 万件で、幾何平均は整数キー 7.13 倍、文字列キー 4.29 倍でした。ただし、この 10 万件の sync.Map の数字は実行ごとに大きく揺れます（下の「対照」）。

**対照（同じ sync.Map を 2 回計った比）**: 36 条件の幾何平均は 1.02 で、全体としては実行による偏りは小さいと言えます。16 件と 1,000 件では条件ごとに 0.78〜1.08 に収まりました。一方、10 万件では 0.53〜1.36 と大きく揺れ、特に「整数キー・10 万件・読み取り 100%・ゴルーチン 1 個」の sync.Map は Before の実行で 160.95 ns、After の実行で 304.25 ns でした。この条件の 21.89 倍は、sync.Map 側の揺れを含んだ数字です。読み取り 100% は書き込みがないので、後で書く「1 回目の実行」もそのまま比べられ、そこでは同じ条件の sync.Map が 125.00 ns と 122.35 ns、比は 8.48 倍でした。xsync.Map 側は 14.43 ns と 13.90 ns でほとんど動いていません。

RWMutex+map は、**ゴルーチン 1 個なら xsync.Map とほぼ同じ速さ**でした（例: 整数キー 16 件・読み取り 100% で 6.13 ns 対 5.05 ns、整数キー 1,000 件・読み取り 75% で 20.51 ns 対 20.95 ns）。記事が「ほぼ 1 つのゴルーチンからしか触らないなら RWMutex + map」と書いているのと合っています。

### 並列度を上げたときの伸び

<!-- fig:go-xsync-vs-syncmap-fig-scaling.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-scaling.svg" alt="ロック方式の弱点"><figcaption>読み取り 100% でゴルーチンを 1 個から 2 個にした伸び</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-chart-scaling.svg" alt="ゴルーチンを 1 個から 2 個にしたときの処理量の伸び"><figcaption>ゴルーチン 1 個 → 2 個での処理量の伸び。RWMutex+map は読み取り 100% で 0.26 倍に落ちる</figcaption></figure>

理想は 2 倍（CPU が 2 個なので）です。キーの種類 2 × 件数 3 の 6 条件の幾何平均で見ると:

- xsync.Map は、読み取り 100% で 2.05 倍（1.81〜2.36）、99% で 1.85 倍、75% で 1.36 倍（0.94〜2.23）。書き込みが増えるほど伸びが小さくなります。
- sync.Map は、100% で 2.52 倍（1.81〜7.00）、99% で 1.91 倍、75% で 1.46 倍（0.85〜3.24）。2 倍を超えるのは、10 万件でゴルーチン 1 個のときだけ極端に遅い（上の 160.95〜304.25 ns）ためで、2 個にすると 3 倍以上速くなっています。CPU が 2 個なのに 2 倍を大きく超える理由は調べていません（ゴルーチン 1 個のときの GC との取り合いや、仮想マシンの CPU の割り当てが考えられますが、確かめていません）。
- **RWMutex+map は、読み取り 100% で 0.26 倍**（0.18〜0.82）に落ちました。2 個にすると 4 倍近く遅くなります。`RLock` は読み手の数を共有のカウンタに足し引きするので、2 つのコアが同じキャッシュラインを奪い合うためと考えられます。99% では 0.98 倍、75% では 0.83 倍でした。

記事の「sync.Map は 8 コアあたりで頭打ちになり、xsync.Map は 24 コアまで伸びる」という主張は、CPU 2 個のこの環境では確かめられません。

### 割り当て

<!-- fig:go-xsync-vs-syncmap-fig-allocations.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-allocations.svg" alt="書き込みの割り当て"><figcaption>1 操作あたりの割り当て回数とバイト数（読み取り 75%、ゴルーチン 2 個）</figcaption></figure>
<!-- /fig -->

読み取り 75%（残り 25% が Store と Delete 半々）・ゴルーチン 2 個で、1 操作あたりの割り当て回数（mallocs/op）とバイト数です。`-benchmem` の値は整数に切り捨てられるので、`runtime.MemStats` から小数まで出しました（After の最後の手順の出力から抜粋）。

```text
mallocs/op and heap B/op at 75% reads, 2 goroutines (median)
  int    size=16     syncmap 0.376 (9.3 B)  xsync 0.125 (2.0 B)  rwmutex 0.000 (0.0 B)
  int    size=1000   syncmap 0.383 (9.4 B)  xsync 0.125 (2.0 B)  rwmutex 0.000 (0.0 B)
  int    size=100000 syncmap 0.378 (8.4 B)  xsync 0.125 (2.0 B)  rwmutex 0.000 (0.0 B)
  string size=16     syncmap 0.384 (10.4 B)  xsync 0.125 (3.0 B)  rwmutex 0.000 (0.0 B)
  string size=1000   syncmap 0.384 (10.4 B)  xsync 0.125 (3.0 B)  rwmutex 0.000 (0.0 B)
  string size=100000 syncmap 0.376 (9.2 B)  xsync 0.125 (3.0 B)  rwmutex 0.000 (0.0 B)
```

xsync.Map は 2.0 B/op（整数）と 3.0 B/op（文字列）、sync.Map は 8.4〜9.4 B/op（整数）と 9.2〜10.4 B/op（文字列）で、記事の数字（xsync 1〜2 B/op と 2〜3 B/op、sync.Map 約 8 B/op と約 10 B/op）とほぼ同じでした。回数で見ると、sync.Map（0.376〜0.384 回/操作）は xsync.Map（0.125 回/操作）の約 3 倍です。xsync.Map の 0.125 は、Store が全操作の 12.5% であることとちょうど同じで、Store 1 回につき 1 回の割り当てと読めます。別に 1 つのゴルーチンだけで確かめると、Delete と Load の割り当ては両方とも 0 回、Store は xsync.Map が 1 回、sync.Map が 2 回でした。並行の負荷で sync.Map が Store 1 回あたり約 3 回に増えて見える理由は調べていません。RWMutex+map は 0 でした（普通のマップは消したキーの場所を使い回すため）。

### メモリ

<!-- fig:go-xsync-vs-syncmap-fig-memory.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-memory.svg" alt="メモリは件数で逆転"><figcaption>文字列キーでのマップ 1 個のメモリ。1,000 件では逆転</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ go run ./cmd/memfoot -impl syncmap,rwmutex -out results/before/mem.json
impl     keys      size   median bytes              (min-max)    B/entry
syncmap  string       0             48                (48-48)          -
rwmutex  string       0             80                (80-80)          -
syncmap  string      16           2115            (2106-2120)      132.2
rwmutex  string      16           1016            (1016-1016)       63.5
syncmap  string    1000         129538        (129447-129797)      129.5
rwmutex  string    1000          54688          (54688-54688)       54.7
syncmap  string  100000       13392412    (13384412-13401852)      133.9
rwmutex  string  100000        3495120      (3495120-3495120)       35.0
syncmap  int          0             48                (48-48)          -
rwmutex  int          0             80                (80-80)          -
syncmap  int         16           1976            (1968-1987)      123.5
rwmutex  int         16            696              (696-696)       43.5
syncmap  int       1000         121615        (121274-121946)      121.6
rwmutex  int       1000          37024          (37024-37024)       37.0
syncmap  int     100000       12590866    (12587444-12599688)      125.9
rwmutex  int     100000        2364624      (2364624-2364680)       23.6
[exit 0 · 6.42 s]</code></pre></div>
<div class="compare-after"><pre><code>$ go run ./cmd/memfoot -impl syncmap,xsync -out results/after/mem.json
impl     keys      size   median bytes              (min-max)    B/entry
syncmap  string       0             48                (48-48)          -
xsync    string       0           3008            (3008-3011)          -
syncmap  string      16           2113            (2108-2122)      132.1
xsync    string      16           3392            (3392-3392)      212.0
syncmap  string    1000         129591        (129367-129810)      129.6
xsync    string    1000          57963          (57844-57976)       58.0
syncmap  string  100000       13392296    (13382052-13406816)      133.9
xsync    string  100000        4687256      (4684976-4688960)       46.9
syncmap  int          0             48                (48-48)          -
xsync    int          0           3008            (3008-3008)          -
syncmap  int         16           1980            (1974-1988)      123.7
xsync    int         16           3264            (3264-3264)      204.0
syncmap  int       1000         121693        (121391-121888)      121.7
xsync    int       1000          49963          (49852-49985)       50.0
syncmap  int     100000       12587310    (12573648-12611368)      125.9
xsync    int     100000        3887040      (3886016-3888480)       38.9
[exit 0 · 5.60 s]</code></pre></div>
<figcaption>マップ 1 個が GC 後に持つメモリ（10 回の中央値と最小〜最大、B/entry は 1 件あたり）</figcaption>
</figure>

<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-chart-memory.svg" alt="件数ごとのマップ 1 個のメモリ。空と 16 件では sync.Map、1,000 件以上では xsync.Map が小さい"><figcaption>件数ごとのマップ 1 個のメモリ（対数目盛）。右端の数字は sync.Map ÷ xsync.Map</figcaption></figure>

メモリの数字は、記事とほぼ同じでした。

| | sync.Map | xsync.Map | sync.Map ÷ xsync.Map | 記事 |
|---|---|---|---|---|
| 空 | 48 B | 3008 B | 0.02 | 48 B 対 約 3.0 KB |
| 文字列 16 件 | 2113 B | 3392 B | 0.62 | 1.9 KB 対 3.3 KB |
| 文字列 1,000 件 | 129591 B | 57963 B | 2.24 | 2.20 倍 |
| 文字列 10 万件 | 13392296 B | 4687256 B | 2.86 | 2.86 倍 |
| 整数 1,000 件 | 121693 B | 49963 B | 2.44 | （記載なし） |
| 整数 10 万件 | 12587310 B | 3887040 B | 3.24 | 3.24 倍 |

（After の実行の中央値。10 回の最小〜最大の幅は、どの行も中央値の 1% 未満でした。）

- 空と 16 件では sync.Map のほうが小さく、1,000 件からは xsync.Map が 2.24〜3.24 倍小さい。記事の「小さいマップを大量に持つなら sync.Map」「件数が入ったマップなら xsync.Map」がそのまま出ました。xsync.Map は `NewMap` の時点で約 3 KB を確保します。
- 対照として、Before と After で 2 回計った sync.Map の値はほぼ同じでした（例: 文字列 1,000 件で 129538 B と 129591 B）。
- 普通のマップを RWMutex で守るやり方は、空の 80 B を除いてどの件数でもいちばん小さい（文字列 10 万件で 3495120 B）。比べている 3 つのうち、メモリの面では RWMutex+map がいちばん有利です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:go-xsync-vs-syncmap-fig-limits.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-limits.svg" alt="示すこと、示さないこと"><figcaption>今回の計測で確かめた範囲と、確かめていない範囲</figcaption></figure>
<!-- /fig -->

- 方法: `go test -bench` の `-test.cpu 1,2 -test.count 10 -test.benchtime 50ms`。1 回の計測は約 50 ミリ秒ぶんの操作で、各条件 10 回の中央値と最小〜最大を出しました。比べる 2 つのマップは同じ条件のなかで続けて動かすように、ベンチマーク名のいちばん内側をマップの種類にしています。Before と After の計測はそれぞれ実時間 87.66 秒と 83.47 秒でした。CPU は 2 個なので、ゴルーチンは 1 個と 2 個しか試していません。
- 時間の比べ方: 主な比（sync.Map ÷ xsync.Map）は、どちらも After の実行の中で隣どうしで計ったものです。Before の sync.Map は、同じコードを別の時間に計った「対照」として使いました。
- 1 回目の実行の失敗: 最初の実行では、書き込みを Store にするか Delete にするかを、読み取りの割合を決めた乱数の偶奇で決めていました。読み取り 99% では書き込みになる値が 1 つ（99）しかなく、それが奇数なので**書き込みがすべて Delete になり、マップが空になっていく**という負荷の誤りがありました（99% のほうが 100% より速いという不自然な結果で気づきました）。Store と Delete を別の乱数で決めるように直して計り直したのが、この記事の数字です。書き込みのない読み取り 100% の条件と、メモリの計測は 1 回目にも同じコードで計れているので、実行ごとの揺れを見るのに使いました（例: 文字列キー・1,000 件・読み取り 100%・ゴルーチン 2 個の sync.Map ÷ xsync.Map は、1 回目 2.20 倍、2 回目 2.07 倍）。
- 示すこと: CPU 2 個の arm64 の環境でも、件数の入ったマップでは xsync.Map が sync.Map より速く（この 36 条件ではすべて）、書き込みでの割り当てが少なく、1,000 件以上でメモリも少ない。空や 16 件では sync.Map のほうが省メモリ。どれも記事の主張と同じ向きで、1,000 件での速さの比とメモリの比は記事の数字に近い大きさでした。
- 示さないこと: 3 コア以上での伸び方（記事の 24 コアまでの主張）は確かめていません。10 万件・ゴルーチン 1 個の sync.Map は実行ごとに 122〜304 ns と揺れ、そこから出る大きな倍率（21.89 倍など）は信用しすぎないでください。負荷は一様乱数の Load/Store/Delete だけで、`Range`（全件の走査）、`Compute` などの xsync 独自の操作、キーの偏り（よく使うキーが決まっている負荷）、マップを作ってすぐ捨てる使い方は試していません。ホストではほかの作業も動いていて、計測の排他ロックはコンテナどうしの重なりしか防ぎません。
- 自分の書いたベンチマークであること: 記事の作者のベンチマーク（xsync のリポジトリの `SYNC_MAP_COMPARISON.md`）は動かしていません。負荷の作り方は記事の説明（読み取り以外は Store と Delete が半々、一様乱数のキー）に合わせましたが、キーの値や乱数の作り方は違います。

## まとめ

<!-- fig:go-xsync-vs-syncmap-fig-summary.svg -->
<figure class="diagram"><img src="../../media/go-xsync-vs-syncmap-fig-summary.svg" alt="まとめ：使い方で選ぶ"><figcaption>同時に触る数とマップの大きさで選ぶ目安</figcaption></figure>
<!-- /fig -->

- 新しい sync.Map と xsync.Map を、CPU 2 個のコンテナで比べ直した。36 条件すべてで xsync.Map が速く、1,000 件では整数キー 2.12 倍・文字列キー 1.66 倍と、記事の 1.89 倍・1.57 倍に近かった。
- 書き込みでの割り当ては xsync.Map が 2〜3 B/op、sync.Map が 8〜10 B/op で、記事と同じ。メモリは空・16 件なら sync.Map、1,000 件からは xsync.Map が 2.24〜3.24 倍小さく、これも記事とほぼ同じ数字だった。
- ゴルーチン 1 個なら RWMutex + map が xsync.Map とほぼ同じ速さで、メモリはいちばん小さい。ただし読み取りだけの負荷でゴルーチンを 2 個にすると 0.26 倍に落ちた。どれを選ぶかは、同時に触るゴルーチンの数とマップの大きさしだい、という記事の結論を、別の機械でも支持する結果だった。

## 再現方法

```sh
uv run digest term go-xsync-vs-syncmap   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/go-xsync-vs-syncmap/run.json                                # 手順ごとの出力・終了コード・時間
cat sandbox/out/go-xsync-vs-syncmap/bench/results/after/compare.json        # 比・対照・伸び・メモリ
cat sandbox/out/go-xsync-vs-syncmap/bench/results/after/benchstat.txt       # benchstat の表（p 値）
```

ベンチマークのコードは `experiments/go-xsync-vs-syncmap/bench/`（`go.mod` と `go.sum` で xsync v4.5.2 と benchstat を固定）にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
