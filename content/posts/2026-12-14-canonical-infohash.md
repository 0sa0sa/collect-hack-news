+++
title = "同じモデルのフォルダから同じ infohash を: Go と Rust で Canonical Packing Standard を試した"
date = 2026-12-14
tags = ["go", "rust", "cli", "bittorrent", "spec", "hands-on"]
summary = "オープンウェイトのモデルを BitTorrent で配るときに、道具ごとに infohash が割れる問題と、それを固定する「Canonical Packing Standard v1」。仕様の文面だけから Go と Rust で詰める道具を書き、サンドボックスで実行して、infohash が 2 種類から 1 種類にそろうこと、仕様のテストベクタに一致することを確かめた。"
video = "canonical-infohash-explainer.mp4"
poster = "canonical-infohash-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:canonical-infohash-fig-what-is-bittorrent.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-what-is-bittorrent.svg" alt="ビットトレントとは"><figcaption>BitTorrent はピースに分けて配り、群れを infohash で見分ける</figcaption></figure>
<!-- /fig -->

<!-- fig:canonical-infohash-fig-hash-and-swarm.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-hash-and-swarm.svg" alt="1バイトで別の名札"><figcaption>info が 1 バイト違えば infohash も別になり、群れが分かれる</figcaption></figure>
<!-- /fig -->

この記事は、BitTorrent・Go・Rust を触ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**BitTorrent と infohash。** BitTorrent は、大きなファイルを多くの人で少しずつ持ち寄って配る仕組みです。ファイル（またはフォルダ）は「ピース」という同じ大きさの塊に分けられ、受け取る人は、いま持っている人たちから別々のピースを同時にもらいます。同じものを持っている人たちの集まりを「スウォーム（群れ）」と呼びます。スウォームを見分ける名札が **infohash** です。torrent ファイルの中の `info` という部分（ファイル名・大きさ・ピースの大きさ・各ピースのハッシュなど）をバイト列にして、ハッシュ関数に通した値です。

**ハッシュ関数。** どんな長さのデータからも決まった長さの値（指紋のようなもの）を作る計算です。入力が 1 バイトでも違えば、出てくる値はまったく別物になります。BitTorrent v1 は SHA-1（40 文字の 16 進数、`btih`）、v2 は SHA-256（64 文字、`btmh`）を使います。中身が同じでも、`info` の書き方が 1 バイト違えば infohash は別になり、**別のスウォームとして扱われます**。持っている人が二手に分かれるので、どちらも集まりが小さくなります。

**Go と Rust は「コンパイルする」言語。** Python のように実行するたびにソースを読みながら動かす言語と違い、Go と Rust は先にコンパイラがソースコードを機械語の実行ファイル（バイナリ）に変換し、そのバイナリを動かします。Go は `go build`、Rust は `cargo build` がこの変換です。この記事の録画でも、まずビルドしてから `bin/pack-go` や `pack-rs` というできあがったバイナリを実行しています。Rust の `cargo` は、使う部品（クレート。ここでは SHA-1 と SHA-256 の実装）を先にダウンロードしてからコンパイルします。

**bencode とパディング。** `info` をバイト列にする書き方が bencode です（整数は `i42e`、文字列は `5:hello` のように長さを前に付ける）。辞書のキーの並べ方まで決まっているので、同じ中身なら同じバイト列になります。一方「どのファイルをどの順で並べるか」「ピースを何バイトにするか」「パディング（ファイルの終わりをピースの境目にそろえるための詰め物ファイル）にどんな名前を付けるか」は道具ごとに自由で、ここが割れる原因になります。

## 何を試したか

<!-- fig:canonical-infohash-fig-what-spec-fixes.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-what-spec-fixes.svg" alt="仕様が決めること"><figcaption>Canonical Packing Standard v1 が固定する 4 つの選択</figcaption></figure>
<!-- /fig -->

<!-- fig:canonical-infohash-fig-four-tools.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-four-tools.svg" alt="書いた4つの道具"><figcaption>Before と After、Go と Rust で書いた 4 つの道具</figcaption></figure>
<!-- /fig -->

