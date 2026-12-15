+++
title = "戻り値を箱に入れない unfold は本当に速いか: Node.js で 2 つの値の返し方を測った"
date = 2026-12-15
tags = ["typescript", "javascript", "nodejs", "gc", "performance", "hands-on"]
summary = "関数から 2 つの値を返すとき、毎回オブジェクトに詰めて返す代わりに「step と end の 2 つの関数を渡して呼んでもらう」と速くなる、という記事を Node.js 24 のサンドボックスで確かめた。記事と同じ入力で、同じ時間帯に交互に測ると箱ありは 1.47 倍遅く（記事は 1.29 倍）、1 要素あたりの割り当ては 68.9〜69.0 バイトと 29.6 バイトで、差はオブジェクト 1 個ぶん（約 40 バイト）だった。ただし箱なしでも GC は走っていて、GC の時間で説明できるのは差の 3 割ほどだった。"
video = "ts-unboxed-multi-return-explainer.mp4"
poster = "ts-unboxed-multi-return-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:ts-unboxed-multi-return-fig-ts-and-node.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-ts-and-node.svg" alt="TypeScriptが動くまで"><figcaption>TypeScript は型を取り除かれ、V8 の上で動く</figcaption></figure>
<!-- /fig -->

<!-- fig:ts-unboxed-multi-return-fig-heap-and-gc.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-heap-and-gc.svg" alt="メモリの掃除係、GC"><figcaption>若い世代がいっぱいになるとスカベンジが走る</figcaption></figure>
<!-- /fig -->

この記事は、TypeScript や JavaScript の速さの話を初めて読む人にも分かるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**TypeScript と Node.js。** TypeScript は JavaScript に「型」（この変数には数が入る、この関数は文字列を返す、という約束）を書き足した言語です。型は書いた人とエディタのためのもので、実行するときには消えます。Node.js はブラウザの外で JavaScript を動かす実行環境です。この実験で使った Node.js 24 は、`.mts` という TypeScript のファイルを渡されると、型の部分だけを取り除いて（type stripping）そのまま JavaScript として動かせます。型が正しいかどうかの検査は別の道具 `tsc`（TypeScript のコンパイラ）の仕事なので、録画では `tsc --noEmit`（検査だけしてファイルは出さない）も実行しています。

**インタプリタと JIT。** Node.js の中の JavaScript エンジン V8 は、最初はコードを 1 行ずつ解釈して動かし、何度も呼ばれる関数を見つけると、実行中に機械語へコンパイルし直します（JIT コンパイル）。そのため、同じ関数でも最初の数回は遅く、温まると速くなります。速さを測るときに「空回し（ウォームアップ）」をしてから測るのはこのためです。

**メモリ割り当てと GC。** JavaScript で `{ seed: 1, result: 2 }` のようなオブジェクトを作ると、そのたびにメモリ（ヒープ）の一部が割り当てられます。使い終わったオブジェクトは、ガベージコレクタ（GC）が後でまとめて回収します。V8 は新しく作られたオブジェクトを「若い世代」という小さな領域に置き、そこがいっぱいになるたびに、まだ使われているものだけを残して残りを捨てる「スカベンジ」という短い GC を走らせます。作っては捨てるオブジェクトが多いほど、スカベンジの回数が増えます。

**「箱に入れる（boxing）」。** 多くの言語では、関数は値を 1 つしか返せません。2 つ返したいときは、オブジェクトや配列にまとめて 1 つにして返すのが普通です。この記事では、このまとめるための入れ物を「箱」と呼びます。箱は返してすぐ中身を取り出して捨てるので、たくさん呼ぶと、捨てるためだけのメモリ割り当てが増えます。

**unfold。** 「種（seed）」から始めて、「次の種」と「結果」を 1 つずつ作り、終わりの合図が来るまで結果を配列にためていく関数です。たとえば種 0、上限 10、ステップ 3 なら `[0, 3, 6, 9]` を作ります。毎ステップ「次の種」と「結果」の 2 つの値を返す必要があるので、箱の話にちょうどよい例です。

## 何を試したか

<!-- fig:ts-unboxed-multi-return-fig-why-test.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-why-test.svg" alt="なぜ試したのか"><figcaption>元の記事の主張と、今回確かめた 3 つの問い</figcaption></figure>
<!-- /fig -->

