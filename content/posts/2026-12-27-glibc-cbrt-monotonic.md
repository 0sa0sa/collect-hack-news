+++
title = "glibc の cbrt は単調か: 隣り合う double 10.7 億組で CORE-MATH と比べる"
date = 2026-12-27
tags = ["c", "glibc", "floating-point", "libm", "core-math", "hands-on"]
summary = "「glibc の立方根 cbrt は単調でない」という記事の例を、Ubuntu 24.04 の glibc 2.39 で再現した。[1, 8) の隣り合う double 約 10.7 億組を調べると、14.17%（1 億 5229 万組）で大小が逆転した。MPFR と比べると半分（49.65%）は正しく丸められておらず、誤差は最大 3.29 ulp、17.7% は 1 ulp を超えた。正しく丸める CORE-MATH の cbrt は同じ入力で逆転 0、誤差は最大 0.5 ulp、速さは 1 回 3.81 ns 対 4.21 ns で遅くならなかった。単精度の cbrtf（2.39 版）も全 21 億個中 34 万 4980 組で逆転した。"
video = "glibc-cbrt-monotonic-explainer.mp4"
poster = "glibc-cbrt-monotonic-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:glibc-cbrt-monotonic-fig-prereq-cbrt.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-prereq-cbrt.svg" alt="cbrt と libm"><figcaption>cbrt は libm の関数。実行時に共有ライブラリから呼ばれる</figcaption></figure>
<!-- /fig -->

<!-- fig:glibc-cbrt-monotonic-fig-prereq-double.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-prereq-double.svg" alt="double と ulp"><figcaption>double の隙間が ulp。最も近い値を返すのが正しい丸め</figcaption></figure>
<!-- /fig -->

この記事は、浮動小数点数や C の数学ライブラリに慣れていない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**cbrt と libm。** `cbrt(x)` は x の立方根（3 乗すると x になる数、∛x）を返す C の標準関数です。`sqrt`（平方根）や `sin` と同じく数学ライブラリ libm に入っています。Linux では多くの場合、GNU の C ライブラリ glibc に含まれる libm が使われます。C はコンパイルする言語なので、プログラムは実行前に gcc で機械語のファイルになり、`cbrt` の中身は実行時に共有ライブラリ（`libm.so.6`）から呼ばれます。`cbrtf` は単精度（float）版です。

**浮動小数点数と double。** コンピュータは実数を、有限個のビットで表せる「とびとびの値」で近似します。double（倍精度）は 64 ビットで、有効数字は 2 進数で 53 桁（10 進でおよそ 16 桁）です。float（単精度）は 32 ビットで 24 桁です。数直線の上で、double どうしの間には隙間があり、ある double の「次の double」が必ず 1 つ決まります。この記事で「隣り合う double」と言うのはそういう組です。

**ulp と正しい丸め。** ulp（unit in the last place）は、その値の付近での隣の値との間隔です。本当の立方根はふつう double ちょうどにはならないので、どれかの double に丸めて返します。いちばん近い double を返すのが「正しく丸める」（correctly rounded）で、このとき誤差は必ず 0.5 ulp 以下です。誤差 1 ulp 未満、つまり本当の値の両隣の double のどちらかを返すことを「忠実な丸め」（faithful rounding）と呼びます。

**単調性。** 数学の立方根は単調増加です。x < y なら ∛x < ∛y です。正しく丸める実装は、丸め方が一貫しているので単調性を保ちます（x ≤ y なら丸めた結果も ≤）。丸め誤差が値ごとにばらつく実装では、隣り合う 2 つの入力で出力の大小が逆転することがあります。値を並べ替えてから立方根を出すと順序が崩れる、二分探索が誤った答えを返す、といった形で表に出ます。

**MPFR と CORE-MATH。** MPFR は任意の精度で正しく丸めた計算ができる C のライブラリで、ここでは 200 ビット（10 進で約 60 桁）で求めた立方根を「正解」として使います。CORE-MATH は INRIA（フランスの国立研究所）のプロジェクトで、速くて正しく丸める数学関数を作り、その正しさを証明付きで公開しています。glibc は 2.41 で単精度の cbrtf を CORE-MATH 版に置き換え、まだ出ていない 2.45 のリリースノートには倍精度 cbrt の置き換えが書かれています。

