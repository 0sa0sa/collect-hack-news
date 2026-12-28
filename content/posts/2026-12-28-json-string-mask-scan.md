+++
title = "JSON の「文字列の中か外か」を並列に求める: 遷移表の Brent–Kung スキャンを GPU なしで確かめた"
date = 2026-12-28
tags = ["rust", "json", "parallel", "algorithm", "hands-on"]
summary = "GPU で JSON を読む記事が使う「1 バイトごとの遷移表を合成して、Brent–Kung のスキャンで並列に求める」方法を、Rust と rayon で CPU 向けに書いて確かめた。合成した JSON 10 種類（計 1 億バイト）で、スキャンは 1 バイトずつ進める状態機械と全バイト一致した。引用符を数えるだけの方法は、エスケープした引用符が 3 個あるだけで 65.66% のバイトを間違えた。合成の回数は 2.000n、段数は 1 億要素で 51 段と、記事の O(n)・O(log n) どおりだった。速さは 100 MB・2 スレッドで状態機械の 1.30 倍（0.855 対 0.659 GB/s）。1 スレッドでは 0.71 倍で、使えるコアが 2 個分だと差は小さかった。"
video = "json-string-mask-scan-explainer.mp4"
poster = "json-string-mask-scan-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:json-string-mask-scan-fig-what-is-json-string.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-what-is-json-string.svg" alt="JSONと文字列"><figcaption>文字列の中のカンマはただの文字。エスケープした引用符は閉じない</figcaption></figure>
<!-- /fig -->

<!-- fig:json-string-mask-scan-fig-state-machine.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-state-machine.svg" alt="状態機械"><figcaption>OUT・IN・ESC の 3 状態。1 バイトずつしか進めない</figcaption></figure>
<!-- /fig -->

この記事は、JSON の読み取り（パース）や並列計算に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**JSON と文字列。** JSON は `{"name": "Alice", "tags": ["a", "b"]}` のように、データを文字で書き表す形式です。`"` で囲んだ部分が文字列で、文字列の外にある `{` `}` `[` `]` `,` `:` が構造（どこからどこまでが 1 つの値か）を表します。文字列の中にも `,` や `{` は書けますが、それは「ただの文字」で、区切りではありません。JSON を読むプログラムが最初に知りたいのは、**各バイトが文字列の中にあるか外にあるか** です。これが分かれば、外にある `,` だけを区切りとして扱えます。

**エスケープ。** 文字列の中に `"` そのものを入れたいときは、`\"` のようにバックスラッシュを前に付けます（エスケープ）。`\\`（バックスラッシュ 1 文字）、`\n`（改行）、`é`（é）などもあります。`\"` の `"` は文字列を閉じません。このため「`"` が何個目か」だけでは中か外かが決まりません。

