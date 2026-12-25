+++
title = "Ruby 4.1 を 4.0 と同じ箱でビルドして測った: Ractor の並列 JSON 解析、起動時間、ZJIT と YJIT"
date = 2026-12-26
tags = ["ruby", "jit", "ractor", "benchmark", "cli", "hands-on"]
summary = "2026-12-25 に出た Ruby 4.1.0 と、ひとつ前の 4.0.10 を公式 tarball からビルドし、CPU 2 個・ネットワークなしのサンドボックスで比べた。Ractor で JSON を 4 並列で解析する時間は 0.802 秒から 0.390 秒（fork の対照は 0.494 秒と 0.487 秒で変わらず）、ruby -e 0 の起動は 26.6 ms から 19.4 ms。ZJIT は 4.1 で 6 本中 3 本で YJIT より 5% 以上速く、1 本で 5% 以上遅かった。4.0 の ZJIT は 5 本で YJIT より遅かった。"
video = "ruby-4-1-zjit-ractor-explainer.mp4"
poster = "ruby-4-1-zjit-ractor-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:ruby-4-1-zjit-ractor-fig-premise-interp.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-premise-interp.svg" alt="インタプリタと JIT"><figcaption>Ruby はバイトコードを解釈して動き、JIT がよく使う所を機械語にする</figcaption></figure>
<!-- /fig -->

<!-- fig:ruby-4-1-zjit-ractor-fig-premise-ractor.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-premise-ractor.svg" alt="スレッド・Ractor・fork"><figcaption>スレッドは同時に 1 本、Ractor と fork は本当に並列で動く</figcaption></figure>
<!-- /fig -->

この記事は、Ruby をあまり触ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Ruby はインタプリタで動く言語。** Go や Rust のように先にソースコードを機械語のバイナリへ変換（コンパイル）してから動かすのではなく、Ruby は実行するたびに `ruby` というプログラムがソースを読み、内部の命令列（バイトコード）に直して、それを 1 命令ずつ解釈しながら動かします。この「1 命令ずつ解釈する部分」をインタプリタと呼びます。手軽な反面、同じ処理を何度も繰り返すとき、毎回「この命令は何だったか」を調べ直すぶん遅くなります。

**JIT（ジャストインタイム）コンパイラ。** よく実行される部分だけを、実行中にその場で機械語へ変換して速くする仕組みです。Ruby には 2 つあります。**YJIT** は Ruby 3.1 から入った JIT で、実行しながら少しずつ「基本ブロック」という小さな単位で機械語を作ります。**ZJIT** は Ruby 4.0 で実験的に入った次の世代の JIT で、メソッド 1 つをまとめて見てから最適化した機械語を作ります。どちらも `ruby --yjit`、`ruby --zjit` で有効になり、何も付けなければインタプリタだけで動きます。JIT は最初の数回で「よく使われる場所」を見つけてから変換するので、測るときは何回か空回し（ウォームアップ）してから時間を取ります。

**Ractor とは。** Ruby には GVL（グローバル VM ロック）という仕組みがあり、ふつうのスレッドをいくつ作っても Ruby のコードは同時に 1 本しか動きません。**Ractor** は、オブジェクトを互いに共有しない「小部屋」をいくつも作り、その部屋ごとに本当に並列で Ruby を動かすための仕組みです。部屋どうしはメッセージ（`send` と `receive`）でやりとりし、`send(move: true)` を使うと文字列をコピーせずに相手の部屋へ「移す」ことができます。昔から並列化には **fork**（プロセスを丸ごと複製して別の OS プロセスとして動かす）が使われてきましたが、プロセスどうしはメモリを共有しないので、データはパイプなどで送る必要があります。

**GC（ガベージコレクション）。** 使い終わったオブジェクトのメモリを自動で回収する仕組みです。Ruby 4.0 までは GC がプロセス全体で 1 つで、どれか 1 つの Ractor のためにメモリ回収が始まると、ほかの Ractor もみな止まって待つ必要がありました。Ruby 4.1 では GC が Ractor ごとに動くようになり、他の部屋を止めずに自分の分だけ回収できます。これが今回いちばん確かめたかった変更です。

