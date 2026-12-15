+++
title = "在庫 1 個を 2 人が同時に予約する: ふつうの並行テストと detest で比べた"
date = 2026-12-15
tags = ["go", "concurrency", "testing", "hands-on"]
summary = "Go のテストフレームワーク detest（v0.14.0）は、ロックや database/sql の操作の実行順を 1 つずつ試して並行処理のバグを探す。在庫 1 個を 2 人が同時に予約できてしまう同じコードを、ゴルーチン 2 つで何度も試す普通のテスト（go test -race）と比べた。普通のテストは 100 万回の試行で 224 回（0.0224%）しか失敗せず、-race は何も報告しなかった。detest は 20 回起動して 20 回とも見つけ（mutex 版は中央値 0.16 ミリ秒）、印字された DETEST_REPLAY で 100 回中 100 回同じ失敗を再現し、直した版では探索し終えて違反 0 件だった。"
video = "detest-go-race-exploration-explainer.mp4"
poster = "detest-go-race-exploration-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:detest-go-race-exploration-fig-gap-between-locks.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-gap-between-locks.svg" alt="ロックのすき間"><figcaption>読む区間と書く区間の間に割り込まれ、2 人とも予約できてしまう</figcaption></figure>
<!-- /fig -->

<!-- fig:detest-go-race-exploration-fig-try-every-order.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-try-every-order.svg" alt="実行順を全部試す"><figcaption>偶然を待つテストと、実行順を 1 つずつ試すモデル検査の違い</figcaption></figure>
<!-- /fig -->

この記事は、Go を書いたことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Go はコンパイル言語。** Go は、実行する前に `go build`（テストなら `go test`）がソースコードを機械語のバイナリに変換し、そのバイナリを動かします。この記事でも、まず `go test -c` でテスト用のバイナリ（`plain.test` など）を作り、それを何度も起動して数えています。外部の部品（モジュール）は `go.mod` に版を書き、`go.sum` にハッシュを記録して固定します。

**ゴルーチンと競合状態。** ゴルーチンは Go の軽いスレッドで、`go f()` と書くだけで関数を並行に動かせます。2 つのゴルーチンが同じデータを触ると、どちらが先に動くか（実行順）で結果が変わることがあります。実行順しだいで結果がおかしくなる不具合を**競合状態**（race condition）と呼びます。実行順は OS やランタイムが決めるので、テストを何度回しても、たまにしか失敗しません。こういう「たまに落ちるテスト」を **flaky なテスト**と呼びます。

**ミューテックス（ロック）。** `sync.Mutex` は「同時に 1 つのゴルーチンしか入れない区間」を作る道具です。`Lock()` から `Unlock()` までの区間を**クリティカルセクション**と呼びます。ロックで守っていても、「残りを読む」と「1 減らして書く」を別々の区間に分けると、その間に別のゴルーチンが割り込めます。この形のバグを **check-then-act**（確かめてから動く）の競合と呼びます。

**`go test -race`（レースディテクタ）。** Go に付いている検出器で、ロックなどの同期なしに 2 つのゴルーチンが同じメモリを触った（**データ競合**）瞬間を見つけます。上の check-then-act は、どのアクセスもロックの中なのでデータ競合ではなく、`-race` の対象外です。

**トランザクションと Read Committed。** データベースでは、複数の SQL をまとめて「全部成功か全部取り消し」にする単位をトランザクションと呼びます。PostgreSQL の標準の分離レベル Read Committed では、2 つのトランザクションが同じ行を同時に読めます。`SELECT ... FOR UPDATE` と書くと、読んだ行に**行ロック**をかけ、もう一方は先のトランザクションが終わるまで待たされます。

**決定的シミュレーションテストとモデル検査。** 実行順を偶然に任せず、テストの側で「次にどのゴルーチンを 1 歩進めるか」を決めながら動かすのが**決定的シミュレーションテスト**（DST）です。順番を自分で決めるので、同じ選び方をすれば同じ結果がもう一度出ます。考えられる実行順を 1 つずつ全部試すのが**モデル検査**で、途中の状態を保存せずに毎回最初からやり直す方式を**ステートレスモデル検査**（SMC）と呼びます。**不変条件**は「いつも成り立っているべき条件」（ここでは「1 個の在庫に予約は 1 件まで」）で、探索はこれが破れる実行順を探します。

## 何を試したか