**状態機械。** 「今どういう状況か（状態）」を持って、1 バイト読むごとに次の状態へ進むしくみです。ここでは状態は 3 つだけです。OUT（文字列の外）、IN（文字列の中）、ESC（文字列の中で、直前がバックスラッシュ）。OUT で `"` を読むと IN、IN で `"` を読むと OUT、IN で `\` を読むと ESC、ESC では何を読んでも IN に戻ります。先頭から 1 バイトずつ進めれば正しく決まりますが、**前のバイトの結果がないと次に進めない** ので、そのままでは並列にできません。

**プレフィックススキャン（累積の計算）。** 「先頭から i 番目までをまとめた結果」を、すべての i について求める計算です。足し算なら 1, 2, 3, 4 から 1, 3, 6, 10 を作る「累積和」です。足し算のように **結合法則**（(a+b)+c = a+(b+c)、どこから組んでも同じ）を満たす計算なら、順番に足さなくても、離れた場所を別々のスレッドでまとめてから組み合わせられます。結合法則を満たし「何もしない値」（足し算の 0）を持つ計算の組を **モノイド** と呼びます。

**Brent–Kung。** スキャンを並列に行う手順の 1 つです。前半（上り）で隣どうし、2 つ飛ばし、4 つ飛ばし……と組み合わせて木を作り、後半（下り）で途中の位置に結果を配ります。要素数を n とすると、組み合わせる回数（仕事量）は約 2n、全部が並列に動けたときの段数は約 2·log₂n です。1 億要素でも 50 段ほどで済む、というのが GPU で使う理由です。

**GPU と CPU。** GPU は数千の小さな計算単位を同時に動かす装置で、Brent–Kung の各段のような「同じ計算を大量のデータに一斉に」が得意です。CPU のコアは数個〜十数個しかありませんが、1 つ 1 つが速く、順番に進める処理も得意です。今回は GPU を使わず、CPU で同じアルゴリズムを動かしました。

**Rust と rayon。** Rust は、実行前に `cargo build` でソースコードを機械語のプログラムに変換（コンパイル）する言語です。`--release` は最適化を有効にする指定です。rayon は Rust で処理を複数のスレッドに分ける定番のライブラリ（クレート）で、`par_chunks_mut` のように書くと配列を区切って並列に処理します。

**GB/s とメモリ帯域。** 速さは「1 秒に何 GB（10 億バイト）処理できたか」で表します。メモリ帯域は、メモリとの間で 1 秒に運べるデータ量の上限です。計算が軽ければ帯域が上限になり、重ければ計算そのものが上限になります。今回はそれを見分けるために、ただコピーするだけの速さも測りました。

**CPU の割り当て（クォータ）。** 実験用のコンテナ（Docker）は「CPU 2 個分」に制限しています。これは「100 ミリ秒ごとに CPU 時間を 200 ミリ秒まで使ってよい」という時間の上限で、コアが 2 個に固定されるわけではありません。短い処理なら 4 本のスレッドが本当に 4 コアで同時に動き、長い処理だと上限に当たって止められます（スロットリング）。

## 何を試したか

<!-- fig:json-string-mask-scan-fig-naive-breaks.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-naive-breaks.svg" alt="数えるだけでは壊れる"><figcaption>記事の例で、引用符を数える方法はカンマ以降を逆に判定する</figcaption></figure>
<!-- /fig -->

[JSON Huang: an algorithm for parsing JSON on GPUs](http://chunkofcoal.com/posts/gpu-json/)（[Hacker News の議論](https://news.ycombinator.com/item?id=51075712)）は、JSON を GPU で読むパーサの最初の一歩、「各バイトが文字列の中か外か」を並列に求める方法を説明した記事です。要点は次のとおりです。

- 引用符を 1、ほかを 0 にして累積和を取り、奇数なら「中」とする素朴な方法は、`["6\"", 28]` のような `\"` で壊れる
- 各バイトを「OUT・IN・ESC のそれぞれから、どの状態に移るか」という 3 つ組の **遷移表** に置き換える。表どうしの合成は結合法則を満たし、何もしない表（恒等）もあるのでモノイドになる
- だから合成を Brent–Kung でスキャンでき、仕事量 O(n)、段数 O(log n) で全バイトの状態が分かる。1〜8 の累積和なら 11 回の足し算と 5 段
- 例 `["6\"", 28]` の結果は `0 0 1 1 2 1 0 0 0 0 0`（0=OUT、1=IN、2=ESC。各バイトを読む前の状態）
- 実装は Rust の `pleasant` というライブラリで、GPU のシェーダに変換して動かす。速度の数字は記事にはない

GPU は使えないので、記事の方法を **CPU で** 書いて、次の 3 つ（＋変形 1 つ）を比べました。どれも自分で書いたコードです（`experiments/json-string-mask-scan/crate/src/lib.rs`）。

| 名前 | 中身 |
|---|---|
| **Before** 状態機械（`fsm`） | 先頭から 1 バイトずつ状態を進める。正しいが並列にできない。**正解として使う** |
| **Before** 引用符を数える（`naive`） | 引用符の個数の偶奇。256 KiB ずつ区切って rayon で並列 |
| **After** Brent–Kung（`bk`） | 全バイトを遷移表にして、全 n 個に Brent–Kung をそのままかける。1 段 = rayon の 1 回の並列処理 |
| **After** ブロック分けスキャン（`blocked`） | 256 KiB ごとに表を 1 つにまとめ、ブロックの表だけ Brent–Kung、各ブロックを開始状態から 1 バイトずつ進め直す（CPU 向けの変形） |
| **対照** コピー（`copy`） | 入力をそのまま別の場所に写すだけ。メモリ帯域の目安 |

測ったのは 4 つです。(1) 記事の例 `["6\"", 28]` の結果、(2) 各 10 MB の合成 JSON 10 種類で、状態機械と食い違ったバイトの数、(3) Brent–Kung が実際に行った合成の回数と段数（O(n)・O(log n) か）、(4) 1・10・100 MB の入力を 1・2・4 スレッドで処理したときの速さ（各 11 回の中央値）。

## なぜ選んだか

記事の主張は「並列にしても正しく、仕事量は増えすぎない」という、手元で確かめられる形をしています。GPU がなくても、正しさ（全バイト一致するか）と、仕事量・段数の数え上げは CPU でそのまま確かめられます。引用符を数える方法がどれくらい間違えるかも、記事は例 1 つで示しているだけなので、いろいろなエスケープの割合で数えてみる価値がありました。

評価指標は、手順書（triage）の案に 3 つ足しました。(a) Python の `json` で読めることと文字列の個数の照合（入力そのものが正しい JSON かの確認）、(b) メモリ帯域の対照としてのコピー、(c) CPU 割り当てに止められた回数（スロットリング）の記録です。4 スレッドの数字が「CPU 2 個分」の制限とどう関係するかを説明するのに、(c) が必要でした。記事の `pleasant` は GPU 用なので取ってきていません。

## 環境（サンドボックス）

