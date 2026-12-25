+++
title = "Rust 1.101 の trim-paths を試す: バイナリに残る自分のディレクトリ名は消えるか"
date = 2026-12-26
tags = ["rust", "cargo", "reproducible-builds", "privacy", "hands-on"]
summary = "Rust 1.101.0 で安定化した Cargo の trim-paths を、同じ小さなクレートを「ユーザー名」だけが違う 3 つのディレクトリでビルドして確かめた。trim-paths なしでは、リリースビルドに 2 本、デバッグ情報付きで 6 本の「/tmp/u/…」を含む文字列が残り、3 つのバイナリの sha256 はすべて違った。trim-paths = \"object\" を付けると 0 本になり、3 つの sha256 が一致した。ビルド時間の差は見えなかった（1 回 0.1 秒ほどの小さなクレート）。1.100.1 では trim-paths も #[optimize] も不安定機能としてビルドが止まる。"
video = "rust-1-101-trim-paths-explainer.mp4"
poster = "rust-1-101-trim-paths-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:rust-1-101-trim-paths-fig-premise-build.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-premise-build.svg" alt="ビルドとパス"><figcaption>ビルドの流れと、バイナリにソースの場所が入る 3 つの入り口</figcaption></figure>
<!-- /fig -->

<!-- fig:rust-1-101-trim-paths-fig-premise-repro.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-premise-repro.svg" alt="再現可能ビルド"><figcaption>置き場所の名前が入ると、同じソースでもハッシュが変わる</figcaption></figure>
<!-- /fig -->

この記事は、Rust やビルドの細かい話に慣れていない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Rust と Cargo。** Rust はコンパイルする言語です。実行する前に、ソースコードを CPU が直接実行できる機械語のファイル（バイナリ）に変換します。この変換をするのがコンパイラ rustc で、ふだんはそれを呼び出すビルドツール Cargo の `cargo build` を使います。`--release` は最適化を有効にしたビルド（リリースビルド）です。Rust は 6 週間ごとに新しい版が出て、今回の 1.101.0 は 2026-12-24 に出ました。

**クレートと依存。** Rust のライブラリやプログラムの単位をクレート（crate）と呼びます。自分のプロジェクト（ワークスペース）の外にあるクレートにも依存できます。crates.io からダウンロードしたものはホームディレクトリの下（たとえば `/home/<ユーザー名>/.cargo/registry/...`）に置かれ、手元の別のフォルダにあるクレートは `path = "../helper"` のように場所を指定して使います。

**絶対パスと、それがバイナリに入る理由。** `/home/<ユーザー名>/work/helper/src/lib.rs` のように、ルート（`/`）から書いたファイルの場所を絶対パスと呼びます。Rust のバイナリには、ソースファイルの場所がいくつか書き込まれます。

- パニック（プログラムが続けられない誤りで止まること）のとき「どのファイルの何行目で止まったか」を表示するための文字列
- `file!()` マクロ（そのソースファイルの場所を文字列にする）
- デバッグ情報（DWARF という形式で、デバッガが機械語とソースの行を結び付けるための情報）。中の `DW_AT_comp_dir` は「コンパイルしたときのディレクトリ」です

ここに絶対パスが入ると、配ったバイナリからユーザー名やフォルダ構成が読めてしまいます。

**再現可能ビルド。** 同じソースを同じ道具でビルドしたら、誰がどこでビルドしても 1 バイトも違わないバイナリができる、という性質です。配られたバイナリが本当にそのソースから作られたかを、第三者がビルドし直して確かめられます。ファイルの中身から計算する短い指紋（ハッシュ値、ここでは sha256）が一致すれば同じファイルです。ビルドしたディレクトリの名前がバイナリに入ると、置き場所が違うだけでハッシュが変わり、この確認ができなくなります。

**trim-paths。** Cargo の設定で、ビルドの成果物に入るパスを短い決まった形に書き換えます（RFC 3127）。`"object"` はバイナリやオブジェクトファイルに入るものを書き換える指定です。これまでは nightly 版（不安定な機能を試せる毎晩の版）でしか使えませんでした。