<!-- fig:detest-go-race-exploration-fig-experiment-setup.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-experiment-setup.svg" alt="試した手順"><figcaption>同じ予約コードを、普通の並行テストと detest の両方にかけた</figcaption></figure>
<!-- /fig -->

2026-12-14 に X で紹介されていた [k1LoW/detest](https://github.com/k1LoW/detest)（GitHub のリポジトリ。README が記事にあたります）は、Go のアプリケーションの競合状態やデッドロックを探すテストフレームワークです。README の主張は次のとおりです。

- OS のスレッドやネットワークのパケットではなく、`database/sql`・`http.RoundTripper`・`sync.Mutex` の代わりに差し込むロックといった「クライアントの境界」で操作を捉える。本番のコードや ORM は変えない。
- Go の標準ライブラリの `testing/synctest`（時間とゴルーチンを閉じ込めて動かす仕組み） の中でゴルーチンを動かし、決めた範囲の実行順をすべて試す。
- 違反を見つけると、その実行順と、同じ順を再生するための `DETEST_REPLAY=...` を印字する。
- PostgreSQL と MySQL はメモリ上で再現する（行ロック、制約、デッドロック検出など）。

README の最初の例が「在庫 1 個の商品を 2 人が同時に予約すると、2 人とも予約できてしまう」バグです。これをそのまま題材にして、**同じコードに対して、普通の並行テスト（Before）と detest（After）がどれだけバグを見つけるか**を数えました。

- コード: 在庫をメモリ上に持つ `Stock`（ロックは `sync.Locker` で受け取る）に、バグ版 `ReserveRacy`（読む区間と書く区間が別）と修正版 `ReserveLocked`（1 つの区間）。もう 1 つ、README と同じ SQL 版 `ReserveSQL`（SELECT してから UPDATE）と修正版 `ReserveSQLForUpdate`（`SELECT ... FOR UPDATE`）。
- Before: 1 回の試行 = 在庫 1 の `Stock` を新しく作り、ゴルーチン 2 つを同時に走らせて 1 回ずつ予約させる。2 人とも成功したら「二重予約」。これを `-race` 付きで 1,000 回または 10 万回繰り返すテストを、10 回起動しました。
- After: 同じ `Stock` に、`sync.Mutex` の代わりに detest の `s.Mutex` を渡し、2 人の買い手を detest に探索させました。SQL 版は detest のメモリ上の PostgreSQL で動かしました。それぞれ 20 回起動し、印字された `DETEST_REPLAY` での再生も 100 回ずつ数えました。
- 対照: どちらの側も、修正版で同じことをしました。修正版では二重予約は起きないので、何か報告されたら道具か実験の誤りです。

## なぜ選んだか

<!-- fig:detest-go-race-exploration-fig-why-tried.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-why-tried.svg" alt="なぜ試したか"><figcaption>detest をハンズオンの題材に選んだ 3 つの理由</figcaption></figure>
<!-- /fig -->

この日の収集データでの fit スコアは 1.3 で、104 件中 37 位でした（X 経由の紹介で、ポイントやコメントによる人気度はほぼありません）。手を動かす候補に残した理由は 3 つです。

- 公開された Go のライブラリで、データベースもメモリ上で再現するので、外部のサービスなしにサンドボックスで動く。
- 主張が「全部の実行順を試す」「同じ失敗を再現できる」という、回数で確かめられる形をしている。
- 普通の並行テストという分かりやすい比較相手がある。同じコードを両方にかければ、違いは道具だけになる。

指標は、ハンズオンの計画にあった 4 つを、そのまま測れる形にしました。(1) バグを見つけた割合（Before は試行あたりと起動あたり、After は起動あたり）、(2) 最初の違反を見つけるまでの時間（テストの中で計った実時間の中央値と最小〜最大）、(3) 失敗の再現率（Before は同じテストの再実行 100 回、After は `DETEST_REPLAY` 付きで 100 回）、(4) 修正版での誤検出の数と、探索し終えた実行順の数。

## 環境（サンドボックス）

すべて `uv run digest term detest-go-race-exploration` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）に入っている Go 1.27.5 linux/arm64（go.dev の配布物をチェックサム確認して展開したもの）。Apple Silicon の Mac の上の Linux VM です。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- 部品: `github.com/k1LoW/detest` v0.14.0（2026-12-02 のタグ。取得時点の最新のタグ）。依存も含めて `go.mod` と `go.sum` で版とハッシュを固定しました。
- ネットワーク: `go mod download && go mod verify`（モジュールの取得とハッシュの照合）の段階だけ開け、ビルド・テスト・計測はすべて `--network none` で動かしました。Go のモジュールは取得時にコードを実行しません。
- 安全面の確認: 動かす前にソースを読みました。テストするのは自分で書いた 100 行ほどのコードだけで、外部のシステムには触れません。detest 本体は `net/http` を使いますが、プロセス内で HTTP ハンドラを呼ぶためで、外に接続するコードや別のプログラムを起動するコードはありません。ダウンロードはモジュールの zip で約 32 MB（90 モジュール）です。
- 1 点だけ注意: detest の PostgreSQL のシミュレーションは、本物の PostgreSQL のパーサー（libpg_query）を WebAssembly にした 2.4 MB のバイナリ（`github.com/wasilibs/go-pgquery` に同梱）を、Go だけで書かれた wasm の実行環境 wazero の中で動かします。ビルド済みのバイナリですが、取得時にどこかからダウンロードされるものではなく、ハッシュで固定したモジュールの中身です。wasm の中からはファイルやネットワークに触れず、そのうえコンテナもネットワークなしです。これを確かめたうえで使いました。
- README は AI エージェント向けのスキル（`gh skill install`）を通して使うことを勧めていますが、今回はスキルは入れず、スキルがテストを書くときに使う Go の API を直接使いました。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業も動いていることがあります。

## コードの Before / After

<!-- fig:detest-go-race-exploration-fig-race-detector-scope.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-race-detector-scope.svg" alt="レース検出器の対象外"><figcaption>今回のバグはどのアクセスもロックの中なので、-race の対象外</figcaption></figure>
<!-- /fig -->

<!-- fig:detest-go-race-exploration-fig-swap-the-lock.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-swap-the-lock.svg" alt="差し替えるのはロック"><figcaption>Stock のコードは変えず、外から渡すロックだけを差し替える</figcaption></figure>
<!-- /fig -->

テストする本番側のコードはどちらも同じです。バグ版は、残りを読む区間と、1 減らして書く区間が分かれています。どのアクセスもロックの中なので、`-race` から見ると問題はありません。

```go
// ReserveRacy takes one item. Every access holds the lock, so `go test -race`
// sees no data race, but the check and the write are two critical sections:
// two callers can both read 1 and both succeed.
func (s *Stock) ReserveRacy(sku string) error {
	s.mu.Lock()
	n := s.n[sku]
	s.mu.Unlock()
	if n == 0 {
		return ErrOutOfStock
	}
	s.mu.Lock()
	s.n[sku] = n - 1
	s.mu.Unlock()
	return nil
}
```

違うのはテストの書き方です。Before は、ゴルーチン 2 つをチャネルを閉じる合図で同時に走らせ、2 人とも成功した試行を数えます。毎回「成功は 1 件か 2 件、在庫は最後に 0」を確かめ、そうでなければテスト自体の誤りとしてすぐ止めます。After は、2 人の買い手を `s.Manual` で宣言し、全員が終わった時点の不変条件を `s.AtQuiescence` に書きます。ロックは detest の `s.Mutex("stock")` を渡すだけで、`Stock` のコードは変えていません。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-go">	for i := 0; i &lt; trials; i++ {
		st := NewStock(&amp;sync.Mutex{})
		st.Put(&quot;apple&quot;, 1)
		var ok atomic.Int32
		var wg sync.WaitGroup
		start := make(chan struct{})
		for range 2 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				&lt;-start
				if reserve(st, &quot;apple&quot;) == nil {
					ok.Add(1)
				}
			}()
		}
		close(start)
		wg.Wait()
		// Sanity, loud: with 1 item and 2 tries, one or two succeed and the
		// count ends at 0 either way. Anything else is a bug in this harness.
		got, left := int(ok.Load()), st.Peek(&quot;apple&quot;)
		if got &lt; 1 || got &gt; 2 || left != 0 {
			t.Fatalf(&quot;trial %d: %d reservations, %d left; the harness is broken&quot;, i, got, left)
		}
		if got == 2 {
			if oversold == 0 {
				first, firstMs = i+1, float64(time.Since(t0).Microseconds())/1000
			}
			oversold++
		}
	}</code></pre></div>
