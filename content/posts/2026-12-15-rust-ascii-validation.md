+++
title = "ASCII かどうかを調べる速さ: Rust の「途中で抜けない」書き方を arm64 で測り直した"
date = 2026-12-15
tags = ["rust", "performance", "simd", "arm64", "hands-on"]
summary = "Rust で「このバイト列は ASCII だけか」を調べる書き方を 5 つ用意し、記事の x86（AVX2）ではなく arm64（NEON）のサンドボックスで測った。全バイトを OR でまとめて最後に 1 回だけ判定する書き方は、13 通りのサイズすべてで標準の str::from_utf8() より速く（中央値で 1.11〜2.00 倍）、NEON で明示的に書くと最高 128 GiB/s。ただし標準ライブラリの is_ascii() もすでに同じくらい速く、途中に非 ASCII があるときは from_utf8 のほうが速い場面が多かった。"
video = "rust-ascii-validation-explainer.mp4"
poster = "rust-ascii-validation-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:rust-ascii-validation-fig-what-is-ascii.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-what-is-ascii.svg" alt="ASCII と UTF-8"><figcaption>ASCII と、それ以外の UTF-8 文字の見分け方</figcaption></figure>
<!-- /fig -->

<!-- fig:rust-ascii-validation-fig-rust-and-check.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-rust-and-check.svg" alt="Rust と文字列の検証"><figcaption>Rust のビルドと、文字列を作るときの検証</figcaption></figure>
<!-- /fig -->

この記事は、Rust や CPU の細かい話に慣れていない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**ASCII と UTF-8。** コンピュータは文字を数値（バイト）で持ちます。ASCII は英数字や記号など 128 種類の文字を 0〜127 の数値で表す古い決まりで、1 文字 = 1 バイトです。UTF-8 は世界中の文字を表せる決まりで、ASCII の文字はそのまま 1 バイト、それ以外（「é」や日本語など）は 2〜4 バイトの並びで表します。UTF-8 の中で ASCII だけは **1 バイトの最上位ビット（128 の位）が必ず 0** という簡単な見分け方があります。つまり「全部 ASCII か」は「128 以上のバイトが 1 つもないか」を調べれば分かります。

**Rust の文字列と検証。** Rust の文字列型 `str` は「中身は必ず正しい UTF-8」という約束を持っています。ファイルや通信から来たバイト列を `str` にするときは、標準の `str::from_utf8()` が中身を 1 回全部調べて（検証して）から渡します。調べずに作る `from_utf8_unchecked()` もありますが、`unsafe`（約束を守る責任がプログラマにある）な関数です。ASCII は UTF-8 の一部なので、「ASCII だけ」と分かっている入力なら、もっと簡単な検証で済むはずです。

**Rust はコンパイルする言語。** Rust は、実行する前に `cargo build` でソースコードを CPU が直接実行する機械語のプログラム（バイナリ）に変換します。この変換のときにコンパイラ（rustc、中身は LLVM）がコードを速く書き換えます。今回は、その書き換えの結果（機械語のループ）も実際に出力して見ています。`--release` は最適化を有効にしてビルドする指定です。

**分岐と SIMD。** 「この 1 バイトが 128 以上なら終わる」という `if` を毎バイト行うと、CPU は 1 バイトごとに判断を挟みます（分岐）。一方 SIMD は、1 つの命令で 16 バイトや 32 バイトをまとめて処理する CPU の機能です。x86（Intel や AMD）の SIMD には SSE2（16 バイト幅）や AVX2（32 バイト幅）があり、arm64（Apple Silicon などの ARM の 64 ビット CPU）には NEON（16 バイト幅）があります。NEON は arm64 では必ず使えるので、特別な指定がなくてもコンパイラは使います。

**GiB/s とキャッシュ。** 処理量は「1 秒に何 GiB（約 10.7 億バイト）調べられたか」で表します。CPU のすぐそばには小さく速いメモリ（キャッシュ。L1、L2 と段がある）があり、入力が小さくてキャッシュに収まっていると速く、大きくなると遅いメモリから読むことになって数字が落ちます。

## 何を試したか

<!-- fig:rust-ascii-validation-fig-five-functions.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-five-functions.svg" alt="比べた5つの書き方"><figcaption>用意した 5 つの書き方と 4 つの測定</figcaption></figure>
<!-- /fig -->