**起動時間と did_you_mean。** `ruby` を起動すると、本体のほかに RubyGems（ライブラリ管理）や、エラーを分かりやすく出すための gem（`error_highlight`、`syntax_suggest`、`did_you_mean`）を読み込みます。`did_you_mean` は `putz` のような打ち間違いに「Did you mean? puts」と候補を出してくれるものです。4.1 ではこれらを、エラーが起きるまで読み込まない（遅延読み込み）ようにしました。

**ベンチマークの見方。** この記事の時間はどれも「短いほど速い」です。同じ条件を 10 回以上繰り返して中央値（真ん中の値）と最小〜最大を出しています。倍率は「4.0 の時間 ÷ 4.1 の時間」や「ZJIT の時間 ÷ YJIT の時間」で、ZJIT ÷ YJIT が 1.0 より小さければ ZJIT のほうが速いことを意味します。

## 何を試したか

<!-- fig:ruby-4-1-zjit-ractor-fig-claims.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-claims.svg" alt="確かめた 3 つの主張"><figcaption>リリースノートと記事の主張のうち、手元で測れる 3 つを選んだ</figcaption></figure>
<!-- /fig -->

2026-12-25 の Hacker News に載った [What's New in Ruby 4.1](https://nithinbekal.com/posts/ruby-4-1/)（[HN のスレッド](https://news.ycombinator.com/item?id=51045612)）は、同じ日に出た Ruby 4.1.0 の変更点をまとめた記事です。数字の出どころは [公式のリリースノート](https://www.ruby-lang.org/en/news/2026/12/25/ruby-4-1-0-released/) と記事本文で、今回はそのうち手元で測れる 3 つを選びました。

| 主張 | 出どころ | 主張の数字 |
|---|---|---|
| Ractor ごとの GC で、Ractor が並列で伸びるようになった | リリースノート | 16 並列で 4.0 の 8.27 秒 → 4.1 の 0.96 秒（約 8.6 倍）。2 並列 0.68 → 0.53 秒、4 並列 1.20 → 0.53 秒。fork は 1.35 → 1.26 秒 |
| エラー表示用の gem の遅延読み込みで、起動が速くなった | 記事（M1 Pro） | あるスクリプトの起動が 114 ms → 30 ms（3.8 倍） |
| ZJIT が本番で使える段階になり、YJIT より速い場面が多い | リリースノート | rubybench の 49 本（マイクロベンチを除く）中 30 本で ZJIT が速い。実アプリに近い 16 本では平均約 3% 遅い |

Ractor の比較は、リリースノートの説明（「メインの Ractor（または親プロセス）が 20000×N 個の JSON 文書を作って N 個のワーカーに渡し、ワーカーが解析する。Ractor は `send(move: true)` で受け取り、fork したプロセスはパイプで受け取る」）を読んで、同じ形のプログラムを書き直しました（`experiments/ruby-4-1-zjit-ractor/bench/ractor_json.rb`）。公開されたコードはないので、文書の形（約 450 バイトの JSON。中身はこちらで決めたもの）や細部は自分で決めています。「文書を作りながら渡す」と読むか「先に作っておいて渡す」と読むかで結果が変わりそうだったので、**inline**（作りながら渡す。作る時間も計測に入る）と **pre**（先に全部作り、渡して解析する時間だけ測る）の両方を測りました。

JIT の比較は、Ruby チームが使っているベンチマーク集 [ruby-bench](https://github.com/ruby/ruby-bench) をコミット固定で取ってきて、gem のインストールなしで動く 6 本（optcarrot = ファミコンのエミュレータ、rubykon = 囲碁の探索、ruby-json = Ruby で書いた JSON パーサ、binarytrees・nbody・fannkuchredux = 言語比較でおなじみの小さな計算）を、インタプリタ・YJIT・ZJIT の 3 通りで動かしました。6 本とも ruby-bench の分類では「Other」で、リリースノートの「30/49」の母集団に入っている種類です。

## なぜ選んだか

<!-- fig:ruby-4-1-zjit-ractor-fig-controls.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-controls.svg" alt="動かないはずの対照"><figcaption>Ractor には fork、起動には gem を読まない起動を対照に置いた</figcaption></figure>
<!-- /fig -->

Ruby のメジャーリリースは毎年 12 月 25 日に出ます。リリースノートには大きな数字が並びますが、その数字は 16 コアのマシンや本番サーバーのような、読者の手元とは違う環境で取られたものです。ノート PC の Docker のような CPU が 2 個しかない環境で同じ方向の差が出るのか、出るならどれくらいかは、Ruby 4.1 に上げるか考える人にとって役に立つと考えました。

指標は triage の案から変えています。案にあった「Rails 相当のベンチマークのメモリ」は gem を大量に入れる必要があり、ネットワークなしの計測と相性が悪いのでやめ、代わりに Ractor の比較に **fork の対照**（4.1 の Ractor GC の変更とは関係ないので、動かないはず）と、起動時間に **`--disable-gems` の対照**（遅延読み込みの対象を最初から読まない。差はほぼ出ないはず）を入れました。対照が動かないことで、「Ruby 4.1 が全体的に速くなった」のではなく「Ractor と起動の部分が変わった」ことを切り分けられます。

## 環境（サンドボックス）

<!-- fig:ruby-4-1-zjit-ractor-fig-setup.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-setup.svg" alt="サンドボックスと測り方"><figcaption>取得とビルドだけネットあり、計測は CPU 2 個・ネットなしで行った</figcaption></figure>
<!-- /fig -->

- Docker のサンドボックス（Ubuntu 24.04、aarch64）。`--cpus 2 --memory 2g --cap-drop=ALL --security-opt no-new-privileges`。**計測の手順はすべて `--network none`**（ネットワークなし）で動かしました。
- ネットワークを使ったのは取得とビルドの段階（`fetch.sh`）だけです。取ってきたものと確かめ方:
  - `ruby-4.0.10.tar.gz` と `ruby-4.1.0.tar.gz`: cache.ruby-lang.org から。各リリース告知に載っている sha256 と照合。
  - json 3.3.2（リリースノートのベンチマークと同じ版）: rubygems.org の `.gem` を、rubygems.org の API が出す sha256 と照合。中の C 拡張を、それぞれの Ruby でビルドしました。4.0 と 4.1 で同じ json を使うためです。
  - ruby-bench: コミット `ad736c2140ac3baa10b7fab4ed18f760f27a47d9`（2026-12-21）の tarball を sha256 を固定して取得。gem は使っていません。
- Ruby は両方とも `./configure --enable-yjit --enable-zjit` でソースからビルド（YJIT と ZJIT は Rust で書かれているので、イメージに入っている rustc 1.100.1 を使用）。イメージに OpenSSL・zlib・libyaml の開発用ファイルがないので、その拡張はビルドされていませんが、今回の計測では使いません。
- 安全面: 公式の配布元からだけ取得し、ハッシュを照合しました。外部へ通信するもの、アカウント、API キーは使っていません。ベンチマークはどれも自分のコンテナの中で完結する計算です。
- 別の記事の実験と同時に走らないよう、計測はマシン全体のロックを取ってから行いました。ただし他の記事の動画の書き出しは並行して動いていたので、絶対値は揺れます（後述）。

## コードの Before / After

ベンチマークの中心部分です。左が Ractor、右が fork。どちらもワーカーに文書を順番に配り、ワーカーは `JSON.parse` して件数と検算用の合計を返します。最後に「全文書をちょうど 1 回ずつ解析したか」「合計が期待どおりか」を確かめ、違えば `SANITY FAIL` で止まります。

<figure class="compare" data-labels="Ractor,fork">
<div class="compare-before"><pre><code class="language-ruby">if mode == &quot;ractor&quot;
  workers = Array.new(n) do
    Ractor.new do
      count = sum = 0
      while (s = Ractor.receive) != :done
        sum += work(s)
        count += 1
      end
      [count, sum]
    end
  end
  each_doc.call { |d, i| workers[i % n].send(d, move: true) }
  workers.each { |w| w.send(:done) }
  workers.map(&amp;:value)</code></pre></div>
<div class="compare-after"><pre><code class="language-ruby">kids = []
n.times do
  r, w = IO.pipe
  rr, rw = IO.pipe
  pid = fork do
    w.close; rr.close
    kids.each { |_, ow, orr| ow.close; orr.close }  # earlier siblings&#x27; pipe ends, or they never see EOF
    count = sum = 0
    r.each_line { |line| sum += work(line); count += 1 }
    rw.puts &quot;#{count} #{sum}&quot;
    exit!(0)
  end
  r.close; rw.close
  kids &lt;&lt; [pid, w, rr]
end
each_doc.call { |d, i| kids[i % n][1].puts(d) }
kids.map do |pid, w, rr|
  w.close
  res = rr.read.split.map(&amp;:to_i)
  Process.wait(pid)
  res
end</code></pre></div>
<figcaption>同じ文書を N 個のワーカーに配って解析する。Ractor は send(move: true) で文字列を移し、fork はパイプで送る（bench/ractor_json.rb）</figcaption>
</figure>

最初の手順では、それぞれの Ruby が何者かを確かめています。YJIT と ZJIT が両方組み込まれていること、json 3.3.2 の C 拡張を使っていることを確かめ、違えば止まります。ついでに 4.1 の小さな変更が 2 つ見えます。`Symbol#to_s` の結果が凍結（変更不可）になったこと、そして `Ractor.new` で出ていた「experimental」の警告が 4.1 では出なくなったことです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ ./ruby ../bench/sanity.rb
ruby 4.0.10 (2026-11-19 revision a704b7cd95) +PRISM [aarch64-linux]
yjit_built=true zjit_built=true
json=3.3.2 parser=JSON::Ext::Parser
Symbol#to_s frozen?=false
../bench/sanity.rb:7: warning: Ractor API is experimental and may change in future versions of Ruby.
Ractor value=2
sanity ok</code></pre></div>
<div class="compare-after"><pre><code>$ ./ruby ../bench/sanity.rb
ruby 4.1.0 (2026-12-25 revision 149c31e378) +PRISM [aarch64-linux]
yjit_built=true zjit_built=true
json=3.3.2 parser=JSON::Ext::Parser
Symbol#to_s frozen?=true
Ractor value=2
sanity ok</code></pre></div>
<figcaption>./ruby ../bench/sanity.rb の出力。左が Ruby 4.0.10、右が Ruby 4.1.0</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（0.7 秒を超える待ちは早送りして、画面下に実時間を出しています）。Before が Ruby 4.0.10、After が Ruby 4.1.0 で、打つコマンドは両側でまったく同じ 4 つです: Ruby の確認 → 起動時間 → Ractor と fork → ruby-bench。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/ruby-4-1-zjit-ractor-term-before.mp4" poster="../../media/ruby-4-1-zjit-ractor-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/ruby-4-1-zjit-ractor-term-after.mp4" poster="../../media/ruby-4-1-zjit-ractor-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Ruby 4.0.10、右が Ruby 4.1.0。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

## 結果の Before / After

### Ractor: 4 並列で約 2 倍。fork は変わらない

<!-- fig:ruby-4-1-zjit-ractor-fig-ractor-result.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-ractor-result.svg" alt="Ractor 4 並列の時間"><figcaption>4 並列で Ractor は 0.802 秒から 0.390 秒、fork はほぼ同じ</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I ../bench/drive.py ractor ./ruby results/ractor.json
inline ractor N=1   20000 docs  median 0.095 s  (min 0.089, max 0.101, n=10)
inline ractor N=2   40000 docs  median 0.235 s  (min 0.214, max 0.277, n=10)
inline ractor N=4   80000 docs  median 0.802 s  (min 0.764, max 0.851, n=10)
inline fork   N=1   20000 docs  median 0.120 s  (min 0.109, max 0.131, n=10)
inline fork   N=2   40000 docs  median 0.195 s  (min 0.182, max 0.215, n=10)
inline fork   N=4   80000 docs  median 0.494 s  (min 0.471, max 0.562, n=10)
pre    ractor N=1   20000 docs  median 0.083 s  (min 0.079, max 0.087, n=10)
pre    ractor N=2   40000 docs  median 0.153 s  (min 0.135, max 0.167, n=10)
pre    ractor N=4   80000 docs  median 0.314 s  (min 0.304, max 0.477, n=10)
pre    fork   N=1   20000 docs  median 0.085 s  (min 0.078, max 0.102, n=10)
pre    fork   N=2   40000 docs  median 0.111 s  (min 0.104, max 0.123, n=10)
pre    fork   N=4   80000 docs  median 0.201 s  (min 0.188, max 0.223, n=10)</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I ../bench/drive.py ractor ./ruby results/ractor.json
inline ractor N=1   20000 docs  median 0.098 s  (min 0.079, max 0.105, n=10)
inline ractor N=2   40000 docs  median 0.174 s  (min 0.157, max 0.200, n=10)
inline ractor N=4   80000 docs  median 0.390 s  (min 0.372, max 0.418, n=10)
inline fork   N=1   20000 docs  median 0.137 s  (min 0.120, max 0.148, n=10)
inline fork   N=2   40000 docs  median 0.242 s  (min 0.193, max 0.279, n=10)
inline fork   N=4   80000 docs  median 0.487 s  (min 0.472, max 0.695, n=10)
pre    ractor N=1   20000 docs  median 0.072 s  (min 0.068, max 0.075, n=10)
pre    ractor N=2   40000 docs  median 0.088 s  (min 0.078, max 0.093, n=10)
pre    ractor N=4   80000 docs  median 0.176 s  (min 0.137, max 0.204, n=10)
pre    fork   N=1   20000 docs  median 0.072 s  (min 0.070, max 0.075, n=10)
pre    fork   N=2   40000 docs  median 0.094 s  (min 0.087, max 0.116, n=10)
pre    fork   N=4   80000 docs  median 0.171 s  (min 0.161, max 0.195, n=10)</code></pre></div>
<figcaption>Ractor と fork で JSON を並列に解析した時間。左が 4.0.10、右が 4.1.0。各行は 10 回の中央値（最小〜最大）</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-chart-ractor.svg" alt="N 並列で JSON を解析した時間。Ractor（作りながら渡す）の N=4 で 4.0.10 は 0.80 秒、4.1.0 は 0.39 秒。fork は両方 0.49 秒"><figcaption>N 並列で JSON を解析した時間。点は 1 回の実行、線は中央値。左上の Ractor（作りながら渡す）だけが大きく開く</figcaption></figure>

- **作りながら渡す（inline）Ractor、4 並列**: 4.0.10 の 0.802 秒（0.764〜0.851）から 4.1.0 の 0.390 秒（0.372〜0.418）へ、**2.05 倍**。2 並列では 0.235 → 0.174 秒（1.35 倍）、1 並列では 0.095 → 0.098 秒でほぼ同じでした。並列数が増えるほど差が開くのは、「GC が全員を止める」コストが Ractor の数とともに増えるという説明と合っています。
- **対照の fork、4 並列**: 0.494 秒 → 0.487 秒（1.01 倍）。fork のほうはプロセスごとに GC が別なので、4.1 の変更の影響を受けないはずで、実際ほぼ動きませんでした。
- **先に作っておく（pre）場合**: Ractor 4 並列は 0.314 → 0.176 秒（1.78 倍）、fork は 0.201 → 0.171 秒（1.18 倍）。こちらは fork も 1 割強速くなっていて（GC のスロットサイズが 5 種類から 12 種類に増えた、などの全体の改善と考えられますが確かめていません）、Ractor 固有の伸びはそのぶん差し引いて見る必要があります。
- 4.0.10 では 4 並列の Ractor（0.802 秒）が fork（0.494 秒）より遅かったのが、4.1.0 では Ractor（0.390 秒）が fork（0.487 秒）より速くなりました。「Ractor を使うより fork のほうがまし」だった状況が、少なくともこの処理では逆転しています。

リリースノートの「16 並列で 8.6 倍」は、CPU が 2 個のこの環境では確かめられません。4 並列でもすでに CPU 数を超えているので、CPU がもっと多いマシンでは差はさらに開くと予想されますが、それは今回の数字からは言えません。

### 起動時間: ruby -e 0 は 26.6 ms → 19.4 ms

<!-- fig:ruby-4-1-zjit-ractor-fig-boot-result.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-boot-result.svg" alt="起動時間の比較"><figcaption>起動は 26.6 ms から 19.4 ms。gem を読まない対照はどちらも数 ms</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I ../bench/drive.py boot /work/cache/ruby-4.0.10/bin/ruby results/boot.json
ruby -e 0                    median    26.6 ms  (min 23.9, max 31.1, n=20)
ruby --disable-gems -e 0     median     3.5 ms  (min 2.8, max 4.9, n=20)
NameError + did_you_mean     median    44.5 ms  (min 39.2, max 49.0, n=20)</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I ../bench/drive.py boot /work/cache/ruby-4.1.0/bin/ruby results/boot.json
ruby -e 0                    median    19.4 ms  (min 15.7, max 23.1, n=20)
ruby --disable-gems -e 0     median     4.8 ms  (min 3.2, max 5.9, n=20)
NameError + did_you_mean     median    24.9 ms  (min 21.5, max 30.7, n=20)</code></pre></div>
<figcaption>起動時間（各 20 回）。左が 4.0.10、右が 4.1.0。3 行目は打ち間違いの NameError を出して終わるまで</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-chart-boot.svg" alt="起動時間。ruby -e 0 は 26.6 ms から 19.4 ms、--disable-gems は 3.5 ms と 4.8 ms、NameError は 44.5 ms から 24.9 ms"><figcaption>起動にかかった時間。--disable-gems（対照）はどちらも数 ms で、差は RubyGems とエラー用 gem の読み込みの部分にある</figcaption></figure>

- `ruby -e 0`（何もせずに終わる）: 26.6 ms → 19.4 ms（1.37 倍）。
- 対照の `ruby --disable-gems -e 0`: 3.5 ms と 4.8 ms。どちらも数 ms で、4.0 と 4.1 の差のほとんどが「RubyGems とエラー用 gem を読む部分」にあることが分かります（この対照の 1 ms ほどの差は、後で述べる回ごとの揺れの範囲です）。
- 打ち間違い（`putz 1`）で NameError を出すまで: 44.5 ms → 24.9 ms（1.79 倍）。遅延読み込みにしたぶんエラーのときに読み込みが起きるはずですが、それでも 4.1 のほうが速く、どちらも「Did you mean?」の候補をちゃんと出しました（出なければ手順が失敗する作りです）。

記事の「114 ms → 30 ms（3.8 倍）」より差は小さく出ました。記事のスクリプトの中身が分からないので同じものは測れておらず、何も読み込まない `ruby -e 0` では差の元になる部分そのものが小さい、というのが一つの説明です。

### ZJIT と YJIT: 4.1 で 6 本中 3 本は ZJIT が 5% 以上速い

<!-- fig:ruby-4-1-zjit-ractor-fig-jit-result.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-jit-result.svg" alt="ZJIT ÷ YJIT の比"><figcaption>4.1 の ZJIT は 3 本で 5% 以上速く、4.0 ではほぼ全部で遅かった</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I ../bench/drive.py jit ./ruby results/jit.json
optcarrot      interp   2360.4 ms  yjit   662.1 ms  zjit  2797.1 ms  zjit/yjit 4.22
rubykon        interp    505.1 ms  yjit   244.4 ms  zjit   405.3 ms  zjit/yjit 1.66
ruby-json      interp    167.7 ms  yjit   141.9 ms  zjit   161.1 ms  zjit/yjit 1.14
binarytrees    interp    263.1 ms  yjit   120.9 ms  zjit   243.8 ms  zjit/yjit 2.02
nbody          interp     54.5 ms  yjit    25.7 ms  zjit    59.6 ms  zjit/yjit 2.32
fannkuchredux  interp    318.8 ms  yjit   312.6 ms  zjit   314.0 ms  zjit/yjit 1.00
ZJIT faster than YJIT on 0 of 6 benchmarks (by more than 5%: 0, slower by more than 5%: 5)</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I ../bench/drive.py jit ./ruby results/jit.json
optcarrot      interp   2455.0 ms  yjit   582.9 ms  zjit   524.0 ms  zjit/yjit 0.90
rubykon        interp    405.7 ms  yjit   196.8 ms  zjit   165.0 ms  zjit/yjit 0.84
ruby-json      interp    126.7 ms  yjit   107.6 ms  zjit   117.8 ms  zjit/yjit 1.09
binarytrees    interp    170.9 ms  yjit    68.4 ms  zjit    42.2 ms  zjit/yjit 0.62
nbody          interp     48.5 ms  yjit    21.3 ms  zjit    22.1 ms  zjit/yjit 1.04
fannkuchredux  interp    285.6 ms  yjit   282.0 ms  zjit   286.1 ms  zjit/yjit 1.01
ZJIT faster than YJIT on 3 of 6 benchmarks (by more than 5%: 3, slower by more than 5%: 1)</code></pre></div>
<figcaption>ruby-bench 6 本の 1 回あたりの時間（ウォームアップ 5 回の後の 10 回の中央値）。左が 4.0.10、右が 4.1.0</figcaption>
</figure>

<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-chart-jit.svg" alt="ZJIT の時間を YJIT の時間で割った比。4.1.0 では optcarrot 0.90、rubykon 0.84、ruby-json 1.09、binarytrees 0.62、nbody 1.04、fannkuchredux 1.01。4.0.10 では 1.00 から 4.22"><figcaption>ZJIT ÷ YJIT。4.0.10（灰）はほぼすべて 1.0 より右（ZJIT が遅い）、4.1.0（青）は半分が左（ZJIT が速い）</figcaption></figure>

- 4.1.0 で ZJIT が YJIT より 5% 以上速かったのは **binarytrees（0.62）・rubykon（0.84）・optcarrot（0.90）の 3 本**。5% 以上遅かったのは **ruby-json（1.09）の 1 本**。nbody（1.04）と fannkuchredux（1.01）は 5% 以内でほぼ同じでした。
- 1 年前の 4.0.10 の ZJIT（実験的という扱い）は、fannkuchredux 以外の 5 本で YJIT より遅く、optcarrot では YJIT の 4.22 倍の時間がかかっていました。この 1 年で ZJIT は「YJIT よりだいぶ遅い」から「YJIT と並ぶか少し速い」まで来たことになります。
- インタプリタとの比較では、YJIT も ZJIT も optcarrot で 4 倍強速く（4.1.0: インタプリタ 2455.0 ms、YJIT 582.9 ms、ZJIT 524.0 ms）、JIT がどれだけ効くかは処理によって大きく違います。fannkuchredux は 3 通りとも 280 ms 台で、JIT がほとんど効いていません（時間の多くを C で書かれた組み込みメソッドの中で使っていると考えられます）。
- メモリ（最大常駐メモリ）は、4.1.0 の YJIT と ZJIT の差が全ベンチで 1.4 MiB 以内でした（optcarrot で 53.1 MiB と 53.5 MiB）。

リリースノートの「49 本中 30 本で ZJIT が速い」と比べると、今回の 6 本で ZJIT が速かったのは 3 本でした（ruby-json は 1 回目の通し実行では 0.96 で速い側だったので、4 本と数えることもできる程度の差です）。母集団が違うので割合の比較はできませんが、「ZJIT が YJIT を上回るベンチがはっきりある一方、負けるものもある」という形は同じでした。

ずんだもんの解説付きで通して見る版です。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/ruby-4-1-zjit-ractor-demo.mp4" poster="../../media/ruby-4-1-zjit-ractor-demo.jpg" width="100%"></video>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:ruby-4-1-zjit-ractor-fig-limits.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-limits.svg" alt="示すこと・示さないこと"><figcaption>方向は 2 回とも同じ。16 並列や実アプリについては何も言えない</figcaption></figure>
<!-- /fig -->

**測り方。** Ractor と fork は、条件ごとに新しいプロセスで 1 回空回ししてから 10 回測り、プログラム自身が計った時間（文書を渡し始めてから全ワーカーの結果がそろうまで）の中央値・最小・最大を出しました。起動時間は、Python から `ruby` を直接起動して終わるまでの実時間を、3 回空回しの後 20 回。JIT は ruby-bench 付属の計測用ハーネスを使い、各ベンチ・各モードを 1 プロセスで、ウォームアップ 5 回の後の 10 回の中央値です。どの計測も、間違った作業をしていたら止まるようにしています（解析した件数と検算用の合計、NameError の候補表示、結果に記録された JIT の種類と回数）。

**回ごとの揺れ。** 同じ手順を最初から最後まで 2 回通しで実行しました。記事の数字は 2 回目（`sandbox/out/ruby-4-1-zjit-ractor/` に残っているもの）です。1 回目との比較:

| | 2 回目（記事の数字） | 1 回目 |
|---|---|---|
| Ractor inline 4 並列（4.0 → 4.1） | 0.802 → 0.390 秒（2.05 倍） | 0.836 → 0.282 秒（2.96 倍） |
| fork inline 4 並列（対照） | 0.494 → 0.487 秒（1.01 倍） | 0.478 → 0.470 秒（1.02 倍） |
| `ruby -e 0` | 26.6 → 19.4 ms（1.37 倍） | 24.3 → 14.2 ms（1.71 倍） |
| ZJIT ÷ YJIT（4.1、binarytrees / rubykon / optcarrot / ruby-json） | 0.62 / 0.84 / 0.90 / 1.09 | 0.66 / 0.79 / 0.90 / 0.96 |

方向（4.1 の Ractor が速い、fork は変わらない、4.1 の起動が速い、ZJIT が速い 3 本）は 2 回とも同じでしたが、倍率は 2 倍〜3 倍、1.4 倍〜1.7 倍と揺れています。同じ時間帯に、他の記事の動画の書き出しが同じマシンで動いていたためと考えられます（計測そのものは他の計測とは重ならないようにロックを取っています）。インタプリタや YJIT の速さを 4.0 と 4.1 で比べると、回によって 4.1 が速かったり遅かったりして、この揺れより大きな差は見えなかったので、そこは主張しません。

**示すこと。**
- CPU 2 個の環境でも、Ruby 4.1 の Ractor は 4.0 より並列で伸び、その差は並列数とともに開く。fork（対照）は動かない。
- `ruby -e 0` の起動は 4.1 で速くなり、差はほぼ RubyGems とエラー用 gem の読み込み部分にある。エラー時の候補表示も 4.1 で遅くはならなかった。
- 4.1 の ZJIT は、gem なしで動く ruby-bench 6 本のうち 3 本で YJIT より 5% 以上速い。4.0 の ZJIT は 5 本で YJIT より遅かった。

**示さないこと。**
- 8 並列・16 並列での伸び（CPU が 2 個しかないため）。リリースノートの「8.6 倍」の再現ではありません。ベンチマークのコードも説明からの書き直しです。
- 実アプリ（Rails など）での ZJIT と YJIT。gem を使うベンチ（リリースノートの「実アプリに近い 16 本」）は 1 本も動かしていません。長時間のウォームアップ（大きなアプリで数十分かかるという報告があります）も見ていません。
- 記事の「114 ms → 30 ms」と同じ条件の起動時間。
- x86_64 での結果。今回は aarch64（Apple シリコン上の Docker）だけです。

## まとめ

<!-- fig:ruby-4-1-zjit-ractor-fig-summary.svg -->
<figure class="diagram"><img src="../../media/ruby-4-1-zjit-ractor-fig-summary.svg" alt="まとめ"><figcaption>Ractor・起動・ZJIT の結果と、この計測の限界</figcaption></figure>
<!-- /fig -->

- Ractor で JSON を 4 並列に解析する処理は、4.0.10 の 0.802 秒から 4.1.0 の 0.390 秒に縮み（2 回の通し実行で 2.05 倍と 2.96 倍）、対照の fork は 0.494 秒と 0.487 秒で変わりませんでした。4.0 では fork に負けていた Ractor が、4.1 では fork より速くなっています。
- `ruby -e 0` の起動は 26.6 ms から 19.4 ms。差は RubyGems とエラー用 gem の読み込みの部分で、エラー時の「Did you mean?」も 4.1 のほうが速く出ました。記事の 3.8 倍ほどの差は、この条件では出ていません。
- ZJIT は 4.1 で、6 本中 3 本で YJIT より 5% 以上速く（binarytrees は 0.62）、1 本（ruby-json）で 5% 以上遅い。1 年前の 4.0 の ZJIT が 5 本で YJIT より遅かったことを考えると大きな前進ですが、「どちらが速いかはベンチ次第なので、自分の処理で両方測る」という記事の助言はそのとおりでした。

## 再現方法

```sh
uv run digest term ruby-4-1-zjit-ractor     # 取得とビルド（ネットワークあり）→ 計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/ruby-4-1-zjit-ractor/run.json                       # 手順ごとの出力・終了コード・時間
cat sandbox/out/ruby-4-1-zjit-ractor/after/results/ractor.json      # Ractor / fork の 10 回ずつの時間
cat sandbox/out/ruby-4-1-zjit-ractor/after/results/boot.json        # 起動時間 20 回ずつ
cat sandbox/out/ruby-4-1-zjit-ractor/after/results/jit.json         # ruby-bench の各イテレーションの時間
```

最初の 1 回は Ruby を 2 つソースからビルドするので、計測の前に十数分かかります（ビルド結果は `.cache/term/ruby-4-1-zjit-ractor/` に残り、2 回目からは使い回します）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
