+++
title = "Dither をインタプリタで動かすか、C や JS にコンパイルするか: 同じ 3 本で最大 975 倍の差"
date = 2026-12-28
tags = ["dither", "creative-coding", "interpreter", "compiler", "c", "javascript", "benchmark", "hands-on"]
summary = "クリエイティブコーディング向けの新言語 Dither は、同じソースをインタプリタ（VM）でも、C や JavaScript に変換しても動かせる。マンデルブロ集合・粒子の重力計算・ライフゲームの 3 本を Dither と手書きの C・JS で書き、サンドボックスで 10 回ずつ測った。VM に比べ C への変換は 220〜975 倍速く、手書き C とほぼ同じ速さ。JS への変換は 2.3〜4.2 倍にとどまった。6 通りの実装の結果（チェックサム）はすべて一致した。arm64 では Makefile どおりのビルドで VM が落ちることも見つけた。"
video = "dither-interp-vs-compiled-explainer.mp4"
poster = "dither-interp-vs-compiled-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:dither-interp-vs-compiled-fig-interp-vs-compile.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-interp-vs-compile.svg" alt="動かし方は 2 通り"><figcaption>インタプリタとコンパイルの違い</figcaption></figure>
<!-- /fig -->

<!-- fig:dither-interp-vs-compiled-fig-dither-three-paths.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-dither-three-paths.svg" alt="Dither の仕組み"><figcaption>Dither のソースが VM・C・JS に分かれる流れ</figcaption></figure>
<!-- /fig -->

この記事は、Dither もインタプリタとコンパイラの違いも知らない人に向けて書いています。知っている人は「何を試したか」まで飛ばしてください。

