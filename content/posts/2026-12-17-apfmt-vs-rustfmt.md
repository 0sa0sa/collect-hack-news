+++
title = "Rust の整形ツール apfmt は rustfmt とどう違うか: コメント 50 例と公開コード 29 万行で比べた"
date = 2026-12-17
tags = ["rust", "formatter", "rustfmt", "cli", "benchmark", "hands-on"]
summary = "Rust の整形ツールを一から作った apfmt を、公式の rustfmt と同じコードで比べた。コメントを変わった位置に置いた自作の 50 例では、rustfmt は 13 例でコメントを消し、17 例で整形せずに元の書き方のまま出力した。どちらも警告はなかった。apfmt は 50 例すべてを整形し、コメントも全部残した。一方、ripgrep・serde・tokio の 1,124 ファイルではどちらもコメントを 1 つも失わず、整形後の行数の差は 0.05% だった。速度は 2 CPU の環境だと 3 つのうち 2 つで apfmt のほうが遅く、cargo fmt の約 1.6 倍の時間がかかった。"
video = "apfmt-vs-rustfmt-explainer.mp4"
poster = "apfmt-vs-rustfmt-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:apfmt-vs-rustfmt-fig-rust-and-cargo.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-rust-and-cargo.svg" alt="Rust とコンパイル"><figcaption>Rust のコードが機械語になって動くまでの流れ</figcaption></figure>
<!-- /fig -->

<!-- fig:apfmt-vs-rustfmt-fig-what-is-formatter.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-what-is-formatter.svg" alt="整形ツールの役割"><figcaption>整形ツールは意味を変えずに見た目をそろえる</figcaption></figure>
<!-- /fig -->

この記事は、Rust を書いたことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Rust とコンパイル。** Rust はコンパイル言語です。書いたソースコードを、コンパイラー（`rustc`）で機械語のプログラムに変換してから実行します。普段は、ビルドや依存ライブラリの管理をまとめて行う `cargo` というコマンドを使います。Rust のライブラリやプログラムの単位を「クレート」と呼びます。

**整形ツール（フォーマッター）。** 空白や改行の入れ方は、ほとんどの場合プログラムの意味に影響しません。そこで、見た目を機械的にそろえる道具が整形ツールです。チームの全員が同じツールを使えば、書き方の好みで議論せずに済み、変更の差分にも本質的な違いだけが残ります。Rust では公式の `rustfmt` が標準で、`cargo fmt` と打つとプロジェクト全体が整形されます。

**行幅。** 1 行の長さの上限です。rustfmt の既定は 100 文字で、収まらない文は途中で改行します。どこで改行するかには何通りもの選び方があり、ここがツールごとの差になります。

**整形ツールがしてはいけないこと。** 見た目を直す道具なので、コードの意味を変えてはいけません。人が書いたコメントを消すのも困ります。コメントは実行結果に影響しないため、消えてもコンパイルは通り、テストも成功します。差分を読まない限り気づけません。

**べき等。** 同じ操作を 2 回しても、1 回のときと結果が変わらない性質です。整形ツールがべき等でないと、整形するたびに差分が出てしまいます。

**トークン。** ソースコードを、名前・数・記号などの最小単位に切り分けたものです。空白と改行の違いは、トークンの並びには現れません。整形の前後でトークンの並びを比べれば、コードの中身が変わっていないかを調べられます。

## 何を試したか

<!-- fig:apfmt-vs-rustfmt-fig-how-tested.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-how-tested.svg" alt="試した手順"><figcaption>2 種類の入力を同じ設定で整形し、4 点を調べた</figcaption></figure>
<!-- /fig -->

<!-- fig:apfmt-vs-rustfmt-fig-apfmt-idea.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-apfmt-idea.svg" alt="新しいツールの考え方"><figcaption>apfmt はレイアウトの候補を比べて 1 つを選ぶ</figcaption></figure>
<!-- /fig -->

