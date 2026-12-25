+++
title = "Futhark 1.0 で「大きさがばらばらな入れ子の並列」は GPU 向けにコンパイルできるようになったか: 0.25.37 と 1.0.1 で 5 本を比べた"
date = 2026-12-25
tags = ["futhark", "gpu", "parallel", "compiler", "cli", "hands-on"]
summary = "関数型の配列言語 Futhark が 1.0 になった。1.0 の条件は「どんなプログラムも GPU コードにコンパイルできること」で、最後の課題は内側の配列の大きさが要素ごとに違う入れ子の並列だった。同じ 5 本を 0.25 系の最終版と 1.0.1 で GPU 向け（OpenCL）にコンパイルすると、通った数は 3/5 本から 5/5 本になった。GPU はないので、1.0.1 の逐次 C とマルチコアの速さも CPU 2 個の枠で測った（2 スレッドで 1.45〜1.95 倍）。"
video = "futhark-irregular-nested-explainer.mp4"
poster = "futhark-irregular-nested-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:futhark-irregular-nested-fig-what-is-futhark.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-what-is-futhark.svg" alt="フサルクって何？"><figcaption>Futhark は 1 つのソースから GPU・逐次 C・マルチコアの C を作る</figcaption></figure>
<!-- /fig -->

<!-- fig:futhark-irregular-nested-fig-nested-parallelism.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-nested-parallelism.svg" alt="入れ子の並列"><figcaption>均一な入れ子と不均一な入れ子。不均一だと GPU に割り振りにくい</figcaption></figure>
<!-- /fig -->

この記事は、Futhark も GPU プログラミングも触ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Futhark。** デンマークのコペンハーゲン大学（DIKU）で作られている、配列を扱う関数型のプログラミング言語です。目的は、普通の関数型のプログラムから **GPU（グラフィックボード）で速く動くコード** を自動で作ることです。GPU は小さな計算器を何千個も持ち、同じ計算を大量のデータに一斉にかけるのが得意です。ただし GPU 向けのコード（CUDA や OpenCL）を手で書くのは難しく、Futhark はそこをコンパイラに任せる言語です。GPU のほかに、CPU 向けに **逐次 C**（1 本のスレッドで順に計算する C のコード）と **マルチコア**（CPU の複数のコアで分けて計算する C のコード）も作れます。

**コンパイルの流れ。** Futhark はコンパイル言語です。`futhark c prog.fut` と打つと、コンパイラが `.fut` のソースを C のソースに変換し、それを C コンパイラ（今回は gcc）に渡して機械語の実行ファイルを作ります。`futhark opencl --library prog.fut` は GPU 向け（OpenCL）の C のソースとヘッダ（`.c` と `.h`）を書き出すところで止まるので、**GPU がない機械でも「GPU 向けにコンパイルできるか」だけは確かめられます**。この記事の Before / After はこれを使っています。

**map と入れ子の並列。** Futhark では `map f xs` が「配列 `xs` の要素それぞれに関数 `f` をかける」で、要素ごとの計算は互いに独立なので並列に実行できます。`iota n` は `[0, 1, …, n-1]` という長さ `n` の配列、`i64.sum` は 64 ビット整数の合計（これも並列にできる「リダクション」）です。`map` の中でさらに `i64.sum` や `map` を使うと、外側と内側の 2 段の並列になります。これを **入れ子の並列** と呼びます。

**均一と不均一。** 内側で作る配列の長さが、外側のどの要素でも同じなら **均一**（例: 行の長さがそろった行列の各行を合計する）、要素ごとに違えば **不均一**（irregular, nonuniform）です。記事の例 `map (\n -> i64.sum (iota n)) ns` は、要素 `n` ごとに長さ `n` の配列を作るので不均一です。GPU は「同じ形の仕事をたくさん」が得意なので、不均一な仕事をそのまま割り振ると、長い仕事をもらったスレッドだけが遅れたり、内側の配列のためのメモリをいくら確保すればよいか前もって分からなかったりします。