2026-12-13 の Hacker News に載った [Deterministic BitTorrent Infohashes for Open-Weight Models](https://github.com/pirateface/pirateface_cli/blob/main/docs/PACKING_SPEC.md)（[HN のスレッド](https://news.ycombinator.com/item?id=50876782)）は、オープンウェイトのモデル（重みが公開された AI モデル）を BitTorrent で配るための仕様「Canonical Packing Standard v1」です。中身は、上の「道具ごとに自由」だった選択をすべて 1 つに決めるものです。

- 形: いつも v1 と v2 を両方持つ「ハイブリッド」の複数ファイル形式
- ファイルの順: パスを `/` で区切った部品ごとに、UTF-8 のバイト列で並べる（`a/b` が `a.txt` より先）
- ピースの大きさ: 合計サイズだけで決める（256 KiB〜256 MiB）
- パディング: ファイルが 2 つ以上なら、各ファイルの後ろに `.pad/<番号>-<長さ>` という名前で入れる
- 仕様の文面だけで実装を確かめられる「オフラインのテストベクタ」（小さな入力と、出るべき infohash）付き

確かめたかったのは 2 つです。(1) 決めごとがないと、本当に別々の道具で infohash が割れるのか。(2) 仕様の文面だけを読んで 2 つの言語で別々に書いた実装が、同じ infohash になり、テストベクタにも一致するのか。

そこで、仕様を読んで次の 4 つの小さな道具を書きました（どれも数百行。リポジトリの `experiments/canonical-infohash/`）。

| | Go（`pack-go`） | Rust（`pack-rs`） |
|---|---|---|
| Before | 昔ながらの v1 だけの torrent。パスを文字列のまま並べ、ピースは約 1500 個になる大きさ（今回は 64 KiB）、パディングなし | 仕様どおりのハイブリッド。ただしパディングの名前だけ BEP 47 / libtorrent 流の `.pad/<長さ>` |
| After | 仕様どおり | 仕様どおり（Before からの差は 2 行） |

同じ架空のモデルフォルダ（7 ファイル、65 MiB、中身は固定の種から作った乱数）を、書き込む順番と更新時刻だけ変えて 2 つ用意し、それぞれ 10 回ずつ詰めて infohash を比べました。

## なぜ選んだか

この日の収集データで fit スコアは **2.337** で 2 位でした。

| 要素 | 値 |
|---|---|
| 興味トピック「テスト・品質・仕様」（URL の `PACKING_SPEC.md` の `spec` に一致） | +1.3 |
| 興味トピック「開発者ツール・ローカル実行」（URL の `pirateface_cli` の `cli` に一致） | +0.6 |
| 人気度 0.5 × log1p(229 points) / log1p(500) | +0.437 |

1 位は数学の論文 PDF で、手元で動かすものではありません。この記事は仕様書そのもので、テストベクタまで載っているので、10 分ほどで「書いて・動かして・答え合わせする」ことができます。なお、どちらの加点もタイトルではなく URL の一部（`_spec`、`_cli`）に当たったもので、「Open-Weight」はハイフンがあるため「ML」トピックの `open weight` には当たっていません。キーワード照合の粗さがここにも出ています。

## 環境（サンドボックス）

すべて `uv run digest term canonical-infohash` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、Playwright、Node 24）に、Go 1.27.5（go.dev の配布物をチェックサム確認して展開）と Rust 1.100.1（rustup の minimal プロファイル）を追加。CPU は arm64。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: Rust のクレート（`sha1` 0.10.7、`sha2` 0.10.9。`Cargo.lock` で固定）を取ってくる `cargo fetch` の段階だけ開け、ビルドと実行の手順はすべて `--network none` で動かしました。Go 側は標準ライブラリだけです。
- Before と After は、それぞれ実験フォルダの新しいコピーと空の Go ビルドキャッシュから始めます。

## コードの Before / After

<!-- fig:canonical-infohash-fig-sort-order.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-sort-order.svg" alt="並び順のちがい"><figcaption>Before は文字列のまま、After は区切りごとに並べる</figcaption></figure>
<!-- /fig -->

Go の Before と After の違いは、ファイルの並べ方とピースの大きさの決め方です（このほか After は、v2 用のマークルツリー = 16 KiB ごとのハッシュを 2 つずつまとめてハッシュし直し、最後に 1 つの「根」にする計算と、パディングを足しています）。Before はパスを文字列のまま比べるので、`tokenizer.json` と `tokenizer/special_tokens_map.json` は 10 文字目の `.`（0x2E）と `/`（0x2F）の比較になり、`tokenizer.json` が先です。After は `/` で区切った部品ごとに比べるので、最初の部品 `tokenizer.json` と `tokenizer` を比べることになり、短い `tokenizer`（フォルダ）の中身が先になります。並び順が違えば `files` の並びも v1 のピースの区切りも変わるので、infohash も変わります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-go">	sort.Slice(files, func(i, j int) bool {
		return strings.Join(files[i].parts, &quot;/&quot;) &lt; strings.Join(files[j].parts, &quot;/&quot;)
	})
	return files, err
}