2026-12-14 に Lobsters に載った [UTF-8 vs. ASCII validation in Rust](https://gendx.dev/blog/2026/12/14/ascii-validation.html)（[Lobsters のスレッド](https://lobste.rs/s/bbdwwj/utf_8_vs_ascii_validation_rust)）は、Rust に「ASCII だけを受け付ける `str::from_ascii()`」があれば `from_utf8()` より速くできるのでは、という記事です。著者は 2017 年の Intel CPU（i7-8550U、1.8 GHz に固定）で、次のように測っています。

- 1 バイトずつ調べて途中で抜ける素朴な書き方は 1.2 GiB/s、標準の `from_utf8()` は 19 GiB/s（データが L1 に収まるとき）
- 全バイトを OR（ビットごとの「または」）でまとめて、最後に 1 回だけ最上位ビットを見る「分岐なし」の書き方は最大 36 GiB/s。コンパイラが勝手に SIMD を使うようになる（自動ベクトル化）
- AVX2 を有効にすると 55 GiB/s、`std::simd` で SIMD を明示すると 70 GiB/s
- 分岐なし版は、無効な入力でも最後まで読んでしまうが、「非 ASCII が最初の数 % にあるとき以外は」それでも速い
- 分岐なし版は、すべての長さで `from_utf8()` より速かった

この記事の数字は x86 の 1 台で測ったものです。そこで、同じ書き方を **arm64（Apple Silicon の Mac の上の Docker）** で測り直しました。用意したのは次の 5 つの関数です（`experiments/rust-ascii-validation/crate/src/lib.rs`）。

| | 名前 | 中身 |
|---|---|---|
| Before | `from_utf8` | 標準の `str::from_utf8()`。UTF-8 全体を検証する（ASCII 以外も通す） |
| Before | `naive`（1 バイトずつ） | <code>bytes.iter().all(&#124;b&#124; b.is_ascii())</code>。128 以上を見つけたらすぐ抜ける |
| After | `branchless`（OR でまとめる） | <code>bytes.iter().fold(0, &#124;a, b&#124; a &#124; b) &amp; 0x80 == 0</code>。記事と同じ |
| After | `neon`（NEON で明示） | 64 バイトずつ 16 バイト × 4 本の NEON レジスタに OR。記事の `std::simd` 版の代わり |
| 参考 | `std_is_ascii` | 安定版 Rust にすでにある `<[u8]>::is_ascii()` で調べて `from_utf8_unchecked()` |

測ったのは 4 つです。(1) 16 バイト〜16 MiB の全部 ASCII の入力での処理量、(2) 16〜64 バイトの短い入力での 1 回あたりの時間、(3) 64 KiB の入力の途中に非 ASCII が 1 バイトあるときの時間（途中で抜けない書き方が不利になる条件）、(4) ランダムな入力 100 万件で、判定が標準の `is_ascii()` と食い違わないか。

## なぜ選んだか

<!-- fig:rust-ascii-validation-fig-why-retest.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-why-retest.svg" alt="なぜ測り直したか"><figcaption>元の記事と今回の測定環境の違い</figcaption></figure>
<!-- /fig -->

この日の収集データでは fit スコア 0.293 と低く、興味トピックにも当たっていません。それでも選んだのは、記事の主張が「関数 1 つと合成データ」で完結していて、外部のサービスもダウンロードもなしに、10 分ほどで同じ実験を組み直せるからです。記事は x86 の 1 台だけで測っていて、著者自身が「特定の CPU に合わせすぎる（過学習する）おそれがある」と書いています。別の CPU アーキテクチャで同じ順位になるかは、そのまま確かめる価値のある問いです。

評価指標は、手順書（triage）の案から少し変えました。criterion（Rust のベンチマーク用ライブラリ）を使う案でしたが、ダウンロードなしで動かすために、繰り返し回数と集計を自分で書きました（各条件 21 回、中央値と最小〜最大）。また、x86 の「AVX2 を有効にしてビルドする」は arm64 にそのまま当てはまらないので、代わりに「`-C target-cpu=native` でビルドし直すと機械語が変わるか」を確かめ、SIMD を明示する版は NEON で書きました。標準の `is_ascii()` も、「今すでに使える選択肢」として比べています。

## 環境（サンドボックス）

すべて `uv run digest term rust-ascii-validation` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）。Rust 1.100.1（rustup の minimal プロファイル）。CPU は `aarch64`（arm64）で、Apple Silicon の Mac 上の Docker Desktop の仮想マシンの中です。コンテナの中からは CPU の型番は見えず、周波数も固定していません（記事は 1.8 GHz に固定）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。`nproc` は 15 と出ますが、使える CPU 時間は 2 個分に制限されています。ベンチマークは 1 スレッドです。
- ネットワーク: 一度も開けていません。依存するクレート（外部ライブラリ）は 0 個で（`Cargo.lock` は自分自身だけ）、ダウンロードの段階がないので、すべての手順を `--network none` で動かしました。
- 安全性の確認: 実行前に記事本文を読み、合成した乱数のバイト列に自作の関数を当てるだけで、他人のシステムに触れず、アカウントや大きなダウンロードも要らないことを確かめました。著者の Codeberg のコードは取ってきておらず、記事に載っている関数を写したものと、自分で書いた NEON 版・計測コードだけを動かしています。

## コードの Before / After

<!-- fig:rust-ascii-validation-fig-or-fold.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-or-fold.svg" alt="途中で抜けない書き方"><figcaption>全バイトを OR で重ねて最後に 1 回だけ判定</figcaption></figure>
<!-- /fig -->

Before は標準の `from_utf8()` と、1 バイトずつ調べる版です。`all()` は「全部が条件を満たすか」を調べ、満たさないものを見つけた時点で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">/// Before (1): the standard UTF-8 validator. Accepts all valid UTF-8, not only ASCII.
#[inline(never)]
pub fn from_utf8(bytes: &amp;[u8]) -&gt; Option&lt;&amp;str&gt; {
    str::from_utf8(bytes).ok()
}

/// Before (2): one byte at a time, stop at the first non-ASCII byte.
#[inline(never)]
pub fn from_ascii_bytes_naive(bytes: &amp;[u8]) -&gt; Option&lt;&amp;str&gt; {
    if bytes.iter().all(|b| b.is_ascii()) {
        Some(unsafe { str::from_utf8_unchecked(bytes) })
    } else {
        None
    }
}</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">/// After (1): OR every byte together, look at the top bit once at the end.
#[inline(never)]
pub fn from_ascii_bytes_branchless(bytes: &amp;[u8]) -&gt; Option&lt;&amp;str&gt; {
    if bytes.iter().fold(0, |a, b| a | b) &amp; 0x80 == 0 {
        Some(unsafe { str::from_utf8_unchecked(bytes) })
    } else {
        None
    }
}

/// After (2): the same OR-fold written with NEON registers, 4 x 16 bytes per
/// iteration (the article&#x27;s std::simd version folds 64 bytes per iteration too).
#[cfg(target_arch = &quot;aarch64&quot;)]
#[inline(never)]
#[allow(unused_unsafe)]
pub fn from_ascii_bytes_neon(bytes: &amp;[u8]) -&gt; Option&lt;&amp;str&gt; {
    use core::arch::aarch64::*;
    let (chunks, rest) = bytes.as_chunks::&lt;64&gt;();
    unsafe {
        let (mut a, mut b, mut c, mut d) = (vdupq_n_u8(0), vdupq_n_u8(0), vdupq_n_u8(0), vdupq_n_u8(0));
        for chunk in chunks {
            let p = chunk.as_ptr();
            a = vorrq_u8(a, vld1q_u8(p));
            b = vorrq_u8(b, vld1q_u8(p.add(16)));
            c = vorrq_u8(c, vld1q_u8(p.add(32)));
            d = vorrq_u8(d, vld1q_u8(p.add(48)));
        }
        let all = vorrq_u8(vorrq_u8(a, b), vorrq_u8(c, d));
        if vmaxvq_u8(all) &amp; 0x80 != 0 {
            return None;
        }
    }
    if rest.iter().fold(0, |a, b| a | b) &amp; 0x80 != 0 {
        return None;
    }
    Some(unsafe { str::from_utf8_unchecked(bytes) })
}</code></pre></div>
<figcaption>Before: from_utf8 と 1 バイトずつ版（crate/src/lib.rs 6〜20 行）。After: OR でまとめる版と NEON 版（同 22〜58 行）。NEON 版の vld1q_u8 は 16 バイトを読み込み、vorrq_u8 は 16 バイト同士の OR、vmaxvq_u8 は 16 バイトの中の最大値を取る</figcaption>
</figure>

After の `branchless` は 1 行です。全バイトを OR で重ねると、どれか 1 つでも最上位ビットが 1 なら結果の最上位ビットも 1 になります。途中で抜けないので、ループの中に「もし〜なら」がありません。

## 機械語の Before / After

コンパイラが実際に作った機械語のうち、いちばん内側のループ（何度も回る部分）だけを取り出しました（`asm.py` が rustc の出力から探します）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ cargo rustc --release --lib -q -- --emit asm=/tmp/lib.s &amp;&amp; python3 ../asm.py /tmp/lib.s from_ascii_bytes_naive
--- from_ascii_bytes_naive: hot loop, 11 instructions
.LBB3_7:
	ldrsb	w10, [x8]
	tbnz	w10, #31, .LBB3_13
	ldrsb	w10, [x8, #1]
	tbnz	w10, #31, .LBB3_13
	ldrsb	w10, [x8, #2]
	tbnz	w10, #31, .LBB3_13
	ldrsb	w10, [x8, #3]
	tbnz	w10, #31, .LBB3_13
	add	x8, x8, #4
	cmp	x8, x9
	b.ne	.LBB3_7
[exit 0 · 0.12 s]</code></pre></div>
<div class="compare-after"><pre><code>$ cargo rustc --release --lib -q -- --emit asm=/tmp/lib.s &amp;&amp; python3 ../asm.py /tmp/lib.s from_ascii_bytes_branchless from_ascii_bytes_neon
--- from_ascii_bytes_branchless: hot loop, 6 instructions
.LBB4_6:
	ldp	q2, q3, [x9, #-16]
	subs	x11, x11, #32
	add	x9, x9, #32
	orr	v0.16b, v2.16b, v0.16b
	orr	v1.16b, v3.16b, v1.16b
	b.ne	.LBB4_6
--- from_ascii_bytes_neon: hot loop, 9 instructions
.LBB2_2:
	ldp	q4, q5, [x10]
	ldp	q6, q7, [x10, #32]
	add	x10, x10, #64
	cmp	x10, x9
	orr	v0.16b, v4.16b, v0.16b
	orr	v3.16b, v5.16b, v3.16b
	orr	v2.16b, v6.16b, v2.16b
	orr	v1.16b, v7.16b, v1.16b
	b.ne	.LBB2_2
[exit 0 · 0.09 s]</code></pre></div>
<figcaption>Before: 1 バイト読む（ldrsb）たびに最上位ビットを見て分岐する（tbnz）。4 バイト分をまとめて展開しているが、分岐は 4 回。After: q レジスタ（16 バイト）に 2 本ずつ読み（ldp）、orr v.16b で 16 バイト同士の OR。OR でまとめる版は 1 周 32 バイト、NEON 版は 1 周 64 バイト</figcaption>
</figure>

記事の x86 では、既定のビルドが 16 バイトの SSE2 レジスタ 2 本（1 周 32 バイト）で、`-C target-cpu=haswell` で AVX2 を有効にすると 32 バイトのレジスタ 4 本（1 周 128 バイト）に変わりました。arm64 では NEON が最初から使えるので、既定のビルドでも同じく 16 バイト × 2 本（1 周 32 バイト）になっています。そこで「この CPU に合わせてビルドし直すと変わるか」を確かめました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ rustc --version &amp;&amp; uname -m &amp;&amp; nproc &amp;&amp; rustc --print cfg | grep target_feature
rustc 1.100.1 (20ddd0171 2026-11-25)
aarch64
15
target_feature=&quot;neon&quot;
[exit 0 · 0.03 s]</code></pre></div>
<div class="compare-after"><pre><code>$ rustc --print cfg -C target-cpu=native | grep target_feature | tr &#x27;\n&#x27; &#x27; &#x27;; echo; RUSTFLAGS=&#x27;-C target-cpu=native&#x27; cargo rustc --release --lib -q --target-dir target-native -- --emit asm=/tmp/native.s &amp;&amp; python3 ../asm.py --diff /tmp/lib.s /tmp/native.s
target_feature=&quot;aes&quot; target_feature=&quot;crc&quot; target_feature=&quot;lse&quot; target_feature=&quot;neon&quot; target_feature=&quot;sha2&quot; target_feature=&quot;sha3&quot; 
identical machine code: 5 of 5 validators (from_ascii_bytes_branchless, from_ascii_bytes_naive, from_ascii_bytes_neon, from_ascii_bytes_std, from_utf8)
[exit 0 · 0.13 s]</code></pre></div>
<figcaption>Before: 既定のビルドで使える CPU の機能は neon だけ。After: -C target-cpu=native にすると aes・crc・lse・sha2・sha3 が増えるが、5 つの関数の機械語はまったく同じだった。x86 の AVX2 にあたる「幅の広い SIMD」（arm64 なら SVE）はこの仮想マシンでは使えない</figcaption>
</figure>

機械語が同じなので、`target-cpu=native` のビルドは別に測っていません。記事の「AVX2 で 36 → 55 GiB/s」という伸びは、この環境では起こりようがありません。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 6 手順（道具と CPU の確認 → コンパイル → 機械語のループ → 100 万件の答え合わせ → サイズごとの処理量 → 途中に非 ASCII）、After はそこに `target-cpu=native` の確認を足した 7 手順です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/rust-ascii-validation-term-before.mp4" poster="../../media/rust-ascii-validation-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/rust-ascii-validation-term-after.mp4" poster="../../media/rust-ascii-validation-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 60 秒）、右が After（約 90 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 40 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（たとえば 1 KiB の行や「最後」の行）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/rust-ascii-validation-demo.mp4" poster="../../media/rust-ascii-validation-demo.jpg" width="100%"></video>

## 結果の Before / After

### 判定は正しいか（100 万件）

ランダムな入力 100 万件（4 割は全部 ASCII、3 割は 1 バイトだけ 128 以上、1.5 割は「é」入り、1.5 割は完全にランダム。長さは 0〜256 バイト、10 件に 1 件は 4096 バイトまで）で、標準の `is_ascii()` と答えを比べました。ASCII 用の 4 つはどれも食い違い 0 件です。`from_utf8` の 148,953 件は、「é」のような正しい UTF-8 を通したもので、UTF-8 の検証としては正しい動きです（ASCII だけを受け付ける関数としては使えない、ということでもあります）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/check from_utf8,naive ../before/results/check.json
1000000 inputs (403101 ASCII, 596899 not); kinds: ascii=399983 one-high-byte=300337 utf8-e-acute=149894 random=149786
function         mismatches
from_utf8            148953
naive                     0
mismatches of the ASCII validators (all but from_utf8): 0
[exit 0 · 0.73 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/check from_utf8,branchless,neon,std_is_ascii ../after/results/check.json
1000000 inputs (403101 ASCII, 596899 not); kinds: ascii=399983 one-high-byte=300337 utf8-e-acute=149894 random=149786
function         mismatches
from_utf8            148953
branchless                0
neon                      0
std_is_ascii              0
mismatches of the ASCII validators (all but from_utf8): 0
[exit 0 · 0.74 s]</code></pre></div>
<figcaption>100 万件の答え合わせ。同じ種（シード）から作るので、Before と After で入力は同じ</figcaption>
</figure>

### 入力の大きさごとの処理量

<!-- fig:rust-ascii-validation-fig-throughput-result.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-throughput-result.svg" alt="1 KiB での処理量"><figcaption>1 KiB の ASCII 入力での処理量（中央値）</figcaption></figure>
<!-- /fig -->

全部 ASCII の入力を、16 バイトから 16 MiB まで 13 通りの大きさで測りました。1 つの組み合わせにつき 21 回測り、表は「中央値（最小〜最大）」で、単位は GiB/s です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/bench sweep from_utf8,naive ../before/results/sweep.json
 bytes         from_utf8             naive   GiB/s median (min-max)
    16   4.9 ( 4.4- 5.5)   4.8 ( 4.5- 5.0)
    32   8.7 ( 7.6- 9.6)   5.3 ( 4.5- 5.7)
    64  14.6 (13.0-15.2)   5.6 ( 5.3- 6.4)
   128  23.9 (22.0-25.3)   5.9 ( 5.4- 6.3)
   256  30.1 (28.0-33.3)   5.9 ( 5.3- 6.2)
    1K  38.7 (37.2-42.0)   5.8 ( 5.4- 6.1)
    4K  38.2 (35.6-40.7)   6.0 ( 5.5- 6.5)
   16K  44.1 (39.3-50.7)   6.2 ( 5.3- 6.6)
   64K  48.0 (42.3-51.0)   6.3 ( 5.7- 6.9)
  256K  44.9 (36.8-49.7)   6.3 ( 5.5- 6.7)
    1M  43.5 (38.6-48.2)   5.9 ( 3.3- 6.8)
    4M  39.8 (35.3-42.8)   5.9 ( 5.4- 6.4)
   16M  39.7 (35.5-47.1)   5.9 ( 5.7- 6.3)
[exit 0 · 8.10 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/bench sweep from_utf8,branchless,neon,std_is_ascii ../after/results/sweep.json
 bytes         from_utf8        branchless              neon      std_is_ascii   GiB/s median (min-max)
    16   4.9 ( 4.2- 6.2)   8.4 ( 7.9- 9.0)   7.5 ( 6.8- 8.6)  10.5 ( 9.5-11.5)
    32   8.9 ( 8.3-10.1)  17.8 (16.1-21.7)  13.9 (12.7-15.2)  14.6 (12.8-15.7)
    64  15.4 (14.2-17.0)  29.5 (26.2-33.0)  43.3 (39.1-49.3)  33.2 (27.9-41.8)
   128  23.7 (21.3-25.4)  38.7 (33.8-43.0)  61.4 (56.1-65.5)  62.4 (55.4-67.4)
   256  29.2 (26.1-32.1)  54.3 (51.2-57.3)  75.7 (69.2-84.7)  87.3 (76.8-92.6)
    1K  39.6 (36.8-44.1)  78.5 (72.7-84.0) 128.4 (110.6-140.6) 121.5 (110.9-134.9)
    4K  37.4 (35.4-41.5)  70.8 (66.9-79.0) 115.3 (100.8-127.0) 126.7 (113.0-136.1)
   16K  41.3 (36.7-47.4)  56.1 (52.4-62.7) 106.4 (94.5-116.4) 123.2 (105.8-130.6)
   64K  43.0 (37.5-46.3)  52.1 (47.3-61.7) 100.1 (86.9-108.0) 118.2 (108.2-126.0)
  256K  40.9 (37.9-48.3)  49.3 (45.3-53.1)  92.5 (85.5-98.0)  90.5 (83.1-98.4)
    1M  38.6 (34.0-44.4)  49.7 (46.2-60.3)  79.1 (64.5-87.9)  80.8 (69.5-85.2)
    4M  35.1 (32.5-37.7)  45.5 (40.7-51.5)  63.0 (54.4-74.6)  62.4 (59.4-69.6)
   16M  37.2 (31.7-43.0)  41.4 (37.3-50.6)  48.1 (40.5-63.6)  51.8 (44.0-61.6)
[exit 0 · 17.12 s]</code></pre></div>
<figcaption>Before: from_utf8 と 1 バイトずつ版。After: from_utf8（対照）、OR でまとめる版、NEON 版、標準の is_ascii()</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rust-ascii-validation-chart-throughput.svg" alt="入力の大きさ（16 B〜16 MiB、対数目盛）と処理量（GiB/s）の折れ線。NEON 版と標準の is_ascii() が最高 128 と 127 GiB/s、OR でまとめる版が最高 79、from_utf8 が 43〜48、1 バイトずつ版は 6 前後"><figcaption>入力の大きさと処理量。線は 21 回の中央値、縦のひげは最小〜最大。点線は Before 側で測った from_utf8（対照）</figcaption></figure>

| 大きさ | from_utf8（After 側） | 1 バイトずつ（Before 側） | OR でまとめる | NEON で明示 | 標準の is_ascii() |
|---|---|---|---|---|---|
| 16 B | 4.9（4.2〜6.2） | 4.8（4.5〜5.0） | 8.4（7.9〜9.0） | 7.5（6.8〜8.6） | 10.5（9.5〜11.5） |
| 64 B | 15.4（14.2〜17.0） | 5.6（5.3〜6.4） | 29.5（26.2〜33.0） | 43.3（39.1〜49.3） | 33.2（27.9〜41.8） |
| 1 KiB | 39.6（36.8〜44.1） | 5.8（5.4〜6.1） | 78.5（72.7〜84.0） | 128.4（110.6〜140.6） | 121.5（110.9〜134.9） |
| 64 KiB | 43.0（37.5〜46.3） | 6.3（5.7〜6.9） | 52.1（47.3〜61.7） | 100.1（86.9〜108.0） | 118.2（108.2〜126.0） |
| 1 MiB | 38.6（34.0〜44.4） | 5.9（3.3〜6.8） | 49.7（46.2〜60.3） | 79.1（64.5〜87.9） | 80.8（69.5〜85.2） |
| 16 MiB | 37.2（31.7〜43.0） | 5.9（5.7〜6.3） | 41.4（37.3〜50.6） | 48.1（40.5〜63.6） | 51.8（44.0〜61.6） |

（13 通りのうち 6 つを抜き出した表です。全部は上の録画の出力と `sandbox/out/rust-ascii-validation/after/results/sweep.json` にあります。）

- **1 バイトずつ版は、大きさによらず 5〜6 GiB/s で頭打ち**でした。記事の 1.2 GiB/s（1.8 GHz）より速いのは CPU と周波数の違いです。
- **OR でまとめる版は、13 通りすべてで from_utf8 より速い**（中央値の比で 1.11 倍〜2.00 倍）。記事の「どの長さでも from_utf8 より速い」は arm64 でも成り立ちました。ただし 256 KiB と 16 MiB では、21 回の最小〜最大の幅が from_utf8 と重なっていて、差ははっきりしません。
- **NEON で明示した版は最高 128.4 GiB/s（1 KiB）**で、OR でまとめる版（最高 78.5 GiB/s）の約 1.6 倍。記事の x86 で「自動ベクトル化 55 → 明示的 SIMD 70」と伸びたのと同じ向きです。自動ベクトル化の版は 1 周 32 バイト、NEON 版は 1 周 64 バイトで、1 周あたりの仕事の量の差が出ていると考えられます。
- **標準の is_ascii() は NEON 版とほぼ同じ速さ**でした（最高 126.7 GiB/s、4 KiB）。上の録画にはありませんが、同じ方法で機械語を見ると、標準の `is_ascii()` は arm64 では 64 バイトずつ 4 本の q レジスタを OR して最大値を見るループになっていました（64 バイトごとに抜けるかどうかを判定）。つまり安定版 Rust でも `if bytes.is_ascii() { unsafe { from_utf8_unchecked(bytes) } }` と書けば、この環境では自分で NEON を書いたのと同じくらいの速さが出ます。記事が提案する `str::from_ascii()` の価値は、速さよりも「`unsafe` を書かずに済む」ほうにある、というのがこの環境での見え方です。
- 入力が大きくなる（256 KiB 以上）と、どの版も下がっていきます。キャッシュから外れて、メモリから読む速さに近づくためです。

### 短い入力（16〜64 バイト）

JSON のキーや 1 行のテキストくらいの短い入力では、1 回あたりの時間（ナノ秒）で見たほうが分かりやすいので、同じ測定を ns で描きました。

<figure class="diagram"><img src="../../media/rust-ascii-validation-chart-short.svg" alt="16・32・64 バイトの入力で 1 回あたりの時間。1 バイトずつ版は 3.1・5.6・10.6 ns、from_utf8 は 3.0・3.3・3.9 ns、ほかの 3 つは 1.4〜2.1 ns"><figcaption>短い入力での 1 回あたりの時間（関数を呼び出す手間を含む）。点は 21 回の中央値、横棒は最小〜最大</figcaption></figure>

16 バイトでは 1 バイトずつ版（3.1 ns）と from_utf8（3.0 ns）がほぼ同じで、OR でまとめる版は 1.8 ns でした。64 バイトになると 1 バイトずつ版は 10.6 ns まで伸び、ほかは 1.4〜3.9 ns にとどまります。この長さでは差はナノ秒単位で、数字には関数ポインタ経由の呼び出しの手間（どの版にも同じだけかかる）が入っています。

### 途中に非 ASCII があるとき（途中で抜けない書き方の弱点）

<!-- fig:rust-ascii-validation-fig-early-exit-result.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-early-exit-result.svg" alt="途中で抜けない弱点"><figcaption>非 ASCII の位置と、調べ終わるまでの時間</figcaption></figure>
<!-- /fig -->

64 KiB の入力のどこか 1 か所だけを非 ASCII（0xFF）にして、位置を変えながら測りました。単位はマイクロ秒（µs）、21 回の中央値です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/bench early from_utf8,naive ../before/results/early.json
64 KiB input, one non-ASCII byte at the given position; microseconds per call, median (min-max)
 bad at          from_utf8              naive
     0%   0.00 (0.00- 0.00)   0.00 (0.00- 0.00)
   0.1%   0.00 (0.00- 0.01)   0.01 (0.01- 0.01)
     1%   0.02 (0.02- 0.02)   0.10 (0.10- 0.11)
     2%   0.04 (0.03- 0.04)   0.20 (0.19- 0.21)
     5%   0.08 (0.07- 0.09)   0.48 (0.46- 0.51)
    10%   0.14 (0.13- 0.16)   0.96 (0.94- 1.06)
    25%   0.34 (0.29- 0.37)   2.44 (2.26- 2.63)
    50%   0.65 (0.61- 0.69)   4.92 (4.36- 5.31)
    end   1.27 (1.11- 1.47)   9.31 (8.77-10.21)
   none   1.28 (1.20- 1.42)   9.90 (8.65-11.68)
[exit 0 · 6.44 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/bench early from_utf8,naive,branchless,neon ../after/results/early.json
64 KiB input, one non-ASCII byte at the given position; microseconds per call, median (min-max)
 bad at          from_utf8              naive         branchless               neon
     0%   0.00 (0.00- 0.00)   0.00 (0.00- 0.00)   1.19 (1.09- 1.36)   0.62 (0.57- 0.99)
   0.1%   0.00 (0.00- 0.01)   0.01 (0.01- 0.01)   1.16 (1.08- 1.25)   0.62 (0.56- 0.70)
     1%   0.02 (0.02- 0.02)   0.11 (0.10- 0.11)   1.17 (1.10- 1.26)   0.61 (0.58- 0.71)
     2%   0.04 (0.03- 0.04)   0.19 (0.18- 0.21)   1.07 (1.02- 1.13)   0.56 (0.54- 0.68)
     5%   0.08 (0.07- 0.08)   0.46 (0.42- 0.50)   1.04 (1.00- 1.32)   0.59 (0.52- 0.66)
    10%   0.14 (0.13- 0.15)   0.90 (0.84- 1.01)   1.09 (1.01- 1.18)   0.55 (0.52- 0.66)
    25%   0.31 (0.29- 0.34)   2.20 (2.09- 2.42)   1.05 (1.01- 1.10)   0.57 (0.53- 0.74)
    50%   0.62 (0.58- 0.85)   4.42 (4.30- 4.87)   1.04 (1.02- 1.14)   0.54 (0.51- 0.75)
    end   1.19 (1.12- 1.32)   8.71 (8.18- 9.33)   1.05 (1.00- 1.12)   0.56 (0.50- 0.74)
   none   1.18 (1.13- 1.68)   8.86 (8.44-10.09)   1.07 (1.02- 1.26)   0.56 (0.53- 0.62)
[exit 0 · 14.81 s]</code></pre></div>
<figcaption>Before: from_utf8 と 1 バイトずつ版。After: 同じ 2 つに、OR でまとめる版と NEON 版を加えて、同じ実行の中で測ったもの</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rust-ascii-validation-chart-early.svg" alt="非 ASCII の位置ごとの時間（対数目盛）。1 バイトずつ版と from_utf8 は位置が後ろになるほど遅くなり、OR でまとめる版は約 1.1 µs、NEON 版は約 0.56 µs で一定"><figcaption>非 ASCII の位置と時間（対数目盛）。途中で抜ける 2 つは右肩上がり、抜けない 2 つは水平</figcaption></figure>

- OR でまとめる版（1.04〜1.19 µs）と NEON 版（0.54〜0.62 µs）は、位置によらずほぼ一定です。全部読むので当然です。
- **1 バイトずつ版より速くなるのは、非 ASCII が 10% と 25% の間より後ろにあるとき**でした（10% で 1 バイトずつ版 0.90 µs、25% で 2.20 µs、OR でまとめる版は 1.09 / 1.05 µs）。記事の「最初の数 % にあるとき以外は分岐なし版が速い」より、損をする範囲は広めです。1 バイトずつ版が記事の CPU より相対的に速いからだと考えられます。
- **from_utf8 と比べると、OR でまとめる版が速いのは「最後の 1 バイト」か「非 ASCII なし」のときだけ**でした（最後で 1.05 µs 対 1.19 µs、なしで 1.07 対 1.18）。from_utf8 は ASCII が続く部分を 2 ワード（16 バイト）ずつ飛ばす速い道を持っていて、しかも見つけた時点で抜けるので、非 ASCII が途中にある限り有利です。NEON 版でも、from_utf8 より速くなるのは 50% より後ろからでした（50% で 0.54 対 0.62 µs）。
- 追加の 2 回（下の「実行全体のばらつき」）では、この測定に標準の `is_ascii()` も入れました。こちらは 64 バイトごとに抜けるかどうかを判定するので、途中で抜ける速さと SIMD の速さの両方を持っていて、10% で 0.04 / 0.05 µs、なしでも 0.43 / 0.44 µs と、どの位置でも 5 つの中でいちばん速くなりました（録画の回には入れていないので、表と図にはありません）。
- 記事の言うとおり、「正しい入力のほうがずっと多い」使い方なら全部読む版が得で、「不正な入力が多く、しかも早めに見つかる」使い方なら途中で抜ける版が得です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:rust-ascii-validation-fig-how-measured.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-how-measured.svg" alt="計測の方法"><figcaption>関数を交互に 21 回測る方法と対照の差</figcaption></figure>
<!-- /fig -->

<!-- fig:rust-ascii-validation-fig-what-numbers-say.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-what-numbers-say.svg" alt="数字が示すこと"><figcaption>この計測から言えることと言えないこと</figcaption></figure>
<!-- /fig -->

- **方法**: 自作の計測プログラム（`crate/src/bin/bench.rs`）で、関数と入力の組み合わせごとに、まず 1 回が 10 ミリ秒以上になる繰り返し回数を決め（これが空回しも兼ねる）、その回数で 21 回測りました。5 つの関数は 1 周ごとに交互に測るので、マシンの調子のゆっくりした変化はどの関数にも同じようにかかります。入力と結果は `std::hint::black_box` に通して、コンパイラが計算を省けないようにしています。入力はずっと同じバッファなので、キャッシュに載った状態の値です（記事と同じ条件）。
- **対照**: `from_utf8` は Before と After の両方で測りました。同じ機械語なので、本来は動かないはずの数字です。13 通りの大きさで、中央値の差は −12%〜+5% でした。**この環境では、実行が違うと 1 割くらいは動く**ので、それより小さい差は意味がないと考えてください（同じ実行の中で交互に測った関数同士の比較のほうが確かです）。
- **実行全体のばらつき**: 録画とは別に、同じ条件（同じイメージ・隔離・ロック、ネットワークなし）で計測全体をもう 2 回動かしました（`repeat.py`、結果は `sandbox/out/rust-ascii-validation/repeats/`）。2 回とも、5 つの関数がそろって録画の回より速く出ました（関数と大きさの 65 通りで +1.5%〜+26.5% / +6.3%〜+28.6%、中央は +10% / +13%）（例: 1 KiB の NEON 版は 128.4 → 139.6 / 145.0 GiB/s、標準の is_ascii() の最高は 142.4 / 151.6 GiB/s）。絶対値はこのくらい動きますが、順位と比はほぼ変わりません。OR でまとめる版 ÷ from_utf8 は 1.11〜1.91 倍 / 1.10〜1.98 倍で、2 回とも 13 通りすべてで 1 を超えました。途中に非 ASCII がある測定でも、OR でまとめる版が from_utf8 に勝つのは「最後」と「なし」だけ、NEON 版が勝つのは 50% から、という境目は 3 回とも同じでした。
- **示すこと**: arm64（NEON）でも、OR でまとめる書き方は 1 バイトずつ調べる書き方より 1.7〜13.6 倍速く（中央値）、from_utf8 よりも全 13 通りで速かった。NEON で明示するとさらに速いが、標準の `is_ascii()` も同じくらい速い。
- **示さないこと**: 記事の数字との直接の比較ではありません。CPU も周波数も違い、こちらは仮想マシンの中で周波数を固定していません（Apple Silicon の高性能コアと省電力コアのどちらで動いたかも分かりません）。x86 の AVX2 は試していません。記事後半のマルチスレッド（rayon、paralight）と `std::simd`（nightly 版の Rust が必要）も試していません。また、ディスクや通信から読んだばかりのキャッシュに載っていないデータでの速さは測っていません。著者も書いているとおり、実際の使い方ではここまでの数字は出にくいはずです。

## まとめ

<!-- fig:rust-ascii-validation-fig-summary.svg -->
<figure class="diagram"><img src="../../media/rust-ascii-validation-fig-summary.svg" alt="まとめ"><figcaption>入力の傾向で変わる、得な書き方</figcaption></figure>
<!-- /fig -->

- 「途中で抜けずに全部 OR でまとめ、最後に 1 回だけ判定する」書き方は、arm64 でも 1 バイトずつ調べる書き方より大幅に速く、標準の `from_utf8()` よりも、試した 13 通りの大きさすべてで速かった（1.11〜2.00 倍）。記事の主張はこの点で別のアーキテクチャでも再現した。
- x86 の「AVX2 を有効にする」に当たるつまみは arm64 にはなく、`target-cpu=native` でも機械語は同じだった。SIMD を NEON で明示すると最高 128 GiB/s まで伸びた。
- 一方で、安定版の標準ライブラリにある `is_ascii()` が、この環境ではすでに NEON 版と同じくらい速かった。
- 途中に非 ASCII がある入力では、全部読む書き方は from_utf8 にほぼ負けた。どちらが得かは、不正な入力がどれだけ来るかで決まる。

## 再現方法

```sh
uv run digest term rust-ascii-validation          # 実行（ネットワークなし）→ 録画 → グラフ
uv run python experiments/rust-ascii-validation/repeat.py 2   # 全体をもう 2 回測る（ばらつきの確認）
cat sandbox/out/rust-ascii-validation/run.json                 # 手順ごとの出力・終了コード・時間
cat sandbox/out/rust-ascii-validation/after/results/sweep.json # 大きさごとの 21 回の中央値・最小・最大
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