**クリエイティブコーディングと Dither。** 絵やアニメーション、音をプログラムで作ることをクリエイティブコーディングと呼びます。Processing や p5.js が有名です。[Dither](https://dither-lang.netlify.app/) はそのための新しいプログラミング言語で、文法は C に近く、変数の型を書かなくても代入した値から型が決まる「型推論」と、ベクトル・行列の計算を文法に組み込んでいます。ソースファイルの拡張子は `.dh` です。

**インタプリタとコンパイル。** プログラムを動かす方法は大きく 2 つあります。インタプリタは、プログラムを 1 命令ずつ読んでは「これは足し算だから足す」と判断しながら実行するプログラムです。すぐ動かせますが、判断する手間が毎回かかります。コンパイルは、実行の前にプログラム全体を CPU が直接実行できる機械語（または別の言語）に変換しておく方法で、変換に時間がかかる代わりに実行が速くなります。C はコンパイルする言語の代表で、`gcc -O3 prog.c -o prog` のようにコンパイラ gcc で機械語の実行ファイルを作ってから動かします（`-O3` は「最適化を強くかける」指定）。

**Dither の 2 つの動かし方。** Dither は両方を選べると書いています（"Use interpreted mode for fast iteration, and compile your code when you're done for fast execution"）。仕組みは次のとおりです。

- まず Node.js（JavaScript の実行環境）で動く Dither のコンパイラ（`src/parser.js`）が、`.dh` を**中間コード**（IR、intermediate representation）に変換します。`add`、`mul`、`jmp` のような単純な命令を 1 行に 1 つ並べたテキストです。
- インタプリタ方式では、C で書かれた **Dither VM**（仮想機械、`src/interp.c`）がこの中間コードを 1 行ずつ読んで実行します。
- コンパイル方式では、中間コードをさらに **C のソース**（`src/to_c.js`）か **JavaScript**（`src/to_js.js`）に書き換えます。C は gcc で機械語にし、JS は Node で動かします。Node の V8 エンジンは、よく通るコードを実行中に機械語へ変換する **JIT コンパイラ**を持っています。

**この記事で使うその他の言葉。**

- **f64**: 64 ビットの浮動小数点数（C の `double`、JS のふつうの数値）。足し算・掛け算・割り算は IEEE 754 という規格で丸め方まで決まっているので、同じ順に計算すれば言語が違っても結果はビット単位で一致します。ただし C コンパイラが `a * b + c` を 1 命令（FMA）にまとめると丸めが 1 回減り、結果が変わりえます。gcc の `-ffp-contract=off` はこのまとめを禁止します。
- **チェックサム**: 計算結果全体を 1 つの数にまとめたもの。ここでは「前の値 × 31 + 次の値 を 1000003 で割った余り」を全画素・全粒子について繰り返しました。1 か所でも違えばほぼ確実に別の値になるので、「同じ計算をしたか」の確認に使います。
- **中央値**: 10 回測って小さい順に並べたときの真ん中。たまたま遅かった 1 回に引っ張られにくい代表値です。
- **arm64 と char**: CPU の種類の 1 つ（Apple シリコンや多くのサーバー）。C の `char` 型が符号付きか符号なしかは CPU ごとに違い、Linux の arm64 では符号なしです。これが後で効いてきます。

試した 3 本のプログラムは、どれもクリエイティブコーディングの定番です。**マンデルブロ集合**は、各画素で簡単な式を最大 400 回くり返し、何回で発散したかで色を決めるフラクタル図形です。**粒子シミュレーション**は、160 個の点が互いに引き合いながら箱の中で跳ね返る計算です。**ライフゲーム**は、マス目の各セルが周りの 8 マスの生死で次の世代の生死を決める、整数だけの計算です。

## 何を試したか

<!-- fig:dither-interp-vs-compiled-fig-what-we-measured.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-what-we-measured.svg" alt="3 本で測った"><figcaption>3 本のプログラムと計測の手順</figcaption></figure>
<!-- /fig -->

2026-12-28 の Hacker News に載った [Dither is a programming language for creative coding](https://dither-lang.netlify.app/)（[HN のスレッド](https://news.ycombinator.com/item?id=51070142)）を題材に、「インタプリタとコンパイルのどちらを選ぶと、どれだけ速さが違うのか」を測りました。

- **Before（インタプリタ）**: Dither のソースを中間コードにして Dither VM で動かす。
- **After（コンパイル）**: 同じ Dither のソースを C に変換して gcc -O3 でビルドしたもの、JS に変換して Node で動かしたもの。
- **物差し**: 同じ処理を手で書いた C と JS。Dither の変換結果が「その言語で素直に書いたもの」にどこまで近いかを見ます。

プログラムは 3 本（マンデルブロ集合 400 × 300 画素、粒子 160 個 × 150 ステップ、ライフゲーム 128 × 128 マス × 100 世代）と、1 行表示するだけの対照 `empty` です。各実装で 1 回の慣らし運転のあと 10 回ずつ実行し、プロセスの起動から終了までの時間を測りました。毎回の出力行（チェックサムを含む）を、あらかじめ決めた正解（`progs/expected.txt`）と照合し、1 回でも違えば計測スクリプトが失敗で止まるようにしています。

## なぜ選んだか

「インタプリタはすぐ試せて、コンパイルすると速い」は多くの言語で言われることですが、その差が何倍なのかは実装しだいで、作者のページにも数字はありません。Dither は 1 つのコンパイラから VM・C・JS の 3 つへ出せるので、**同じソースのまま出力先だけを変えて**比べられます。これは他の言語ではなかなかできない比べ方です。

HN のスレッドでは「Processing や p5.js と何が違うのか」という疑問も出ていました。p5.js は JS そのものなので、「Dither を JS に変換したもの」と「手書きの JS」を並べれば、その疑問の一面（速さ）に数字で答えられます。描画や GPU（シェーダー）の部分はサンドボックスに画面も GPU もないので対象外にし、CPU だけで完結する計算に絞りました。

## 環境（サンドボックス）

すべて `uv run digest term dither-interp-vs-compiled` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、gcc 13.3.0、Node v24.24.0、Python 3.12.3）。CPU は arm64（aarch64）、コンテナに割り当てたのは CPU 2 個とメモリ 2 GB。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 公式サイトからリンクされている公式リポジトリ（`github.com/LingDong-/dither-lang`）をコミット `bc41eb0`（2026-11-01）に固定して `git clone` する段階だけ開け、ビルドと計測の手順はすべて `--network none` で動かしました。
- 取得前に読んだこと: リポジトリは Node で動くコンパイラと C の VM だけで、外部の npm パッケージには依存していません。`build.sh` は途中で `third_party/pull.sh` を呼び、画像・音声用のヘッダファイル（stb、miniaudio など、コミット固定）を curl で取ってきますが、今回使う `io` と `list` のライブラリには不要なので実行していません。配布されているビルド済みバイナリ、`sudo` を使う `make cmdline`、エディタも使わず、コマンドラインツール（`editor/cmdline/index.js`）をソースのまま Node で動かしました。VM の `--tcp` オプション（REPL 用にソケットを開く）は使っていません。
- 計測中は、ほかの実験と同時に走らないようマシン全体のロックを取っています。

## コードの Before / After

<!-- fig:dither-interp-vs-compiled-fig-one-expr-many-lines.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-one-expr-many-lines.svg" alt="1 つの式が何行にも"><figcaption>1 つの式が中間コードで何行にも分かれる</figcaption></figure>
<!-- /fig -->

Dither のコードは C とほとんど同じ見た目です。違いは、型を `:` の後ろに書くこと、`:=` で宣言と代入を同時にすると型が推論されること、文末のセミコロンを省けることくらいです。3 本とも、Dither・C・JS で**同じ演算を同じ順に**書いています。ずれないように、`sin` や `sqrt` のような関数（ライブラリによって最後の 1 ビットが違いうる）は使わず、四則演算と比較だけにしました。小数の定数も `1.0 / 1024.0` のように 2 進数で割り切れる値だけにしています（Dither では `0.1` のような小数の書き方は 32 ビットの f32 になるため）。

<figure class="compare" data-labels="Dither,手書き C">
<div class="compare-before"><pre><code class="language-c">func mbrot(x0:f64, y0:f64) : i32 {
  x : f64 = 0
  y : f64 = 0
  x2 : f64 = 0
  y2 : f64 = 0
  it := 0
  while (it &lt; MAXIT &amp;&amp; x2 + y2 &lt;= 4) {
    y = 2 * x * y + y0
    x = x2 - y2 + x0
    x2 = x * x
    y2 = y * y
    it++
  }
  return it
}</code></pre></div>
<div class="compare-after"><pre><code class="language-c">static int mbrot(double x0, double y0) {
  double x = 0, y = 0, x2 = 0, y2 = 0;
  int it = 0;
  while (it &lt; MAXIT &amp;&amp; x2 + y2 &lt;= 4) {
    y = 2 * x * y + y0;
    x = x2 - y2 + x0;
    x2 = x * x;
    y2 = y * y;
    it++;
  }
  return it;
}</code></pre></div>
<figcaption>マンデルブロ集合の 1 点ぶんの計算。左が Dither（progs/mandel.dh 8〜22 行）、右が同じ処理を手で書いた C（progs/mandel.c 7〜18 行）。型を書かない変数は代入された値から型が決まり、<code>x : f64 = 0</code> のように書けば 64 ビット浮動小数点数になる</figcaption>
</figure>

<figure class="compare" data-labels="Dither,手書き JS">
<div class="compare-before"><pre><code class="language-c">for (s := 0; s &lt; STEPS; s++) {
  for (i := 0; i &lt; N; i++) {
    a := ps[i]
    ax : f64 = 0
    ay : f64 = 0
    for (j := 0; j &lt; N; j++) {
      if (j != i) {
        b := ps[j]
        dx := b.x - a.x
        dy := b.y - a.y
        inv := G / (dx * dx + dy * dy + EPS)
        ax += dx * inv
        ay += dy * inv
      }
    }
    a.vx += ax * DT
    a.vy += ay * DT
  }</code></pre></div>
<div class="compare-after"><pre><code class="language-javascript">for (let s = 0; s &lt; STEPS; s++) {
  for (let i = 0; i &lt; N; i++) {
    const a = ps[i];
    let ax = 0, ay = 0;
    for (let j = 0; j &lt; N; j++) {
      if (j !== i) {
        const b = ps[j];
        const dx = b.x - a.x, dy = b.y - a.y;
        const inv = G / (dx * dx + dy * dy + EPS);
        ax += dx * inv;
        ay += dy * inv;
      }
    }
    a.vx += ax * DT;
    a.vy += ay * DT;
  }</code></pre></div>
<figcaption>粒子シミュレーションの中心。全部の組について引力を足し合わせる（160 × 159 組 × 150 ステップ）。左が Dither（progs/particles.dh 29〜46 行）、右が手書き JS（progs/particles.js 13〜28 行）</figcaption>
</figure>

Dither のコンパイラが出したものを並べると、Before と After の違いがよく見えます。中間コードも生成された C も、1 つの演算を 1 行に分けて一時変数（`__r_9` など）に書き出しています。VM はこの 1 行ごとに「命令の種類を調べ、変数を探し、型に合わせて計算する」ので時間がかかります。一方 C になれば、gcc が一時変数をまとめて消し、ふつうの C と同じ機械語にしてくれます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>loopstart_KISSXX:
        decl    __r_4   i32
        decl    __r_5   i32
        lt      __r_5   __11.it __0.MAXIT
        jeqz    __r_5   land0_VRLYPJ
        decl    __r_6   f64
        add     __r_6   __11.x2 __11.y2
        decl    __r_7   f64
        cast    __r_7   4
        decl    __r_8   i32
        leq     __r_8   __r_6   __r_7
        jeqz    __r_8   land0_VRLYPJ
        mov     __r_4   1
        jmp     land1_WFCSKL
land0_VRLYPJ:
        mov     __r_4   0
land1_WFCSKL:
        jeqz    __r_4   loopend_RQBGAR
        decl    __r_9   f64
        cast    __r_9   2
        mul     __r_9   __r_9   __11.x
        mul     __r_9   __r_9   __11.y</code></pre></div>
<div class="compare-after"><pre><code>loopstart_KRKCHR:;
int32_t __r_4 = 0;
int32_t __r_5 = 0;
__r_5 = __11__o_it &lt; __0__o_MAXIT;
if (!__r_5) goto land0_CJZDBP;
double __r_6 = 0;
__r_6 = OP_ADD(__11__o_x2,__11__o_y2);
double __r_7 = 0;
__r_7 = 4;
int32_t __r_8 = 0;
__r_8 = __r_6 &lt;= __r_7;
if (!__r_8) goto land0_CJZDBP;
((int32_t*)&amp;(__r_4))[0] = 1;
goto land1_HVVUKI;
land0_CJZDBP:;
((int32_t*)&amp;(__r_4))[0] = 0;
land1_HVVUKI:;
if (!__r_4) goto loopend_AOXCTU;
double __r_9 = 0;
__r_9 = 2;
__r_9 = OP_MUL(__r_9,__11__o_x);
__r_9 = OP_MUL(__r_9,__11__o_y);</code></pre></div>
<figcaption>同じ Dither のループが、Before では VM が 1 行ずつ読む中間コードに、After では C のソースになる。どちらも <code>4</code> を毎回 f64 に変換し（<code>cast __r_7 4</code> / <code>__r_7 = 4;</code>）、<code>2 * x * y</code> を一時変数に 1 演算ずつ書き出している（録画の Before 手順 5 と After 手順 5 の出力）</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（0.7 秒を超える待ちは早送りし、画面下に実時間を出しています）。Before は 6 手順（コミット確認 → Makefile どおりにビルドして落ちることの確認 → `-fsigned-char` 付きでビルド → 中間コードへの変換 → 中間コードを見る → VM で計測）、After は 8 手順（ビルド → C への変換とビルド → JS への変換 → 手書き C のビルド → 生成された C を見る → 5 通りで計測 → 全体の突き合わせ → 絵の保存）です。VM の計測は実時間で 143 秒、After の計測は 50 秒かかりました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/dither-interp-vs-compiled-term-before.mp4" poster="../../media/dither-interp-vs-compiled-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/dither-interp-vs-compiled-term-after.mp4" poster="../../media/dither-interp-vs-compiled-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（インタプリタ）、右が After（コンパイル）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

## 結果の Before / After

<!-- fig:dither-interp-vs-compiled-fig-speedup-vs-vm.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-speedup-vs-vm.svg" alt="VM との速さの比"><figcaption>VM に比べた速さ（C 変換と JS 変換）</figcaption></figure>
<!-- /fig -->

<!-- fig:dither-interp-vs-compiled-fig-why-js-slow.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-why-js-slow.svg" alt="JS 変換が遅い理由"><figcaption>マンデルブロ集合の時間と JS 変換が遅い理由</figcaption></figure>
<!-- /fig -->

10 回の中央値（ミリ秒）と、その下に最小〜最大です。

| | Dither VM | Dither → JS | Dither → C | 手書き JS | 手書き C |
|---|---|---|---|---|---|
| マンデルブロ集合 | 5,982.9<br><small>5,961.6〜6,238.9</small> | 2,616.1<br><small>2,460.8〜2,695.9</small> | 27.2<br><small>26.3〜28.4</small> | 41.5<br><small>38.7〜44.9</small> | 27.5<br><small>25.9〜29.0</small> |
| 粒子 160 個 | 4,143.3<br><small>4,102.4〜4,243.6</small> | 991.7<br><small>946.9〜1,031.0</small> | 4.2<br><small>4.1〜4.4</small> | 30.8<br><small>26.6〜38.3</small> | 3.2<br><small>3.0〜3.4</small> |
| ライフゲーム | 2,829.2<br><small>2,760.0〜2,879.1</small> | 707.2<br><small>677.9〜742.6</small> | 4.8<br><small>4.6〜6.0</small> | 24.3<br><small>23.6〜27.3</small> | 4.3<br><small>4.0〜4.9</small> |
| 何もしない（対照） | 0.5<br><small>0.5〜0.5</small> | 12.1<br><small>10.9〜13.5</small> | 0.7<br><small>0.7〜0.9</small> | 11.6<br><small>10.5〜12.9</small> | 0.8<br><small>0.7〜0.8</small> |

<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-chart-times.svg" alt="実装ごとの実行時間"><figcaption>実装ごとの 1 回の実行時間（対数目盛）。青が Dither、橙が手書き</figcaption></figure>

<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-chart-speedup.svg" alt="VM に比べた速さ"><figcaption>Dither VM に比べた速さ。C への変換は 220〜975 倍、JS への変換は 2.3〜4.2 倍</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>vm         mandel    median    5982.9 ms  (min   5961.6, max   6238.9, n=10)
vm         particles median    4143.3 ms  (min   4102.4, max   4243.6, n=10)
vm         life      median    2829.2 ms  (min   2760.0, max   2879.1, n=10)
ALL OUTPUTS MATCH progs/expected.txt (1 impl x 4 programs x 11 runs)</code></pre></div>
<div class="compare-after"><pre><code>median wall time per run, ms (1 warm-up + 10 runs each)
              Dither VM   Dither-&gt;JS    Dither-&gt;C      hand JS       hand C C (contract)
empty               0.5         12.1          0.7         11.6          0.8          0.6
mandel           5982.9       2616.1         27.2         41.5         27.5         24.9
particles        4143.3        991.7          4.2         30.8          3.2          3.3
life             2829.2        707.2          4.8         24.3          4.3          4.1

VM / Dither-&gt;C and VM / Dither-&gt;JS (ratio of medians)
mandel     VM/D-&gt;C   220.1x   VM/D-&gt;JS  2.29x   D-&gt;C/C  0.99x   D-&gt;JS/JS  63.0x
particles  VM/D-&gt;C   974.9x   VM/D-&gt;JS  4.18x   D-&gt;C/C  1.31x   D-&gt;JS/JS  32.2x
life       VM/D-&gt;C   595.6x   VM/D-&gt;JS  4.00x   D-&gt;C/C  1.11x   D-&gt;JS/JS  29.2x

checksums: all 6 implementations agree on all 4 programs</code></pre></div>
<figcaption>Before 手順 6（VM だけの計測）と After 手順 7（全実装の突き合わせ）の出力。数字はミリ秒の中央値。「C (contract)」は対照に置いた、<code>-ffp-contract=off</code> を付けない手書き C</figcaption>
</figure>

読み取れることは 4 つです。

1. **C に変換すると VM の 220.1〜974.9 倍速い。** マンデルブロ集合で 220.1 倍、ライフゲームで 595.6 倍、粒子で 974.9 倍です。VM で 6 秒かかったマンデルブロ集合が 27 ミリ秒で終わります。「仕上げたらコンパイルせよ」という作者の勧めは、CPU で計算する作品には強く当てはまります。
2. **C への変換は手書き C とほぼ同じ。** 手書き C との比は、マンデルブロ集合 0.99、ライフゲーム 1.11、粒子 1.31 です。粒子だけ 3 割遅いのは、データの持ち方の違いだと考えています。手書き C は粒子を構造体の配列として並べて持ちますが、Dither の `typedef` で作ったオブジェクトは 1 個ずつ別々にメモリを確保され、リストにはそのポインタが入ります。生成された C では、座標を読むたびにリストからポインタを取り出してたどっていました（コードを読んで確認しただけで、プロファイルは取っていません）。どちらも 3〜5 ミリ秒の世界なので、起動の約 0.7 ミリ秒も含まれています。
3. **JS への変換は VM の 2.29〜4.18 倍速いだけで、手書き JS の 29.2〜63.0 倍遅い。** 生成された JS を読むと、すべての関数が `async`（呼ぶたびに `await` する非同期関数）で、ループは `while` と `switch` で goto をまねた形になり、定数 4 を f64 にするだけでも `new Float64Array([4])[0]` のように配列を作っています。V8 の JIT にとって最適化しにくい形です。手書き JS はマンデルブロ集合で手書き C の 1.5 倍程度なので、遅さは JS という言語ではなく変換のしかたから来ています。Web 版のエディタも Dither を JS に変換して動かしているようなので（`editor/site/make_editor.js` が `to_js.js` を読み込んでいる）、ブラウザで重い計算をする場合はこの差に注意が要ります。
4. **6 通りの実装のチェックサムはすべて一致した。** 3 本とも、VM・C 変換・JS 変換・手書き C・手書き JS、さらに対照の「`-ffp-contract=off` を付けない手書き C」の 6 通りが、11 回すべてで同じチェックサムを出しました（例: マンデルブロ集合は反復回数の合計 12,805,345、チェックサム 402231）。今回の式では、gcc に FMA へのまとめを許しても結果は変わりませんでした。

<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-mandel.png" alt="計算したマンデルブロ集合"><figcaption>6 通りの実装が一致した反復回数を、手書き C で 400 × 300 の白黒画像にしたもの（黒が 400 回で発散しなかった点）。Dither 側は画像を出さず、同じチェックサムで一致を確かめた</figcaption></figure>

ビルドにかかる時間も測りました（各 3 回の中央値、Node や gcc の起動を含むコマンド全体）。

<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-chart-build.svg" alt="ビルド時間と生成物の大きさ"><figcaption>C への変換は、Dither → C が約 40〜65 ms、gcc が約 180〜230 ms。中間コードや JS への変換は 35〜60 ms</figcaption></figure>

- 中間コードへの変換（VM 用）: マンデルブロ集合 35 ms、ライフゲーム 52 ms。
- JS への変換: 35 ms、60 ms。
- C への変換 + gcc: 218 ms（うち gcc 180 ms）、286 ms（うち gcc 227 ms）。生成された C は、ランタイム（メモリ管理や引数の受け渡し）込みで 991 行と 1161 行。手書き C の gcc は 20 ms と 26 ms でした。

C に変換しても待ち時間は 0.3 秒以下です。この大きさのプログラムなら、「試すときはインタプリタ、仕上げはコンパイル」と使い分けなくても、最初から C に変換して困ることは少なそうです。

### 試す途中で見つけたこと

<!-- fig:dither-interp-vs-compiled-fig-why-vm-crashed.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-why-vm-crashed.svg" alt="落ちた理由"><figcaption>arm64 の Linux で EOF を見落とす仕組み</figcaption></figure>
<!-- /fig -->

**arm64 の Linux では、Makefile どおりにビルドした VM がどのプログラムでも落ちる。** 最初の実行で、何もしないプログラムでさえ VM がセグメンテーション違反（終了コード 139）で止まりました。原因は中間コードを読む部分の書き方です。

<pre><code>built build/vm 142192 bytes
tools/try_plain.sh: line 9:    62 Segmentation fault      timeout 20 env DITHER_ROOT=/tmp/dither /tmp/d-plain/build/vm empty.dsm
vm exit=139 (char is unsigned on aarch64)
588:    }while ((c=fgetc(fd))!=EOF);
849:  while ((c=fgetc(fd))!=EOF){
1099:  while ((c=fgetc(fd))!=EOF) {</code></pre>

`char c; while ((c=fgetc(fd))!=EOF)` は、`fgetc` が返すファイル終端の印 `EOF`（-1）を `char` に入れて比べています。x86 では `char` が符号付きなので -1 のまま比べられますが、arm64 の Linux では符号なしなので 255 になり、終端に気づかずに読み続けて壊れます。gcc に `-fsigned-char` を付けて `char` を符号付き扱いにすると直ったので、以降のビルドはすべてこの指定を足しています（ソースは変えていません）。x86_64 と macOS では試していません。

**C への変換では `list.make` が使えない。** ライフゲームのマス目を `list.make(W * H, 0)`（長さと初期値を指定してリストを作る関数）で作ったところ、VM と JS では動きましたが、C への変換だけがリンクの段階で `undefined reference to list__make` で失敗しました。`list.make` は VM 用（`std/list/dynamic.c`）と JS 用（`std/list/static.js`）にはあり、C 用（`std/list/static.c`）にはありません。今回は `push` を繰り返して作る書き方に変えています。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:dither-interp-vs-compiled-fig-what-numbers-show.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-what-numbers-show.svg" alt="示すこと・示さないこと"><figcaption>この計測が示すことと示さないこと</figcaption></figure>
<!-- /fig -->

- **何を測ったか**: 各プログラムを 1 プロセスとして起動し、終了するまでの壁時計の時間（Python の `time.perf_counter`）。実装ごと・プログラムごとに慣らし 1 回 + 本番 10 回で、実装は交互に回しました。表とグラフは 10 回の中央値と最小〜最大です。
- **ばらつき**: VM のマンデルブロ集合は 5,961.6〜6,238.9 ms、Dither → JS は 2,460.8〜2,695.9 ms で、この 2 つは中央値の ±6% 以内に収まりました。数ミリ秒の C の結果は、相対的なばらつきが大きくなります（ライフゲームの Dither → C で 4.6〜6.0 ms）。
- **起動時間を含む**: 何もしない `empty` は、VM・C で 0.5〜0.8 ms、Node で約 12 ms でした。手書き JS の 24〜42 ms のうち約 12 ms は Node の起動で、粒子やライフゲームの C の 3〜5 ms のうち約 0.7 ms も起動です。倍率はこの起動込みの中央値どうしの比です。
- **正しさの確認**: 全実装の全実行で、出力行が `progs/expected.txt` と一致しないと計測スクリプトが止まります。手順の最後でも、Before と After の結果を突き合わせて 6 通りが一致することを確かめました。
- **示さないこと**: 1 台のマシン（arm64、Docker 上の 2 CPU）での結果で、x86_64 では試していません。描画（`drw`）・音・GPU シェーダー、ブラウザ版（`-t html`）は動かしていないので、「画面に最初の絵が出るまで」の時間は測れていません。代わりに起動だけを見る `empty` を置きました。プログラムは私たちが書いた小さなもの 3 本で、作者の作品やもっと大きなプログラムでは比が変わりえます。Dither → JS の遅さの原因は、生成コードを読んだうえでの推測で、プロファイラでは確かめていません。gcc は `-O3` だけで、`-march=native` なども試していません。

## まとめ

<!-- fig:dither-interp-vs-compiled-fig-summary.svg -->
<figure class="diagram"><img src="../../media/dither-interp-vs-compiled-fig-summary.svg" alt="まとめ"><figcaption>学びと見つかった 2 つの穴</figcaption></figure>
<!-- /fig -->

- 同じ Dither のソースで、**VM（インタプリタ）に比べて C への変換は 220〜975 倍速く**、手書きの C とほぼ同じ速さ（0.99〜1.31 倍）でした。C への変換にかかるのは 0.2〜0.3 秒です。
- **JS への変換は VM の 2.3〜4.2 倍にとどまり**、手書き JS より 29〜63 倍遅いままです。ブラウザで重い計算をするときは注意が要ります。
- 浮動小数点の計算を含めて、**6 通りの実装のチェックサムはすべて一致**しました（粒子は座標を 100 万倍して整数にした値で比べています）。
- arm64 の Linux では `-fsigned-char` を付けないと VM が動かず、C への変換には `list.make` がない、という 2 つの穴も見つかりました。README にも「開発中」と書かれている言語なので、報告して直してもらう価値がありそうです。

ずんだもんの解説付きで通して見る版です。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/dither-interp-vs-compiled-demo.mp4" poster="../../media/dither-interp-vs-compiled-demo.jpg" width="100%"></video>

## 再現方法

```sh
uv run digest term dither-interp-vs-compiled          # 取得（ネットワークあり）→ 計測（--network none）→ 録画
python3 -m json.tool sandbox/out/dither-interp-vs-compiled/results/after/summary.json | head -40
```

コンテナの中で行っていることは、`experiments/dither-interp-vs-compiled/steps.toml` の手順そのままです。手で試す場合は次のとおりです（Dither のソースを `/tmp/src` に置いた場合）。

```sh
bash tools/build_dither.sh /tmp/src /tmp/d -fsigned-char      # VM と std（io, list）をビルド
node /tmp/d/editor/cmdline/index.js -t vm -o mandel.dsm progs/mandel.dh
DITHER_ROOT=/tmp/dither /tmp/d/build/vm mandel.dsm             # インタプリタ
node /tmp/d/editor/cmdline/index.js -t c -o mandel.c progs/mandel.dh
bash tools/dc.sh /tmp/d mandel.c mandel "-fsigned-char -ffp-contract=off" && ./mandel   # C に変換
node /tmp/d/editor/cmdline/index.js -t js -o mandel.js progs/mandel.dh && node mandel.js # JS に変換
```

VOICEVOX:ずんだもん