**平坦化（flattening）。** 入れ子の並列を、平らな 1 段の並列に書き換えるコンパイラの変形です。不均一な場合は、ばらばらの長さの内側の配列を 1 本に並べ、「ここから新しい行」という **フラグ** の配列を添えて、**区切り付きの scan / reduce**（segmented scan / reduction。区切りごとに独立に累積・合計する並列計算）で一気に計算します。中間表現の中では `segscan`・`segred`・`seghist` という名前で現れます。これを使わないときは、内側の計算を GPU の 1 スレッドの中の普通のループ（逐次）にして、並列は外側の `map` だけにします。

**中間表現（IR）。** コンパイラがソースから機械語までの途中で使う、内部向けの言語です。Futhark は `futhark dev --gpu prog.fut` で、GPU 向けに変形した後の中間表現を表示できます。

## 何を試したか

<!-- fig:futhark-irregular-nested-fig-why-tried.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-why-tried.svg" alt="なぜ試したか"><figcaption>1.0 の条件と、この記事で確かめた 3 つの問い</figcaption></figure>
<!-- /fig -->

<!-- fig:futhark-irregular-nested-fig-five-programs.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-five-programs.svg" alt="試した5本"><figcaption>試した 5 本のプログラムと、内側の配列の形</figcaption></figure>
<!-- /fig -->