2026-12-14 の Hacker News に載った [Multiple Return Values, Without Boxing](https://jnkr.tech/blog/unboxed-multiple-returns)（[HN のスレッド](https://news.ycombinator.com/item?id=50884634)）は、2 つの値を箱なしで返す書き方を紹介しています。中身はこうです。

- Before（箱あり）: コールバックが毎ステップ `{ seed, result }` を返し、unfold がそれを受け取って中身を取り出す。
- After（箱なし）: unfold が `step(seed, result)` と `end()` という 2 つの関数をコールバックに渡す。コールバックはどちらかを呼ぶだけで、何も返さない。`step` と `end` は unfold の中の変数を直接書き換える（継続渡しスタイルと呼ばれる書き方の一種）。
- 記事の計測（Node.js 26.15.0、ランダムな 1,000 件の入力）では、箱ありが中央値 144.8 ms、箱なしが 111.5 ms で「箱ありは 1.29 倍遅い」。著者は、箱なしのほうがばらつきが小さいのは GC が走らなかったからだろう、と書いていますが、これは測っていない推測だと断っています。

確かめたかったのは 3 つです。(1) 別の Node.js（24）と別のマシンでも、箱なしは速いのか。(2) 速さの理由は本当にメモリ割り当てと GC なのか。(3) 入力の大きさが変わると差はどうなるか。

## なぜ選んだか

<!-- fig:ts-unboxed-multi-return-fig-how-measured.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-how-measured.svg" alt="測り方"><figcaption>空回し 5 回と本番 10 回を、10 プロセス分集める</figcaption></figure>
<!-- /fig -->

この日の収集データで、この記事の fit スコアは **0.256** と高くありません（興味トピックに当たる語がなく、23 points）。それでも選んだのは、ハンズオン候補の振り分けで「手元で動かせる」と判定されたうえ、記事が自分で速さの数字（1.29 倍）と、測っていない推測（GC が理由）をはっきり書いていたからです。前者は再現でき、後者は GC の回数とメモリ割り当て量を数えれば確かめられます。コードは数十行で、記事の著者がベンチマークのコードと入力データを CC0（パブリックドメイン）で公開しています。

指標は、振り分けの段階で決めたもの（時間・GC・割り当て量・出力の一致）を土台に、次のように決めました。

- 時間: 1 回の計測（記事と同じく 1,000 件 × 10 周など）にかかったミリ秒。プロセスごとに 5 回空回しして 10 回測り、その中央値を 1 プロセスの値とします。これを 10 プロセス分集めて、中央値と最小〜最大を出します。
- GC の回数とメモリ割り当て量: 時間とは別のプロセスで測ります（GC を記録する道具そのものが時間を食うため）。
- 出力の一致: すべての実装・入力で、作った配列の中身のハッシュが同じか。
- 対照: 箱ありを After 側でもう一度測ります。同じコードなので、値が動けば、それは測り方の揺れです。

## 環境（サンドボックス）

すべて `uv run digest term ts-unboxed-multi-return` が起動する Docker コンテナの中で動かしました。

- イメージ: このブログのサンドボックス（Ubuntu 24.04 ベース）に入っている Node.js v24.24.0（V8 13.6）。TypeScript は Node.js の型の取り除き機能で直接実行し、型の検査だけに typescript 5.9.3 と @types/node 24.10.1 を使いました（`package-lock.json` で固定）。CPU は arm64（Apple Silicon の Mac 上の Linux）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: `npm ci --ignore-scripts`（インストール時のスクリプトを動かさない）で typescript と @types/node を取ってくる段階だけ開け、型検査・実行・計測の手順はすべて `--network none` で動かしました。
- 安全性の確認: 記事と著者の公開リポジトリ（ベンチマークのコードと入力データ）を読み、外部への通信・インストール時のスクリプト・他人のシステムへの操作がないことを確かめました。記事のコードをそのまま取ってくるのではなく、記事に載っている unfold の 2 つの実装と計測の部分を写して書き、入力データ（1,000 件の JSON）だけを実験フォルダにコピーしました。
- 計測中は、ほかの実験とマシン全体のロックを取り合うので、ほかの計測とは同時に動いていません。

## コードの Before / After

<!-- fig:ts-unboxed-multi-return-fig-code-change.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-code-change.svg" alt="変えたのは渡し方"><figcaption>Before は箱を返し、After は step か end を呼ぶ</figcaption></figure>
<!-- /fig -->

unfold の本体です。Before はコールバックの戻り値（`{ seed, result }` か `undefined`）を見て、自分で結果を配列に足し、種を進めます。After は `step` と `end` という 2 つの小さな関数を作ってコールバックに渡し、ループの中ではコールバックを呼ぶだけです。結果を配列に足す仕事は `step` の中に移っています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-typescript">// Before: the callback boxes its two return values into one object
// (from the article "Multiple Return Values, Without Boxing", CC0).
export type UnfoldResult&lt;Seed, Result&gt; = { seed: Seed; result: Result };

export function unfoldBoxed&lt;Seed, Result&gt;(
  seed: Seed,
  fn: (seed: Seed) =&gt; UnfoldResult&lt;Seed, Result&gt; | undefined,
): Array&lt;Result&gt; {
  const results: Array&lt;Result&gt; = [];
  let currentSeed = seed;
  let isDone = false;
  while (!isDone) {
    const stepResult = fn(currentSeed); // a new { seed, result } every step
    if (stepResult) {
      results.push(stepResult.result);
      currentSeed = stepResult.seed;
    } else {
      isDone = true;
    }
  }
  return results;
}</code></pre></div>
<div class="compare-after"><pre><code class="language-typescript">// After: no box. The callback gets two continuations, step and end, and
// calls one of them; they write straight into unfold's local state
// (from the article "Multiple Return Values, Without Boxing", CC0).
export function unfoldUnboxed&lt;Seed, Result&gt;(
  seed: Seed,
  fn: &lt;T&gt;(
    seed: Seed,
    step: (seed: Seed, result: Result) =&gt; T,
    end: () =&gt; T,
  ) =&gt; T,
): Array&lt;Result&gt; {
  const results: Array&lt;Result&gt; = [];
  let currentSeed = seed;
  let isDone = false;
  function step(seed: Seed, result: Result) {
    results.push(result);
    currentSeed = seed;
  }
  function end() {
    isDone = true;
  }
  while (!isDone) {
    fn(currentSeed, step, end); // nothing is returned, nothing is boxed
  }
  return results;
}</code></pre></div>
<figcaption>unfold の本体。Before は毎ステップ箱を受け取り、After は step と end を渡す（before/unfold.mts 1〜22 行 / after/unfold.mts 1〜26 行）</figcaption>
</figure>

After の型 `fn: <T>(seed, step, end) => T` には、記事が後半で説明している工夫があります。コールバックの戻り値の型 `T` を、コールバックを書く側ではなく **呼ぶたびに** 決める（高ランク多相と呼ばれる型）ことで、「コールバックが返せるのは `step(...)` か `end()` の戻り値だけ」になり、どちらも呼ばずに抜けるコードは型エラーになります。録画の 2 番目の手順で `tsc --noEmit` が両方とも型エラーなしで通ることを確かめています。

使う側（記事の `runBoxed` / `runUnboxed` を写したもの）です。同じ入力 `{ start, stop, step }` から、`start` から `step` ずつ進めて `stop` の手前までの数を並べます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-typescript">function runBoxed(out: number[][]) {
  for (let i = 0; i &lt; inputs.length; i++) {
    const input = inputs[i]!;
    out.push(unfoldBoxed(input.start, (seed: number) =&gt;
      seed &lt; input.stop ? { seed: seed + input.step, result: seed } : undefined));
  }
}</code></pre></div>
<div class="compare-after"><pre><code class="language-typescript">function runUnboxed(out: number[][]) {
  for (let i = 0; i &lt; inputs.length; i++) {
    const input = inputs[i]!;
    out.push(unfoldUnboxed&lt;number, number&gt;(input.start, (seed, step, end) =&gt;
      seed &lt; input.stop ? step(seed + input.step, seed) : end()));
  }
}</code></pre></div>
<figcaption>使う側。Before は箱を返し、After は step か end を呼ぶ（shared/bench.mts 36〜42 行 / 50〜56 行）</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、長い待ちは早送りして画面下に実時間を出しています）。手順は、バージョン確認 → 型検査 → 小さな入力で動かす → （Before だけ）記事の入力を数える → 10 プロセスずつ計測 → （After だけ）Before と比べる、です。計測の手順は 1 回に約 2 分 45 秒かかっています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/ts-unboxed-multi-return-term-before.mp4" poster="../../media/ts-unboxed-multi-return-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/ts-unboxed-multi-return-term-after.mp4" poster="../../media/ts-unboxed-multi-return-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before、右が After。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/ts-unboxed-multi-return-demo.mp4" poster="../../media/ts-unboxed-multi-return-demo.jpg" width="100%"></video>