すべて `uv run digest term json-string-mask-scan` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）。rustc 1.100.1 (20ddd0171 2026-11-25)、cargo 1.100.1 (3acc79c0c 2026-11-05)、Python 3.12.3。CPU は `aarch64`（arm64）で、Apple Silicon の Mac 上の Docker Desktop の仮想マシンの中です。CPU の型番と周波数はコンテナからは見えません。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分（`cpu.max` は `200000 100000`）、プロセス数 512。ホームディレクトリや認証情報はマウントしません。`nproc` は 15 と出ますが、rayon が見る `available_parallelism` は 2 でした。
- ネットワーク: 開けたのは `[fetch]` の段階だけで、crates.io から rayon 1.12.0 と、それが使う 5 つのクレート（rayon-core 1.13.0、crossbeam-deque 0.8.8、crossbeam-epoch 0.9.21、crossbeam-utils 0.8.23、either 1.19.0）を `cargo fetch --locked` で取りました。版とチェックサムは `Cargo.lock` で固定しています。ビルドと計測の手順はすべて `--network none` と `--offline --locked` です。
- 安全性の確認: 実行前に記事を読み、自分で作った合成 JSON に自分で書いた関数を当てるだけで、他人のシステムに触れず、アカウントや GPU、大きなダウンロードも要らないことを確かめました。入力は固定の乱数の種から作るので、何度でも同じものができます。

## コードの Before / After

<!-- fig:json-string-mask-scan-fig-transition-table.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-transition-table.svg" alt="1バイトを遷移表に"><figcaption>引用符・バックスラッシュ・それ以外の 3 種類の遷移表</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-variants="状態と遷移表,数えるとスキャン" data-labels="Before,After">
<div class="compare-before" data-variant="状態と遷移表"><pre><code class="language-rust">
/// Runs the state machine from `start`, writes the state before each byte, returns the end state.
#[inline]
pub fn fsm_run(bytes: &amp;[u8], start: u8, mask: &amp;mut [u8]) -&gt; u8 {
    let mut s = start;
    for (m, &amp;b) in mask.iter_mut().zip(bytes) {
        *m = s;
        s = NEXT[s as usize * 256 + b as usize];
    }
    s
}

pub fn fsm_mask(bytes: &amp;[u8], mask: &amp;mut [u8]) {
    fsm_run(bytes, OUT, mask);
}</code></pre></div>
<div class="compare-after" data-variant="状態と遷移表"><pre><code class="language-rust">/// A transition table f: {OUT, IN, ESC} -&gt; state, packed as f(OUT) + 3 f(IN) + 9 f(ESC).
pub type T = u8;

pub const fn enc(from_out: u8, from_in: u8, from_esc: u8) -&gt; T {
    from_out + 3 * from_in + 9 * from_esc
}
pub const ID: T = enc(OUT, IN, ESC);
pub const QUOTE: T = enc(IN, OUT, IN);
pub const BSLASH: T = enc(OUT, ESC, IN);
pub const OTHER: T = enc(OUT, IN, IN);

// …（中略）…

/// Literal GPU-style pipeline: map bytes to tables, Brent–Kung over all n tables, read from OUT.
/// `tables` is scratch of length n.
pub fn bk_mask(bytes: &amp;[u8], tables: &amp;mut [T], mask: &amp;mut [u8]) -&gt; Work {
    tables.par_iter_mut().zip(bytes.par_iter()).with_min_len(64 * 1024).for_each(|(t, &amp;b)| *t = CLASS[b as usize]);
    let w = brent_kung(tables, compose);
    // exclusive result: the state before byte i is (t[0] ∘ … ∘ t[i-1])(OUT)
    mask[0] = OUT;
    mask[1..].par_iter_mut().zip(tables[..tables.len() - 1].par_iter()).with_min_len(64 * 1024)
        .for_each(|(m, &amp;t)| *m = apply(t, OUT));
    w
}</code></pre></div>
<div class="compare-before" data-variant="数えるとスキャン"><pre><code class="language-rust">// ---- 2. naive quote counting (prefix sum of quotes, parallel by blocks) ----

pub const BLOCK: usize = 256 * 1024;