// pieceLength aims at about 1500 pieces: 16 KiB up to 16 MiB.
func pieceLength(total int64) int64 {
	plen := int64(16 * 1024)
	for plen &lt; 16&lt;&lt;20 &amp;&amp; total/plen &gt; 1500 {
		plen *= 2
	}
	return plen
}</code></pre></div>
<div class="compare-after"><pre><code class="language-go">	sort.Slice(files, func(i, j int) bool { return lessParts(files[i].parts, files[j].parts) })
	return files, err
}

func lessParts(a, b []string) bool {
	for k := 0; k &lt; len(a) &amp;&amp; k &lt; len(b); k++ {
		if a[k] != b[k] {
			return a[k] &lt; b[k] // Go compares strings bytewise
		}
	}
	return len(a) &lt; len(b)
}

// pieceLength depends on the total size alone: 256 KiB up to 256 MiB.
func pieceLength(total int64) int64 {
	exp := 18
	for exp &lt; 26 &amp;&amp; float64(total)/float64(int64(1)&lt;&lt;exp) &gt; 2000 {
		exp++
	}
	for float64(total)/float64(int64(1)&lt;&lt;exp) &gt; 57000 &amp;&amp; exp &lt; 28 {
		exp++
	}
	return 1 &lt;&lt; exp
}</code></pre></div>
<figcaption>Go: ファイルの並べ方とピースの大きさ。Before は文字列のまま比べ、ピースは約 1500 個になる大きさ。After は部品ごとに比べ、ピースは合計サイズだけで決まる（before/go/main.go 49〜62 行 / after/go/main.go 53〜76 行）</figcaption>
</figure>

Rust の Before と After の違いは、パディングの名前の 1 か所だけです。どちらもパディングは「名前のある空のファイル」として `info` の `files` に入るので、名前が違えば infohash も違います。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-rust">        if files.len() &gt; 1 {
            let pad = (plen - f.size % plen) % plen;
            if pad &gt; 0 {
                h.write(&amp;vec![0u8; pad as usize]);
                let pad_name = format!(&quot;{}&quot;, pad);
                list.push(dict(vec![(&quot;attr&quot;, s(&quot;p&quot;)), (&quot;length&quot;, B::Int(pad as i64)), (&quot;path&quot;, B::List(vec![s(&quot;.pad&quot;), s(&amp;pad_name)]))]));
                pads += 1;
            }</code></pre></div>