**#[optimize(..)]。** 関数 1 つに付ける属性で、その関数だけ最適化の方針を変えます。`speed` は速さ優先、`size` は機械語を小さく、`none` は最適化をほぼしない（デバッグしやすい）です。これもこれまでは不安定機能でした。

## 何を試したか

<!-- fig:rust-1-101-trim-paths-fig-what-tried.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-what-tried.svg" alt="実験の組み立て"><figcaption>ユーザー名だけ違う 3 か所で、2 つの版を比べる</figcaption></figure>
<!-- /fig -->

2026-12-24 の [Announcing Rust 1.101.0](https://blog.rust-lang.org/2026/12/24/Rust-1.101.0/)（[Lobsters のスレッド](https://lobste.rs/s/ccll5t/announcing_rust_1_101_0)、[Hacker News のスレッド](https://news.ycombinator.com/item?id=51037898)）は、Rust 1.101.0 の公開告知です。Cargo の `build.profile`、関数ごとの `#[optimize(..)]`、Cargo の `trim-paths`、git 依存の取得方法の変更、`std::sync::SyncView` などが入りました。trim-paths については「ユーザー名やホームディレクトリのような絶対パスをビルド成果物から取り除き、プライバシーと再現可能ビルドに役立つ」と書かれています。Lobsters のコメントでも、いちばん反応があったのは trim-paths でした。

そこで、次の実験をしました。

- 自分で書いた小さなクレート `pathdemo`（`proj/`）と、それが `path = "../helper"` で使う `helper`（ワークスペースの外にある依存）を用意する。
- これを `/tmp/u/alice/`・`/tmp/u/bob/`・`/tmp/u/carol/src/work/` の 3 か所にコピーしてビルドする。違うのは「ユーザー名」にあたるディレクトリ名だけ。
- Before は Rust 1.100.1（trim-paths なし）、After は Rust 1.101.0 で `trim-paths = "object"` あり。リリースビルドの既定（デバッグ情報なし）と、デバッグ情報ありの 2 通り。1.101.0 の trim-paths なしも対照として測る。
- 数えたのは、(1) バイナリの中で「/tmp/u/」を含む文字列の数、(2) 3 か所のバイナリの sha256 が一致するか、(3) 同じ場所で 10 回ビルドし直したときのハッシュと時間、(4) パニック表示と DWARF の `comp_dir` がどう変わるか。
- おまけとして、同じ関数に `#[optimize(speed)]`・`size`・`none` を付けたときの機械語の大きさと速さも測る。

## なぜ選んだか

この日の Lobsters で 62 ポイント、Hacker News では前日に 193 ポイントを集めたリリース告知です。言語の新しい版の告知は「何ができるようになったか」の一覧で終わりがちですが、trim-paths の効き目は「バイナリに何本パスが残るか」「別の場所でビルドしたらハッシュが一致するか」という、そのまま数えられる形をしています。公式の配布物だけで、ネットワークを切ったまま試せるのも選んだ理由です。

評価指標は、手順書（triage）の案から少し変えました。案の「2 か所で 3 組」の代わりに、深さの違う 1 か所（carol）を加えた 3 か所にし、同じ場所で 10 回ビルドし直す対照を足しました（ここでハッシュが揺れるなら、場所によるハッシュの違いは意味を持たないからです）。ビルド時間は `build.profile` の dev と debug ではなく、trim-paths あり・なしで測りました。1.101.0 ではまだ dev プロファイルの中身が変わっていないので、`build.profile` で比べるものがないためです。`#[optimize]` は criterion（ダウンロードが必要なベンチマーク用ライブラリ）を使わず、自分で書いた繰り返し計測にしました。

## 環境（サンドボックス）

すべて `uv run digest term rust-1-101-trim-paths` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64）。Before の Rust 1.100.1 はイメージに入っているもの（rustup の minimal プロファイル）。After の Rust 1.101.0 は、static.rust-lang.org の公式配布物（`rustc`・`cargo`・`rust-std` の aarch64 Linux 版、合わせて約 100 MB）を、`channel-rust-1.101.0.toml` に載っている SHA-256 と照合してから、配布物に入っている `install.sh` でキャッシュ用のフォルダに入れました（`fetch.sh`）。rustup の自己更新や `curl | sh` は使っていません。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。Apple Silicon の Mac の Docker Desktop の仮想マシンの中です。
- ネットワーク: 開けたのは 1.101.0 の配布物をダウンロードする `[fetch]` の段階だけです。ビルドと計測の手順はすべて `--network none` で動かしました。crates.io の依存は 0 個です（`Cargo.lock` には自分の 2 つのクレートだけ）。
- 安全性の確認: 実行前に告知本文を読み、公式のツールチェーンで自分のクレートをビルドして中身を数えるだけで、他人のシステムに触れず、アカウントも要らないことを確かめました。
- `/tmp/u/alice` などは実験のために作った架空のディレクトリ名です。

## コードの Before / After

`helper` は、0 で割ろうとするとパニックするだけの小さな関数と、`file!()` を返す関数を持っています。`pathdemo` はそれをワークスペースの外の依存として使います。After で変えたのはソースではなく、Cargo の設定 1 行だけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">// helper/src/lib.rs（13〜22 行）
pub fn checked_div(a: u32, b: u32) -&gt; u32 {
    if b == 0 {
        panic!(&quot;helper: division by zero&quot;);
    }
    a / b
}

pub fn where_am_i() -&gt; &amp;&#x27;static str {
    file!()
}