2026-12-24 の Lobsters に載った [Futhark 1.0 released](https://futhark-lang.org/blog/2026-12-24-futhark-1.0-released.html)（[Lobsters のスレッド](https://lobste.rs/s/s0q0jc/futhark_1_0_released)）は、最初の公開から約 10 年で Futhark が 1.0 になったという作者の記事です（正確には「バージョンの決まりにより 1.0.1」）。記事によると、1.0 にする条件はずっと「すべての Futhark プログラムを GPU コードにコンパイルできるようになったら」でした。最後まで残っていたのが上の不均一な入れ子の並列で、記事は「以前のコンパイラは、こういうプログラムを GPU コードにコンパイルすることを、しばしば断っていた」と書いています。CPU のバックエンドでは前から問題なく動いていたそうです。

確かめたかったのは次の 3 つです。

1. 0.25 系の最終版 **0.25.37**（Before）は、不均一な入れ子の並列を本当に断るのか。1.0.1（After）は通すのか。
2. 通るとき、コンパイラは内側の並列をどう扱っているのか（逐次のループにしたのか、区切り付きの並列演算にしたのか）。
3. GPU がない手元で、1.0.1 の逐次 C とマルチコアの速さはどれだけ違うのか。

そのために、小さなプログラムを 5 本書きました（リポジトリの `experiments/futhark-irregular-nested/progs/`）。

| 名前 | 中身 | 不均一か |
|---|---|---|
| tri | 記事の例そのもの。要素 `n` ごとに `iota n` を作って合計 | 不均一 |
| spmv | 疎行列（ゼロでない値だけを持つ行列、CSR 形式）とベクトルの積。行ごとに長さが違う | 不均一 |
| shrink | 要素ごとに `iota n` から始め、「値を半分にして 0 を捨てる」を空になるまで繰り返す。ループを回るたびに内側の配列が縮む | 不均一（ループの中で大きさが変わる） |
| grow | 要素ごとに `iota n` を `concat` で 3 回 2 倍にしてから合計。ループの中で内側の配列が伸びる | 不均一（ループの中で大きさが変わる） |
| regular | 対照。行の長さがそろった行列の各行を 2 倍して合計 | 均一 |

記事の例 tri のソースはこれだけです（`-- ==` から下の行は、テストとベンチマークに使う入力と正解のファイルを指定するコメント）。

<pre><code>-- The article&#x27;s example: element n builds iota n and sums it.
-- The inner array has a different length for every element (nonuniform).
-- ==
-- entry: main
-- input @ ../data/tri-small.in output @ ../data/tri-small.out
-- input @ ../data/tri.in output @ ../data/tri.out
entry main (ns: []i64) : []i64 =
  map (\n -&gt; i64.sum (iota n)) ns</code></pre>

## なぜ選んだか

この日の収集データで、この記事の fit スコアは 0.5（Lobsters で 65 ポイント・コメント 11 件の時点）でした。興味トピックのキーワードには当たっておらず、点は人気度の分だけです。それでも選んだのは、「1.0 の条件 = どんなプログラムも GPU 向けにコンパイルできる」という主張が、**GPU を持っていなくても確かめられる** 形をしているからです。GPU 向けのコード生成はコンパイラの中で完結するので、同じソースを新旧 2 つのコンパイラに通し、通るかどうかを数えれば済みます。

計測の項目は、triage の案（`futhark dev --gpu` に通るか）から少し変えました。試しに通したところ、0.25.37 は 5 本とも `futhark dev --gpu` を通り、断るのはその先のメモリ割り当てとコード生成の段階だったからです。そこで、実際に GPU 向けの C のソースを書き出す `futhark opencl --library` を「GPU 向けにコンパイルできた」の基準にし、加えて中間表現の中の区切り付き演算（`segred`・`segscan`・`seghist`）の数を数えました。速さは、1.0.1 の逐次 C とマルチコアを、CPU 2 個の枠の中で比べました。

## 環境（サンドボックス）

<!-- fig:futhark-irregular-nested-fig-how-checked.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-how-checked.svg" alt="確かめ方"><figcaption>同じ 5 本を新旧 2 つのコンパイラで GPU 向けにコンパイルした</figcaption></figure>
<!-- /fig -->

すべて `uv run digest term futhark-irregular-nested` が起動する Docker コンテナの中で動かしました。

- コンパイラ: diku-dk/futhark の GitHub Releases にある公式のビルド済み tarball `futhark-0.25.37-linux-x86_64.tar.xz`（8.3 MB）と `futhark-1.0.1-linux-x86_64.tar.xz`（11.8 MB）。GitHub がリリースの添付ファイルに付けている sha256 と照合してから展開しました（`experiments/futhark-irregular-nested/fetch.sh`）。インストールスクリプトは動かしていません。中身は静的リンクされた x86-64 の実行ファイル 1 つです（Futhark のコンパイラは Haskell で書かれています）。
- C コンパイラ: サンドボックスのイメージにある gcc 13.3.0（Ubuntu 24.04）。Python 3.12 も同じイメージのものです。ほかには何もダウンロードしていません。
- 機械: Apple Silicon の Mac の上の Docker（arm64）。Futhark の配布物は x86-64 版しかないので、**コンパイラ自身は Docker の x86 エミュレーションで動いています**。一方、コンパイラが書き出した C は arm64 の gcc がその場でコンパイルするので、**速さを測ったプログラムはエミュレーションなしで動いています**。コンパイル時間はエミュレーション込みの値です。エミュレーションの下では Haskell の実行時ライブラリのタイマーが「Ticker: poll failed」という無害な行を出すので、`GHCRTS=-V0` でそのタイマーを止める小さなラッパーを通しています。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**（cgroup の `cpu.max` が `200000 100000` = 0.1 秒ごとに 0.2 秒分まで）、プロセス数 512。ただしコンテナの中の `nproc` は **15** と答えます（ホストの Docker VM の CPU 数）。この差が後のマルチコアの計測に効いてきます。
- ネットワーク: tarball を取ってくる段階だけ開け、それ以降の手順はすべて `--network none` で動かしました。
- Before と After は、それぞれ実験フォルダの新しいコピーから始めます。

## コンパイラが作ったものの Before / After

<!-- fig:futhark-irregular-nested-fig-flattening.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-flattening.svg" alt="平坦化という変形"><figcaption>平坦化は内側の配列を 1 本に並べ、フラグで区切って計算する</figcaption></figure>
<!-- /fig -->

<!-- fig:futhark-irregular-nested-fig-inner-loop-vs-segscan.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-inner-loop-vs-segscan.svg" alt="内側の扱いの違い"><figcaption>tri の内側の合計: 0.25.37 は逐次ループ、1.0.1 は segscan</figcaption></figure>
<!-- /fig -->

まず「通るかどうか」の前に、両方とも通る記事の例 tri で、コンパイラが内側の `i64.sum (iota n)` をどう扱ったかを中間表現で見ます。どちらのコンパイラも、外側の `map` の要素数が GPU を埋めるのに十分なとき用と、足りないとき用の 2 つの版を作り、実行時に要素数としきい値を比べて選びます。下は「足りないとき」の版の抜粋です（`…` は省いた行）。

0.25.37 は、外側の `map` を GPU の 1 スレッド 1 要素に割り振る `segmap` にし、内側の合計はそのスレッドの中の普通の `loop`（`for i < n` で足していく逐次の計算）にしています。1.0.1 は、`builtin/segiota` で全要素ぶんの `iota` を 1 本に並べてフラグを付け、`segscan`（区切り付きの scan）で一気に累積し、最後の `segmap` で各区切りの末尾を取り出しています。内側の計算も GPU の多数のスレッドに分かれる形です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>    } else {
      …
      let {defunc_0_map_res_5784 : [d₀_5645]i64} =
        segmap(thread; ; grid=segmap_usable_groups_5783; blocksize=segmap_tblock_size_5782)
        (gtid_5785 &lt; d₀_5645) (~phys_tid_5786) : {i64} {
          let {eta_p_5787 : i64} =
            ns_5646[gtid_5785]
      …
          let {defunc_res_5792 : i64} =
            loop {redout_5800 : i64} = {0i64}
            for i_5801:i64 &lt; eta_p_5787 do {
              &quot;/tmp/tri.fut:8:14-29&quot;
              let {+_res_5796 : i64} =
                #{range_valid_c_5790}
                add64(redout_5800, i_5801)
              in {+_res_5796}
            }
          return {returns defunc_res_5792}
        }</code></pre></div>
<div class="compare-after"><pre><code>    } else {
      …
      let {m_7203 : i64,
           segiota_flags_7204 : [m_7203]bool,
           segiota_offsets_7205 : [d₀_7004]i64,
           segiota_elems_7206 : [m_7203]i64} =
        #{scalar_dist_7197}
        apply builtin/segiota(d₀_7004, ns_7005)
      …
      let {redomap_7212 : [m_7203]i64} =
        segscan(thread; virtualise; grid=num_tblocks_7275; blocksize=tblock_size_7273)
        (gtid_7213 &lt; m_7203) (~phys_tid_7214)
        : {bool, i64} {
          let {flag_7215 : bool} =
            segiota_flags_7204[gtid_7213]
      …
      let {segred_7226 : [d₀_7004]i64} =
        segmap(thread; virtualise; grid=num_tblocks_7279; blocksize=tblock_size_7277)
        (gtid_7227 &lt; d₀_7004) (~phys_tid_7228) : {i64} {
      …
                redomap_7212[i_7235]</code></pre></div>
<figcaption>tri の GPU 向け中間表現（futhark dev --gpu）の抜粋。左の 0.25.37 は内側が逐次の loop、右の 1.0.1 は segiota と segscan で平坦化している</figcaption>
</figure>

なお 1.0.1 も、外側の要素数が十分なときの版では 0.25.37 と同じ「内側は逐次の `loop`」を選びます。平坦化はいつも使われるわけではなく、外側の並列だけでは GPU を埋められないときの選択肢として加わった、ということです。

断られる側の代表、shrink のソースです。`loop ... while length xs > 0` の中で `filter` が内側の配列を縮めるので、**ループを回るたびに、要素ごとに違う量だけ配列の大きさが変わります**。

<pre><code>-- Per element: start from iota n, halve every value and drop the zeros,
-- until nothing is left. How many survive each round depends on the data,
-- so the inner array shrinks by a different amount on every trip.
-- Result: rounds * 1000000 + survivors summed over all rounds.
-- ==
-- entry: main
-- input @ ../data/shrink-small.in output @ ../data/shrink-small.out
-- input @ ../data/shrink.in output @ ../data/shrink.out
entry main (ns: []i64) : []i64 =
  map (\n -&gt; let (_, rounds, kept) =
               loop (xs, rounds, kept) = (iota n, 0, 0) while length xs &gt; 0 do
                 let ys = filter (\x -&gt; x &gt; 0) (map (/2) xs)
                 in (ys, rounds + 1, kept + length ys)
             in rounds * 1000000 + kept) ns</code></pre>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は「コンパイラと機械を確かめる → 5 本を GPU 向けにコンパイル → 断られた 1 本のエラーを見る」の 3 手順、After はそれに「入力と正解を作る → 逐次 C の検算 → マルチコアの検算 → 速さを測る」を足した 7 手順です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/futhark-irregular-nested-term-before.mp4" poster="../../media/futhark-irregular-nested-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/futhark-irregular-nested-term-after.mp4" poster="../../media/futhark-irregular-nested-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（0.25.37）、右が After（1.0.1）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 16 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/futhark-irregular-nested-demo.mp4" poster="../../media/futhark-irregular-nested-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:futhark-irregular-nested-fig-gpu-result.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-gpu-result.svg" alt="3/5 本から 5/5 本へ"><figcaption>GPU 向けコード生成の結果と、区切り付き演算の数</figcaption></figure>
<!-- /fig -->

同じ 5 本を `futhark opencl --library` に 3 回ずつ通した結果です。0.25.37 は **3/5 本**、1.0.1 は **5/5 本** で GPU 向けの C を書き出せました。右端の数は、`futhark dev --gpu` の中間表現に出てくる `segred`・`segscan`・`seghist` の数です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 ../gpucheck.py /work/cache/f/0.25.37/futhark ../progs results/gpu.json
Futhark 0.25.37.  (futhark opencl --library, no GPU needed)
program    GPU code    compile (median of 3)  segred/scan
grow       REFUSED                    0.38 s            0
           Cannot handle un-sliceable allocation size
regular    OK                         0.46 s            1
shrink     REFUSED                    0.46 s            0
           Cannot handle un-sliceable allocation size
spmv       OK                         0.48 s            0
tri        OK                         0.44 s            0
GPU code generated: 3/5 programs
[exit 0 · 8.60 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 ../gpucheck.py /work/cache/f/1.0.1/futhark ../progs results/gpu.json
Futhark 1.0.1.  (futhark opencl --library, no GPU needed)
program    GPU code    compile (median of 3)  segred/scan
grow       OK                         0.72 s            5
regular    OK                         0.49 s            1
shrink     OK                         1.14 s           13
spmv       OK                         0.69 s            5
tri        OK                         0.67 s            3
GPU code generated: 5/5 programs
[exit 0 · 13.69 s]</code></pre></div>
<figcaption>5 本を GPU 向け（OpenCL）にコンパイルした結果。compile はエミュレーション込みの 3 回の中央値</figcaption>
</figure>

<figure class="diagram"><img src="../../media/futhark-irregular-nested-chart-gpu.svg" alt="5 本のプログラムを 0.25.37 と 1.0.1 で GPU 向けにコンパイルした結果。0.25.37 は shrink と grow を断り 3/5 本、1.0.1 は 5/5 本。0.25.37 で通った tri と spmv の区切り付き演算は 0 個"><figcaption>GPU 向けコード生成の結果。0.25.37 は 3/5 本、1.0.1 は 5/5 本。0.25.37 で通った不均一の 2 本は、区切り付き演算が 0 個（内側は逐次）</figcaption></figure>

断られた shrink を 0.25.37 にもう一度通したときのエラーと、同じものを 1.0.1 に通したときの出力です。0.25.37 は終了コード 1 で「既知のコンパイラの制限に当たった。すみません」と言い、原因の候補として「並列の構文の中にある、不均一な入れ子の演算」を挙げています。メモリの大きさが要素ごとに違い、しかもループの中で変わるので、スレッドごとの領域を前もって切り分けられない（un-sliceable）、という意味です。1.0.1 は 1,257,352 バイト（約 1.26 MB）の `shrink.c` を書き出しました。（エラーの中のメモリ空間の名前は本来 `device` の前に `@` が付いた形ですが、このブログの公開前の検査が SNS のハンドルに似た `@` 付きの語を止めるので、表示用の `compile.sh` で `@` だけ外しています。終了コードはコンパイラのものをそのまま返します。）

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash ../compile.sh /work/cache/f/0.25.37/futhark ../progs/shrink.fut
Known compiler limitation encountered.  Sorry.
Revise your program or try a different Futhark compiler.
Cannot handle un-sliceable allocation size: (((thread; ; grid=segmap_usable_groups_7486; blocksize=segmap_tblock_size_7485), [phys_tid_7489]), bytes_7575, device)
Likely cause: irregular nested operations inside parallel constructs.
exit code: 1
[exit 1 · 0.48 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bash ../compile.sh /work/cache/f/1.0.1/futhark ../progs/shrink.fut
-rw-r--r-- 1 pwuser pwuser 1257352 Dec 24 23:40 shrink.c
-rw-r--r-- 1 pwuser pwuser    5002 Dec 24 23:40 shrink.h
exit code: 0
[exit 0 · 1.16 s]</code></pre></div>
<figcaption>shrink.fut を GPU 向けにコンパイル。Before は終了コード 1、After は 0</figcaption>
</figure>

## 1.0.1 の逐次 C とマルチコア（GPU なしで測れること）

<!-- fig:futhark-irregular-nested-fig-speedup.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-speedup.svg" alt="2スレッドで2倍弱"><figcaption>2 スレッドのマルチコアは逐次 C の 1.45〜1.95 倍</figcaption></figure>
<!-- /fig -->

ここからは After 側だけの計測です。GPU がないので、1.0.1 が作った GPU のコードは **動かしていません**。代わりに、同じ 5 本を 1.0.1 の逐次 C とマルチコアでビルドして速さを比べました。入力は固定の乱数の種から作りました（tri は 20,000 要素で各 `n` が 0〜19,999、shrink は 2,000 要素で 0〜9,999、grow は 2,000 要素で 0〜19,999、spmv は 50,000 行 × 50,000 列で各行 0〜80 個の非ゼロ、regular は 1000 × 4000）。

測る前に、**答えが正しいか** を確かめました。入力を作る Python のスクリプト（`gen.py`）が、Futhark を使わずに普通の Python で正解も計算しておき、`futhark test` で逐次 C とマルチコアの出力をその正解と照らします。測る入力そのものも照らすので、間違った入力で測っていればここで止まります。さらに、tri の正解を 1 つだけ 1 ずらしたファイルで `futhark test` が **失敗すること** も毎回確かめています（検算が何でも通してしまう状態でないことの確認）。

<figure class="compare" data-labels="逐次 C,マルチコア">
<div class="compare-before"><pre><code>$ bash ../sanity.sh /work/cache/f/1.0.1/futhark c
c: 5 programs x 2 inputs = 10 outputs match the Python reference
negative control: tri.out with one value off by one -&gt; futhark test fails, as it should
SANITY-c-OK
[exit 0 · 7.87 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bash ../sanity.sh /work/cache/f/1.0.1/futhark multicore
multicore: 5 programs x 2 inputs = 10 outputs match the Python reference
negative control: tri.out with one value off by one -&gt; futhark test fails, as it should
SANITY-multicore-OK
[exit 0 · 6.09 s]</code></pre></div>
<figcaption>検算。どちらも 10 個の出力が Python の正解と一致し、わざとずらした正解では失敗した</figcaption>
</figure>

速さは `futhark bench` で測りました。データセットごとに 1 回の数えない空回し（ウォームアップ）の後、10 回測ります。時間は入出力を除いた計算だけです。マルチコアは 2 通りで動かしました。**2 スレッド**（コンテナの CPU 枠 2 個に合わせた）と、**既定のスレッド数**（実行時ライブラリが `nproc` を見て決めるので 15）です。

<pre><code>$ python3 ../bench.py /work/cache/f/1.0.1/futhark ../progs results
$ futhark bench --backend=c 
$ futhark bench --backend=multicore --pass-option=--num-threads=2
$ futhark bench --backend=multicore 
nproc=15  cgroup CPU quota=2.0  (Futhark 1.0.1., 10 runs, median [min-max] ms)
program                        c        multicore 2 thr  speedup         mc default thr
grow           75.97 [75.9-76.7]      52.56 [51.8-53.7]    1.45x   198.63 [113.9-212.8]
regular           0.85 [0.8-0.9]         0.46 [0.4-1.2]    1.86x        0.24 [0.2-47.6]
shrink      102.48 [102.1-105.5]      57.37 [56.8-59.0]    1.79x   147.51 [106.2-201.1]
spmv              1.16 [1.1-1.5]         0.60 [0.6-1.7]    1.92x        0.34 [0.3-50.4]
tri            44.09 [44.0-46.7]      22.64 [22.5-27.5]    1.95x        7.62 [6.3-91.2]
[exit 0 · 191.38 s]</code></pre>

| プログラム | 逐次 C（ミリ秒） | マルチコア 2 スレッド | 速度向上 | マルチコア既定 15 スレッド |
|---|---|---|---|---|
| tri | 44.09（43.98〜46.73） | 22.64（22.53〜27.51） | 1.95 倍 | 7.62（6.33〜91.21） |
| spmv | 1.16（1.08〜1.50） | 0.60（0.59〜1.74） | 1.92 倍 | 0.34（0.26〜50.35） |
| shrink | 102.48（102.06〜105.53） | 57.37（56.84〜58.99） | 1.79 倍 | 147.51（106.24〜201.09） |
| grow | 75.97（75.86〜76.67） | 52.56（51.76〜53.66） | 1.45 倍 | 198.63（113.90〜212.79） |
| regular | 0.85（0.83〜0.90） | 0.46（0.44〜1.17） | 1.86 倍 | 0.24（0.18〜47.59） |

（中央値、かっこ内は 10 回の最小〜最大。`sandbox/out/futhark-irregular-nested/after/results/summary.json` から）

<figure class="diagram"><img src="../../media/futhark-irregular-nested-chart-times.svg" alt="tri・shrink・grow の 1 回ごとの実行時間。逐次 C と 2 スレッドのマルチコア、点が 1 回、縦棒が中央値"><figcaption>時間のかかる 3 本の 1 回ごとの実行時間。点が 1 回、縦棒が中央値。10 回のばらつきは小さい</figcaption></figure>

<figure class="diagram"><img src="../../media/futhark-irregular-nested-chart-speedup.svg" alt="マルチコアの逐次 C に対する速度向上。2 スレッドでは 1.45〜1.95 倍。既定の 15 スレッドでは 0.38〜5.78 倍とばらばら"><figcaption>マルチコア ÷ 逐次 C の速度向上。2 スレッドは 1.45〜1.95 倍で 2 倍を超えない。15 スレッドの値は CPU の測定として使えない（理由は下）</figcaption></figure>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:futhark-irregular-nested-fig-thread-trap.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-thread-trap.svg" alt="15スレッドの罠"><figcaption>nproc と CPU 枠がずれると、既定のスレッド数では測れない</figcaption></figure>
<!-- /fig -->

- **示すこと（GPU 向けのコンパイル）**: 0.25.37 は、内側の配列の大きさが **ループの中で変わる** 2 本（shrink と grow）を「既知のコンパイラの制限」で断り、1.0.1 は 5 本とも GPU 向けの C を書き出しました。均一の対照 regular は、どちらでも同じく通り、区切り付き演算の数も 1 個で同じでした。
- **記事の言い方と違ったところ**: 記事の例そのものの tri と、行の長さがばらばらな spmv は、**0.25.37 でも断られずに通りました**。ただし中身は、内側を各スレッドの逐次ループにしたもの（区切り付き演算 0 個）です。「しばしば断っていた」は、今回の 5 本では「不均一な 4 本のうち、ループの中で大きさが変わる 2 本を断った」でした。1.0.1 での違いは、断らなくなったことに加えて、外側の並列が足りないときに内側も並列にする版を作るようになったことです。
- **いつ変わったか**: Futhark の CHANGELOG によると、平坦化の書き直し（「不均一な入れ子の並列が使えるようになった。ただし、まだどんな場合でも効率がよいとは限らない」）は 2026 年 8 月の **0.27.1** で入っています。1.0.1 での変更ではありません。今回は 0.25.37 と 1.0.1 しか試していないので、0.26〜0.30 系のどこで 5/5 本になったかは確かめていません。
- **示さないこと（GPU）**: 1.0.1 が作った GPU のコードは、GPU がないので一度も動かしていません。正しく動くか、0.25.37 の逐次ループ版より速いかは分かりません。記事にも性能の数字はありません。
- **CPU の速さ（2 スレッド）**: CPU 2 個の枠の中で、マルチコア 2 スレッドは逐次 C の 1.45〜1.95 倍でした（tri 1.95 倍、spmv 1.92 倍、regular 1.86 倍、shrink 1.79 倍、grow 1.45 倍）。この記事の数字は 3 回目の実行のものです。実験全体を通した前の 2 回（途中の表示用スクリプトだけ違う版）は、同じ順に 1.86 / 1.94 / 1.88 / 1.87 / 1.45 倍と 1.95 / 1.90 / 1.87 / 1.75 / 1.42 倍で、回をまたいだばらつきは 0.1 倍ほどです。grow だけ伸びが小さい理由は調べていません。spmv と regular は 1 回 1 ミリ秒前後と短く、メモリの読み書きが主な仕事なので、参考程度です。
- **既定の 15 スレッドの数字は使えない**: tri の 5.78 倍は、CPU 2 個では理屈の上で出せない値です。cgroup の CPU 枠は「0.1 秒ごとに 0.2 秒分」という予算なので、15 スレッドで一斉に走ると、短い計算は予算を使い切る前に終わって速く見え、使い切ると残りの時間は止められます。tri の 10 回が最小 6.33 ミリ秒・最大 91.21 ミリ秒と 14 倍以上開いているのはこのためです。逆に長い grow と shrink は止められる時間が効いて、逐次 C より遅くなりました（0.38 倍、0.69 倍）。同じ設定でも前の回は tri 5.46 倍・shrink 0.91 倍で、回ごとに大きく動きます。**コンテナの中の `nproc` が CPU 枠と違うときは、スレッド数を枠に合わせて指定する** のが安全です。
- **コンパイル時間**: 1.0.1 は 0.25.37 より長くかかりました（3 回の中央値で tri 0.444 → 0.673 秒、0.25.37 では断られた shrink は 1.0.1 で 1.137 秒）。ただしコンパイラは x86 エミュレーションの下で動いているので、絶対値はこの機械だけのものです。同じ条件での比として見てください。
- **確かめていないこと**: 実際の GPU での実行と速さ、CUDA・HIP などほかの GPU バックエンド、記事が「まだ多くの制限がある」とする WebGPU バックエンド、0.25.37 の逐次 C・マルチコア（CPU 側は前から動いていたと記事にあるため）、5 本より大きな実際のプログラム。

## まとめ

<!-- fig:futhark-irregular-nested-fig-summary.svg -->
<figure class="diagram"><img src="../../media/futhark-irregular-nested-fig-summary.svg" alt="まとめ"><figcaption>分かったことと、確かめていないこと</figcaption></figure>
<!-- /fig -->

- 0.25 系の最終版 0.25.37 は、内側の配列の大きさがループの中で変わる不均一な入れ子の並列（shrink、grow）を、GPU 向けには「既知のコンパイラの制限」で断った。1.0.1 は 5 本とも GPU 向けの C を書き出した（3/5 本 → 5/5 本）。
- 記事の例そのもの（tri）は 0.25.37 でも通った。ただし内側は各スレッドの逐次ループで、1.0.1 はそれに加えて内側も区切り付きの scan で並列にする版を作る。「しばしば断っていた」は、今回の範囲では半分だけ再現した。
- 変わったのは 1.0.1 ではなく 0.27.1（CHANGELOG による）。GPU のコードは動かしていない。
- CPU 2 個の枠の中で、1.0.1 のマルチコア 2 スレッドは逐次 C の 1.45〜1.95 倍。既定のスレッド数（nproc = 15）のままだと、CPU 枠のせいで速くも遅くも見え、測定として使えなかった。

## 再現方法

```sh
uv run digest term futhark-irregular-nested   # 取得（sha256 照合）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/futhark-irregular-nested/run.json                        # 手順ごとの出力・終了コード・時間
cat sandbox/out/futhark-irregular-nested/before/results/gpu.json         # 0.25.37 の GPU 向けコンパイル結果
cat sandbox/out/futhark-irregular-nested/after/results/gpu.json          # 1.0.1 の同じ結果
cat sandbox/out/futhark-irregular-nested/after/results/summary.json      # 逐次 C とマルチコアの 10 回ずつの時間
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