2026-12-11 に公開され、Lobsters に投稿された [apfmt: A Pretty Expressive Rust formatter](https://spirali.github.io/blog/apfmt/)（[Lobsters のスレッド](https://lobste.rs/s/cj2gt3/apfmt_pretty_expressive_rust_formatter)）は、Rust の整形ツールを一から作った話です。rustfmt は多くの改行を局所的なルールで決めます。apfmt は、ありうるレイアウトの候補をまとめて表し、はみ出しと行数が最も少ないものを選びます。2023 年の論文「A Pretty Expressive Printer」の方法が土台です。

著者は rustfmt と比べて、次のように書いています。

- 文全体のレイアウトを比べるので、より良い形を見つけられる。
- rustfmt が黙って消すコメントを残す。
- 整形を諦める場面が少なく、諦めたときは知らせる。
- 16 コアのノート PC で `cargo fmt` より 2〜4 倍速い。1 スレッドでは、整形そのものは 1.3〜3 倍遅い。

そこで、Before を rustfmt、After を apfmt とし、同じ入力と同じ設定（行幅 100）で次を測りました。

1. **コメントの保持**: コメントを変わった位置に置いた自作の 50 例と、公開クレート 3 つ（ripgrep・serde・tokio）の全コメント。
2. **整形を諦めた数**: 50 例のうち、整形されずに元の書き方のまま出てきた例の数。
3. **行数と、行幅を超えた行の数**: 公開クレート 3 つの全 1,124 ファイル。
4. **安全性**: 整形の前後でコードの中身が同じか、2 回目の整形で何も変わらないか、コンパイラーの検査を通るか。
5. **時間**: `cargo fmt` と `cargo apfmt` の所要時間。

## なぜ選んだか

この日の収集データでの fit スコアは 0.472 で、146 件中 91 位でした。スコアは高くありませんが、次の理由で手を動かす記事に選びました。

- 「コメントを消す」「諦める」「速い」という主張が、どれも数で確かめられる。
- 整形ツールは毎日のように動くのに、何を失う可能性があるかはあまり意識されない。
- ソースからビルドでき、公開コードの複製に使うだけなので、安全に試せる。

行数だけを比べても、良し悪しは決まりません。短ければ読みやすいとは限らないからです。そのため、失うと困るもの（コメントとコードの中身）の検査を中心に置きました。

## 環境（サンドボックス）

すべて `uv run digest term apfmt-vs-rustfmt` が起動する Docker コンテナの中で動かしました。

- **隔離**: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**。ホームディレクトリや認証情報はマウントしません。
- **rustfmt**: Rust 1.100.1 に付属する公式の 1.11.0-stable。配布ファイルの SHA-256 を照合しました。
- **apfmt**: 2026-12-16 時点のコミット `fc86b38` をソースからビルドしました。0.2.0 に、パニックや属性の消失などの修正が入った版です。依存クレートの版は、リポジトリの `Cargo.lock` で固定しています。
- **整形の対象**: ripgrep 16.0.0、serde 1.0.230、tokio 1.54.2。いずれもコミットを固定しました。
- **設定**: 各プロジェクトの設定は使わず、`max_width = 100` と `style_edition = "2024"` だけの同じ `rustfmt.toml` を両方に読ませました。
- **ネットワーク**: 取得の段階だけ開け、apfmt のビルドから計測まではすべて `--network none` です。
- **ビルド前の確認**: apfmt 自身には、ビルド時に動くスクリプト（`build.rs`）も手続きマクロもありません。プログラムの中で起動する外部コマンドは `cargo metadata` だけでした。依存クレートのうち 10 個に `build.rs` があり、外部コマンドの起動と通信にあたる記述を検索したところ、見つかったのはコンパイラーなどの版や機能を調べる処理だけでした。

## ターミナルの Before / After

コンテナの中で打ったコマンドと出力を、再生して録画したものです。0.7 秒を超える待ちは早送りしています。Before は 8 手順、After は apfmt のビルドと出力どうしの比較を加えた 9 手順です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/apfmt-vs-rustfmt-term-before.mp4" poster="../../media/apfmt-vs-rustfmt-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/apfmt-vs-rustfmt-term-after.mp4" poster="../../media/apfmt-vs-rustfmt-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（rustfmt）、右が After（apfmt）</figcaption>
</figure>

次は、同じ録画にずんだもんの解説を付けた版です。手順ごとに、どの行を見ればよいかを説明しています。

<video controls preload="metadata" src="../../media/apfmt-vs-rustfmt-demo.mp4" poster="../../media/apfmt-vs-rustfmt-demo.jpg" width="100%"></video>

## 結果 1: コメントは残るか

<!-- fig:apfmt-vs-rustfmt-fig-rustfmt-pattern.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-rustfmt-pattern.svg" alt="公式ツールの失敗の偏り"><figcaption>rustfmt は構文によって失敗のしかたが違う</figcaption></figure>
<!-- /fig -->

まず、3 行の小さな例です。わざと空白を省き、コメントを普段は置かない位置に入れています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ cat odd.rs &amp;&amp; echo '--- rustfmt ---' &amp;&amp; rustfmt --edition 2024 &lt; odd.rs
fn add(x:u8,y:u8) /* 合計 */ -&gt; /* あふれ注意 */ u8 { x+y }
use std::fmt::{Debug,Display as /* 別名 */ Show};
fn main() { let total = add(1,2) /* 税抜き */ + add(3,4); }
--- rustfmt ---
fn add(x: u8, y: u8) -&gt; u8 {
    x + y
}
use std::fmt::{Debug, Display as Show};
fn main() {
    let total = add(1,2) /* 税抜き */ + add(3,4);
}
[exit 0 · 0.01 s]</code></pre></div>
<div class="compare-after"><pre><code>$ cat odd.rs &amp;&amp; echo '--- apfmt ---' &amp;&amp; apfmt --edition 2024 &lt; odd.rs
fn add(x:u8,y:u8) /* 合計 */ -&gt; /* あふれ注意 */ u8 { x+y }
use std::fmt::{Debug,Display as /* 別名 */ Show};
fn main() { let total = add(1,2) /* 税抜き */ + add(3,4); }
--- apfmt ---
fn add(x: u8, y: u8) /* 合計 */ -&gt; /* あふれ注意 */ u8 {
    x + y
}
use std::fmt::{Debug, Display as /* 別名 */ Show};
fn main() {
    let total = add(1, 2) /* 税抜き */ + add(3, 4);
}
[exit 0 · 0.00 s]</code></pre></div>
<figcaption>同じ 3 行を整形した結果。Before は 2 か所の宣言からコメントが 3 つ消え、3 行目は足し算の中の空白が直っていない</figcaption>
</figure>

rustfmt の出力では、`->` の前後と `as` の後ろのコメントが消えました。終了コードは 0 で、警告も出ません。3 行目ではコメントが残った代わりに、`add(1,2)` の空白が直っていません。文を整形せずに写していて、記事が「諦める」と呼んでいる動作です。

同じような例を 50 個作りました。関数の宣言、型、`use`、`match` など 10 種類の構文に 5 例ずつです。どの例にも、整形されれば必ず直る書き方（`x,y` のような空白のないカンマ）を入れてあり、それが残っていれば「整形されなかった」と判定します。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py cases rustfmt
fn-sig       DROP DROP  ok   ok   ok 
generics      ok   ok   ok   ok  DROP
types         ok  DROP DROP DROP  ok 
use          DROP  ok  DROP DROP DROP
struct-enum  DROP DROP DROP asis asis
expr         asis asis asis  ok  asis
control       ok  asis  ok  asis asis
match        asis asis asis asis  ok 
closure       ok  asis asis asis  ok 
misc          ok   ok   ok   ok  asis
(ok = formatted, all comments kept / DROP = a comment is gone / asis = code copied unformatted)
rustfmt: comments kept 75/97
  cases that lost a comment 13/50
  cases left unformatted    17/50  (with a warning: 0)
  errors 0
[exit 0 · 0.62 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py cases apfmt
fn-sig        ok   ok   ok   ok   ok 
generics      ok   ok   ok   ok   ok 
types         ok   ok   ok   ok   ok 
use           ok   ok   ok   ok   ok 
struct-enum   ok   ok   ok   ok   ok 
expr          ok   ok   ok   ok   ok 
control       ok   ok   ok   ok   ok 
match         ok   ok   ok   ok   ok 
closure       ok   ok   ok   ok   ok 
misc          ok   ok   ok   ok   ok 
(ok = formatted, all comments kept / DROP = a comment is gone / asis = code copied unformatted)
apfmt: comments kept 97/97
  cases that lost a comment 0/50
  cases left unformatted    0/50  (with a warning: 0)
  errors 0
[exit 0 · 0.17 s]</code></pre></div>
<figcaption>50 例の結果。DROP はコメントが消えた例、asis は整形されず元の書き方のまま出てきた例</figcaption>
</figure>

<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-chart-cases.svg" alt="50 例の結果。rustfmt は整形してコメントも残したのが 20、整形せずに出力したのが 17、コメントが消えたのが 13。apfmt は 50 例すべてで整形し、コメントも残した"><figcaption>50 例の内訳。rustfmt は宣言や型でコメントを消し、式や match では整形を見送る傾向がある</figcaption></figure>

| | rustfmt | apfmt |
|---|---|---|
| 整形し、コメントも全部残した | 20 例 | **50 例** |
| 整形せず、元の書き方のまま出力した | 17 例 | 0 例 |
| コメントが消えた | 13 例 | 0 例 |
| 残ったコメント | 97 個中 75 個 | 97 個中 97 個 |
| 警告を出した例 | 0 例 | 0 例 |

rustfmt の失敗には、はっきりした偏りがあります。関数の宣言・型・`use`・構造体の宣言では**コメントを消し**、式・`match`・クロージャでは**コメントを守る代わりに整形を見送りました**。

1 例だけ、コメント以外も変わったものがあります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">// 入力: use a::{b::{ /* c1 */ },x,y};
use a::{ x, y};</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">// 入力: use a::{b::{ /* c1 */ },x,y};
use a::{
    b::{/* c1 */},
    x, y,
};</code></pre></div>
<figcaption>中身がコメントだけの波かっこ。Before では <code>b::{}</code> ごと消え、空白も乱れている</figcaption>
</figure>

rustfmt は、中身がコメントだけの `b::{}` を丸ごと削除しました。出力の `{ x, y}` は空白が崩れていて、もう一度 rustfmt にかけると結果が変わります。50 例のうち、2 回目で結果が変わったのはこの 1 例だけでした。

### 公開コードではどうか

<!-- fig:apfmt-vs-rustfmt-fig-public-code.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-public-code.svg" alt="公開コードのコメント"><figcaption>公開コードではどちらもコメントを失わなかった</figcaption></figure>
<!-- /fig -->

ripgrep・serde・tokio にあるコメントは、合わせて 74,788 個です。**rustfmt も apfmt も、1 つも失いませんでした。**

ただし、これは「rustfmt は実際のコードではコメントを消さない」という証拠としては弱いものです。整形前のコードがすでに rustfmt に近い形なので（1,124 ファイルのうち 719 は、今回の設定の rustfmt をかけても 1 文字も変わりませんでした）、rustfmt に消されるコメントがあったとしても、すでに消えているか、別の位置に書き直されている可能性が高いからです。言えるのは、ふつうの位置に書いたコメントなら、どちらのツールでも 7 万個以上で問題がなかった、ということです。

## 結果 2: 見た目はどれだけ変わるか

<!-- fig:apfmt-vs-rustfmt-fig-look-difference.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-look-difference.svg" alt="見た目の違い"><figcaption>公開コードでの出力の一致と、違いが出た例</figcaption></figure>
<!-- /fig -->

入力は 2 通り用意しました。

- **orig**: 公開されたままのコード。
- **flat**: 改行と字下げをつぶしたコード。コメントの前後の改行と空行だけを残し、ほかの空白はすべて 1 個の空白にします。公開コードはもともと rustfmt に近い形なので、元の見た目に頼れない入力も試すためです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py format rustfmt
orig ripgrep  lines  57,957  over 100 cols    5  warnings  0  failed 0  2nd run changed 0
orig serde    lines  42,545  over 100 cols  142  warnings  0  failed 0  2nd run changed 0
orig tokio    lines 189,200  over 100 cols  670  warnings  0  failed 0  2nd run changed 0
flat ripgrep  lines  57,539  over 100 cols   20  warnings  0  failed 0  2nd run changed 0
flat serde    lines  39,442  over 100 cols  414  warnings  0  failed 0  2nd run changed 0
flat tokio    lines 180,411  over 100 cols 1490  warnings  0  failed 0  2nd run changed 0
ripgrep  same output from orig and flat input: 91/105 files
serde    same output from orig and flat input: 173/208 files
tokio    same output from orig and flat input: 512/811 files
[exit 0 · 14.30 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py format apfmt
orig ripgrep  lines  57,938  over 100 cols    6  warnings 10  failed 0  2nd run changed 0
orig serde    lines  42,534  over 100 cols  138  warnings 27  failed 0  2nd run changed 0
orig tokio    lines 189,074  over 100 cols  674  warnings 15  failed 0  2nd run changed 0
flat ripgrep  lines  57,524  over 100 cols   15  warnings 10  failed 0  2nd run changed 0
flat serde    lines  40,078  over 100 cols  403  warnings 27  failed 0  2nd run changed 0
flat tokio    lines 181,346  over 100 cols 1467  warnings 15  failed 0  2nd run changed 0
ripgrep  same output from orig and flat input: 88/105 files
serde    same output from orig and flat input: 173/208 files
tokio    same output from orig and flat input: 526/811 files
[exit 0 · 10.95 s]</code></pre></div>
<figcaption>全ファイルを 2 回ずつ整形した結果。orig は公開されたままの入力、flat は改行をつぶした入力</figcaption>
</figure>

| 入力 | 指標（3 クレートの合計） | rustfmt | apfmt |
|---|---|---|---|
| orig | 行数 | 289,702 | 289,546 |
| orig | 100 文字を超えた行 | 817 | 818 |
| flat | 行数 | 277,392 | 278,948 |
| flat | 100 文字を超えた行 | 1,924 | 1,885 |

**行数の差は orig で 156 行、0.05% でした。** はみ出した行の数もほぼ同じです。個々の文では違いが出ても、プロジェクト全体の行数はほとんど変わりません。

出力どうしを比べると、次のようになりました。

<pre><code>$ python3 lab.py compare
orig ripgrep  identical output   75/ 105 files,   388 of  57,957 lines differ
orig serde    identical output  181/ 208 files,   236 of  42,545 lines differ
orig tokio    identical output  576/ 811 files, 1,278 of 189,200 lines differ
flat ripgrep  identical output   69/ 105 files,   645 of  57,539 lines differ
flat serde    identical output  168/ 208 files, 1,214 of  39,442 lines differ
flat tokio    identical output  542/ 811 files, 3,557 of 180,411 lines differ
[exit 0 · 1.22 s]</code></pre>

orig では、1,124 ファイルのうち 832 ファイルで、2 つのツールの出力が 1 文字も違いませんでした。普段のコードなら、見た目はかなり近いと言えます。

なお `same output from orig and flat input` は、元の改行をつぶしても同じ出力に戻ったファイルの数です。rustfmt は 776、apfmt は 787 で、入力の見た目への左右されやすさもほぼ同じでした。

違いが出た場所には、行数が減ったものも、増えたものもあります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">        let out = assert_ok!(
            tokio::spawn(async {
                assert_ok!(
                    task::spawn_blocking(|| {
                        thread::sleep(Duration::from_millis(5));
                        "hello"
                    })
                    .await
                )
            })
            .await
        );</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">        let out = assert_ok!(tokio::spawn(async {
            assert_ok!(task::spawn_blocking(|| {
                thread::sleep(Duration::from_millis(5));
                "hello"
            }).await)
        }).await);</code></pre></div>