<div class="compare-after"><pre><code class="language-go">func TestDetestMutex(t *testing.T) {
	reserve := Reserver(os.Getenv(&quot;IMPL&quot;))
	t0 := time.Now()
	defer report(t, &quot;mutex&quot;, t0)
	detest.Explore(t, func(t *testing.T, s *detest.Sim) {
		st := NewStock(s.Mutex(&quot;stock&quot;))
		reserved := 0
		s.Seed(func() { st.Put(&quot;apple&quot;, 1); reserved = 0 })
		for _, buyer := range []string{&quot;alice&quot;, &quot;bob&quot;} {
			s.Manual(buyer, 1, func(p *detest.Proc) error {
				if reserve(st, &quot;apple&quot;) == nil {
					reserved++
				}
				return nil
			})
		}
		s.AtQuiescence(func(*detest.State) error {
			if reserved &lt; 1 || st.Peek(&quot;apple&quot;) != 0 {
				return fmt.Errorf(&quot;harness broken: %d reservations, %d left&quot;, reserved, st.Peek(&quot;apple&quot;))
			}
			if reserved &gt; 1 {
				return fmt.Errorf(&quot;%d reservations of 1 item&quot;, reserved)
			}
			return nil
		})
		expect(s)
	})
}</code></pre></div>
<figcaption>Before は同時に走らせて数える普通のテスト（shop/plain_test.go 44〜74 行）、After は detest に実行順を探させるテスト（shop/detest_test.go 16〜43 行）。テストする Stock のコードは同じ</figcaption>
</figure>