# proj/Cargo.toml（1〜12 行）
[package]
name = &quot;pathdemo&quot;
version = &quot;0.1.0&quot;
edition = &quot;2021&quot;
publish = false

[dependencies]
# A path dependency outside this workspace (like a vendored or sibling crate):
# without trim-paths its absolute path ends up in the binary.
helper = { path = &quot;../helper&quot; }

[workspace]</code></pre></div>
<div class="compare-after"><pre><code class="language-toml"># 告知にある書き方（Cargo.toml）
[profile.release]
trim-paths = &quot;object&quot;

# 今回の実験では Cargo.toml を 1.100 と共通にするため、
# 同じ設定をコマンドラインで渡した
cargo build --release \
  --config &#x27;profile.release.trim-paths=&quot;object&quot;&#x27;

# デバッグ情報ありの組み合わせ
cargo build --release \
  --config profile.release.debug=true \
  --config &#x27;profile.release.trim-paths=&quot;object&quot;&#x27;</code></pre></div>
<figcaption>Before: 両方の版で使った同じソース（helper/src/lib.rs と proj/Cargo.toml）。After: 1.101.0 で足した設定。Cargo.toml に trim-paths を書くと 1.100.1 ではファイルの読み込みで止まるので、--config で渡した</figcaption>
</figure>

## ターミナルの Before / After

### パニック表示と、バイナリの中のパス

<!-- fig:rust-1-101-trim-paths-fig-panic-path.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-panic-path.svg" alt="パニック表示の変化"><figcaption>パニック表示のパスが /cargo/deps/helper-0.1.0 に置き換わる</figcaption></figure>
<!-- /fig -->

`/tmp/u/alice` でビルドして、普通に動かし（checksum を表示）、パニックさせ、バイナリの中の文字列から「/tmp/u/」を探しました。`strings` はバイナリの中の読める文字列を取り出すコマンドです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env-1.100.sh &amp;&amp; rm -rf /tmp/u &amp;&amp; mkdir -p /tmp/u/alice &amp;&amp; cp -r proj helper /tmp/u/alice/ &amp;&amp; cd /tmp/u/alice/proj &amp;&amp; cargo build --release --offline --locked -q &amp;&amp; ./target/release/pathdemo; ./target/release/pathdemo panic; echo &#x27;--- strings | grep /tmp/u/&#x27;; strings -a target/release/pathdemo | grep /tmp/u/
checksum = 3747734532092165925

thread &#x27;main&#x27; (48) panicked at /tmp/u/alice/helper/src/lib.rs:15:9:
helper: division by zero
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace
--- strings | grep /tmp/u/
/tmp/u/alice/helper/src/lib.rs
/tmp/u/alice/helper/src/lib.rshelper: division by zero
[exit 0 · 0.14 s]</code></pre></div>
<div class="compare-after"><pre><code>$ source env-1.101.sh &amp;&amp; rm -rf /tmp/u &amp;&amp; mkdir -p /tmp/u/alice &amp;&amp; cp -r proj helper /tmp/u/alice/ &amp;&amp; cd /tmp/u/alice/proj &amp;&amp; cargo build --release --offline --locked -q --config &#x27;profile.release.trim-paths=&quot;object&quot;&#x27; &amp;&amp; ./target/release/pathdemo; ./target/release/pathdemo panic; ./target/release/pathdemo where; echo &quot;--- strings containing /tmp/u/: $(strings -a target/release/pathdemo | grep -c /tmp/u/)&quot;
checksum = 3747734532092165925