## 何を試したか

<!-- fig:glibc-cbrt-monotonic-fig-article-claim.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-article-claim.svg" alt="記事が示した一組"><figcaption>記事は隣り合う double 1 組の逆転だけを示した</figcaption></figure>
<!-- /fig -->

2026-12-26 の記事 [Glibc cbrt is not monotonic](https://nick-black.com/dankwiki/index.php/Glibc_cbrt_is_not_monotonic)（[Lobsters のスレッド](https://lobste.rs/s/h30ad1/glibc_cbrt_is_not_monotonic)、[Hacker News のスレッド](https://news.ycombinator.com/item?id=51058956)）は、glibc の cbrt で大小が逆転する 2 つの double を示しています。d1 = 3812728.8723485488 と d2 = 3812728.8723485493 で、d1 < d2 なのに cbrt(d1) > cbrt(d2) になる、というものです。記事が示すのはこの 1 組だけで、glibc の版、逆転がどれくらいの頻度で起きるか、置き換え先の CORE-MATH 版との比較はありません。Lobsters のコメントには「glibc の cbrt は忠実な丸め（誤差 1 ulp 未満）にとどまるので、単調でないのは驚くことではない」というものもありました。

そこで、同じ計測プログラムを 2 通りにビルドして比べました。

- Before: Ubuntu 24.04 が配っている glibc 2.39 の `cbrt` / `cbrtf` をそのまま呼ぶ。
- After: CORE-MATH の正しく丸める `cbrt` / `cbrtf` をソースからコンパイルして同じプログラムに入れる（記号名は `cr_cbrt` / `cr_cbrtf`）。
- 計測したのは、(1) 記事の 2 つの数が再現するか、(2) [1, 8) の隣り合う double 約 10.7 億組と全指数範囲の約 6700 万組で、大小が逆転した組の数、(3) MPFR と比べた誤差（ulp）と、正しく丸められていない割合（500 万点）、(4) 1 回の呼び出しにかかる時間、(5) 単精度の cbrtf を 0 以上の有限な float 全部（2,139,095,039 個）で調べたときの逆転数と、正しく丸められていない数。

## なぜ選んだか

この日の Lobsters で 24 ポイントの記事です。「単調でない」は、そのまま数えられる主張です。小さな C のプログラムだけで再現でき、外部への通信もいりません。記事には頻度も置き換え先との比較もないので、ここを数字で埋める余地がありました。

指標は手順書（triage）の案を少し変えました。案の「1e8 回の平均を 5 回」の代わりに、1000 万回 × 21 回の中央値を、プロセスを分けて glibc と交互に 7 回測りました（1 回のプロセスの中だけのばらつきでは、まるごとの再計測のばらつきが分からないためです）。何もしない関数を同じ方法で呼ぶ対照も足しました。cbrtf は逆転数に加えて、全 21 億個について正しく丸められているかを 128 ビット整数で厳密に調べました。Lobsters のコメントの「忠実な丸め」を確かめるため、誤差が 1 ulp を超える割合も数えました。

## 環境（サンドボックス）

- すべて Docker のサンドボックスの中で実行しました（Ubuntu 24.04、arm64、`--cap-drop=ALL`、CPU 2 個、メモリ 2 GB）。ホストでは何も実行していません。
- ネットワークを使ったのは取得の段階（`fetch.sh`）だけです。計測の手順はすべて `--network none` で実行しました。
- glibc 2.39-0ubuntu8.13（Ubuntu のパッケージそのまま）、gcc 13.3.0、`-O2`。どちらの側も、関数は `volatile` な関数ポインタ経由で呼び、コンパイラが計算を省いたり埋め込んだりできないようにしました。
- MPFR 4.2.1：実行時のライブラリはイメージに入っているものを使い、ヘッダだけを Ubuntu の `libmpfr-dev` / `libgmp-dev`（arm64 の .deb）から取りました。SHA256 はアーカイブの Packages 索引の値と照合し、`dpkg-deb -x` で展開しただけでインストールはしていません。
- **CORE-MATH の出どころ（予定から変えた点）。** 予定では INRIA の公式リポジトリ（gitlab.inria.fr/core-math/core-math）からコミットを固定して取るつもりでした。ところが 2026-12-27 の 07:26〜08:03（日本時間）の間、gitlab.inria.fr は git・ウェブ・API のどれにも「Busy server」のページしか返しませんでした（90 秒おきに 20 回試しました）。そこで、glibc 自身の git（sourceware.org）に取り込まれた同じ CORE-MATH のファイルを、glibc のコミット `6855b7cdf22739896170a12e45f6d5c723ebe876` に固定し、SHA256 を照合して使いました。ファイルの冒頭には「CORE-MATH の src/binary64/cbrt/cbrt.c、リビジョン 2863c7f2 からコピーした」（cbrtf はリビジョン f7c7408d）と書かれています。glibc の内部ヘッダを 4 つ読み込むので、最小限の代わり（`shim/`）を用意しました。INRIA が応答するようになれば `SOURCE=inria CORE_MATH_COMMIT=<コミット>` で取り直せるようにしてあります。
- 安全面：数値計算だけで、外部への通信も、インストール時に動くスクリプトもありません。取得したのはソース 2 つと .deb 2 つ（合計 1 MB 未満）です。

## コードの Before / After

<!-- fig:glibc-cbrt-monotonic-fig-setup.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-setup.svg" alt="Before と After"><figcaption>入力もループも同じ。違うのは呼ぶ立方根の関数だけ</figcaption></figure>
<!-- /fig -->

計測プログラム `src/cbrtlab.c` は 1 つだけで、コンパイル時のマクロでどちらの立方根を呼ぶかを切り替えます。それ以外の入力・乱数の種・ループは両側で同じです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-c">// src/cbrtlab.c（26〜29 行）
#if defined(IMPL_GLIBC)
#define IMPL &quot;glibc&quot;
static double (*volatile f)(double) = cbrt;
static float (*volatile ff)(float) = cbrtf;</code></pre></div>
<div class="compare-after"><pre><code class="language-c">// src/cbrtlab.c（30〜35 行）
#elif defined(IMPL_COREMATH)
#define IMPL &quot;core-math&quot;
double cr_cbrt(double);
float cr_cbrtf(float);
static double (*volatile f)(double) = cr_cbrt;
static float (*volatile ff)(float) = cr_cbrtf;</code></pre></div>
<figcaption>違うのは呼ぶ関数だけ。Before は libm の cbrt / cbrtf、After は CORE-MATH の cr_cbrt / cr_cbrtf</figcaption>
</figure>

ビルドした後、実際にどちらの関数がつながったかを `nm` で確かめています。Before は libm の `cbrt@GLIBC_2.17` を外から読み込み、After は `cr_cbrt` がバイナリの中にあって libm の cbrt は読み込んでいません。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bash build.sh glibc
                 U cbrt@GLIBC_2.17
                 U cbrtf@GLIBC_2.17
cr_cbrt/cr_cbrtf: not linked in
built bin/lab-glibc
[exit 0 · 0.13 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bash build.sh core-math
libm cbrt/cbrtf: not imported
0000000000003380 T cr_cbrt
00000000000036d0 T cr_cbrtf
built bin/lab-core-math
[exit 0 · 0.19 s]</code></pre></div>
<figcaption>ビルドと、つながった関数の確認</figcaption>
</figure>

## ターミナルの Before / After

### 答え合わせと、記事の 2 つの数

最初の手順は答え合わせです。特殊な値（±0、無限大、NaN）、ちょうど 3 乗になっている数、ランダムな 10 万点で MPFR との誤差が 4 ulp 以内か、記事の d1 と d2 が本当に隣り合う double か、を調べ、どれかが外れたら `SANITY FAIL` で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/lab-glibc sanity
impl=glibc glibc=2.39 mpfr=4.2.1
  cbrt(27        ) = 3.0000000000000004     NOT exact
  cbrt(-8        ) = -2                     exact
  cbrt(1         ) = 1                      exact
  cbrt(1000      ) = 10                     exact
  cbrt(4.94066e-324) = 1.7031839360032601e-108 NOT exact
  cbrt(0.125     ) = 0.49999999999999994    NOT exact
  exact cubes returned exactly: 3 of 6
  cbrt(+-0) keeps the sign                     ok
  cbrt(inf), cbrt(nan)                         ok
  cbrtf(27) == 3, cbrtf(-0.125) == -0.5        ok
  MPFR reference: cbrt(27) is exactly 3        ok
  worst error on the cubes and 100000 random inputs: 3.0159 ulp
  every result within 4 ulp of MPFR (fail-loud threshold) ok
  d1 = 3812728.8723485488 (0x1.d16bc6fa91e04p+21)
  d2 = 3812728.8723485493 (0x1.d16bc6fa91e05p+21)  next double: yes
  cbrt(d1) = 156.22312024659539 (0x1.38723cd12467cp+7)
  cbrt(d2) = 156.22312024659536 (0x1.38723cd12467bp+7)
  article&#x27;s d1, d2 are adjacent doubles        ok
  d1 &lt; d2: 1   cbrt(d1) &lt;= cbrt(d2): 0   -&gt; NOT MONOTONIC
SANITY OK
[exit 0 · 0.06 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bin/lab-core-math sanity
impl=core-math glibc=2.39 mpfr=4.2.1
  cbrt(27        ) = 3                      exact
  cbrt(-8        ) = -2                     exact
  cbrt(1         ) = 1                      exact
  cbrt(1000      ) = 10                     exact
  cbrt(4.94066e-324) = 1.7031839360032603e-108 exact
  cbrt(0.125     ) = 0.5                    exact
  exact cubes returned exactly: 6 of 6
  cbrt(+-0) keeps the sign                     ok
  cbrt(inf), cbrt(nan)                         ok
  cbrtf(27) == 3, cbrtf(-0.125) == -0.5        ok
  MPFR reference: cbrt(27) is exactly 3        ok
  worst error on the cubes and 100000 random inputs: 0.5000 ulp
  every result within 4 ulp of MPFR (fail-loud threshold) ok
  d1 = 3812728.8723485488 (0x1.d16bc6fa91e04p+21)
  d2 = 3812728.8723485493 (0x1.d16bc6fa91e05p+21)  next double: yes
  cbrt(d1) = 156.22312024659536 (0x1.38723cd12467bp+7)
  cbrt(d2) = 156.22312024659539 (0x1.38723cd12467cp+7)
  article&#x27;s d1, d2 are adjacent doubles        ok
  d1 &lt; d2: 1   cbrt(d1) &lt;= cbrt(d2): 1   -&gt; monotonic here
SANITY OK
[exit 0 · 0.06 s]</code></pre></div>
<figcaption>記事の d1, d2（隣り合う double）で、glibc 2.39 は cbrt(d1) &gt; cbrt(d2)。CORE-MATH は順序を保つ</figcaption>
</figure>

記事の例は glibc 2.39 でそのまま再現しました。cbrt(d1) = 156.22312024659539、cbrt(d2) = 156.22312024659536 で、出力の最後の 1 ulp だけ逆になっています。CORE-MATH では入れ替わって、順序どおりになりました。

途中の行も見てください。glibc 2.39 では `cbrt(27)` が 3 ではなく 3.0000000000000004 に、`cbrt(0.125)` が 0.5 ではなく 0.49999999999999994 になりました。ちょうど 3 乗の 6 つの数のうち、ぴったり返ったのは 3 つです。CORE-MATH は 6 つともぴったりでした。

### 逆転を数える

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/lab-glibc mono before/results/mono-core.json 1024 1048576 core
impl=glibc range=core pairs=1074790400 (expected 1074790400) ties=521322121 violations=152292410 (1.42e+05 per million pairs) 8.5 s
  x=0x1.dc1fe0f7d1df4p+1 -&gt; 0x1.dc1fe0f7d1df5p+1   cbrt: 0x1.8ca70817e8ep+0 &gt; 0x1.8ca70817e8dfep+0
  x=0x1.dc1fe0f7d1df9p+1 -&gt; 0x1.dc1fe0f7d1dfap+1   cbrt: 0x1.8ca70817e8e01p+0 &gt; 0x1.8ca70817e8ep+0
  x=0x1.dc1fe0f7d1dfep+1 -&gt; 0x1.dc1fe0f7d1dffp+1   cbrt: 0x1.8ca70817e8e02p+0 &gt; 0x1.8ca70817e8e01p+0
  x=0x1.dc1fe0f7d1e02p+1 -&gt; 0x1.dc1fe0f7d1e03p+1   cbrt: 0x1.8ca70817e8e03p+0 &gt; 0x1.8ca70817e8e02p+0
workload check ok
[exit 0 · 8.53 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bin/lab-core-math mono after/results/mono-core.json 1024 1048576 core
impl=core-math range=core pairs=1074790400 (expected 1074790400) ties=717258648 violations=0 (0 per million pairs) 4.5 s
workload check ok
[exit 0 · 4.49 s]</code></pre></div>
<figcaption>[1, 8) の隣り合う double 1,074,790,400 組。glibc は 152,292,410 組で逆転、CORE-MATH は 0</figcaption>
</figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/lab-glibc f32 before/results/f32.json
impl=glibc floats=2139095039 (expected 2139095039) ties=1421313201 violations=344980 not_correctly_rounded=226746081 (10.6001%) 33.7 s
  x=0x1.00248ep-126 -&gt; 0x1.00249p-126   cbrtf: 0x1.000c3p-42 &gt; 0x1.000c2ep-42
  x=0x1.002614p-126 -&gt; 0x1.002616p-126   cbrtf: 0x1.000cb2p-42 &gt; 0x1.000cbp-42
  x=0x1.00268p-126 -&gt; 0x1.002682p-126   cbrtf: 0x1.000cd6p-42 &gt; 0x1.000cd4p-42
workload check ok
[exit 0 · 33.74 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bin/lab-core-math f32 after/results/f32.json
impl=core-math floats=2139095039 (expected 2139095039) ties=1421879634 violations=0 not_correctly_rounded=0 (0.0000%) 19.7 s
workload check ok
[exit 0 · 19.74 s]</code></pre></div>
<figcaption>単精度 cbrtf を 0 以上の有限な float 全部で。glibc 2.39 は 344,980 組で逆転、10.6% が正しく丸められていない</figcaption>
</figure>

### 録画

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/glibc-cbrt-monotonic-term-before.mp4" poster="../../media/glibc-cbrt-monotonic-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/glibc-cbrt-monotonic-term-after.mp4" poster="../../media/glibc-cbrt-monotonic-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 51 秒）、右が After（約 59 秒）。長い待ち時間は縮めて再生している</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 12 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（`NOT MONOTONIC` の行、`violations=` の件数、`not_correctly_rounded=` の割合、7 回測り直した中央値など）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/glibc-cbrt-monotonic-demo.mp4" poster="../../media/glibc-cbrt-monotonic-demo.jpg" width="100%"></video>

## 結果の Before / After

### 記事の数のまわり

<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-chart-trace.svg" alt="d1 の前後 41 個の double に対する cbrt の出力。glibc は本当の値のまわりを上下し 3 回下がる。CORE-MATH は本当の値に最も近い階段で一度も下がらない"><figcaption>d1 の前後 41 個。glibc（橙）は本当の値（黒）のまわりを行き来して 3 回下がり、CORE-MATH（青）は一度も下がらない</figcaption></figure>

d1 の前後 20 個ずつ、合わせて 41 個の double を並べ、出力を「glibc の cbrt(d1) から何 ulp 離れているか」で描きました。この付近では、入力が 1 つ進むごとに本当の立方根はおよそ 0.22 ulp ずつ増えます（黒い線）。CORE-MATH は黒い線にいちばん近い段を選ぶので、出力は平らな段の後に 1 段上がる、をくり返すだけです。glibc は段が早く上がりすぎたり遅れたりして、41 個のうち 3 か所で 1 つ左より下がりました。その 1 つが記事の d1 → d2（横軸の 0 → +1）です。

### 逆転の頻度

<!-- fig:glibc-cbrt-monotonic-fig-violations.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-violations.svg" alt="逆転の頻度"><figcaption>glibc の double は 100 万組あたり約 14 万組が逆転、CORE-MATH は 0</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-chart-violations.svg" alt="100 万組あたりの逆転数。double [1,8) で glibc 141,695、全指数範囲で 140,284、float 全部で 161。CORE-MATH はすべて 0"><figcaption>隣り合う入力で出力が逆転した組の割合。glibc の double は 100 万組あたり約 14 万組、CORE-MATH は 0</figcaption></figure>

| 調べた範囲 | glibc 2.39 | CORE-MATH |
|---|---|---|
| double [1, 8)、1,074,790,400 組 | 152,292,410 組（14.17%） | 0 |
| double 全指数範囲（非正規化数を含む）、67,174,400 組 | 9,423,485 組 | 0 |
| float 0 以上の有限な値すべて、2,139,095,039 個 | 344,980 組 | 0 |

記事の例は珍しい角ではありませんでした。glibc 2.39 の double の cbrt では、隣り合う入力の組のおよそ 7 組に 1 組で出力が逆転します。[1, 8) と全指数範囲でほぼ同じ割合（100 万組あたり 141,695 と 140,284）なので、値の大きさにはほとんどよりません。単精度の cbrtf（2.39 版）は 100 万組あたり 161 組と桁違いに少ないものの、0 ではありません。

### MPFR と比べた誤差

<!-- fig:glibc-cbrt-monotonic-fig-ulp-error.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-ulp-error.svg" alt="MPFR と比べた誤差"><figcaption>glibc は約半分が正しく丸めでなく、17.7% が 1 ulp を超える</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-chart-ulp.svg" alt="誤差の分布。glibc は 0.5 ulp 以下が 50.4%、1 ulp を超えるものが 17.7%。CORE-MATH は 100% が 0.5 ulp 以下"><figcaption>MPFR（200 ビット）と比べた誤差の分布。glibc は 17.7% が 1 ulp を超える</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/lab-glibc ulp before/results/ulp.json 4000000 1000000
impl=glibc set=core n=4000000 not_correctly_rounded=1985987 (49.6497%) max=3.2924 ulp at x=0x1.9be5cfae4db56p+1 mean=0.5901
impl=glibc set=wide n=1000000 not_correctly_rounded=547417 (54.7417%) max=3.2089 ulp at x=0x1.827617598eafap-611 mean=0.6531
[exit 0 · 3.10 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bin/lab-core-math ulp after/results/ulp.json 4000000 1000000
impl=core-math set=core n=4000000 not_correctly_rounded=0 (0.0000%) max=0.5000 ulp at x=0x1.844fbd6fbb59ap+1 mean=0.2501
impl=core-math set=wide n=1000000 not_correctly_rounded=0 (0.0000%) max=0.5000 ulp at x=0x1.a33212f30d1ebp-79 mean=0.2502
[exit 0 · 3.05 s]</code></pre></div>
<figcaption>500 万点の誤差。glibc は約半分が正しく丸められておらず、最大 3.29 ulp</figcaption>
</figure>

| | glibc 2.39 | CORE-MATH |
|---|---|---|
| 正しく丸められていない（[1, 8)、400 万点） | 1,985,987（49.6497%） | 0 |
| 正しく丸められていない（全指数範囲、100 万点） | 547,417（54.7417%） | 0 |
| 誤差が 1 ulp を超える（[1, 8)） | 707,609（17.7%） | 0 |
| 最大誤差 | 3.2924 ulp | 0.5000 ulp |
| 平均誤差 | 0.5901 ulp | 0.2501 ulp |

Lobsters のコメントは glibc の cbrt を「忠実な丸め（誤差 1 ulp 未満）」としていましたが、この版では当てはまりませんでした。[1, 8) の 400 万点のうち 17.7% が 1 ulp を超え、最大は 3.29 ulp でした。誤差が 1 ulp を超えると、本当の値の両隣の double のどちらでもない値が返ります。隣り合う入力の誤差が +1.5 ulp と −1.5 ulp のようにばらつけば、出力の大小は簡単に入れ替わります。逆転が 14% もあるのはこのためです。

### 速さ

<!-- fig:glibc-cbrt-monotonic-fig-speed.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-speed.svg" alt="速さ"><figcaption>7 回交互に測った中央値。CORE-MATH は遅くならなかった</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-chart-bench.svg" alt="1 回あたりの時間。glibc 4.21 ns、CORE-MATH 3.81 ns、対照の何もしない関数は 0.76 ns と 0.81 ns"><figcaption>1 回の呼び出しの時間。CORE-MATH は遅くならず、この計測では約 1.1 倍速かった</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ bin/lab-glibc bench before/results/bench.json 21 10000000
impl=glibc calls/run=10000000
  cbrt       median 4.138 ns/call  (min 3.989, max 4.373, 21 runs)
  identity   median 0.763 ns/call  (min 0.654, max 0.822, 21 runs)
[exit 0 · 1.09 s]</code></pre></div>
<div class="compare-after"><pre><code>$ bash build.sh glibc &gt; /dev/null &amp;&amp; python3 repeat.py 7 after/results/repeat.json
glibc      median of 7 whole runs 4.214 ns/call (min 4.132, max 4.359)
core-math  median of 7 whole runs 3.806 ns/call (min 3.775, max 3.837)
glibc / core-math per round: median 1.10x (min 1.08, max 1.15)
[exit 0 · 15.00 s]</code></pre></div>
<figcaption>左は Before 側の 1 回の計測、右は After 側でプロセスを分けて glibc と交互に 7 回測り直したもの</figcaption>
</figure>

正しく丸める実装は遅い、という印象を持つ人は多いと思います。CORE-MATH の cbrt はそうではありませんでした。プロセスを分けて 7 回ずつ交互に測ると、1 回の呼び出しは glibc が中央値 4.214 ns（4.132〜4.359）、CORE-MATH が 3.806 ns（3.775〜3.837）で、同じ回どうしの比は中央値 1.10 倍（1.08〜1.15 倍）でした。何もしない関数を同じように呼ぶ対照は 0.763 ns と 0.809 ns で、ループと呼び出しそのものの手間はこれくらいです。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:glibc-cbrt-monotonic-fig-limits.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-limits.svg" alt="示すこと・示さないこと"><figcaption>約 10.7 億組は見積もり。CPU や丸めモードの違いは未調査</figcaption></figure>
<!-- /fig -->

- **逆転の数え方。** [1, 8) からランダムに選んだ開始点から 2^20 個ずつ連続する double を 1,024 本、それに記事の d1 を中心にした 1 本を走査し、f(次の x) < f(x) の組を数えました。glibc も CORE-MATH も、x を指数で 3 つずつまとめて [1, 8) に縮めてから計算するので（cbrt(8x) = 2·cbrt(x)）、[1, 8) は 1 周期にあたります。全指数範囲の走査は、どの大きさの値でも同じ割合になるかの確認です。
- **示すこと。** glibc 2.39 の cbrt では、隣り合う入力の約 14% で出力が逆転し、約半分の結果が正しく丸められていない。CORE-MATH は同じ 11 億組あまりで逆転 0、500 万点で全部正しく丸めていて、速さも落ちない。
- **示さないこと。** [1, 8) にある double は約 6.8 × 10^15 個あり、調べたのはそのうち約 10.7 億組です。割合の見積もりであって全数ではありません。CORE-MATH の逆転 0 は「正しく丸めるなら単調」という理屈から来るもので、今回の走査はそれと食い違わなかった、というところまでです。cbrtf だけは全数を調べました。
- **答え合わせの仕組み。** 計測プログラムは、組の数が予定どおりか、出力が同じ値になる組（立方根は入力よりゆっくり変わるので、同じ出力が続く組が多い）が 1 割以上あるかを確かめ、外れたら `WORKLOAD CHECK FAILED` で止まります。float の「正しく丸められているか」の判定は、隣の値との中点を 3 乗したものと x を 128 ビット整数で比べる厳密な方法で、正しく丸める CORE-MATH が 21 億個すべてで合格したことが、判定そのものの確認にもなっています。
- **速さについて。** 測ったのは、互いに関係しない入力を次々に渡したときの処理量で、1 回の結果を待って次を計算する場合（レイテンシ）は測っていません。glibc は共有ライブラリの関数を PLT 経由で呼び、CORE-MATH は同じバイナリの中にあるので、差の一部は呼び出し方の違いかもしれません。マシンは 1 台（arm64、CPU 2 個）で、ほかのエージェントの動画の書き出しが同時に動いていました（計測どうしは重ならないようにロックしています）。After 側の 1 回の計測には 11.581 ns の外れ値が 1 回あり、開発中の試し計測でも差の向きが揺れたことがあります。言えるのは「CORE-MATH は遅くならない、今回は 1 割ほど速い」までです。
- **試していないこと。** 負の入力（どちらも符号を外して計算する奇関数です）、四捨五入以外の丸めモード、x86 などほかの CPU、glibc の新しい版（2.41 以降の cbrtf はすでに CORE-MATH 版です）。

## まとめ

<!-- fig:glibc-cbrt-monotonic-fig-summary.svg -->
<figure class="diagram"><img src="../../media/glibc-cbrt-monotonic-fig-summary.svg" alt="まとめ"><figcaption>glibc 2.39 は 14% で逆転。CORE-MATH は逆転 0 で遅くもない</figcaption></figure>
<!-- /fig -->

- 記事の d1, d2 は Ubuntu 24.04 の glibc 2.39 でそのまま再現した。cbrt(d1) = 156.22312024659539 > cbrt(d2) = 156.22312024659536。
- これは珍しい角ではなく、[1, 8) の隣り合う double の 14.17%（10.7 億組中 1 億 5229 万組）で起きた。glibc 2.39 の cbrt は約半分の結果が正しく丸められておらず、誤差は最大 3.29 ulp、17.7% は 1 ulp を超える。cbrt(27) も 3 にならない。
- CORE-MATH の cbrt は同じ入力で逆転 0、誤差は最大 0.5 ulp で、1 回 3.81 ns 対 4.21 ns と遅くならなかった。glibc 2.45 でこれに置き換わるなら、記事の問題は解消する見込みが高い。
- 単精度の cbrtf（2.39 版）も、全 21 億個中 34 万 4980 組で逆転し、10.6% が正しく丸められていなかった。glibc 2.41 以降は CORE-MATH 版に置き換わっている。
- 並べ替えた値の立方根の順序に頼るコードは、今使っている glibc の版を確かめるか、正しく丸める実装を使うのが安全です。

## 再現方法

```sh
# リポジトリのルートで。Docker が必要（すべてサンドボックスの中で動く）
uv run digest term glibc-cbrt-monotonic      # 取得（ネットワークあり）→ 計測（--network none）→ 録画
cat sandbox/out/glibc-cbrt-monotonic/before/results/mono-core.json
cat sandbox/out/glibc-cbrt-monotonic/after/results/repeat.json

# INRIA のリポジトリが応答するなら、steps.toml の [fetch] を次に変えて取り直せる
#   SOURCE=inria CORE_MATH_COMMIT=<コミット> bash fetch.sh
```

実験のファイルは `experiments/glibc-cbrt-monotonic/`（`steps.toml`、`fetch.sh`、`build.sh`、`src/cbrtlab.c`、`repeat.py`、`charts.py`、`notes.md`）にあります。

VOICEVOX:ずんだもん
