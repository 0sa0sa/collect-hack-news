+++
title = "P-521 の署名で「同じナンス」が出る: RUSTSEC-2026-0675 を ecdsa 0.17.0 と 0.17.1 で確かめた"
date = 2026-12-15
tags = ["rust", "go", "security", "cryptography", "ecdsa", "hands-on"]
summary = "Rust の ecdsa クレート 0.17.0 は、P-521 で 66 バイト以上のプリハッシュに署名するとき、規格と違うビットを署名対象の数値に使っていた。使い捨てのテスト鍵で 4 つの長さ × 1,000 件に署名すると、0.17.0 の署名は 66・72・128 バイトで Go の crypto/ecdsa に 1 件も通らず（0/1000）、最後の 7 ビットだけ違う入力 1,000 組ではすべて r が同じで s が違った（ナンスの使い回し）。修正版 0.17.1 では Go との相互検証が全長さで 1000/1000、r が重なって s が違う組は 0。64 バイト（SHA-512）は両版で 1,000 件とも同じ署名で、署名の速さに差は見えなかった。秘密鍵を取り出す計算はしていない。"
video = "ecdsa-p521-prehash-fix-explainer.mp4"
poster = "ecdsa-p521-prehash-fix-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:ecdsa-p521-prehash-fix-fig-signature-basics.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-signature-basics.svg" alt="電子署名とは"><figcaption>秘密鍵で署名し、公開鍵で確かめる。署名は r と s の組</figcaption></figure>
<!-- /fig -->

<!-- fig:ecdsa-p521-prehash-fix-fig-p521-extra-bits.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-p521-extra-bits.svg" alt="521ビットの余り"><figcaption>521 ビットを 66 バイトに入れると 7 ビット余る</figcaption></figure>
<!-- /fig -->

この記事は、暗号や Rust に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**電子署名と ECDSA。** 電子署名は、「このデータはこの秘密鍵の持ち主が認めたもので、途中で書き換えられていない」ことを、対になる公開鍵で誰でも確かめられるようにする仕組みです。ECDSA は楕円曲線という数学の道具を使う代表的な署名方式で、署名は `r` と `s` という 2 つの大きな整数の組です。署名する側は秘密鍵を、確かめる（検証する）側は公開鍵を使います。

**P-521。** ECDSA は使う曲線を選べます。P-256・P-384・P-521 は米国の標準（NIST）が決めた曲線で、数字はおおよその鍵の大きさ（ビット数）です。P-521 の「位数」（署名の計算で使う整数の範囲）は 521 ビットで、**8 の倍数ではありません**。521 ビットを入れるには 66 バイト（528 ビット）が必要で、7 ビット余ります。今回の問題はこの「余り」から起きています。

**ハッシュとプリハッシュ。** 署名するときは、データそのものではなく、データをハッシュ関数（SHA-512 など）で短い固定長の値にしたものに署名します。ハッシュ計算を署名ライブラリの外で先に済ませ、その結果（プリハッシュ）だけを渡して署名させる使い方もあります。SHA-512 の出力は 64 バイトですが、SHAKE256 のように長さを選べるハッシュを使うと、66 バイト以上のプリハッシュもあり得ます。

**ハッシュから整数へ（bits2int）。** ハッシュは整数として計算に使います。ハッシュが位数より長いときは、規格（FIPS 186-5、SEC1、RFC 6979）では **左端（先頭）から 521 ビット** を取ると決まっています。

**ナンスと RFC 6979。** ECDSA は署名のたびに、秘密の使い捨ての数 `k`（ナンス）を使います。`r` は `k` から決まるので、**`k` が同じなら `r` も同じ**になります。昔は乱数で `k` を作っていましたが、乱数が壊れていると事故になるので、RFC 6979 は「秘密鍵とハッシュから `k` を決まった手順で作る」方式（決定的署名）を定めています。同じ鍵・同じハッシュなら毎回同じ署名になります。ナンスは絶対に使い回してはいけない値で、**違うデータへの 2 つの署名で `k` が同じだと、秘密鍵が計算できてしまう**ことが知られています。

**Rust・クレート・Cargo.lock。** Rust は実行前に `cargo build` で機械語のプログラムにコンパイルする言語です。外部のライブラリは「クレート」と呼ばれ、crates.io から取ってきます。`Cargo.lock` はどのクレートのどの版を使うかを固定するファイルで、今回はこれで「問題のある版」と「直った版」を正確に選びました。「取り下げ（yank）」は、crates.io が新しいプロジェクトにその版を選ばせないようにする印です（すでに `Cargo.lock` で固定していれば使えます）。

## 何を試したか