thread &#x27;main&#x27; (1086) panicked at /cargo/deps/helper-0.1.0/src/lib.rs:15:9:
helper: division by zero
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace
main: src/main.rs
helper: /cargo/deps/helper-0.1.0/src/lib.rs
--- strings containing /tmp/u/: 0
[exit 0 · 0.28 s]</code></pre></div>
<figcaption>Before（1.100.1）: パニック表示に /tmp/u/alice/helper/... がそのまま出て、バイナリにも 2 本残っている。After（1.101.0 + trim-paths）: 同じ場所が /cargo/deps/helper-0.1.0/... に置き換わり、/tmp/u/ を含む文字列は 0 本。checksum は同じで、動きは変わらない</figcaption>
</figure>

ここで分かったことが 2 つあります。

- **ワークスペースの中のクレートは、もともと相対パスでした。** `pathdemo where` の `main: src/main.rs` のとおり、Cargo は自分のプロジェクトのファイルを相対パスでコンパイラに渡しています。リリースビルドで絶対パスが漏れていたのは、ワークスペースの外の依存（今回の `helper`。crates.io の依存も同じ扱いのはずですが、今回は試していません）でした。
- **書き換え先は「クレート名-版」です。** `/tmp/u/alice/helper` は `/cargo/deps/helper-0.1.0` になりました。どのクレートのどのファイルかは分かるまま、誰のどこにあったかだけが消えています。

### trim-paths は 1.100.1 では使えない / デバッグ情報はどうなるか

<!-- fig:rust-1-101-trim-paths-fig-dwarf.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-dwarf.svg" alt="デバッグ情報も"><figcaption>DWARF の comp_dir は「.」とクレート名-版の形になる</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env-1.100.sh &amp;&amp; cd /tmp/u/alice/proj &amp;&amp; cargo build --release --offline --locked --config &#x27;profile.release.trim-paths=&quot;object&quot;&#x27;
error: config profile `release` is not valid (defined in `--config cli option`)

Caused by:
  feature `trim-paths` is required

  The package requires the Cargo feature called `trim-paths`, but that feature is not stabilized in this version of Cargo (1.100.1 (3acc79c0c 2026-11-05)).
  Consider trying a newer version of Cargo (this may require the nightly release).
  See https://doc.rust-lang.org/nightly/cargo/reference/unstable.html#profile-trim-paths-option for more information about the status of this feature.
[exit 101 · 0.01 s]</code></pre></div>
<div class="compare-after"><pre><code>$ source env-1.101.sh &amp;&amp; cd /tmp/u/alice/proj &amp;&amp; for t in &#x27;&quot;none&quot;&#x27; &#x27;&quot;object&quot;&#x27;; do echo &quot;--- trim-paths=$t&quot;; cargo build --release --offline --locked -q --config profile.release.debug=true --config &quot;profile.release.trim-paths=$t&quot; &amp;&amp; readelf --debug-dump=info target/release/pathdemo | grep DW_AT_comp_dir | sed &#x27;s/.*: //&#x27; | sort -u; done
--- trim-paths=&quot;none&quot;
/rustc/4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25
/tmp/u/alice/helper
/tmp/u/alice/proj
--- trim-paths=&quot;object&quot;
.
/cargo/deps/helper-0.1.0
/rustc/4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25
[exit 0 · 0.33 s]</code></pre></div>
<figcaption>Before: 1.100.1 の Cargo は trim-paths を「安定化されていない機能」として拒否し、ビルドしない（終了コード 101）。After: 1.101.0 でデバッグ情報付きにビルドし、DWARF の comp_dir（コンパイルしたディレクトリ）を見た。trim-paths="none" では /tmp/u/alice/proj と /tmp/u/alice/helper が入り、"object" では「.」と /cargo/deps/helper-0.1.0 になる</figcaption>
</figure>