<div class="compare-after"><pre><code class="language-rust">        if files.len() &gt; 1 {
            let pad = (plen - f.size % plen) % plen;
            if pad &gt; 0 {
                h.write(&amp;vec![0u8; pad as usize]);
                let pad_name = format!(&quot;{}-{}&quot;, idx + 1, pad);
                list.push(dict(vec![(&quot;attr&quot;, s(&quot;p&quot;)), (&quot;length&quot;, B::Int(pad as i64)), (&quot;path&quot;, B::List(vec![s(&quot;.pad&quot;), s(&amp;pad_name)]))]));
                pads += 1;
            }</code></pre></div>
<figcaption>Rust: パディングの名前。Before は .pad/&lt;長さ&gt;、After は .pad/&lt;ファイルの番号&gt;-&lt;長さ&gt;（before/rust/src/main.rs 211〜218 行 / after/rust/src/main.rs 211〜218 行）</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。手順は両側とも同じ 7 つです: バージョン確認 → モデルフォルダを 2 つ作る → Go をビルド → Rust をビルド → 2 つの道具で詰める → 2 コピー × 10 回ずつ詰めて比べる → テストベクタと照合。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/canonical-infohash-term-before.mp4" poster="../../media/canonical-infohash-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/canonical-infohash-term-after.mp4" poster="../../media/canonical-infohash-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before、右が After。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 40 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/canonical-infohash-demo.mp4" poster="../../media/canonical-infohash-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:canonical-infohash-fig-result-count.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-result-count.svg" alt="2種類から1種類へ"><figcaption>infohash は 2 種類から 1 種類に。テストベクタも一致</figcaption></figure>
<!-- /fig -->

同じフォルダを 2 つの道具で詰めた結果です。Before は Go と Rust で infohash が違い、After は v1（`btih`）も v2（`btmh`）も一致しました。Rust の Before と After を比べると、`info` の大きさが 6809 バイトと 6823 バイトで、パディングの名前の文字数の差（7 個 × 2 文字）だけ違います。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/pack-go ../data/a/tiny-model; rust/target/release/pack-rs ../data/a/tiny-model
pack-go  layout=v1 files=7 pads=0 piece=64KiB info=21242B
  btih 5520888b2c2a45104bc0e788659ea12606075194
  btmh -
pack-rs  layout=hybrid files=7 pads=7 piece=256KiB info=6809B
  btih 2dacc5879ed9978c4594107939f6d1ba6b8e5163
  btmh 41fbbaed8cf42766e3112550fa3f9096d5a9adaf9dff564e20e0359c2e0a7058
[exit 0 · 0.27 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bin/pack-go ../data/a/tiny-model; rust/target/release/pack-rs ../data/a/tiny-model
pack-go  layout=hybrid files=7 pads=7 piece=256KiB info=6823B
  btih 4a6e0aa263e7cf2a2c6ac490e4acb27886b8192d
  btmh 0d4b1caadb0d80b7118fc3e035f84741a7bc8fce91fd693cbc7c95796ebd4f7e
pack-rs  layout=hybrid files=7 pads=7 piece=256KiB info=6823B
  btih 4a6e0aa263e7cf2a2c6ac490e4acb27886b8192d
  btmh 0d4b1caadb0d80b7118fc3e035f84741a7bc8fce91fd693cbc7c95796ebd4f7e
[exit 0 · 0.30 s]</code></pre></div>
<figcaption>同じフォルダ（コピー a）を Go と Rust で詰めた出力</figcaption>
</figure>

2 コピー × 10 回ずつ詰めた結果です。Before でも、それぞれの道具は 20 回とも同じ infohash を出しています（書き込み順や更新時刻には左右されない）。割れているのは **道具と道具の間** です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 ../check.py bin/pack-go rust/target/release/pack-rs
tool      runs  distinct btih  btih                                      median  (min-max) s
pack-go     20              1  5520888b2c2a45104bc0e788659ea12606075194  0.049  (0.038-0.064)
pack-rs     20              1  2dacc5879ed9978c4594107939f6d1ba6b8e5163  0.198  (0.194-0.214)
distinct infohashes across all tools: 2  -&gt; the swarm splits
[exit 0 · 5.26 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../check.py bin/pack-go rust/target/release/pack-rs
tool      runs  distinct btih  btih                                      median  (min-max) s
pack-go     20              1  4a6e0aa263e7cf2a2c6ac490e4acb27886b8192d  0.090  (0.082-0.112)
pack-rs     20              1  4a6e0aa263e7cf2a2c6ac490e4acb27886b8192d  0.199  (0.195-0.207)
distinct infohashes across all tools: 1  -&gt; one swarm
[exit 0 · 6.18 s]</code></pre></div>
<figcaption>2 コピー × 10 回ずつ詰めた集計</figcaption>
</figure>

<figure class="diagram"><img src="../../media/canonical-infohash-chart-agreement.svg" alt="1 回の実行を 1 点として、出た infohash の値で色分け。Before は 2 色、After は 1 色"><figcaption>1 回の実行を 1 点として、出た infohash の値で色分け。Before は 2 色、After は 1 色</figcaption></figure>

仕様のオフラインのテストベクタ（`a/b` = "x" × 16385 バイト、`a.txt` = "hello"、フォルダ名 `golden`）との照合です。Before は 2 つとも不一致で、After は 2 つとも一致しました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash ../golden.sh bin/pack-go rust/target/release/pack-rs
spec  btih d43217e5af66216a8e48ce8c10d05fd9d2aa1909
      btmh d32a8c1e6387e894af6f1edea849b007500cd690e549a847f52abc1355b2df98
FAIL  pack-go  btih 3023f4db869ce75040e59661991f58a21bd07eed  btmh -...
FAIL  pack-rs  btih fe042c0cd428e557d64a0854fe0b796e54fcffa6  btmh 7a566e6f64ac2924...
[exit 1 · 0.01 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bash ../golden.sh bin/pack-go rust/target/release/pack-rs
spec  btih d43217e5af66216a8e48ce8c10d05fd9d2aa1909
      btmh d32a8c1e6387e894af6f1edea849b007500cd690e549a847f52abc1355b2df98
PASS  pack-go  btih d43217e5af66216a8e48ce8c10d05fd9d2aa1909
PASS  pack-rs  btih d43217e5af66216a8e48ce8c10d05fd9d2aa1909
[exit 0 · 0.01 s]</code></pre></div>
<figcaption>仕様のテストベクタとの照合。Before は終了コード 1、After は 0</figcaption>
</figure>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:canonical-infohash-fig-how-compared.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-how-compared.svg" alt="比べ方"><figcaption>2 コピー × 10 回ずつ詰め、infohash の種類を数える</figcaption></figure>
<!-- /fig -->

<!-- fig:canonical-infohash-fig-pack-time.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-pack-time.svg" alt="詰める時間"><figcaption>1 回詰める時間の中央値。Go の After は約 1.8 倍</figcaption></figure>
<!-- /fig -->

時間も測りましたが、主役は「一致するかどうか」です。時間は参考として載せます。

- 方法: 道具ごとに 1 回空回ししてから、コピー a と b に 10 回ずつ、計 20 回、プロセスの起動から終了までの壁時計時間を測りました（ファイルはメモリ上のキャッシュに載った状態）。コンテナは CPU 2 個、Apple Silicon の Mac 上の arm64 です。

<figure class="diagram"><img src="../../media/canonical-infohash-chart-pack-time.svg" alt="1 回詰めるのにかかった時間。点が 1 回、縦棒が中央値"><figcaption>1 回詰めるのにかかった時間。点が 1 回、縦棒が中央値</figcaption></figure>

| | Before 中央値（最小〜最大） | After 中央値（最小〜最大） |
|---|---|---|
| Go | 0.049 秒（0.038〜0.064） | 0.090 秒（0.082〜0.112） |
| Rust | 0.198 秒（0.194〜0.214） | 0.199 秒（0.195〜0.207） |

- 示すこと: Go の After は Before の約 1.8 倍かかりました。After は v1 用の SHA-1 に加えて v2 用の SHA-256 も全データに計算し、パディングの 0 も SHA-1 に通すので、計算が増えた分です。Rust は Before と After で計算量が同じ（違いは名前だけ）で、時間も同じでした。これは対照として働いています。
- 示さないこと: 言語の速さ比べではありません。Rust が Go より遅いのは、使ったクレートの既定設定と Go の標準ライブラリの実装の差かもしれませんが、調べていません。また、実験全体を 3 回動かしたところ、Go の Before の中央値は 0.102 / 0.052 / 0.049 秒と回によって約 2 倍動きました（After / Before の比は 1.8〜2.0 倍で安定）。絶対値は環境しだいです。
- 確かめていないこと: 仕様にある「実在のモデルを使ったテストベクタ」（21 MB と 992 GB のモデル）はダウンロードが必要なので試していません。記事の CLI（pirateface）そのものもインストールしていません。今回の 4 つの道具は、仕様の文面から書いたものです。

## まとめ

<!-- fig:canonical-infohash-fig-summary.svg -->
<figure class="diagram"><img src="../../media/canonical-infohash-fig-summary.svg" alt="まとめ"><figcaption>分かったことと、確かめていないこと</figcaption></figure>
<!-- /fig -->

- 決めごとがないと、それぞれの道具は自分の中では毎回同じ infohash を出すのに、道具同士では割れる。Rust ではパディングの名前を変えただけで割れた。
- 仕様の文面だけから Go と Rust で別々に書いた実装が、同じ infohash になり、仕様のテストベクタにも一致した。テストベクタがあるおかげで、元の実装（Python）を読まずに答え合わせができる。
- 代わりに、v1 だけの torrent より計算は増える（今回の Go では約 1.8 倍）。

## 再現方法

```sh
uv run digest term canonical-infohash   # 取得 → 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/canonical-infohash/run.json                    # 手順ごとの出力・終了コード・時間
cat sandbox/out/canonical-infohash/after/results/check.json    # 20 回ずつの infohash と時間
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