<figcaption>tokio/tests/task_blocking.rs の一部。12 行が 6 行になった</figcaption>
</figure>

rustfmt は `.await` を次の行に置き、それに合わせて外側の呼び出しも開いています。apfmt は閉じかっこの直後に `.await` を続け、入れ子を浅くしました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">unsafe impl&lt;T&gt; Send for Mutex&lt;T&gt; where T: ?Sized + Send {}
unsafe impl&lt;T&gt; Sync for Mutex&lt;T&gt; where T: ?Sized + Send {}
unsafe impl&lt;T&gt; Sync for MutexGuard&lt;'_, T&gt; where T: ?Sized + Send + Sync {}</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">unsafe impl&lt;T&gt; Send for Mutex&lt;T&gt;
where
    T: ?Sized + Send,
{}
unsafe impl&lt;T&gt; Sync for Mutex&lt;T&gt;
where
    T: ?Sized + Send,
{}
unsafe impl&lt;T&gt; Sync for MutexGuard&lt;'_, T&gt;
where
    T: ?Sized + Send + Sync,
{}</code></pre></div>
<figcaption>tokio/src/sync/mutex.rs の一部。3 行が 12 行になった</figcaption>
</figure>

こちらは逆です。rustfmt が 1 行に収めた短い `where` を、apfmt は改行しました。`mutex.rs` では、この形の宣言が 6 つ並ぶ部分が 6 行から 24 行に増えています。