SQL 版は README の例と同じ形で、違いは最初の `SELECT` に `FOR UPDATE` が付くかどうかだけです（`shop/sqlstock.go`）。detest のテストは `//go:build detest` と `detestsql` のビルドタグで分け、普段の `go test ./...` では動かないようにしました（README のスキルが書くテストと同じやり方）。mutex 版と SQL 版でバイナリを分けたのは、SQL のシミュレーションをリンクすると、探索のたびに SQL パーサーの準備（後述）が走るためです。

両方の側で、まず「1 人ずつ予約すれば正しく動く」こと（1 回目は成功、2 回目は在庫切れ、残り 0）を `TestSequential` で確かめてから計っています。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 5 手順（版の確認 → 1 人ずつの確認 → `-race` 付きのコンパイル → 1,000 回の試行を 1 回 → 10 回ずつ起動して数える、実時間 143.72 秒）、After は 8 手順（版の確認 → 1 人ずつの確認 → コンパイル → mutex 版の探索 → `DETEST_REPLAY` での再生 → SQL 版 → 20 回ずつ起動して数える、実時間 87.48 秒 → 比較）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/detest-go-race-exploration-term-before.mp4" poster="../../media/detest-go-race-exploration-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/detest-go-race-exploration-term-after.mp4" poster="../../media/detest-go-race-exploration-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（ゴルーチン 2 つ + go test -race）、右が After（detest v0.14.0）</figcaption>
</figure>

同じバグ版を 1 回ずつ動かしたときの出力です。Before は 1,000 回試して二重予約 0 回、`DATA RACE` の報告もなく PASS しました。After は 2 回目に試した実行順で不変条件の違反を見つけ、その順を 1 歩ずつ印字しました。alice と bob が 2 人とも残り 1 を読み（40 行目）、それから 2 人とも 0 を書いて（46 行目）います。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ IMPL=racy TRIALS=1000 ../bin/plain.test -test.run &#x27;TestPlainStress$&#x27; -test.v 2&gt;&amp;1 | grep -E &#x27;RESULT|DATA RACE|PASS|FAIL&#x27;
RESULT {&quot;first_ms&quot;:-1,&quot;first_trial&quot;:-1,&quot;impl&quot;:&quot;racy&quot;,&quot;ms&quot;:9.614,&quot;oversold&quot;:0,&quot;trials&quot;:1000}
--- PASS: TestPlainStress (0.01s)
PASS
[exit 0 · 1.02 s]</code></pre></div>
<div class="compare-after"><pre><code>$ set -o pipefail; IMPL=racy ../bin/mutex.test -test.run &#x27;TestDetestMutex$&#x27; 2&gt;&amp;1 | grep -v &#x27;^RESULT&#x27;
--- FAIL: TestDetestMutex (0.00s)
    detest_test.go:20: detest: quiescence invariant violated: 2 reservations of 1 item
        run 2, schedule (3 choices): DETEST_REPLAY=0,1,0
            1  alice#1  lock stock   (stock.go:40)
            2  alice#1  unlock stock   (stock.go:42)
            3  bob#1    lock stock   (stock.go:40)
            4  bob#1    unlock stock   (stock.go:42)
            5  alice#1  lock stock   (stock.go:46)
            6  alice#1  unlock stock   (stock.go:48)
            7  alice#1  done
            8  bob#1    lock stock   (stock.go:46)
            9  bob#1    unlock stock   (stock.go:48)
           10  bob#1    done