/// mask[i] = 1 if an odd number of &#x27;&quot;&#x27; precede byte i, else 0.
pub fn naive_mask(bytes: &amp;[u8], mask: &amp;mut [u8]) {
    let parity: Vec&lt;u8&gt; = bytes.par_chunks(BLOCK).map(|c| (c.iter().filter(|&amp;&amp;b| b == b&#x27;&quot;&#x27;).count() &amp; 1) as u8).collect();
    let mut start = Vec::with_capacity(parity.len());
    let mut acc = 0u8;
    for p in &amp;parity {
        start.push(acc);
        acc ^= p;
    }
    mask.par_chunks_mut(BLOCK).zip(bytes.par_chunks(BLOCK)).zip(start).for_each(|((m, c), mut p)| {
        for (m, &amp;b) in m.iter_mut().zip(c) {
            *m = p;
            p ^= (b == b&#x27;&quot;&#x27;) as u8;
        }
    });
}</code></pre></div>
<div class="compare-after" data-variant="数えるとスキャン"><pre><code class="language-rust">/// In-place inclusive Brent–Kung scan: a[i] = a[0] ∘ a[1] ∘ … ∘ a[i] for an associative `op`.
/// Up-sweep: for s = 1, 2, 4, …: a[i] = op(a[i-s], a[i]) for i = 2s-1, 4s-1, …
/// Down-sweep: for s = …, 2, 1: a[i] = op(a[i-s], a[i]) for i = 3s-1, 5s-1, …
/// Each level is one parallel round (rayon over chunks of 2s); every full chunk does
/// exactly one `op`, so `ops` counts the combines that actually run.
pub fn brent_kung&lt;X: Copy + Send + Sync, F: Fn(X, X) -&gt; X + Sync&gt;(a: &amp;mut [X], op: F) -&gt; Work {
    let n = a.len();
    let mut w = Work::default();
    let mut s = 1usize;
    let mut top = 0usize;
    while 2 * s &lt;= n {
        let full = n / (2 * s);
        a.par_chunks_mut(2 * s).with_min_len(chunk_min(s)).for_each(|c| {
            if c.len() == 2 * s {
                c[2 * s - 1] = op(c[s - 1], c[2 * s - 1]);
            }
        });
        w.ops += full as u64;
        w.rounds += 1;
        top = s;
        s *= 2;
    }
    let mut s = top;
    while s &gt;= 1 {
        if 3 * s &lt;= n {
            let full = (n - s) / (2 * s);
            a[s..].par_chunks_mut(2 * s).with_min_len(chunk_min(s)).for_each(|c| {
                if c.len() == 2 * s {
                    c[2 * s - 1] = op(c[s - 1], c[2 * s - 1]);
                }
            });
            w.ops += full as u64;
            w.rounds += 1;
        }
        s /= 2;
    }
    w
}</code></pre></div>
<figcaption>左が Before、右が After（<code>crate/src/lib.rs</code> から抜粋）。1 つ目の組は、状態を 1 つずつ進めるループと、各バイトを遷移表（OUT・IN・ESC からの移り先を 0〜26 の 1 バイトに詰めたもの）に置き換えて合成する版。2 つ目の組は、引用符の偶奇を数える版と、Brent–Kung の本体。</figcaption>
</figure>

Before の状態機械は、`NEXT[状態 × 256 + バイト]` の表を引いて次の状態を決めます。各バイトの答えは「そのバイトを読む前の状態」で、記事と同じ決め方です。引用符を数える版は、ブロックごとに `"` の個数の偶奇を数え、ブロックの開始時の偶奇を順に求めてから、各ブロックを並列に埋めます。

After では、各バイトを遷移表に置き換えます。`"` なら「OUT→IN、IN→OUT、ESC→IN」、`\` なら「OUT→OUT、IN→ESC、ESC→IN」、それ以外は「OUT→OUT、IN→IN、ESC→IN」です。3 つの状態の移り先の組み合わせは 3³ = 27 通りしかないので、表は 1 バイトに収まり、2 つの表の合成は 27×27 の早見表を 1 回引くだけです。Brent–Kung は、間隔 s を 1, 2, 4, … と倍にしながら `a[i] = a[i-s] ∘ a[i]` を行い（上り）、次に s を半分にしながら途中の位置を埋めます（下り）。各段では、書き込む位置と読む位置が重ならないので、`par_chunks_mut(2s)` で区切った各かたまりを別々のスレッドで処理できます。合成の回数は、実際に処理したかたまりの数から数えています。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/json-string-mask-scan-term-before.mp4" poster="../../media/json-string-mask-scan-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/json-string-mask-scan-term-after.mp4" poster="../../media/json-string-mask-scan-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>サンドボックスの中で実際に流れた出力の再生。Before はビルド、記事の例、合成 JSON 作成と Python での確認、引用符を数える方法の採点、速さの計測。After は単体テスト、記事の例、合成の回数と段数、3 つの方法の採点、速さの計測。</figcaption>
</figure>

次の動画は、手順ごとの出力を区切って、何を確かめているかをずんだもんが説明するものです。記事の例が通るところ、引用符を数える方法が半分ほど間違えるところ、スキャンが全バイト一致するところ、速さの表が順に出ます。

<video controls preload="metadata" src="../../media/json-string-mask-scan-demo.mp4" poster="../../media/json-string-mask-scan-demo.jpg" width="100%"></video>

## 結果の Before / After

### 記事の例 `["6\"", 28]`

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/jmask example
input   [&quot;6\&quot;&quot;, 28]
bytes    [ &quot; 6 \ &quot; &quot; ,   2 8 ]
fsm      0 0 1 1 2 1 0 0 0 0 0   matches the article
naive    0 0 1 1 1 0 1 1 1 1 1   DIFFERS
bk       0 0 1 1 2 1 0 0 0 0 0   matches the article
blocked  0 0 1 1 2 1 0 0 0 0 0   matches the article
article  0 0 1 1 2 1 0 0 0 0 0
PASS: fsm, bk, blocked = article; naive (0/1 parity) is wrong from the comma on</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/jmask example
input   [&quot;6\&quot;&quot;, 28]
bytes    [ &quot; 6 \ &quot; &quot; ,   2 8 ]
fsm      0 0 1 1 2 1 0 0 0 0 0   matches the article
naive    0 0 1 1 1 0 1 1 1 1 1   DIFFERS
bk       0 0 1 1 2 1 0 0 0 0 0   matches the article
blocked  0 0 1 1 2 1 0 0 0 0 0   matches the article
article  0 0 1 1 2 1 0 0 0 0 0
PASS: fsm, bk, blocked = article; naive (0/1 parity) is wrong from the comma on</code></pre></div>
<figcaption><code>jmask example</code> の出力。状態機械（fsm）と 2 つのスキャン（bk、blocked）は記事の <code>0 0 1 1 2 1 0 0 0 0 0</code> と一致。引用符を数える方法（naive、0/1 で表示）は 4 番目の引用符を「閉じる」と数えてしまい、カンマ以降をすべて「中」と判定する。同じ実行ファイルなので Before と After の出力は同じで、どちらの側でも確認している。</figcaption>
</figure>

### 判定は正しいか（10 種類、計 1 億バイト）

入力は自作の生成器で作った、レコードの配列の JSON です（`{"id":…,"name":"…","tags":[…],"score":…,"note":"…","ok":true}` の繰り返し）。文字列の各文字を一定の確率でエスケープに置き換え、その確率と種類を変えて 10 種類作りました。`plain` はエスケープなし、`noquote-*` は引用符を含まないエスケープ（`\\` `\n` `\t` `\/` `é`）だけ、`all-*` はそれに `\"` も混ぜたものです。各ファイルは Python の `json` で読めること、Python が数えた文字列の数・生成器が書いた数・状態機械が見つけた「文字列の開始」の数が 3 つとも一致することを確かめてから比べています（一致しなければその場で失敗します）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ mkdir -p ../before/results &amp;&amp; target/release/jmask verify /tmp/jdata naive ../before/results/verify.json
input            strings    esc.&quot;   python                   naive
plain             581146        0   581146               0 (0.00%)
noquote-1pct      575215        0   575215               0 (0.00%)
noquote-10pct     527473        0   527473               0 (0.00%)
all-2e-6          580320        3   580320        6565773 (65.66%)
all-1e-5          580591        7   580591        5408361 (54.08%)
all-1e-4          580546       88   580546        5408268 (54.08%)
all-1e-3          579916      876   579916        5331351 (53.31%)
all-1pct          575096     9136   575096        5012193 (50.12%)
all-5pct          554658    44328   554658        4993807 (49.94%)
all-20pct         489213   157006   489213        5021040 (50.21%)
mismatched bytes (naive): 37740793 of 100001039
string counts: state machine = generator = Python on all 10 inputs</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/jmask verify /tmp/jdata naive,bk,blocked ../after/results/verify.json
input            strings    esc.&quot;   python                   naive                    bk               blocked
plain             581146        0   581146               0 (0.00%)             0 (0.00%)             0 (0.00%)
noquote-1pct      575215        0   575215               0 (0.00%)             0 (0.00%)             0 (0.00%)
noquote-10pct     527473        0   527473               0 (0.00%)             0 (0.00%)             0 (0.00%)
all-2e-6          580320        3   580320        6565773 (65.66%)             0 (0.00%)             0 (0.00%)
all-1e-5          580591        7   580591        5408361 (54.08%)             0 (0.00%)             0 (0.00%)
all-1e-4          580546       88   580546        5408268 (54.08%)             0 (0.00%)             0 (0.00%)
all-1e-3          579916      876   579916        5331351 (53.31%)             0 (0.00%)             0 (0.00%)
all-1pct          575096     9136   575096        5012193 (50.12%)             0 (0.00%)             0 (0.00%)
all-5pct          554658    44328   554658        4993807 (49.94%)             0 (0.00%)             0 (0.00%)
all-20pct         489213   157006   489213        5021040 (50.21%)             0 (0.00%)             0 (0.00%)
mismatched bytes (naive): 37740793 of 100001039
mismatched bytes (bk): 0 of 100001039
mismatched bytes (blocked): 0 of 100001039
string counts: state machine = generator = Python on all 10 inputs</code></pre></div>
<figcaption><code>jmask verify</code> の出力。列は入力名、文字列の数、エスケープした引用符の数、Python が数えた文字列の数、各方法が状態機械と食い違ったバイト数（割合）。Before は引用符を数える方法だけ、After は 3 つを採点。</figcaption>
</figure>

<figure class="diagram"><img src="../../media/json-string-mask-scan-chart-errors.svg" alt="引用符を数える方法の誤りの割合。エスケープした引用符がない 3 種類は 0.00%、3 個ある all-2e-6 は 65.66%、ほかは 49.94〜54.08%。スキャンは全入力で 0"><figcaption>引用符を数える方法が間違えたバイトの割合（各 10 MB）。2 つのスキャンは 10 種類すべてで 0 バイト。</figcaption></figure>

引用符を含まないエスケープしかない 3 種類（対照）では、引用符を数える方法も 0 バイトで正確でした。`\"` が 1 個でもあると、そこから先の偶奇がすべて反転します。エスケープした引用符が 10 MB に 3 個しかない `all-2e-6` で 65.66%、7 個の `all-1e-5` で 54.08%、15 万個ある `all-20pct` でも 50.21% と、**数がわずかでもほぼ半分が間違い** になりました。反転した区間と反転し直した区間が交互に並ぶので、数が増えると 50% 付近に落ち着きます。2 つのスキャンは、10 種類・1 億 1,039 バイトのすべてで状態機械と 3 状態まで一致しました（食い違い 0）。

### 合成の回数と段数

<!-- fig:json-string-mask-scan-fig-work-depth.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-work-depth.svg" alt="合成の回数と段数"><figcaption>合成は要素数の 2.000 倍、段数は 1 億要素で 51 段</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="1..8 の和,文字列マスク（n 個の遷移表）">
<div class="compare-before"><pre><code>$ mkdir -p ../after/results &amp;&amp; target/release/jmask workdepth ../after/results/workdepth.json
sum 1..8 -&gt; [1, 3, 6, 10, 15, 21, 28, 36]: 11 additions in 5 rounds (article: 11 additions, 5 rounds)</code></pre></div>
<div class="compare-after"><pre><code>          n    combines      /n  rounds  2*log2(n)-1
       1024        2036   1.988      19           19
       1000        1984   1.984      18           17
      65536      131054   2.000      31           31
    1000000     1999973   2.000      38           37
    1048576     2097130   2.000      39           39
   16777216    33554406   2.000      47           47
  100000000   199999961   2.000      51           51
PASS: combines &lt; 2n and rounds &lt;= 2*ceil(log2 n) for every n</code></pre></div>
<figcaption><code>jmask workdepth</code> の出力。左は記事の例と同じ 1〜8 の累積和を同じ Brent–Kung 関数で計算したもの。右は実際の文字列マスクで、合成（combines）の回数、それを n で割った値、段数（rounds）、比較用の 2·⌊log₂n⌋−1。</figcaption>
</figure>

<figure class="diagram"><img src="../../media/json-string-mask-scan-chart-workdepth.svg" alt="左: 合成の回数を n で割った値は n=1000 から 1 億まで 1.984〜2.000。右: 段数は log2 n に対して傾き 2 の直線に乗り、1 億要素で 51 段"><figcaption>Brent–Kung が実際に行った合成の回数（左、n あたり）と段数（右）。</figcaption></figure>

1〜8 の累積和は記事のとおり 11 回の足し算・5 段でした。文字列マスクでは、合成の回数は n の 1.984〜2.000 倍（1 億バイトで 199,999,961 回）、段数は 1 億要素で 51 段（2·⌊log₂n⌋−1 = 2×26−1）でした。2 のべき乗でない n では下りの段が 1 つ増えることがあり、n=1,000 では 18 段（2·⌊log₂n⌋−1 は 17）でした。O(n) の仕事量・O(log n) の段数という記事の説明どおりです。裏返すと、**状態機械の 1 回の表引き（n 回）に対して、スキャンはおよそ 2n 回の合成と、表に置き換える 1 回・状態を読み出す 1 回の走査** をします。並列にする代わりに、仕事は増えます。

### 速さ

<!-- fig:json-string-mask-scan-fig-speed-result.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-speed-result.svg" alt="100MBでの速さ"><figcaption>100 MB の速さ。BK は 2 スレッドで状態機械の 1.30 倍</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/jmask bench fsm,naive 1,2,4 1,10,100 11 ../before/results/speed.json
available_parallelism 2, cgroup cpu.max &quot;200000 100000&quot;, 11 runs per cell after 2 warm-ups
method       MB threads      GB/s           min-max  throttled
fsm           1       1     0.660       0.614-0.662     0x 0ms
naive         1       1     2.360       2.011-2.377     0x 0ms
naive         1       2     2.766       2.722-3.195     0x 0ms
naive         1       4     3.374       2.862-3.404     0x 0ms
fsm          10       1     0.658       0.637-0.691     0x 0ms
naive        10       1     2.374       2.258-2.414     0x 0ms
naive        10       2     3.827       3.709-4.560     0x 0ms
naive        10       4     6.403       5.488-6.925     0x 0ms
fsm         100       1     0.662       0.647-0.671     0x 0ms
naive       100       1     2.203       2.142-2.393     0x 0ms
naive       100       2     4.213       3.715-4.393     0x 0ms
naive       100       4     7.250       1.475-8.000   4x 471ms</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/jmask bench fsm,bk,blocked,copy 1,2,4 1,10,100 11 ../after/results/speed.json
available_parallelism 2, cgroup cpu.max &quot;200000 100000&quot;, 11 runs per cell after 2 warm-ups
method       MB threads      GB/s           min-max  throttled
fsm           1       1     0.697       0.631-0.702     0x 0ms
bk            1       1     0.500       0.269-0.523     0x 0ms
bk            1       2     0.660       0.582-0.737     0x 0ms
bk            1       4     0.741       0.684-0.770     0x 0ms
blocked       1       1     0.327       0.317-0.328     0x 0ms
blocked       1       2     0.620       0.618-0.623     0x 0ms
blocked       1       4     1.054       0.588-1.146     0x 0ms
copy          1       1    68.185     27.211-72.506     0x 0ms
copy          1       2    69.166     49.791-80.263     0x 0ms
copy          1       4   125.000    13.873-153.846     0x 0ms
fsm          10       1     0.666       0.626-0.697     0x 0ms
bk           10       1     0.457       0.437-0.506     0x 0ms
bk           10       2     0.838       0.803-0.877     0x 0ms
bk           10       4     1.441       0.192-1.522    1x 85ms
blocked      10       1     0.325       0.305-0.332    1x 12ms
blocked      10       2     0.650       0.636-0.664     0x 0ms
blocked      10       4     1.226       0.196-1.271   2x 278ms
copy         10       1    54.422     45.836-55.944     0x 0ms
copy         10       2    91.848    70.423-103.987     0x 0ms
copy         10       4   108.942    96.308-119.700     0x 0ms
fsm         100       1     0.659       0.627-0.674     0x 0ms
bk          100       1     0.465       0.451-0.477     0x 0ms
bk          100       2     0.855       0.797-0.875     1x 8ms
bk          100       4     0.895       0.590-0.997 16x 2236ms
blocked     100       1     0.334       0.321-0.337     0x 0ms
blocked     100       2     0.640       0.623-0.667    4x 26ms
blocked     100       4     0.754       0.545-0.852 20x 3342ms
copy        100       1    51.089     43.288-52.568     0x 0ms
copy        100       2    72.551     54.959-76.650     0x 0ms
copy        100       4   100.870    80.781-108.573     0x 0ms</code></pre></div>
<figcaption><code>jmask bench</code> の出力。GB/s は 11 回の中央値、min-max は最小〜最大、throttled はその条件の 13 回（ウォームアップ 2 回を含む）の間に CPU 割り当てで止められた回数と時間。状態機械（fsm）は 1 スレッドだけで、After 側でも同じものを測り直している（対照）。</figcaption>
</figure>

<figure class="diagram"><img src="../../media/json-string-mask-scan-chart-speed.svg" alt="入力 1・10・100 MB ごとに、スレッド数 1・2・4 での処理速度。状態機械は 0.66〜0.70 GB/s。Brent–Kung は 1 スレッドで 0.46〜0.50、2 スレッドで 0.66〜0.86。ブロック分けは 1 スレッド 0.33、2 スレッド 0.62〜0.65。引用符を数える方法は 2.2〜7.3"><figcaption>処理速度（GB/s）。点線は状態機械（1 スレッド）。引用符を数える方法は桁が違うので上に数字だけ示した。</figcaption></figure>

100 MB の入力での中央値です（GB/s、状態機械は同じ実行の中で測った値）。

| 方法 | 1 スレッド | 2 スレッド | 4 スレッド | 状態機械との比（2 スレッド） |
|---|---:|---:|---:|---:|
| 状態機械（After 側） | 0.659 | – | – | 1 |
| Brent–Kung | 0.465 | 0.855 | 0.895 | 1.30 倍 |
| ブロック分けスキャン | 0.334 | 0.640 | 0.754 | 0.97 倍 |
| 引用符を数える（誤りあり） | 2.203 | 4.213 | 7.250 | （正しくないので比べない） |
| コピー（対照） | 51.089 | 72.551 | 100.870 | – |

- **1 スレッドでは、スキャンは状態機械より遅い。** Brent–Kung は 0.71 倍（0.465 対 0.659）、ブロック分けは 0.51 倍です。仕事量が約 2 倍になるぶん（ブロック分けは入力を 2 回読む）、そのまま遅くなっています。
- **2 スレッドで、Brent–Kung が状態機械を 1.30 倍上回った。** ブロック分けは 0.97 倍で、ほぼ同じです。スレッドを 2 本にすると、どちらも 1 スレッドのほぼ 1.8〜1.9 倍になりました。
- **4 スレッドは「割り当ての範囲内の短い処理」だけ伸びた。** 10 MB では Brent–Kung が 1.441 GB/s（状態機械の 2.16 倍）になりましたが、100 MB では 0.895 と 2 スレッドとほぼ同じでした。100 MB の条件では 13 回の間に 16 回（計 2,236 ミリ秒）止められていて、1 回の処理が 100 ミリ秒の区切りを超えると「CPU 2 個分」の上限に当たることが分かります。10 MB の 1 回（数ミリ秒）は区切りの中に収まるので、4 コアで同時に動けます。
- **メモリ帯域は上限になっていない。** コピーは 51〜101 GB/s で、どの方法よりも約 60〜150 倍速く運べます。状態機械は「1 バイトごとに、前の結果を使って表を 1 回引く」ので、1 バイトあたり約 1.5 ナノ秒かかる表引きの待ち時間が上限です。スキャンは独立な表引きを並べられる代わりに、回数と走査の回数が多い。どちらも計算側が上限でした。
- **引用符を数える方法は桁違いに速いが、正しくない。** 1 スレッド 2.2 GB/s で、状態機械の 3 倍以上です。前の結果に依存するのが 1 ビットの XOR だけだからです。ただし上で見たとおり、`\"` が 1 個あるだけで答えの半分が変わります。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:json-string-mask-scan-fig-cpu-quota.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-cpu-quota.svg" alt="CPU2個分は時間の上限"><figcaption>短い処理は 4 コアで動けるが、長い処理は上限で止められる</figcaption></figure>
<!-- /fig -->

- 各条件はウォームアップ 2 回のあと 11 回測り、中央値と最小〜最大を記録しました（`sandbox/out/json-string-mask-scan/{before,after}/results/speed.json`）。時間は `std::time::Instant` で、関数の呼び出しの前後を測っています。入力の生成と正解の計算は計測に含みません。計測した出力はそのつど状態機械の答えと比べ、違えば失敗にしています。
- 計測は他の実験と同時に走らないよう、マシン全体のロックを取ってから行いました。全体をさらに 2 回やり直したところ（`repeat.py 2`、`repeats/1`・`repeats/2`）、100 MB の中央値は状態機械が 0.599〜0.662、Brent–Kung 2 スレッドが 0.742〜0.855、ブロック分け 2 スレッドが 0.585〜0.640 GB/s の範囲で動きました。1 回ごとの数字は 10% ほど揺れますが、Brent–Kung 2 スレッドと状態機械の比は 3 回とも 1.24〜1.32 倍でした。
- 対照は 2 つあります。状態機械を Before と After の両方で測り（100 MB で 0.662 と 0.659）、同じコードが別の実行で同じ数字になることを確かめました。正しさでは、`\"` を含まない 3 種類で引用符を数える方法が 0 バイトの誤りになることを確かめています（違えば失敗）。
- 示さないこと: GPU での速さ（記事の本来の対象）は測っていません。CPU 2 個分を超える持続的な並列（8 コア、16 コアでどう伸びるか）も測っていません。Brent–Kung が 2 スレッドで状態機械を上回ったことは、コアが増えればもっと伸びることを示唆しますが、確かめてはいません。simdjson などの実用のパーサとも比べていません。入力は合成で、実際の JSON の文字列の長さやエスケープの頻度とは違います。x86 では動かしていません。
- 状態機械はごく素直な書き方で、SIMD などで速くする工夫はしていません。状態機械を速くする方法（たとえば simdjson のようにビット演算で 64 バイトずつ処理する方法）と比べれば、スキャンの優位はなくなるかもしれません。

## まとめ

<!-- fig:json-string-mask-scan-fig-summary.svg -->
<figure class="diagram"><img src="../../media/json-string-mask-scan-fig-summary.svg" alt="学びと限界"><figcaption>分かったことと、まだ確かめていないこと</figcaption></figure>
<!-- /fig -->

- 記事の「遷移表を合成してスキャンする」方法は、CPU で書いても正しく動きました。合成 JSON 10 種類・計 1 億バイトで、1 バイトずつ進める状態機械と全バイト一致しました。
- 引用符を数えるだけの方法は、`\"` を含む入力では 10 MB 中に 3 個しかなくても 65.66% のバイトを間違えました。`\"` を含まない入力では正確でした。
- 合成の回数は 2.000n、段数は 1 億要素で 51 段と、O(n)・O(log n) の説明どおりでした。1〜8 の和も記事どおり 11 回・5 段でした。
- 並列にする代わりに仕事が約 2 倍になるので、1 スレッドでは状態機械の 0.71 倍。2 スレッドで 1.30 倍（100 MB、0.855 対 0.659 GB/s）になりました。使えるのが CPU 2 個分だと、GPU のように一気に速くはなりません。コアの多い環境での伸びは今回は確かめていません。

## 再現方法

```sh
uv run digest term json-string-mask-scan                     # rayon を取得 → ネットワークなしでビルド・照合・計測 → 録画 → グラフ
uv run python experiments/json-string-mask-scan/repeat.py 2  # 全体の計測をもう 2 回（ばらつきの確認）
cat sandbox/out/json-string-mask-scan/run.json                  # 手順ごとの出力・終了コード
cat sandbox/out/json-string-mask-scan/after/results/verify.json # 入力ごとの誤りの数
cat sandbox/out/json-string-mask-scan/after/results/speed.json  # 条件ごとの 11 回の中央値・最小・最大
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