デバッグ情報ありでは、ワークスペースの中の `proj` も `/tmp/u/alice/proj` という形で入っていました。trim-paths は、こちらも `.`（カレントディレクトリ）に置き換えています。標準ライブラリの `/rustc/<コンパイラのコミット>` は、もともと配布物の段階で書き換え済みの形で、どちらでも同じです。

### 録画

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです。Before は 5 手順（道具の確認 → パニック表示と strings → trim-paths を指定 → `#[optimize]` を使ってみる → 3 か所と 10 回の計測）、After も 5 手順（道具の確認 → trim-paths 付きで同じものを見る → DWARF → 3 か所と 10 回の計測 → `#[optimize]` の計測）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/rust-1-101-trim-paths-term-before.mp4" poster="../../media/rust-1-101-trim-paths-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/rust-1-101-trim-paths-term-after.mp4" poster="../../media/rust-1-101-trim-paths-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 49 秒）、右が After（約 67 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 39 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（パニックの行、strings の本数、「3 dirs same sha256」の列など）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/rust-1-101-trim-paths-demo.mp4" poster="../../media/rust-1-101-trim-paths-demo.jpg" width="100%"></video>

## 結果の Before / After

### 3 か所でビルドして比べる

<!-- fig:rust-1-101-trim-paths-fig-results.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-results.svg" alt="3 か所の比較"><figcaption>trim-paths ありだけ 0 本になり、3 か所の sha256 が一致</figcaption></figure>
<!-- /fig -->

<!-- fig:rust-1-101-trim-paths-fig-control-time.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-control-time.svg" alt="対照とビルド時間"><figcaption>同じ場所の再ビルドはハッシュ不変、時間差は揺れの範囲内</figcaption></figure>
<!-- /fig -->

`measure.py` が、それぞれの組み合わせについて 3 か所でビルドし、残ったパスの本数と sha256 を比べ、さらに alice の場所で空回し 1 回のあと 10 回ビルドし直して時間とハッシュを見ます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env-1.100.sh &amp;&amp; python3 measure.py 1.100.1 before/results/trim.json --trim-unsupported
rustc 1.100.1 (20ddd0171 2026-11-25) / cargo 1.100.1 (3acc79c0c 2026-11-05)
release          470376 B  /tmp/u/ strings  2  3 dirs same sha256: NO   rebuild same: yes  build 0.09 s (0.08-0.09)
               panic at /tmp/u/alice/helper/src/lib.rs:15:9
release+trim   build failed (exit 101): feature `trim-paths` is required
debug           4609712 B  /tmp/u/ strings  6  3 dirs same sha256: NO   rebuild same: yes  build 0.10 s (0.10-0.11)
               panic at /tmp/u/alice/helper/src/lib.rs:15:9
               comp_dir /rustc/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf
               comp_dir /rustc/20ddd01716a87c0fcf06ae4752d85a4abc15bcdf/library/compiler-builtins/compiler-builtins
               comp_dir /tmp/u/alice/helper
               comp_dir /tmp/u/alice/proj
debug+trim     build failed (exit 101): feature `trim-paths` is required
wrote trim.json
[exit 0 · 3.35 s]</code></pre></div>
<div class="compare-after"><pre><code>$ source env-1.101.sh &amp;&amp; python3 measure.py 1.101.0 after/results/trim.json
rustc 1.101.0 (4fe83d837 2026-12-22) / cargo 1.101.0 (6b5fa4792 2026-12-16)
release          469904 B  /tmp/u/ strings  2  3 dirs same sha256: NO   rebuild same: yes  build 0.09 s (0.09-0.10)
               panic at /tmp/u/alice/helper/src/lib.rs:15:9
release+trim     469904 B  /tmp/u/ strings  0  3 dirs same sha256: yes  rebuild same: yes  build 0.09 s (0.09-0.09)
               panic at /cargo/deps/helper-0.1.0/src/lib.rs:15:9
debug           4750168 B  /tmp/u/ strings  6  3 dirs same sha256: NO   rebuild same: yes  build 0.11 s (0.11-0.12)
               panic at /tmp/u/alice/helper/src/lib.rs:15:9
               comp_dir /rustc/4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25
               comp_dir /tmp/u/alice/helper
               comp_dir /tmp/u/alice/proj