FAIL
[exit 1 · 0.00 s]</code></pre></div>
<figcaption>同じバグ版を 1 回ずつ。Before は 1,000 回の試行で 0 回、After は 2 つ目の実行順で違反と再生用の値を印字</figcaption>
</figure>

印字された値をそのまま環境変数に入れて動かすと、探索をせずにその 1 つの実行順だけを再生します（`--- replay`、`run 1`）。SQL 版でも同じように、3 つ目の実行順で違反（`DETEST_REPLAY=0,0,0,1,1,0`）が出て、`FOR UPDATE` 版は 24 通りを探索し終えて（`complete=true`）違反なしでした。

```text
$ IMPL=racy DETEST_REPLAY=0,1,0 ../bin/mutex.test -test.run 'TestDetestMutex$' 2>&1 | grep -E 'replay|violated|run |FAIL'
--- replay
--- FAIL: TestDetestMutex (0.00s)
    detest_test.go:20: detest: quiescence invariant violated: 2 reservations of 1 item
        run 1, schedule (3 choices): DETEST_REPLAY=0,1,0
FAIL

$ IMPL=racy ../bin/sql.test ... ; IMPL=forupdate ../bin/sql.test ...
    detestsql_test.go:29: detest: quiescence invariant violated: 2 reservations of 1 item (stock now 0)
        run 3, schedule (6 choices): DETEST_REPLAY=0,0,0,1,1,0
    detestsql_test.go:29: detest: explored 24 runs (max depth 5, complete=true, EagerStart) in 645ms
--- PASS: TestDetestSQL (0.65s)
```

ずんだもんの解説付きで通して見る版です。同じ録画を手順ごとに区切って、1 人ずつの確認、`-race` が何も言わないこと、detest が印字した実行順の読み方、再生、SQL 版、最後の集計までを順に説明しています。

<video controls preload="metadata" src="../../media/detest-go-race-exploration-demo.mp4" poster="../../media/detest-go-race-exploration-demo.jpg" width="100%"></video>

## 結果の Before / After

### バグを見つけた割合と再現率

<!-- fig:detest-go-race-exploration-fig-result-detection.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-result-detection.svg" alt="見つけた割合と再現率"><figcaption>見つけた起動・再現・直した版での報告を並べた比較表</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 ../measure.py before
     racy-1000: 2 oversold in 10000 trials, 2/10 launches failed, median 6.6 ms
   racy-100000: 224 oversold in 1000000 trials, 10/10 launches failed, median 733.9 ms
   locked-1000: 0 oversold in 10000 trials, 0/10 launches failed, median 5.7 ms
 locked-100000: 0 oversold in 1000000 trials, 0/10 launches failed, median 671.2 ms
  rerun x100 (1 trial each, racy): 0 failed