### 諦めたことを知らせるか

apfmt は、まだ対応していない構文をそのまま写し、警告を出します。3 クレートでは 52 件でした。

| 警告の対象 | 件数 |
|---|---|
| `extern crate` 宣言 | 19 |
| 型の位置にあるマクロ（`Token![,]` など） | 15 |
| 式に付いた属性（`#[cfg(unix)]` など） | 14 |
| `union` | 4 |

記事は、未対応のものを「主に nightly（開発版）の機能」と説明し、例に `try` ブロックや式に付いた属性を挙げています。今回の 3 クレートでは、52 件のうち 38 件が、記事の例にない `extern crate`・型の位置のマクロ・`union` でした。いずれも安定版の Rust で使える構文です。多くは 1 行の宣言なので実害は小さそうですが、「安定版のコードならほぼ全部対応済み」とは受け取らないほうがよさそうです。

rustfmt は警告を 1 件も出しませんでした。50 例で見たとおり、警告がないことは、全部整形したことを意味しません。

## 結果 3: コードの中身は変わっていないか

<!-- fig:apfmt-vs-rustfmt-fig-token-check.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-token-check.svg" alt="中身の確かめ方"><figcaption>整形前後のトークンを比べ、検査自体も試した</figcaption></figure>
<!-- /fig -->