<!-- fig:ecdsa-p521-prehash-fix-fig-wrong-bits.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-wrong-bits.svg" alt="取る場所がずれていた"><figcaption>0.17.0 はナンスと署名する整数で、使うビットの場所が違う</figcaption></figure>
<!-- /fig -->

<!-- fig:ecdsa-p521-prehash-fix-fig-the-fix.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-the-fix.svg" alt="修正版で変えたこと"><figcaption>0.17.1 は 7 ビット右にずらし、左端の 521 ビットを残す</figcaption></figure>
<!-- /fig -->

2026-12-14 に Lobsters に載った [RUSTSEC-2026-0675: ecdsa: P-521 prehash signing reuses the RFC 6979 nonce and discloses the private key](https://rustsec.org/advisories/RUSTSEC-2026-0675.html)（[Lobsters のスレッド](https://lobste.rs/s/noud6m/rustsec_2026_0675_ecdsa_p_521_prehash)）は、Rust の暗号ライブラリ集 RustCrypto の `ecdsa` クレートについての勧告です（CVSS 7.4）。要点は次のとおりです。

- 対象は `ecdsa` 0.17.0-rc.23〜0.17.0（どちらも取り下げ済み）。0.17.1 で修正。P-521 用の `p521` クレートは 0.14.1 で 0.17.1 を必須にした
- P-521 で **66 バイト以上のプリハッシュ** に署名すると、署名する整数を「先頭の 66 バイトの **下位** 521 ビット」で作っていた。規格は「**左端の** 521 ビット」。一方、ナンス `k` を作る RFC 6979 の部分は規格どおり左端を使っていた
- そのため、左端 521 ビットが同じで最後の 7 ビットだけ違う 2 つのプリハッシュに決定的に署名すると、`k`（したがって `r`）は同じなのに、署名する整数だけが違う、という組ができる
- 規格に沿った他の実装とは、66 バイト以上のプリハッシュで署名を検証し合えない
- 64 バイト以下（SHA-512 を含む）は影響なし。P-256・P-384・secp256k1 のような位数が 8 の倍数の曲線も影響なし

勧告によれば、この結果、攻撃者が長いプリハッシュへの署名を 1 回させることができ、以前の 66 バイトのプリハッシュへの署名を知っていれば、その 2 つの署名から P-521 の秘密鍵を求められます。勧告は 0.17.1（または `p521` 0.14.1）への更新に加えて、該当する使い方をした鍵の交換を求めています。

修正（[RustCrypto/signatures#1451](https://github.com/RustCrypto/signatures/pull/1451)、報告は [#1450](https://github.com/RustCrypto/signatures/issues/1450)）は、署名する整数を作る関数を `bits2scalar` に分けて、左端のビットを取るようにしたものです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">// ecdsa 0.17.0 src/hazmat.rs（sign_prehashed の中）
    // Reduce message hash into an element of the scalar field for `C`.
    let z = bytes2scalar::&lt;C&gt;(z);

// bytes2scalar: 先頭 n_bytes バイトに切り、from_be_slice_truncated(bytes, n_bits)。
// crypto-bigint の *_truncated は「下位」 n_bits ビットを残す
// → P-521 では 66 バイト（528 ビット）のうち先頭 7 ビットが捨てられる</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">// ecdsa 0.17.1 src/hazmat.rs
    let z = bits2scalar::&lt;C&gt;(z);

/// Interpret the leftmost `n_bits` bits of `bytes` as a big endian integer.
fn bits2uint&lt;U: Encoding + ShrAssign&lt;usize&gt;&gt;(bytes: &amp;[u8], n_bits: u32) -&gt; U {
    let n_bytes = usize::try_from(n_bits.div_ceil(8)).expect(&quot;overflow&quot;);
    let bytes = &amp;bytes[..bytes.len().min(n_bytes)];
    let mut uint = U::from_be_slice_truncated(bytes, n_bits.next_multiple_of(8));

    // Drop the excess low bits when `n_bits` is not a multiple of 8 (e.g. P-521)
    if bytes.len() == n_bytes {
        uint &gt;&gt;= usize::try_from(n_bits.next_multiple_of(8) - n_bits).expect(&quot;overflow&quot;);
    }

    uint
}</code></pre></div>
<figcaption>Before: 0.17.0 の署名で使う整数の作り方（日本語のコメントは筆者の補足）。After: 0.17.1。66 バイトに切ってから 7 ビット右にずらし、左端の 521 ビットだけを残す。検証（verify_prehashed）と公開鍵の復元にも同じ関数を使うようになった</figcaption>
</figure>

この記事では、勧告が言う 2 つの症状、(1) 規格どおりの別の実装と署名が通じない、(2) 違う入力なのに `r` が同じで `s` が違う署名ができる、が実際に起きるか、そして 0.17.1 で消えるかを、手元で生成した使い捨ての鍵だけを使って数えました。

| | Before | After |
|---|---|---|
| クレート | `ecdsa` 0.17.0 + `p521` 0.14.0（取り下げ済み） | `ecdsa` 0.17.1 + `p521` 0.14.1 |
| ソース | 同じ `src/main.rs`（`p521lab`） | 同じ |
| 鍵 | 固定の種から作った使い捨ての P-521 鍵（両側で同じ） | 同じ |
| 入力 | 種を固定した乱数のプリハッシュ（両側で同じ） | 同じ |

指標は 4 つです。(1) Go の標準ライブラリ `crypto/ecdsa` による検証の成功率（64・66・72・128 バイト × 各 1,000 件、Rust → Go と Go → Rust の両方向）、(2) 違うプリハッシュの組 1,000 組で「`r` が同じで `s` が違う」組の数（勧告の条件の組と、対照 2 種）、(3) 0.17.0 と 0.17.1 で署名がまったく同じになる割合（長さごと 1,000 件）、(4) 署名 1 回の時間（各 100 回、さらに全体を 10 回繰り返し）。

## なぜ選んだか

この日の収集データでは fit スコア 0.228 と低く、興味トピックにも当たっていません。それでも選んだのは、勧告が「影響する版」「直した版」「影響する入力の長さ」をはっきり書いていて、同じ入力で両方の版を走らせれば、主張をそのまま数で確かめられるからです。依存はすべて crates.io の公開クレートで、Go の標準ライブラリという独立した実装を「規格どおりの答え」として使えます。

一方で、これは秘密鍵が漏れる種類の脆弱性なので、どこまで手を動かすかを先に決めました（次の節）。評価指標は手順書（triage）の案をほぼそのまま使い、2 点を足しました。Go → Rust の逆方向の検証（直ったのは署名だけでなく検証側もだと確かめるため）と、「67 バイト目以降だけ違う組」という対照です。後者は、`r` が同じになること自体は異常ではない（同じ整数に署名すれば同じ署名になる）ことを示すためのものです。

## 環境（サンドボックス）

すべて `uv run digest term ecdsa-p521-prehash-fix` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）。Rust 1.100.1、Go 1.27.5、`aarch64`（Apple Silicon の Mac 上の Docker Desktop の仮想マシン）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: クレートを取ってくる `[fetch]` の段階（`cargo fetch --locked`）だけ開け、ビルドとすべての手順は `--network none` です。`Cargo.lock` で `ecdsa` 0.17.0 / 0.17.1、`p521` 0.14.0 / 0.14.1、`rfc6979` 0.6.0 などを固定しています（両側の `Cargo.lock` の違いは `ecdsa` と `p521` の 2 行だけ）。取り下げ済みの 0.17.0 は `cargo update --precise` で選びました。Go 側は標準ライブラリだけで、外部モジュールはありません。
- 安全性の確認（実行前）: 勧告本文と、報告（#1450）・修正（#1451）の差分を読みました。動かすのは自分のコンテナの中で作った使い捨ての鍵への署名と検証だけで、他人のシステムや鍵には触れません。ビルド時にネットからコードを取ってきて実行するクレートもありません。
- **どこで線を引いたか**: 示すのは「Go に通らない」「`r` が同じで `s` が違う」という症状の **件数** までです。2 つの署名から秘密鍵を計算する式やコードは、書いてもいないし動かしてもいません。プログラムは秘密鍵も署名の全体も画面に出さず（例として出すのは `r` と `s` の先頭 8 バイトだけ）、署名ファイルは記録に残していません。勧告に書かれている以上の手順は、この記事にはありません。

## コードの Before / After

<!-- fig:ecdsa-p521-prehash-fix-fig-experiment-plan.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-experiment-plan.svg" alt="試した手順"><figcaption>同じ鍵と入力で、版だけを変えて 4 つの点を比べる</figcaption></figure>
<!-- /fig -->

Before と After は同じソース（`experiments/ecdsa-p521-prehash-fix/src/main.rs`）で、違うのは `Cargo.toml` で固定した版だけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-toml">[dependencies]
ecdsa = { version = &quot;=0.17.0&quot;, default-features = false }
p521 = { version = &quot;=0.14.0&quot;, default-features = false, features = [&quot;ecdsa&quot;] }</code></pre></div>
<div class="compare-after"><pre><code class="language-toml">[dependencies]
ecdsa = { version = &quot;=0.17.1&quot;, default-features = false }
p521 = { version = &quot;=0.14.1&quot;, default-features = false, features = [&quot;ecdsa&quot;] }</code></pre></div>
<figcaption>before/Cargo.toml と after/Cargo.toml の依存（12〜14 行）。= で版を完全に固定している</figcaption>
</figure>

`p521lab` は次のことをする小さなプログラムです。

- `sanity`: RFC 6979 の付録 A.2.7 にある P-521 + SHA-512 のテストベクタ（RFC に公開されているテスト用の鍵とメッセージ "sample"）で、決まった署名が出るか。使い捨ての鍵で署名して検証できるか、1 ビット変えた入力が拒否されるか、同じ入力で同じ署名になるか。1 つでも外れたら `SANITY FAIL` を出して終了コード 1 で止まります。
- `sign`: 固定の種から作った使い捨ての鍵で、64・66・72・128 バイトのプリハッシュ各 1,000 件に `sign_prehash`（決定的署名）で署名し、Go に渡すファイルに書きます。
- `verify`: Go が作った署名を `verify_prehash` で検証します。
- `pairs`: 違うプリハッシュの組 1,000 組ずつに署名し、`r` と `s` が一致したかを数えるだけです。
- `bench`: 署名 1 回の時間を測ります。

Go 側の `gocheck` は、`crypto/ecdsa` の `Verify` と `Sign` を呼ぶだけです。Go の実装は長いハッシュの左端のビットを使う（規格どおりの）実装なので、ここでは「規格どおりの相手」の役をしてもらいます。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです。どちらも 7 手順（版の確認 → コンパイル → 健全性チェック → Rust の署名を Go で検証 → Go の署名を Rust で検証 → `r` の重なりを数える → 時間を測る）で、After には「0.17.0 と同じ署名か比べる」手順が 1 つ増えています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/ecdsa-p521-prehash-fix-term-before.mp4" poster="../../media/ecdsa-p521-prehash-fix-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/ecdsa-p521-prehash-fix-term-after.mp4" poster="../../media/ecdsa-p521-prehash-fix-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 69 秒）、右が After（約 75 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 51 秒）。同じ録画に、いまどの手順を実行していて、出力のどの表（「Go accepted」の列や、`r` の重なりを数えた表の 1 行目）を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/ecdsa-p521-prehash-fix-demo.mp4" poster="../../media/ecdsa-p521-prehash-fix-demo.jpg" width="100%"></video>

## 結果の Before / After

### 健全性チェック

まず、両方の版が「ふつうの ECDSA」として正しく動くことを確かめました。RFC 6979 のテストベクタは SHA-512（64 バイト）なので、両方の版で一致するはずで、実際に一致しました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ cargo --version &amp;&amp; go version &amp;&amp; grep -A1 -E &#x27;name = &quot;(ecdsa|p521|rfc6979)&quot;&#x27; Cargo.lock | grep -v -- --
cargo 1.100.1 (3acc79c0c 2026-11-05)
go version go1.27.5 linux/arm64
name = &quot;ecdsa&quot;
version = &quot;0.17.0&quot;
name = &quot;p521&quot;
version = &quot;0.14.0&quot;
name = &quot;rfc6979&quot;
version = &quot;0.6.0&quot;
[exit 0 · 0.02 s]

$ target/release/p521lab sanity
RFC 6979 A.2.7 (SHA-512, &quot;sample&quot;) signature matches: PASS
sign then verify (64 B): PASS
flipped bit rejected:     PASS
deterministic (same in, same sig): PASS
SANITY OK
[exit 0 · 0.01 s]</code></pre></div>
<div class="compare-after"><pre><code>$ cargo --version &amp;&amp; go version &amp;&amp; grep -A1 -E &#x27;name = &quot;(ecdsa|p521|rfc6979)&quot;&#x27; Cargo.lock | grep -v -- --
cargo 1.100.1 (3acc79c0c 2026-11-05)
go version go1.27.5 linux/arm64
name = &quot;ecdsa&quot;
version = &quot;0.17.1&quot;
name = &quot;p521&quot;
version = &quot;0.14.1&quot;
name = &quot;rfc6979&quot;
version = &quot;0.6.0&quot;
[exit 0 · 0.01 s]

$ target/release/p521lab sanity
RFC 6979 A.2.7 (SHA-512, &quot;sample&quot;) signature matches: PASS
sign then verify (64 B): PASS
flipped bit rejected:     PASS
deterministic (same in, same sig): PASS
SANITY OK
[exit 0 · 0.01 s]</code></pre></div>
<figcaption>固定した版の確認と健全性チェック。自分のライブラリで署名して自分で検証する限り、0.17.0 でも問題は見えない</figcaption>
</figure>

### 規格どおりの実装と通じるか（Rust → Go、Go → Rust）

<!-- fig:ecdsa-p521-prehash-fix-fig-interop-result.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-interop-result.svg" alt="自分のテストでは見えない"><figcaption>自分同士では全部通り、Go と突き合わせて初めて差が出る</figcaption></figure>
<!-- /fig -->

同じ鍵・同じ 4,000 件の入力に署名し、Go の `crypto/ecdsa` で検証しました。逆に、Go が自分の使い捨て鍵で署名した 4,000 件を Rust で検証しました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/p521lab sign results &amp;&amp; ../gocheck/bin/gocheck verify results/pub.hex results/sigs.tsv results/go-verify.json
 bytes   signed  verify (this lib)
    64     1000          1000/1000
    66     1000          1000/1000
    72     1000          1000/1000
   128     1000          1000/1000
wrote results/sigs.tsv (4000 signatures) and results/pub.hex
 bytes    Go accepted
    64      1000/1000  (100.0%)
    66         0/1000  (0.0%)
    72         0/1000  (0.0%)
   128         0/1000  (0.0%)
[exit 0 · 8.40 s]

$ ../gocheck/bin/gocheck sign results/go-sigs.tsv &amp;&amp; target/release/p521lab verify results/go-sigs.tsv results/rust-verify.json
Go signed 4000 prehashes (64/66/72/128 B x 1000) -&gt; results/go-sigs.tsv
 bytes       accepted
    64      1000/1000  (100.0%)
    66         0/1000  (0.0%)
    72         0/1000  (0.0%)
   128         0/1000  (0.0%)
[exit 0 · 3.23 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/p521lab sign results &amp;&amp; ../gocheck/bin/gocheck verify results/pub.hex results/sigs.tsv results/go-verify.json
 bytes   signed  verify (this lib)
    64     1000          1000/1000
    66     1000          1000/1000
    72     1000          1000/1000
   128     1000          1000/1000
wrote results/sigs.tsv (4000 signatures) and results/pub.hex
 bytes    Go accepted
    64      1000/1000  (100.0%)
    66      1000/1000  (100.0%)
    72      1000/1000  (100.0%)
   128      1000/1000  (100.0%)
[exit 0 · 8.15 s]

$ ../gocheck/bin/gocheck sign results/go-sigs.tsv &amp;&amp; target/release/p521lab verify results/go-sigs.tsv results/rust-verify.json
Go signed 4000 prehashes (64/66/72/128 B x 1000) -&gt; results/go-sigs.tsv
 bytes       accepted
    64      1000/1000  (100.0%)
    66      1000/1000  (100.0%)
    72      1000/1000  (100.0%)
   128      1000/1000  (100.0%)
[exit 0 · 3.32 s]</code></pre></div>
<figcaption>Before: 0.17.0 は自分の署名を自分では 4,000 件すべて検証できるのに、66 バイト以上では Go と互いに 1 件も通じない。After: 0.17.1 は両方向とも全長さで 1000/1000</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-chart-interop.svg" alt="長さ 64・66・72・128 バイトごとの受け入れ率。0.17.0 は 64 バイトだけ 100% で、66 バイト以上は Rust→Go、Go→Rust とも 0%。0.17.1 はすべて 100%"><figcaption>ほかの実装と話が通じるか。橙が 0.17.0、青が 0.17.1。各棒 1,000 件</figcaption></figure>

| プリハッシュの長さ | 0.17.0 の署名を Go が検証 | 0.17.1 の署名を Go が検証 | Go の署名を 0.17.0 が検証 | Go の署名を 0.17.1 が検証 |
|---|---|---|---|---|
| 64 B（SHA-512） | 1000/1000 | 1000/1000 | 1000/1000 | 1000/1000 |
| 66 B | 0/1000 | 1000/1000 | 0/1000 | 1000/1000 |
| 72 B | 0/1000 | 1000/1000 | 0/1000 | 1000/1000 |
| 128 B | 0/1000 | 1000/1000 | 0/1000 | 1000/1000 |

0.17.0 は署名と検証の両方で同じ「下位のビット」を使うので、自分同士なら 100% 通ります。**自分の中でテストしているだけでは気づけない**種類の誤りで、別の実装と突き合わせて初めて見えます。境目は勧告のとおり 64 と 66 バイトの間でした（65 バイトは今回試していません）。

### 違う入力で、同じ r が出るか

<!-- fig:ecdsa-p521-prehash-fix-fig-pairs-meaning.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-pairs-meaning.svg" alt="rの一致が示すこと"><figcaption>危ないのは r の一致だけでなく、s が違うこと</figcaption></figure>
<!-- /fig -->

1,000 組ずつ、3 種類の「違うプリハッシュの組」に署名して、2 つの署名の `r` と `s` を比べました。

- **勧告の条件**: 66 バイトの乱数と、その最後の 1 バイトの下位 7 ビットだけを変えたもの。規格の「左端 521 ビット」は同じで、0.17.0 の「下位 521 ビット」は違う
- **対照 1**: 72 バイトの乱数と、67〜72 バイト目のどこか 1 バイトだけを変えたもの。どちらの版でも、先頭 66 バイトより後ろは使われない
- **対照 2**: 無関係な 66 バイトの乱数どうし

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/p521lab pairs results/pairs.json
1,000 pairs of different prehashes              r same,    r same,        r
                                              s differs     s same  differs
66 B, differ only in last 7 bits (advisory)        1000          0        0
  e.g. r 00aa0501e7417493.. / 00aa0501e7417493..  s 00601d526fab44fc.. / 013023880da5b4e5..
72 B, differ only after byte 66 (control)             0       1000        0
  e.g. r 00a8c60ba64eed94.. / 00a8c60ba64eed94..  s 002909b0d9c70531.. / 002909b0d9c70531..
66 B, independent random (control)                    0          0     1000
  e.g. r 004f955df15a54e5.. / 000b65371badff3d..  s 001a7df3a172a3b6.. / 00a4ed139b95dfd5..
[exit 0 · 2.56 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/p521lab pairs results/pairs.json
1,000 pairs of different prehashes              r same,    r same,        r
                                              s differs     s same  differs
66 B, differ only in last 7 bits (advisory)           0       1000        0
  e.g. r 00aa0501e7417493.. / 00aa0501e7417493..  s 019f815585763ad4.. / 019f815585763ad4..
72 B, differ only after byte 66 (control)             0       1000        0
  e.g. r 00a8c60ba64eed94.. / 00a8c60ba64eed94..  s 01492c00907be151.. / 01492c00907be151..
66 B, independent random (control)                    0          0     1000
  e.g. r 004f955df15a54e5.. / 000b65371badff3d..  s 008b102a3d3b3d5b.. / 000800bb488282ce..
[exit 0 · 2.60 s]</code></pre></div>
<figcaption>Before: 勧告の条件の 1,000 組すべてで r が同じなのに s が違う。After: 同じ 1,000 組は署名がまるごと同じになる（同じ整数に署名しているので正しい）。例の行は最初の 1 組の r と s の先頭 8 バイトだけ</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-chart-pairs.svg" alt="3 種類の組それぞれ 1,000 組の内訳。勧告の条件では 0.17.0 が 1,000 組とも r が同じで s が違い、0.17.1 は 1,000 組とも署名がまるごと同じ。対照の 2 種類は両版で同じ内訳"><figcaption>違う入力 1,000 組で、r が重なった数。赤が「r が同じで s が違う」（ナンスの使い回し）</figcaption></figure>

| 組の種類（各 1,000 組） | 版 | r が同じで s が違う | 署名がまるごと同じ | r が違う |
|---|---|---|---|---|
| 66 B・最後の 7 ビットだけ違う（勧告の条件） | 0.17.0 | **1000** | 0 | 0 |
| | 0.17.1 | **0** | 1000 | 0 |
| 72 B・67 バイト目以降だけ違う（対照） | 0.17.0 | 0 | 1000 | 0 |
| | 0.17.1 | 0 | 1000 | 0 |
| 66 B・無関係な乱数（対照） | 0.17.0 | 0 | 0 | 1000 |
| | 0.17.1 | 0 | 0 | 1000 |

`r` が同じということは、2 つの署名で同じナンス `k` が使われたということです。0.17.0 では、それが「違う整数への署名」で起きています。「はじめに読む前提」で書いたとおり、これはナンスの使い回しそのもので、勧告が秘密鍵の漏えいにつながると言っている状態です。この記事では、ここから先（鍵を求める計算）には進んでいません。

0.17.1 では同じ 1,000 組が「まるごと同じ署名」になりました。規格では 2 つの入力は同じ整数（左端 521 ビット）を表すので、同じ署名になるのが正しい動きです。対照の 2 種類は両方の版で同じ内訳で、`r` の一致が「でたらめに起きる」ものではなく、入力の作り方どおりに起きていることが分かります。

### 0.17.0 と 0.17.1 で、署名は同じか

<!-- fig:ecdsa-p521-prehash-fix-fig-compat-and-speed.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-compat-and-speed.svg" alt="更新の影響は?"><figcaption>64 バイトの署名は版が変わっても同じで、速さにも差は見えない</figcaption></figure>
<!-- /fig -->

同じ鍵・同じ入力で作った署名を、版の間で 1 件ずつ比べました。After の最後の手順は、ここまでの結果の筋が通っているか（両側で入力と鍵が同じか、64 バイトは両版で通るか、対照が想定どおりか）も確かめていて、外れたら `SANITY FAIL` で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ cargo build --release --offline --locked &amp;&amp; (cd ../gocheck &amp;&amp; go build -o bin/gocheck .) &amp;&amp; ls ../gocheck/bin target/release/p521lab
   Compiling subtle v2.6.1
   Compiling zeroize v1.9.2
   Compiling typenum v1.20.1
   Compiling rand_core v0.10.1
   Compiling cmov v0.5.4
   Compiling ctutils v0.4.9
   Compiling const-oid v0.10.3
   Compiling hybrid-array v0.4.16
   Compiling autocfg v1.5.2
   Compiling num-traits v0.2.19
   Compiling crypto-common v0.2.2
   Compiling block-buffer v0.12.2
   Compiling digest v0.11.3
   Compiling cpubits v0.1.1
   Compiling crypto-bigint v0.7.12
   Compiling ff v0.14.0
   Compiling group v0.14.0
   Compiling der v0.8.3
   Compiling base16ct v1.0.0
   Compiling libc v0.2.191
   Compiling sec1 v0.8.1
   Compiling cpufeatures v0.3.2
   Compiling elliptic-curve v0.14.3
   Compiling primefield v0.14.0
   Compiling hmac v0.13.0
   Compiling rfc6979 v0.6.0
   Compiling wnaf v0.14.1
   Compiling signature v3.0.0
   Compiling cfg-if v1.0.5
   Compiling ecdsa v0.17.0
   Compiling sha2 v0.11.3
   Compiling primeorder v0.14.0
   Compiling p521 v0.14.0
   Compiling p521lab v0.1.0 (/tmp/ws-before/before)
    Finished `release` profile [optimized] target(s) in 6.15s
target/release/p521lab

../gocheck/bin:
gocheck
[exit 0 · 6.37 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../compare.py /tmp/ws-before/before/results results results/compare.json
 bytes   identical 0.17.0 vs 0.17.1
    64                  1000/1000  (100.0%)
    66                     0/1000  (0.0%)
    72                     0/1000  (0.0%)
   128                     0/1000  (0.0%)
SANITY OK: same inputs and key on both sides, 64 B untouched, controls as expected
[exit 0 · 0.03 s]</code></pre></div>
<figcaption>Before: 0.17.0 のビルド（自分を除いて 33 個のクレートをコンパイルし、6 秒ほど）。After: 版の間の比較と全体の健全性チェック。64 バイトは 1,000 件すべて同じ署名、66 バイト以上は 1 件も同じにならない</figcaption>
</figure>

64 バイト（SHA-512 の長さ）の署名は 1,000 件すべて 0.17.0 と同じで、**ふつうの使い方の人にとって、更新で署名が変わることはありません**。66 バイト以上ではすべて変わります。勧告が「更新の前後で同じ長いプリハッシュに同じ鍵で署名し直さないこと」と注意しているのはこのためです（版の間で `k` は同じで、署名する整数だけが変わる組になります）。

### 署名の速さ

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ target/release/p521lab bench results/bench.json
sign_prehash, microseconds per call, 100 samples after 10 warm-up
 bytes     median        min        max
    64      402.5      355.8      670.7
    66      401.4      360.6      601.2
[exit 0 · 0.09 s]</code></pre></div>
<div class="compare-after"><pre><code>$ target/release/p521lab bench results/bench.json
sign_prehash, microseconds per call, 100 samples after 10 warm-up
 bytes     median        min        max
    64      395.0      343.5      712.8
    66      398.0      343.5      592.8
[exit 0 · 0.09 s]</code></pre></div>
<figcaption>署名 1 回の時間。空回し 10 回のあと、64 バイトと 66 バイトを交互に 100 回ずつ</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-chart-bench.svg" alt="署名 1 回の時間の 100 個の点と中央値。0.17.0 は 64 バイト 402.5、66 バイト 401.4 マイクロ秒、0.17.1 は 395.0 と 398.0 マイクロ秒。点の広がりは大きく重なっている"><figcaption>署名 1 回の時間（録画した回）。点は 1 回ずつ、縦線は中央値</figcaption></figure>

録画した回では、0.17.0 と 0.17.1 の中央値の差は 64 バイトで 1.9%、66 バイトで 0.8% で、100 回の最小〜最大は大きく重なっています。1 回の実行だけでは決められないので、別のコンテナでビルドからやり直して全体を 10 回測りました（`repeat.py`、2 つの版を測る順番は 1 回ごとに入れ替え、結果は `sandbox/out/ecdsa-p521-prehash-fix/repeats/`）。

| 版・長さ | 10 回の中央値の中央値（µs） | 10 回の中央値の最小〜最大（µs） |
|---|---|---|
| 0.17.0・64 B | 340.7 | 334.5〜518.8 |
| 0.17.0・66 B | 342.3 | 336.3〜516.5 |
| 0.17.1・64 B | 344.5 | 337.4〜527.3 |
| 0.17.1・66 B | 343.8 | 333.8〜519.6 |

66 バイトでの「0.17.1 ÷ 0.17.0」は、同じ回の中で比べると 0.980〜1.127 倍で、10 回のうち 9 回は ±2.2% 以内でした（外れた 1 回は 8 回目で、この回は 0.17.1 の 64 バイト・66 バイトがそろって約 395 µs と遅く出ています）。1 回目は両方の版がそろって約 520 µs で、マシン全体の調子で絶対値は 5 割ほど動きます。録画した回（約 400 µs）もその途中にあたります。**修正で署名が遅くなった、あるいは速くなったとは言えません**。修正で増えたのはビットを 7 つずらす処理 1 回だけで、署名全体（数百マイクロ秒）から見れば無視できる大きさなので、これは予想どおりです。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:ecdsa-p521-prehash-fix-fig-limits.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-limits.svg" alt="数字が示さないこと"><figcaption>確かめたのは症状の件数まで。鍵の漏えいは勧告に頼っている</figcaption></figure>
<!-- /fig -->

- **方法（件数）**: 鍵も入力も、種を固定した自作の擬似乱数（SplitMix64）から作るので、Before と After はまったく同じ鍵・同じ入力に署名しています（After の最後の手順で確かめています）。Go 側の署名だけは `crypto/rand` の鍵と乱数を使うので回ごとに違いますが、結果は 0/1000 か 1000/1000 のどちらかでした。件数の測定に時間のばらつきは関係しません。
- **方法（時間）**: `std::time::Instant` で 1 回ずつ測り、`std::hint::black_box` でコンパイラが計算を省けないようにしています。1 回の実行で空回し 10 回 + 100 回、さらに別のコンテナで全体を 10 回繰り返しました。CPU 2 個分、周波数は固定していません。測定中はほかの実験と重ならないよう、マシン全体のロックを取っています。
- **示すこと**: 勧告の 2 つの症状は、勧告が言う条件（P-521、66 バイト以上、決定的署名）で、言うとおりの形で出た。0.17.1 + `p521` 0.14.1 では、どちらも出なくなった。64 バイトの署名は版の間で変わらず、速さにも差は見えない。
- **示さないこと**: 秘密鍵が実際に求められるかは確かめていません（意図して確かめていません。勧告と、ナンスの使い回しの一般的な性質に頼っています）。65 バイトのプリハッシュ、0.17.0 より前の候補版（勧告では rc.23 から影響）、乱数でナンスを作る署名（勧告では使い回しは起きないが、長いプリハッシュでは違う整数に署名する）、公開鍵の復元（`recover_from_prehash`、これも修正された）は試していません。Go 以外の実装（OpenSSL など）とは突き合わせていません。速さは、署名する整数を作る部分が署名全体（数百マイクロ秒）のごく一部なので、差が出ないのは予想どおりで、それ以上のことは言えません。

## まとめ

<!-- fig:ecdsa-p521-prehash-fix-fig-summary.svg -->
<figure class="diagram"><img src="../../media/ecdsa-p521-prehash-fix-fig-summary.svg" alt="まとめ"><figcaption>渡す値の長さで変わる対応。66 バイト以上は鍵の交換も必要</figcaption></figure>
<!-- /fig -->

- `ecdsa` 0.17.0 + `p521` 0.14.0 では、P-521 で 66 バイト以上のプリハッシュに署名すると、規格どおりの実装（Go の `crypto/ecdsa`）と両方向で 1 件も通じなかった（各 0/1000）。自分同士の署名・検証は 100% 通るので、自分の中のテストでは気づけない。
- 最後の 7 ビットだけ違う 1,000 組では、0.17.0 はすべて「`r` が同じで `s` が違う」署名を作った。これは勧告が秘密鍵の漏えいにつながると言うナンスの使い回しで、0.17.1 では 0 組になった。
- 64 バイト（SHA-512）の署名は両版で 1,000 件とも同じで、署名の速さにも差は見えなかった。SHA-512 で P-521 を使っているだけなら、更新で困ることはないはず。
- 長いプリハッシュで P-521 の決定的署名を使っていたなら、0.17.1 への更新だけでなく、勧告どおり鍵の交換が必要。

## 再現方法

```sh
uv run digest term ecdsa-p521-prehash-fix                          # crates を取得 → ネットワークなしで実行 → 録画 → グラフ
uv run python experiments/ecdsa-p521-prehash-fix/repeat.py 10      # 署名の時間を、コンテナごと 10 回測り直す
cat sandbox/out/ecdsa-p521-prehash-fix/run.json                     # 手順ごとの出力・終了コード・時間
cat sandbox/out/ecdsa-p521-prehash-fix/after/results/compare.json   # 版の間の比較と健全性チェックの結果
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