wrote results/before/before.json
[exit 0 · 143.72 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../measure.py after
      mutex-racy: found in 20/20, median 0.2 ms, run 2, DETEST_REPLAY=[&#x27;0,1,0&#x27;]
    mutex-locked: found in 0/20, median 0.1 ms, 2 runs explored, complete=True
        sql-racy: found in 20/20, median 630.3 ms, run 3, DETEST_REPLAY=[&#x27;0,0,0,1,1,0&#x27;]
   sql-forupdate: found in 0/20, median 588.0 ms, 24 runs explored, complete=True
  replay mutex-racy DETEST_REPLAY=0,1,0 x100: reproduced 100
  replay sql-racy DETEST_REPLAY=0,0,0,1,1,0 x100: reproduced 100
wrote results/after/after.json
[exit 0 · 87.48 s]</code></pre></div>
<figcaption>どちらも 1 起動ごとに新しいプロセス。Before は 10 起動（再実行は 100 起動）、After は 20 起動と再生 100 起動</figcaption>
</figure>

<figure class="diagram"><img src="../../media/detest-go-race-exploration-chart-detect.svg" alt="二重予約を見つけた起動の割合。Before は 1,000 回の試行で 10 起動中 2、10 万回で 10 起動中 10、再実行 100 回で 0。After は探索 20 起動中 20、再生 100 回中 100。修正版はどれも 0"><figcaption>二重予約を見つけた（再現した）起動の割合。修正版（対照）はどれも 0%</figcaption></figure>

- **Before: 試行 1 回あたりの失敗率は約 0.02%。** 10 万回 × 10 起動の 100 万回の試行で、二重予約は 224 回（0.0224%）でした。1 起動あたりでは中央値 21 回（17〜36 回）です。1,000 回 × 10 起動では、1 万回の試行で 2 回、10 起動中 2 起動だけが失敗しました。同じテストの 1 回だけの試行を 100 回起動し直すと、失敗は 0 回でした。
- **`-race` は 1 度も報告しませんでした。** 全 40 起動の出力に `DATA RACE` はありません。どのアクセスもロックの中なので、これは検出器の設計どおりの動きです。`-race` が緑でも、このバグがないことは意味しません。
- **After: 20 起動中 20 起動で見つけました**（mutex 版も SQL 版も）。毎回同じ実行順（mutex 版は 2 つ目の `0,1,0`、SQL 版は 3 つ目の `0,0,0,1,1,0`）で見つかりました。探索の順番が決まっているので、何度起動しても同じ結果になります。
- **再現率: After は 100 回中 100 回、Before は再実行 100 回中 0 回。** detest は印字した `DETEST_REPLAY` で同じ違反を毎回出しました。Before で失敗した試行を同じ条件でもう一度起こす手段は、テストの側にはありません。
- **修正版（対照）では、どちらも何も報告しませんでした。** Before の修正版は 101 万回の試行で 0 回。detest は mutex 版で 2 通り、`FOR UPDATE` 版で 24 通りの実行順を探索し終え（20 起動とも `complete=true`、同じ数）、違反は 0 件でした。

### 最初の違反を見つけるまでの時間

<figure class="diagram"><img src="../../media/detest-go-race-exploration-chart-time.svg" alt="1 起動あたりの時間（対数目盛）。Before 10 万回の試行で最初の二重予約まで中央値 13.57 ミリ秒、detest の mutex 版は 0.16 ミリ秒、SQL 版は 630.29 ミリ秒"><figcaption>1 起動あたりの時間（中央値と最小〜最大、対数目盛）。SQL 版は SQL パーサーの準備を含む</figcaption></figure>

時間はどれもテストの中で計った実時間で、プロセスの起動は含みません。

- Before の 10 万回の試行で、最初の二重予約が出るまでは中央値 13.57 ミリ秒（4.72〜103.67 ミリ秒）、試行の回数では中央値 2,077.5 回目（740〜17,207 回目）でした。10 万回を回し終えるには 733.92 ミリ秒（694.16〜760.83）かかります。1,000 回の試行（6.59 ミリ秒）で見つかった 2 起動では、126 回目と 659 回目でした。
- detest の mutex 版は、最初の違反の報告まで中央値 0.16 ミリ秒（0.13〜0.51）、修正版を探索し終えるまで 0.09 ミリ秒（0.06〜0.20）でした。
- SQL 版は、違反の報告まで 630.29 ミリ秒（609.79〜696.21）、`FOR UPDATE` 版を探索し終えるまで 588.00 ミリ秒（567.31〜664.29）でした。この時間のほとんどは、`detest.Explore` が最初に行う SQL パーサー（WebAssembly）の準備です。開発中の試し打ちで、同じテストを SQL のシミュレーションをリンクしたバイナリで動かすと mutex 版も約 0.7 秒かかり、リンクしないバイナリでは 1 ミリ秒未満になったことから、そう判断しました（準備の時間だけを切り出しては計っていません）。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:detest-go-race-exploration-fig-what-numbers-mean.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-what-numbers-mean.svg" alt="数字が示さないこと"><figcaption>今回確かめた範囲と、まだ確かめていないこと</figcaption></figure>
<!-- /fig -->

- 方法: `measure.py` がテストのバイナリを 1 回ずつ新しいプロセスとして起動し、テストが出す `RESULT` 行と detest の要約行を読み取りました。Before はバグ版と修正版を 1,000 回 × 10 起動と 10 万回 × 10 起動、バグ版の 1 回だけの試行を 100 起動。After は 4 通り（mutex/SQL × バグ版/修正版）を 20 起動ずつと、バグ版の再生を 100 起動ずつ。読み取れない出力や、「成功 0 件」「在庫が 0 でない」などテストの誤りを示す結果が 1 つでも出たら、その場で止まるようにしました（どれも出ませんでした）。
- 実行ごとの揺れ: Before の 1,000 回の試行で失敗する起動の数は揺れます。記事の数字の実行では 10 起動中 2 起動でしたが、開発中に排他ロックなしで 1 度通しで動かしたとき（数字には使っていません）は 10 起動中 0 起動、10 万回では 100 万回中 247 回でした。試行あたり約 0.02% という大きさは 2 回とも同じです。detest の側は、2 回とも同じ実行順・同じ探索数でした。
- 示すこと: この小さな check-then-act のバグについて、普通の並行テストは 1,000 回程度の繰り返しでは見逃すことが多く、`-race` は役に立たず、見つけてもその失敗を再現できない。detest は同じコードに `s.Mutex` を差し込むだけで、毎回同じ実行順で見つけ、印字した値で 100% 再現し、直した版では探索し終えたうえで何も言わない。README の主張（実行順を順に試す、`DETEST_REPLAY` で再生できる、本番のコードを変えない）は、この例では成り立ちました。
- 示さないこと: Before の失敗率は、この機械（CPU 2 個）とこの極端に短いコードでの数字です。読むと書くの間に I/O や重い処理がある実際のコードなら、割り込める隙間が広く、普通のテストでももっと見つかるはずです。SQL 版は本物の PostgreSQL では動かしておらず、Before もありません。`FOR UPDATE` 版が正しいというのは detest のシミュレーションの上での結果です。登場人物 2 人・1 操作ずつという最小の例なので、人数や手順を増やしたときに探索する実行順がどれだけ増えるか（README も「探索の空間はすぐ大きくなる」と書いています）は測っていません。detest が見るのは自分の境界（データベース、HTTP、キュー、差し込んだロック）を通る操作だけで、ロックを通さずに共有するメモリの競合は探索しません（README もそれは `-race` の役割としています）。

## まとめ

<!-- fig:detest-go-race-exploration-fig-summary.svg -->
<figure class="diagram"><img src="../../media/detest-go-race-exploration-fig-summary.svg" alt="まとめ"><figcaption>たまに落ちるテストが、同じ順で落ち、直すと通るテストになる</figcaption></figure>
<!-- /fig -->

- 在庫 1 個を 2 人が同時に予約できてしまう、同じ Go のコードで比べた。普通の並行テスト（ゴルーチン 2 つ、`-race` 付き）は 100 万回の試行で 224 回（0.0224%）しか失敗せず、1,000 回の繰り返しでは 10 起動中 2 起動しか気づかず、`-race` は 1 度も報告しなかった。
- detest v0.14.0 は、`sync.Mutex` の代わりに `s.Mutex` を渡すだけで、20 起動中 20 起動で 2 つ目の実行順に違反を見つけ（中央値 0.16 ミリ秒）、印字した `DETEST_REPLAY` で 100 回中 100 回同じ失敗を再現した。README と同じ SQL 版でも 20 起動中 20 起動で見つけ、`FOR UPDATE` で直した版は 24 通りを探索し終えて違反 0 件だった。
- 「たまに落ちるテスト」を「毎回同じ順で落ちて、直したら探索し終えて通るテスト」に変えられる、という README の売りは、この小さな例でははっきり出た。どこまで大きな例に効くかと、本物のデータベースとの違いは、確かめていない。

## 再現方法

```sh
uv run digest term detest-go-race-exploration   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/detest-go-race-exploration/run.json                                  # 手順ごとの出力・終了コード・時間
cat sandbox/out/detest-go-race-exploration/shop/results/after/summary.json           # Before と After の集計
cat sandbox/out/detest-go-race-exploration/shop/results/before/before.json           # Before の起動ごとの数字
cat sandbox/out/detest-go-race-exploration/shop/results/after/after.json             # After の起動ごとの数字と再生
```

テストするコードとテストは `experiments/detest-go-race-exploration/shop/`（`go.mod` と `go.sum` で detest v0.14.0 を固定）、数える仕組みは `measure.py` と `compare.py` にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