小さな入力では、どちらも同じ `[0,3,6,9]` を返します。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node shared/demo.mts
boxed  : [0,3,6,9]
unboxed: [0,3,6,9]
[exit 0 · 0.04 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node shared/demo.mts
boxed  : [0,3,6,9]
unboxed: [0,3,6,9]
[exit 0 · 0.05 s]</code></pre></div>
<figcaption>種 0、上限 10、ステップ 3 で unfold を動かした出力</figcaption>
</figure>

### 記事の入力について気づいたこと

記事の入力 1,000 件を数えると、514 件は「`start` が `stop` より大きく、`step` が負」の組でした。使う側の条件は `seed < input.stop` なので、これらは 1 歩目で終わり、要素を 1 つも作りません。記事の集計スクリプトが出す「平均 2,428.8 ステップ」は `(stop - start) / step` の平均で、実際に作られる要素は 1 周あたり 1,127,543 個（1 件あたり平均 1,127.5 個）でした。箱ありと箱なしは同じ入力を同じ条件で処理するので比較の公平さは変わりませんが、「1 回の unfold の長さ」は記事の数字の半分ほどです。

<pre><code>$ node shared/inputs.mts
inputs: 1000
mean of (stop-start)/step: 2428.8
inputs that end at once (start &gt; stop, step &lt; 0): 514
elements actually produced per pass: 1127543 (mean 1127.5)
[exit 0 · 0.04 s]</code></pre>

## 結果の Before / After

<!-- fig:ts-unboxed-multi-return-fig-speed-result.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-speed-result.svg" alt="どの入力でも箱なしが速い"><figcaption>同じ時間帯に測った箱あり ÷ 箱なしの時間の比</figcaption></figure>
<!-- /fig -->

<!-- fig:ts-unboxed-multi-return-fig-allocation.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-allocation.svg" alt="差は箱1個ぶん"><figcaption>1 要素あたりの割り当てと、1 回の計測中の GC 回数</figcaption></figure>
<!-- /fig -->

10 プロセスずつ計測した集計です（`round 1/10` 〜 `round 9/10` の進み具合の行は省略）。左が Before の側（箱ありのオブジェクト版とタプル版）、右が After の側（箱なしと、対照として箱ありをもう一度）です。`ms/timing` は 1 回の計測のミリ秒、`GCs` は 1 回の計測中の GC の回数、`B/element` は 1 要素あたりの割り当てバイト数の見積もり、`hash` は作った配列の中身のハッシュです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node shared/driver.mts before/results 10 boxed tuple
round 10/10 done (166 s)

workload   impl            ms/timing median (min-max over processes)  GCs  B/element  hash
article    boxed              74.70 (71.53-83.28)                       26      68.9  d64c2319
article    tuple              95.92 (89.64-123.87)                      36      93.0  d64c2319
1000       boxed              12.85 (12.26-15.92)                        4      69.0  2e94c245
1000       tuple              15.33 (13.54-19.79)                        6      92.8  2e94c245
100000     boxed              15.14 (14.57-20.75)                        2      67.6  7d622c55
100000     tuple              18.06 (16.87-21.16)                        4      91.5  7d622c55
10000000   boxed              89.24 (84.61-105.99)                      15      75.7  4ca8279f
10000000   tuple             100.82 (92.31-117.54)                      22      99.7  4ca8279f
[exit 0 · 166.17 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node shared/driver.mts after/results 10 unboxed boxed-control
round 10/10 done (164 s)

workload   impl            ms/timing median (min-max over processes)  GCs  B/element  hash
article    unboxed            60.35 (48.89-73.43)                       13      29.6  d64c2319
article    boxed-control      88.45 (73.76-112.72)                      26      69.0  d64c2319
1000       unboxed            11.14 (8.26-12.69)                         2      29.2  2e94c245
1000       boxed-control      15.58 (12.81-18.91)                        4      69.0  2e94c245
100000     unboxed            13.04 (9.75-18.57)                         1      27.8  7d622c55
100000     boxed-control      16.90 (13.19-24.33)                        2      67.6  7d622c55
10000000   unboxed            77.28 (61.36-90.09)                        4      35.7  4ca8279f
10000000   boxed-control      99.83 (88.35-121.97)                      15      75.7  4ca8279f
[exit 0 · 163.79 s]</code></pre></div>
<figcaption>10 プロセスずつの集計。ハッシュは入力ごとに全実装で同じ</figcaption>
</figure>

After の最後の手順で、2 つの側の結果を比べました。

<pre><code>$ node shared/compare.mts /work/out/before/results/bench.json after/results/bench.json
ratios of median ms (higher = slower than unboxed)
workload   same run: boxed/unboxed | Before run: boxed/unboxed  tuple/unboxed | control/boxed
article                     1.47x |                     1.24x          1.59x |         1.18x
1000                        1.40x |                     1.15x          1.38x |         1.21x
100000                      1.30x |                     1.16x          1.39x |         1.12x
10000000                    1.29x |                     1.15x          1.30x |         1.12x
output mismatches across all implementations and workloads: 0
[exit 0 · 0.05 s]</code></pre>

ここで対照が効きました。一番右の `control/boxed` は、まったく同じ箱ありのコードを Before の側と After の側で測った比で、本来 1.00 倍になるはずです。録画したこの回は 1.12〜1.21 倍で、After の側を測っている間のほうがマシン全体が遅かったことが分かります（同じマシンでは、ほかの記事の動画づくりやビルドが並行して動いていました）。そのため、側をまたいだ比（`Before run`）は差を小さく見せます。この記事では、**同じ時間帯に交互に測った箱あり（対照）と箱なしの比**（`same run`）を主な数字にしています。

<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-chart-time.svg" alt="入力ごとの 1 回の計測時間。点が 1 プロセスの中央値、縦棒がその中央値。どの入力でも箱なしが最も短い"><figcaption>入力ごとの 1 回の計測時間（録画した回）。点が 1 プロセス、縦棒が 10 プロセスの中央値。白抜きが対照</figcaption></figure>

<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-chart-alloc.svg" alt="1 要素あたりの割り当てバイト数と GC の回数。箱ありは約 69 バイト、タプルは約 93 バイト、箱なしは約 30 バイト"><figcaption>1 要素あたりの割り当てと、1 回の計測中の GC の回数（10 プロセスの中央値）</figcaption></figure>

実験全体（取得 → 両側の計測 → 録画）を 3 回通しました。同じ時間帯の比はほとんど動かず、側をまたいだ比と対照は回ごとに動きました。

| 入力 | 同じ時間帯の 箱あり ÷ 箱なし（1 / 2 / 3 回目） | 側をまたいだ比（1 / 2 / 3 回目） | 対照 ÷ Before の箱あり（1 / 2 / 3 回目） |
|---|---|---|---|
| 記事の入力 1,000 件 × 10 周 | 1.46 / 1.47 / 1.47 | 1.62 / 1.47 / 1.24 | 0.90 / 1.00 / 1.18 |
| 1,000 要素 × 2,000 回 | 1.41 / 1.41 / 1.40 | 1.64 / 1.40 / 1.15 | 0.86 / 1.01 / 1.21 |
| 10 万要素 × 20 回 | 1.43 / 1.34 / 1.30 | 1.53 / 1.35 / 1.16 | 0.94 / 0.99 / 1.12 |
| 1,000 万要素 × 1 回 | 1.40 / 1.42 / 1.29 | 1.52 / 1.43 / 1.15 | 0.92 / 0.99 / 1.12 |

割り当て量と GC の回数は、3 回とも同じでした（記事の入力で、箱あり 68.9〜69.0 バイト・26 回、タプル 93.0 バイト・36 回、箱なし 29.6 バイト・13 回。1,000 万要素では 75.7 / 99.7 / 35.7 バイト、15 / 22〜23 / 4 回）。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:ts-unboxed-multi-return-fig-control.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-control.svg" alt="対照が見つけた揺れ"><figcaption>同じ箱ありのコードでも、測る時間帯で値が動く</figcaption></figure>
<!-- /fig -->

<!-- fig:ts-unboxed-multi-return-fig-gc-share.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-gc-share.svg" alt="GCだけが理由ではない"><figcaption>時間の差のうち、GC の時間の差は 3 割ほど</figcaption></figure>
<!-- /fig -->

- 方法: 1 つの条件（実装 × 入力 × 測るもの）ごとに新しい Node.js のプロセスを起動し、`gc()` で掃除してから 1 回の計測をする、を 5 回（空回し）＋ 10 回（本番）繰り返します。10 回の中央値をそのプロセスの値とし、10 プロセスの中央値と最小〜最大を出しました。プロセスを起動する順番は、毎周、実装の順を入れ替えています。時間を測るプロセスでは時間以外は何も記録せず、GC と割り当ては別のプロセスで、Node.js の `v8.GCProfiler` を使って記録しました。割り当て量は「計測の間のヒープの増加分 ＋ その間の GC が回収した量」を要素数で割った見積もりです。
- 示すこと（1）: 記事の入力で、同じ時間帯に測った箱ありは箱なしの 1.46〜1.47 倍の時間がかかりました（3 回とも）。記事の 1.29 倍より大きい差ですが、Node.js の版（記事は 26.15.0、こちらは 24.24.0）・CPU・計測のしかた（記事は 1 つのプロセスの中で 30 回）が違うので、どちらが正しいという話ではありません。「箱なしのほうが速い」という向きは、4 種類の入力すべてで同じでした（1.29〜1.47 倍）。
- 示すこと（2）: 差の量は割り当てで説明がつきます。箱ありは 1 要素あたり 68.9〜69.0 バイト、箱なしは 29.6 バイトで、差の約 39 バイトは `{ seed, result }` のオブジェクト 1 個とほぼ同じです（64 ビットでポインタ圧縮なしなら、オブジェクトの見出し 3 語＋値 2 語 = 8 バイト × 5 = 40 バイトと計算できます。今回のビルドの内部の配置そのものは確かめていません）。タプル版は 93.0 バイトで、配列そのものとその中身の 2 つの領域を作るぶん、箱なしより約 63 バイト多く、オブジェクトの箱より遅くなりました（同じ時間帯ではないので倍率は参考ですが、3 回とも箱ありより遅い）。
- 示すこと（3）: GC の回数は箱ありが箱なしの約 2 倍（記事の入力で 26 回と 13 回）です。ただし、**箱なしでも GC は走っています**。結果をためる配列そのものが 1 要素あたり約 30 バイトを割り当てるからです。記事の「箱なしでは GC が走らなかったのだろう」という推測は、少なくともこの環境とこの入力では当たりませんでした。
- 示さないこと: GC の時間だけで差が説明できるわけではありません。GC を記録したプロセスで、GCProfiler が報告した GC の時間の合計は、記事の入力で箱ありが箱なしより 1 回の計測あたり 6.5〜7.5 ms 長く（3 回の値）、時間の差（22.8〜28.1 ms）の 3 割ほどです。残りは、オブジェクトを作ってメモリに書く手間そのものなどが考えられますが、測っていません。また、GC の時間は時間を測ったのとは別のプロセスの値なので、単純に引き算できる数字ではありません。
- 示さないこと: 録画した回の絶対値（たとえば箱なし 60.35 ms）は、マシンの混み具合で大きく動きました（3 回の中央値は 49.02 / 52.45 / 60.35 ms）。絶対値ではなく比を見てください。
- 確かめていないこと: Node.js 26 や Bun など別の実行環境、x86 の CPU、JIT がコールバックを関数の中に取り込む（インライン化）かどうかとその影響、箱のオブジェクトを使い回す書き方（毎回作らない箱）、記事が触れている「`step` を 2 回呼んでしまう」誤用。

## まとめ

<!-- fig:ts-unboxed-multi-return-fig-summary.svg -->
<figure class="diagram"><img src="../../media/ts-unboxed-multi-return-fig-summary.svg" alt="まとめ"><figcaption>分かったことと、確かめていないこと</figcaption></figure>
<!-- /fig -->

- 記事の言う「箱に入れないほうが速い」は、Node.js 24 でも再現しました。記事と同じ入力で 1.46〜1.47 倍、ほかの大きさの入力でも 1.29〜1.43 倍、箱なしのほうが速く、出力はすべて一致しました。
- 理由は割り当ての量で、箱ありは 1 要素あたりオブジェクト 1 個ぶん（約 40 バイト）多く割り当て、GC の回数も約 2 倍でした。ただし箱なしでも GC は走り、GC の時間で説明できるのは差の 3 割ほどでした。
- 同じコードを 2 回測る対照を入れたことで、測る時間帯がずれると 10〜20% 程度の見かけの差が生まれることが分かりました。速さ比べは、比べたいもの同士を同じ時間帯に交互に測るのが安全です。

## 再現方法

```sh
uv run digest term ts-unboxed-multi-return   # 取得（npm ci --ignore-scripts）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/ts-unboxed-multi-return/run.json                        # 手順ごとの出力・終了コード・時間
cat sandbox/out/ts-unboxed-multi-return/after/results/compare.json      # 比と出力の一致
cat sandbox/out/ts-unboxed-multi-return/before/results/bench.json       # 全プロセス・全計測の生の値
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