debug+trim      4750160 B  /tmp/u/ strings  0  3 dirs same sha256: yes  rebuild same: yes  build 0.12 s (0.11-0.13)
               panic at /cargo/deps/helper-0.1.0/src/lib.rs:15:9
               comp_dir .
               comp_dir /cargo/deps/helper-0.1.0
               comp_dir /rustc/4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25
wrote trim.json
[exit 0 · 7.03 s]</code></pre></div>
<figcaption>Before: 1.100.1 では trim-paths ありの 2 通りはビルドできない。After: 1.101.0 では 4 通りすべてビルドでき、trim-paths ありの 2 通りだけ「/tmp/u/ を含む文字列 0、3 か所の sha256 が一致」になった</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-chart-paths.svg" alt="組み合わせごとの「/tmp/u/」を含む文字列の数の横棒グラフ。trim-paths なしはリリース既定で 2、デバッグ情報ありで 6（1.100.1 と 1.101.0 で同じ）。1.100.1 の trim-paths ありはビルドできない。1.101.0 の trim-paths ありは 0 で、3 か所の sha256 が一致"><figcaption>組み合わせごとの、バイナリに残った「/tmp/u/…」の数と、3 か所の sha256 が一致したか</figcaption></figure>

数字は `sandbox/out/rust-1-101-trim-paths/before/results/trim.json` と `after/results/trim.json` からそのまま写しました。ビルド時間は 10 回の中央値（最小〜最大）で、単位は秒です。

| 版 | 組み合わせ | バイナリの大きさ（alice） | /tmp/u/ を含む文字列 | 3 か所の sha256 | 10 回ビルドし直して同じか | ビルド時間 |
|---|---|---|---|---|---|---|
| 1.100.1 | リリース既定 | 470,376 B | 2 | 不一致 | 同じ | 0.087（0.084〜0.093） |
| 1.100.1 | リリース既定 + trim-paths | ビルドできない（exit 101） | — | — | — | — |
| 1.100.1 | デバッグ情報あり | 4,609,712 B | 6 | 不一致 | 同じ | 0.104（0.099〜0.111） |
| 1.101.0 | リリース既定 | 469,904 B | 2 | 不一致 | 同じ | 0.091（0.087〜0.102） |
| 1.101.0 | リリース既定 + trim-paths | 469,904 B | 0 | **一致** | 同じ | 0.089（0.086〜0.091） |
| 1.101.0 | デバッグ情報あり | 4,750,168 B | 6 | 不一致 | 同じ | 0.114（0.110〜0.119） |
| 1.101.0 | デバッグ情報あり + trim-paths | 4,750,160 B | 0 | **一致** | 同じ | 0.115（0.111〜0.126） |

- **trim-paths なしでは、版が新しくなっても何も変わりません。** 1.101.0 のリリース既定・デバッグ情報ありは、1.100.1 と同じく 2 本・6 本が残り、3 か所の sha256 はばらばらでした。trim-paths は自分で付けないと効きません（告知には、将来いくつかの組み込みプロファイルで `"object"` を既定にすることを検討中とあります）。
- **trim-paths = "object" を付けると 0 本になり、3 か所で同じバイナリになりました。** リリース既定は sha256 が `348c9663b744285e…`、デバッグ情報ありは `f89af036d860369b…` で、alice・bob・carol（深さの違う `/tmp/u/carol/src/work/`）の 3 つとも同じです。この 2 つの値は、試しに動かした回、2 回目、録画した回の 3 回の実行全体でも変わりませんでした。
- **対照: 同じ場所でビルドし直すと、どの組み合わせでもハッシュは毎回同じでした。** つまり、trim-paths なしで 3 か所のハッシュが違ったのは、ビルドごとの揺れではなく、場所の違いだけが原因です。
- デバッグ情報ありで残っていた 6 本の内訳は、パニック表示用のパス（2 本。1 本はメッセージとつながった形）、`helper` と `proj` のディレクトリ、そして `<helper のパス>/@/helper.<ハッシュ>-cgu.0` という形のコード生成単位の名前でした。
- **ビルド時間の差は見えませんでした。** trim-paths なし・ありで中央値の差は 0.002 秒と 0.001 秒で、最小〜最大の幅の中に収まっています。ただし 1 回 0.1 秒ほどの小さなクレートなので、大きなプロジェクトで差が出ないとまでは言えません。
- バイナリの大きさは、パスの長さが変わっても同じか 8 バイト違うだけでした（並びの都合で詰め物が入るためと考えられます）。