整形ツールは、空白以外も少し変えます。行末のカンマを足す、`use` を並べ替える、式が 1 つだけの波かっこを外す、などです。そこで、どちらのツールとも無関係な小さな字句解析器を Python で書き、許される違いをそろえたうえで、整形前後のトークンを比べました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py check rustfmt
orig ripgrep  comments 10,016 lost 0  same code 105/105 files  (control: 105/105 edits caught)
orig serde    comments  5,152 lost 0  same code 208/208 files  (control: 208/208 edits caught)
orig tokio    comments 59,620 lost 0  same code 811/811 files  (control: 811/811 edits caught)
flat ripgrep  comments 10,016 lost 0  same code 105/105 files  (control: 105/105 edits caught)
flat serde    comments  5,152 lost 0  same code 208/208 files  (control: 208/208 edits caught)
flat tokio    comments 59,620 lost 0  same code 811/811 files  (control: 811/811 edits caught)
[exit 0 · 12.99 s]</code></pre><pre><code>$ python3 lab.py compiles rustfmt
ripgrep  cargo check --workspace --lib --bins --tests: exit 0, 0 errors
serde    cargo check -p serde -p serde_core -p serde_derive: exit 0, 0 errors
tokio    cargo check -p tokio --features full --all-targets: exit 0, 0 errors
[exit 0 · 17.82 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py check apfmt
orig ripgrep  comments 10,016 lost 0  same code 105/105 files  (control: 105/105 edits caught)
orig serde    comments  5,152 lost 0  same code 208/208 files  (control: 208/208 edits caught)
orig tokio    comments 59,620 lost 0  same code 811/811 files  (control: 811/811 edits caught)
flat ripgrep  comments 10,016 lost 0  same code 105/105 files  (control: 105/105 edits caught)
flat serde    comments  5,152 lost 0  same code 208/208 files  (control: 208/208 edits caught)
flat tokio    comments 59,620 lost 0  same code 811/811 files  (control: 811/811 edits caught)
[exit 0 · 13.58 s]</code></pre><pre><code>$ python3 lab.py compiles apfmt
ripgrep  cargo check --workspace --lib --bins --tests: exit 0, 0 errors
serde    cargo check -p serde -p serde_core -p serde_derive: exit 0, 0 errors
tokio    cargo check -p tokio --features full --all-targets: exit 0, 0 errors
[exit 0 · 12.90 s]</code></pre></div>
<figcaption>コードの中身とコメントの照合（上）と、コンパイラーによる検査（下）</figcaption>
</figure>

- **中身の一致**: 両ツールとも、orig と flat の全 1,124 ファイルで一致しました。
- **検査が働いているかの確認**: 整形後のコードから無作為にトークンを 1 つ消し、検査が気づくかも試しました。どの条件でも、1,124 件すべてを検出しました。
- **べき等**: 2 回目の整形で変わったファイルは、両ツールとも 0 でした。
- **コンパイラーの検査**: orig を整形したコードは、両ツールとも `cargo check` をエラーなしで通りました。

apfmt は、ブロックの最後の式にセミコロンを足すことが rustfmt より多くありました（差し引きで 153 個増。rustfmt は 31 個増）。ループ本体の末尾などに付くもので、apfmt の変更履歴にも意図した動作として書かれています。この検査ではブロック末尾のセミコロンの有無を同じとみなしているため、その部分の確認は `cargo check` に頼っています。

## 結果 4: 速さ

すでに整形済みのコードに、コマンドをもう一度実行した時間です。保存のたびに整形する、CI で確認するといった、書き換えるものがほとんどない場面にあたります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py time rustfmt rustfmt rustfmt-again
ripgrep  rustfmt  reaches 104 files
ripgrep  rustfmt       median   145.1 ms  (138.6-151.0, n=20)
ripgrep  rustfmt-again median   146.7 ms  (142.7-158.2, n=20)
serde    rustfmt  reaches 62 files
serde    rustfmt       median   102.2 ms  (98.8-111.0, n=20)
serde    rustfmt-again median   101.7 ms  (97.8-126.4, n=20)
tokio    rustfmt  reaches 414 files
tokio    rustfmt       median   213.0 ms  (207.3-223.7, n=20)
tokio    rustfmt-again median   215.4 ms  (206.4-238.0, n=20)
[exit 0 · 21.04 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py time apfmt rustfmt rustfmt-again apfmt apfmt-j1 metadata
ripgrep  apfmt    reaches 104 files
ripgrep  rustfmt  reaches 104 files
ripgrep  rustfmt       median   155.5 ms  (141.6-198.2, n=20)
ripgrep  rustfmt-again median   155.5 ms  (139.5-233.4, n=20)
ripgrep  apfmt         median   259.2 ms  (245.8-313.8, n=20)
ripgrep  apfmt-j1      median   473.1 ms  (441.9-573.7, n=20)
ripgrep  metadata      median     5.6 ms  (5.0-9.2, n=20)
serde    apfmt    reaches 62 files
serde    rustfmt  reaches 62 files
serde    rustfmt       median   102.9 ms  (100.3-111.2, n=20)
serde    rustfmt-again median   103.7 ms  (99.6-107.0, n=20)
serde    apfmt         median    82.7 ms  (78.5-86.3, n=20)
serde    apfmt-j1      median   157.5 ms  (153.6-162.6, n=20)
serde    metadata      median     5.1 ms  (4.6-5.5, n=20)
tokio    apfmt    reaches 414 files
tokio    rustfmt  reaches 414 files
tokio    rustfmt       median   215.2 ms  (205.2-228.1, n=20)
tokio    rustfmt-again median   213.0 ms  (205.9-234.8, n=20)
tokio    apfmt         median   338.3 ms  (330.5-355.6, n=20)
tokio    apfmt-j1      median   609.9 ms  (590.4-638.3, n=20)
tokio    metadata      median     6.0 ms  (5.8-6.4, n=20)
[exit 0 · 65.82 s]</code></pre></div>
<figcaption>After の手順では、両方のコマンドを順番を混ぜながら 20 周している。Before は cargo fmt だけを同じ方法で測ったもの</figcaption>
</figure>

<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-chart-speed.svg" alt="コマンドの所要時間の中央値。ripgrep は cargo fmt 155 ms、cargo apfmt 259 ms、1 スレッドで 473 ms。serde は 103 ms、83 ms、157 ms。tokio は 215 ms、338 ms、610 ms"><figcaption>2 CPU での所要時間。apfmt が速かったのは serde だけ</figcaption></figure>

| クレート（対象ファイル数） | cargo fmt | cargo apfmt | cargo apfmt -j 1 |
|---|---|---|---|
| ripgrep（104） | 155.5 ms | 259.2 ms（1.67 倍） | 473.1 ms（3.04 倍） |
| serde（62） | 102.9 ms | **82.7 ms（0.80 倍）** | 157.5 ms（1.53 倍） |
| tokio（414） | 215.2 ms | 338.3 ms（1.57 倍） | 609.9 ms（2.83 倍） |

かっこ内は `cargo fmt` を 1 とした時間です。

- **記事の「2〜4 倍速い」は、この環境では再現しませんでした。** 著者の条件は 16 コアで、こちらは 2 CPU です。apfmt はファイルを並列に処理して時間を縮めるので、使える CPU が少ないと利点が小さくなります。CI の小さなマシンでは、この結果に近くなる可能性があります。
- **1 スレッドでの比は、記事と合っています。** 記事は整形そのものについて 1.3〜3 倍遅いとしていて、こちらのコマンド全体の比は 1.53〜3.04 倍でした。
- どちらも 1 秒未満で終わります。2 CPU でいちばん差が大きい tokio でも、待ち時間の差は約 0.12 秒です。

ところで、tokio には 811 個の `.rs` ファイルがありますが、`cargo fmt` も `cargo apfmt` も 414 個しか対象にしませんでした。tokio は多くのモジュールを `cfg_rt! { mod runtime; }` のようにマクロの中で宣言していて、その先のファイルをたどれないためです。tokio の CI は `cargo fmt` を使わず、`git ls-files` で得た全ファイルを rustfmt に直接渡しています。結果 1〜3 では、この漏れを避けるため、全ファイルを 1 つずつツールに渡しました。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:apfmt-vs-rustfmt-fig-limits.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-limits.svg" alt="数字が示さないこと"><figcaption>今回の計測から言えることと、言えないこと</figcaption></figure>
<!-- /fig -->

- **時間の測り方**: クレートごとに 2 周の慣らしのあと、20 周しました。1 周の中でコマンドの順番を毎回入れ替え、中央値と最小・最大を出しています。
- **対照**: 同じ `cargo fmt` を別の名前でもう 1 組測りました。中央値の差は 3 回の実行を通して 1.6% 以内だったので、ツール間の差は測定のぶれよりずっと大きいと言えます。
- **実行全体のばらつき**: 録画とは別に、計測をもう 2 回動かしました。`cargo fmt` に対する `cargo apfmt` の時間の比は、3 回を通して ripgrep が 1.61〜1.67 倍、tokio が 1.57〜1.65 倍、serde が 0.79〜0.83 倍で、順位は変わりませんでした。
- **50 例は頻度を表しません。** 変わった位置だけを集めた例なので、「rustfmt は 26% の確率でコメントを消す」という意味ではありません。例は私が考えたもので、一部は記事の例と同じ位置（`->` の前後など）です。
- **試していないこと**: 3 コア以上での速度、rustfmt の安定版以外、整形されていない実在のコード、エディターからの利用。どちらの見た目が読みやすいかも評価していません。
- **`cargo check` の範囲**: Linux（arm64）で有効になるコードだけです。Windows 専用の部分などは、トークンの照合だけで確かめています。

## まとめ

<!-- fig:apfmt-vs-rustfmt-fig-wrap-up.svg -->
<figure class="diagram"><img src="../../media/apfmt-vs-rustfmt-fig-wrap-up.svg" alt="まとめ"><figcaption>結果のまとめと、使うときに気をつけること</figcaption></figure>
<!-- /fig -->

- コメントを変わった位置に置くと、rustfmt は 50 例中 13 例でコメントを消し、17 例で整形を見送った。どちらも警告は出ない。apfmt は 50 例すべてで整形し、コメントも残した。記事の主張どおりだった。
- ふつうの公開コード 1,124 ファイルでは、どちらもコメントを失わず、中身も変えなかった。行数の差は 0.05% で、832 ファイルは出力が完全に同じだった。
- 「2〜4 倍速い」は CPU の数しだい。2 CPU では 3 クレートのうち 2 つで apfmt のほうが遅かった。
- rustfmt を使い続ける場合も、宣言や型の途中にコメントを書いたときは、整形後の差分を見ておくと安心できる。
- apfmt は著者自身が実験的と位置づけている。乗り換えるなら、`where` の改行など、好みの分かれる差も含めて差分を確かめてからがよい。

## 再現方法

```sh
uv run digest term apfmt-vs-rustfmt                  # 取得 → ビルドと計測（ネットワークなし）→ 録画 → グラフ
bash experiments/apfmt-vs-rustfmt/repeat.sh 2        # 時間の計測だけをもう 2 回（ばらつきの確認）
cat experiments/apfmt-vs-rustfmt/cases.rs            # 自作の 50 例
ls sandbox/out/apfmt-vs-rustfmt/results/             # ツールごとの結果（JSON）
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