### おまけ: #[optimize(..)] を 1 つの関数で試す

<!-- fig:rust-1-101-trim-paths-fig-optimize.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-optimize.svg" alt="おまけ: optimize"><figcaption>#[optimize] の指定ごとの機械語の大きさと 1 回あたりの時間</figcaption></figure>
<!-- /fig -->

同じ中身の関数を 4 つ（指定なし・`speed`・`size`・`none`）並べ、`cargo build --release`（最適化レベル 3）でビルドしました。中身は、`u32` の配列を順に読み、偶数なら 2 乗、奇数なら 3 倍して足していく関数です。1.100.1 では同じクレートがビルドできません。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ source env-1.100.sh &amp;&amp; cd opt &amp;&amp; cargo build --release --offline --locked --color never 2&gt;&amp;1 | grep -E &#x27;^error&#x27; | sort | uniq -c; exit ${PIPESTATUS[0]}
      1 error: could not compile `optdemo` (bin &quot;optdemo&quot;) due to 3 previous errors
      3 error[E0658]: the `optimize` attribute is an experimental feature
[exit 101 · 0.04 s]</code></pre></div>
<div class="compare-after"><pre><code>$ source env-1.101.sh &amp;&amp; mkdir -p after/results &amp;&amp; (cd opt &amp;&amp; cargo build --release --offline --locked -q &amp;&amp; ./target/release/optdemo /tmp/opt-timing.json) &amp;&amp; python3 optsize.py opt/target/release/optdemo /tmp/opt-timing.json after/results/optimize.json
all 4 copies agree: 748875317558889
 default: median     198.7 us per call (min 190.4, max 236.2, 15 rounds)
   speed: median     203.5 us per call (min 193.0, max 343.8, 15 rounds)
    size: median     380.0 us per call (min 350.2, max 453.5, 15 rounds)
    none: median    4059.0 us per call (min 3949.1, max 4340.0, 15 rounds)
 default:  580 B, 145 instructions, 0 calls, NEON, same code as speed; 198.7 us per call (median of 15)
   speed:  580 B, 145 instructions, 0 calls, NEON, same code as default; 203.5 us per call (median of 15)
    size:   48 B,  12 instructions, 0 calls; 380.0 us per call (median of 15)
    none:  136 B,  34 instructions, 2 calls; 4059.0 us per call (median of 15)
[exit 0 · 0.79 s]</code></pre></div>
<figcaption>Before: 1.100.1 では #[optimize] を付けた 3 か所すべてが「実験的な機能」のエラー E0658。After: 1.101.0 では 4 つとも同じ答えを返し、機械語の大きさと 1 回あたりの時間がはっきり分かれた</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-chart-optimize.svg" alt="指定なしと speed は 580 バイト・約 200 µs、size は 48 バイト・380.0 µs、none は 136 バイト・4,059.0 µs"><figcaption>#[optimize] の指定ごとの、関数本体のバイト数と 1 回あたりの時間（15 回の中央値）</figcaption></figure>

- **指定なしと `speed` は同じ機械語でした**（580 バイト、145 命令、NEON の SIMD 命令を使うループ）。最適化レベル 3 はもともと速さ優先なので、`speed` を付けても変わらず、同じ中身の関数として 1 つにまとめられていました。この 2 つの時間の差（198.7 と 203.5 µs）は、同じ機械語どうしの揺れなので、計測の対照として読めます。
- **`size` は 48 バイト（12 命令）まで小さくなり、時間は約 1.9 倍（380.0 µs）**になりました。SIMD を使わず、1 要素ずつ処理するループです。
- **`none` は 136 バイトですが、時間は約 20 倍（4,059.0 µs）**でした。本体が小さいのは、ループの中で `into_iter` と `Iterator::next` を別の関数として呼び出していて（`bl` 命令が 2 つ）、その呼び出し先の大きさが入っていないためです。
- 告知のとおり、これはコンパイラへのヒントで、保証ではありません。1 つの関数・1 つの最適化レベルでの結果です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:rust-1-101-trim-paths-fig-limits.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-limits.svg" alt="示さないこと"><figcaption>この実験で言えることと、試していないこと</figcaption></figure>
<!-- /fig -->

- **方法（trim-paths）**: `measure.py` が、組み合わせごとに 3 か所へ新しくコピーしてビルドし（毎回 `target` を消す）、`strings -a -n 6` の出力のうち「/tmp/u/」を含む行を数え、sha256、大きさ、パニック表示、`readelf` で読んだ `DW_AT_comp_dir` を記録します。続いて alice の場所で空回し 1 回のあと、`target` を消して 10 回ビルドし、時間と、10 個のバイナリが同じかを見ます。
- **方法（#[optimize]）**: 4 つの関数を `#[inline(never)]`（呼び出し元に埋め込まない）で並べ、同じ 1,048,576 要素の入力で、空回し 3 回のあと 1 周ごとに交互に 8 回ずつ呼ぶのを 15 周しました。大きさは `nm -S`、命令数と呼び出し数は `objdump` で数えています。
- **途中で止まる確認**: rustc の版が違う、プログラムの checksum が違う、trim-paths なしなのにパスが 1 本も見つからない（実験の前提が崩れている）、4 つの関数の答えが食い違う、のどれかで計測は失敗として止まります。
- **示すこと**: Rust 1.101.0 で `trim-paths = "object"` を付けると、この実験のクレートでは、ビルドした場所の絶対パスがバイナリから消え（リリース既定 2 → 0 本、デバッグ情報あり 6 → 0 本）、置き場所だけが違う 3 か所のビルドが同じ sha256 になった。付けなければ 1.101.0 でも何も変わらない。ビルド時間の差は計測の揺れより小さかった。
- **示さないこと**: crates.io からの依存（`~/.cargo/registry` の下に置かれるもの）は試していません。trim-paths を付けたバイナリでデバッガ・プロファイラ・クラッシュ報告・カバレッジの道具がソースを見つけられるかも試していません（告知はここでの不具合の報告を求めています）。試したのは Linux（ELF、デバッグ情報はバイナリに埋め込み）と `"object"` だけで、macOS や Windows、`"all"` などほかの値は見ていません。ビルド時間は小さなクレートでの値です。`build.profile` は、1.101.0 ではまだ dev プロファイルが変わっていないので測っていません。

## まとめ

<!-- fig:rust-1-101-trim-paths-fig-summary.svg -->
<figure class="diagram"><img src="../../media/rust-1-101-trim-paths-fig-summary.svg" alt="まとめ"><figcaption>trim-paths は自分で付ければ効く。optimize も安定版に</figcaption></figure>
<!-- /fig -->

- Rust 1.100.1 までは、ワークスペースの外の依存のパスがリリースビルドにそのまま残り、デバッグ情報を付けると自分のプロジェクトのディレクトリも入っていた。置き場所が違うだけで sha256 が変わる。
- Rust 1.101.0 で安定化した `trim-paths = "object"` を付けると、この実験ではそれが全部消え、`/cargo/deps/helper-0.1.0` や `.` のような決まった形になった。3 か所でビルドしたバイナリは 1 バイトも違わなかった。
- 何もしなければ 1.101.0 でも変わらない。配るバイナリをビルドするなら、`[profile.release]` に 1 行足すのが今のところの手順になる。
- `#[optimize]` も安定版で使えるようになった。今回の関数では `size` で機械語が 580 → 48 バイト、時間は約 1.9 倍。`speed` は最適化レベル 3 の既定と同じ機械語だった。

## 再現方法

```sh
uv run digest term rust-1-101-trim-paths                       # 1.101.0 の取得（ここだけネットワーク）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/rust-1-101-trim-paths/run.json                 # 手順ごとの出力・終了コード・時間
cat sandbox/out/rust-1-101-trim-paths/after/results/trim.json  # 組み合わせ・場所ごとの sha256、パスの本数、10 回のビルド時間
cat sandbox/out/rust-1-101-trim-paths/after/results/optimize.json
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
