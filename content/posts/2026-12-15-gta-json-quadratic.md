+++
title = "10 MB の JSON に 78 秒: GTA Online の読み込みが遅かった 2 つの原因を C で再現して測った"
date = 2026-12-15
tags = ["c", "performance", "algorithm", "json", "hands-on"]
summary = "GTA Online の読み込みが約 6 分かかった原因として 2021 年の記事が挙げた「sscanf が毎回 10 MB の残り全部の長さを数える」「6 万 3 千件を総当たりで重複チェックする」の 2 つを、小さな C のプログラムと合成した 10.7 MB の JSON で再現した。サンドボックスで 10 回ずつ測ると、両方そのままで中央値 78.1 秒、両方直すと 0.070 秒。今の Mac の上では、遅さのほぼすべてが sscanf の側だった。"
video = "gta-json-quadratic-explainer.mp4"
poster = "gta-json-quadratic-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:gta-json-quadratic-fig-c-and-json.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-c-and-json.svg" alt="C と JSON の前提"><figcaption>C はビルドしてから実行し、パーサが JSON を先頭から区切って読む</figcaption></figure>
<!-- /fig -->

<!-- fig:gta-json-quadratic-fig-strlen-sscanf.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-strlen-sscanf.svg" alt="文字列の長さの数え方"><figcaption>先頭の数だけ欲しくても、長さを知るには終端まで数える</figcaption></figure>
<!-- /fig -->

この記事は、C 言語やゲームの内部に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**C はコンパイルする言語。** C で書いたソースコードは、先にコンパイラ（ここでは `gcc`）が機械語の実行ファイル（バイナリ）に変換し、そのバイナリを動かします。Python のように実行のたびにソースを読みながら動かすのとは違い、`gcc -O2 -o bin/catalog-before src/catalog.c` のように一度ビルドしてから `bin/catalog-before` を実行します。`-O2` は「最適化をかけて速いコードを作る」指定です。

**JSON。** データを `{"key":"WEAP_A12_t3_v00042_n1","price":45000}` のような文字で表す形式です。プログラムは文字を先頭から 1 文字ずつ読み、「ここからここまでが文字列」「ここは数」と区切っていきます。この区切る処理を **パーサ**（構文解析器）と呼びます。

**C の文字列と strlen。** C の文字列には長さの情報がなく、最後に「0 という値の 1 バイト（終端）」が置かれているだけです。長さを知るには、先頭から終端まで数えるしかありません。これをする標準関数が `strlen` で、10 MB の文字列なら 10 MB 分を読みます。

**sscanf。** 「文字列から、書式に従って値を読み取る」C の標準関数です。`sscanf(p, "%lf", &x)` なら、`p` が指す文字列の先頭から数を 1 つ読みます。読むのは先頭の数文字だけなのに、実装によっては **最初に文字列全体の長さを数えます**。記事の筆者が Windows 版のゲームで見つけたのがこれで、今回使った Linux の標準 C ライブラリ glibc 2.39 でも、`sscanf` は読み始める前に入力の終端を探します（後で測った数字がそのことを示しています）。

**計算量。** データが n 件のとき処理の手間が n に比例するものを「線形」、n × n に比例するものを「2 乗」と言います。2 乗の処理は、件数が 2 倍になると時間が 4 倍、10 倍になると 100 倍になります。小さなデータで試すと気づかず、本番の大きさで急に遅くなるのが怖いところです。

**ハッシュとハッシュ表。** ハッシュは、文字列から決まった長さの数（指紋のようなもの）を作る計算です。ハッシュ表は、その数を引き出しの番号のように使って、「この値はもう登録済みか」を全件と比べずにほぼ一発で調べる仕組みです。

**中央値と対数グラフ。** 同じものを 10 回測って小さい順に並べた真ん中の値が中央値です。たまたま 1 回だけ遅かった、という外れ値に引きずられにくい代表値です。両方の軸を対数（目盛り 1 つで 10 倍）にしたグラフでは、「n の k 乗に比例する」関係が傾き k の直線になります。

## 何を試したか

<!-- fig:gta-json-quadratic-fig-two-causes.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-two-causes.svg" alt="遅さの原因は 2 つ"><figcaption>2 つの原因。どちらも件数の 2 乗で手間が増える</figcaption></figure>
<!-- /fig -->

<!-- fig:gta-json-quadratic-fig-five-binaries.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-five-binaries.svg" alt="5 つの版で比べる"><figcaption>1 つのソースから作った 5 つの版と、それぞれの違い</figcaption></figure>
<!-- /fig -->

2026-12-15 の Hacker News に、2021 年の記事 [How I cut GTA Online loading times by 70%](https://nee.lv/2021/02/28/How-I-cut-GTA-Online-loading-times-by-70/)（[HN のスレッド](https://news.ycombinator.com/item?id=50893962)）が再び載りました。オンラインゲーム「GTA Online」の読み込みが約 6 分かかるのを、ソースコードを持たない 1 人のプレイヤーが調べた記録です。筆者は CPU の 1 コアだけが 4 分ほど働き続けていることに気づき、原因を 2 つ見つけました。

1. 約 10 MB の JSON（ゲーム内の店の商品一覧）を読むパーサが、値を 1 つ読むたびに `sscanf` に **残りの 10 MB 全部** を渡していた。`sscanf` は毎回その長さを数えるので、10 MB を何十万回も読み直すことになる。
2. 約 6 万 3 千件の商品を登録するたびに、登録済みの一覧を **先頭から全部** 比べて重複を調べていた。筆者の計算で約 20 億回の比較。しかも商品はすべて固有で、この確認は何も見つけない。

筆者の PC では、片方だけ直すと 6 分が 4 分 30 秒（重複チェック）または 2 分 50 秒（パーサ）に、両方直すと 1 分 50 秒になりました。

この記事では、ゲームには触れずに、この 2 つの「作り方」だけを小さな C のプログラム（`experiments/gta-json-quadratic/src/catalog.c`、約 200 行）で作り直し、記事と同じ大きさのデータで測りました。

- データ: 記事の商品一覧に似せた JSON を Python で合成（固定の乱数の種）。6 万 3 千件で 10,688,159 バイト（10.7 MB）。キーはすべて固有。
- 1 つのソースから、2 つのスイッチだけを変えて 5 つのバイナリを作る:

| バイナリ | sscanf に渡すもの | 重複チェック |
|---|---|---|
| Before（`catalog-before`） | 残りの全部 | 先頭から全件と比べる |
| 重複チェックだけ直す（`catalog-dedupfix`） | 残りの全部 | ハッシュ表 |
| sscanf の入力だけ直す（`catalog-parsefix`） | 512 バイトの切れ端 | 先頭から全件と比べる |
| 対照（`catalog-control`） | 512 バイトの切れ端 | **新しい方から** 全件と比べる |
| After（`catalog-after`） | 512 バイトの切れ端 | ハッシュ表 |

確かめたかったのは 3 つです。(1) 本当に件数の 2 乗で遅くなるのか。(2) 2 つの原因はそれぞれどれだけ効いているのか。(3) 記事の 2021 年の PC と比べて、今の機械ではどちらが重いのか。

## なぜ選んだか

この日の収集データでの fit スコアは 0.461 で、興味トピックには 1 つも当たっていません（加点は人気度 307 points の分だけ）。それでも選んだのは、ほかの記事と違い、**記事の主張を手元で丸ごと検証できる** からです。

- 原因が 2 つとも数行のコードの「書き方」で、ゲームなしで同じ書き方を再現できる。
- 規模（約 10 MB、約 6 万 3 千件）と、片方だけ直したときの効果まで記事に数字がある。答え合わせの相手がいる。
- 「小さなデータでは気づかない 2 乗の処理」は、どんなプログラムでも起きる普遍的な落とし穴で、測る価値がある。

指標は、記事の主張そのものを測るものにしました。読み込み全体の時間（5 通り × 10 回、中央値と最小〜最大）、件数を 1 万・2 万・4 万・6 万 3 千と変えたときの時間の伸び方（対数グラフの傾き）、そしてプログラムの中で数えた「重複チェックの比較回数」と「sscanf に渡した文字列の長さの合計」です。後の 2 つは時計を使わない数え上げなので、機械の速さに左右されず、何回測っても同じ値になります。

## 環境（サンドボックス）

すべて `uv run digest term gta-json-quadratic` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）。gcc 13.3.0、glibc 2.39、Python 3.12.3 は最初から入っているので、**何もダウンロードしていません**（取得の段階なし）。CPU は arm64（Apple Silicon の Mac 上）。
- 隔離: `--network none`、`--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- 安全面の確認: 元の記事は、ゲームに自作の DLL を差し込み、関数を横取り（フック）し、メモリを書き出して逆アセンブルしています。今回はそのどれもしていません。ゲームも他人のバイナリも使わず、記事が名指しした 2 つの処理の書き方だけを、自分で書いた C と合成データで再現しました。
- Before と After は、それぞれ実験フォルダの新しいコピーから始め、同じ合成コマンドで同じ JSON を作ります（After の 1 回目の出力で、件数 63000 とチェックサム `af47b8321018e929` が Before と一致することを確かめています）。
- 計測は、他の実験と時間をずらすためのロックを取ってから行いました。ただし同じ Mac の上で、ビルドや動画の書き出しなど計測以外の作業は並行して動いていました。

## コードの Before / After

<!-- fig:gta-json-quadratic-fig-what-changed.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-what-changed.svg" alt="After で変えたこと"><figcaption>直したのは、sscanf に渡す長さと重複の探し方の 2 か所</figcaption></figure>
<!-- /fig -->

パーサは両方とも同じで、空白と記号（`{` `:` `,` など）は 1 文字ずつ自分で読み、文字列・数・`true` などの値は `sscanf` で読みます。値を読むところは、たとえば文字列なら次の 1 行です。

```c
sscanf(arg(p), "%255[^\"]%n", t->str, &n);   /* 次の " までを読む */
```

違いは `arg(p)`、つまり **sscanf に何を渡すか** だけです。Before は、いま読んでいる位置 `p` をそのまま渡します。`p` から先はファイルの終わりまで続いているので、`sscanf` は毎回、残り全部の長さを数えます。After は、`p` から 512 バイトだけを別の場所に写し、終端を付けて渡します。記事の筆者は「長さの計算結果を使い回す」形で直しましたが、ねらいは同じで、「毎回残り全部を数えさせない」ことです。どちらも、渡した文字列の長さを `bytes_measured` に足していきます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-c">#if PARSE == 0
/* Before: the string handed to sscanf runs to the end of the file. */
static const char *arg(const char *p) {
    n_sscanf++;
    bytes_measured += (uint64_t)(end - p);
    return p;
}</code></pre></div>
<div class="compare-after"><pre><code class="language-c">/* After: hand sscanf a short NUL-terminated copy. Every token in this
 * catalog is far shorter than the window; longer ones are rejected below. */
#define WINDOW 512
static char window[WINDOW + 1];
static const char *arg(const char *p) {
    size_t len = (size_t)(end - p) &lt; WINDOW ? (size_t)(end - p) : WINDOW;
    memcpy(window, p, len);
    window[len] = 0;
    n_sscanf++;
    bytes_measured += len;
    return window;
}</code></pre></div>
<figcaption>sscanf に渡す文字列。Before は残りの全部、After は 512 バイトの写し（src/catalog.c 86〜92 行 / 94〜105 行）</figcaption>
</figure>

重複チェックは、Before が登録済みの一覧を先頭から順に全部比べ、After はハッシュ表で同じハッシュの入っている引き出しだけを見ます。Before の側の `#if DEDUP == 2` は対照版で、同じ全件比較を新しい方から逆向きに行うだけです。重複が 1 つもないので、どちらの向きでも毎回最後まで比べることになり、手間は変わらないはずです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-c">static int seen(uint32_t h) {
#if DEDUP == 2
    for (size_t i = n_items; i-- &gt; 0;) {
#else
    for (size_t i = 0; i &lt; n_items; i++) {
#endif
        n_compare++;
        if (items[i].hash == h) return 1;
    }
    return 0;
}</code></pre></div>
<div class="compare-after"><pre><code class="language-c">#if DEDUP == 1
static uint32_t *table; /* index + 1, 0 = empty */
static size_t table_mask;
static int seen(uint32_t h) {
    size_t i = h &amp; table_mask;
    while (table[i]) {
        n_compare++;
        if (items[table[i] - 1].hash == h) return 1;
        i = (i + 1) &amp; table_mask;
    }
    table[i] = (uint32_t)n_items + 1; /* the slot the new item will take */
    return 0;
}</code></pre></div>
<figcaption>重複チェック。Before は全件を順に比べる（DEDUP == 2 は逆順の対照版）、After はハッシュ表（src/catalog.c 60〜70 行 / 46〜58 行）</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before の録画では、1 回の読み込みに 80 秒近くかかる待ちが何度も早送りされます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/gta-json-quadratic-term-before.mp4" poster="../../media/gta-json-quadratic-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/gta-json-quadratic-term-after.mp4" poster="../../media/gta-json-quadratic-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before、右が After。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 4 分 10 秒）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/gta-json-quadratic-demo.mp4" poster="../../media/gta-json-quadratic-demo.jpg" width="100%"></video>

## 結果の Before / After

6 万 3 千件の JSON を 1 回読み込んだときの出力です。読み込んだ件数（63000）と、全商品から計算したチェックサムは同じで、結果は変わっていません。変わったのは、時間と、プログラムの中で数えた 2 つの値です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ time bin/catalog-before data/c63000.json
{&quot;parse&quot;:0,&quot;dedup&quot;:0,&quot;bytes&quot;:10688159,&quot;items&quot;:63000,&quot;checksum&quot;:&quot;af47b8321018e929&quot;,&quot;compares&quot;:1984468500,&quot;sscanf_calls&quot;:900830,&quot;bytes_measured&quot;:4814023666807,&quot;load_s&quot;:79.883158}

real	1m19.885s
user	1m19.871s
sys	0m0.006s</code></pre></div>
<div class="compare-after"><pre><code>$ time bin/catalog-after data/c63000.json
{&quot;parse&quot;:1,&quot;dedup&quot;:1,&quot;bytes&quot;:10688159,&quot;items&quot;:63000,&quot;checksum&quot;:&quot;af47b8321018e929&quot;,&quot;compares&quot;:10078,&quot;sscanf_calls&quot;:900830,&quot;bytes_measured&quot;:461214147,&quot;load_s&quot;:0.072693}

real	0m0.075s
user	0m0.074s
sys	0m0.001s</code></pre></div>
<figcaption>1 回の読み込み。件数とチェックサムは同じ。比較回数は 1,984,468,500 回から 10,078 回に、sscanf に渡した長さの合計は約 4.8 TB から約 0.46 GB に</figcaption>
</figure>

- **比較回数**: Before は 1,984,468,500 回。これは 63000 × 62999 ÷ 2 そのもので、「k 件目を登録するとき、それまでの k − 1 件と全部比べる」を足し合わせた数です（記事の筆者の見積もりは (n² + n) / 2 = 1,984,531,500 回）。After のハッシュ表では 10,078 回でした。
- **sscanf に渡した文字列の長さの合計**: sscanf の呼び出しはどちらも 900,830 回で同じです。Before はそのたびに残り全部を渡すので合計 4,814,023,666,807 バイト（約 4.8 TB）、After は 461,214,147 バイト（約 0.46 GB）です。10.7 MB のファイルを、Before は実質 45 万回読み直している計算になります。

次に、5 つのバイナリをそれぞれ 10 回ずつ、同じ 6 万 3 千件のファイルで測りました。

<figure class="diagram"><img src="../../media/gta-json-quadratic-chart-fourway.svg" alt="6 万 3 千件を読み込む時間。Before 78.1 秒、重複チェックだけ直す 77.5 秒、sscanf の入力だけ直す 0.61 秒、対照 0.70 秒、After 0.070 秒"><figcaption>6 万 3 千件を読み込む時間（10 回ずつ、横軸は対数）。sscanf を直すかどうかで 2 つの群に分かれる</figcaption></figure>

| バイナリ | 中央値 | 最小〜最大 | 比較回数 | sscanf に渡した長さ |
|---|---|---|---|---|
| Before | 78.142 秒 | 77.721〜104.748 | 1,984,468,500 | 4814.02 GB |
| 重複チェックだけ直す | 77.460 秒 | 77.239〜77.846 | 10,078 | 4814.02 GB |
| sscanf の入力だけ直す | 0.612 秒 | 0.598〜0.622 | 1,984,468,500 | 0.46 GB |
| 対照（逆順に全件比較） | 0.702 秒 | 0.670〜0.716 | 1,984,468,500 | 0.46 GB |
| After | 0.070 秒 | 0.069〜0.072 | 10,078 | 0.46 GB |

Before と After の中央値の比は約 1115 倍です。記事の筆者の PC では両方直して約 70% の短縮でしたが、ここでは読み込みの 99.9% が消えました（記事の 6 分にはゲームの他の処理も含まれるので、この差は単純には比べられません。後述）。

件数を変えて、伸び方を測りました。

<figure class="diagram"><img src="../../media/gta-json-quadratic-chart-scaling.svg" alt="件数と読み込み時間の両対数グラフ。Before は傾き 2.07、After は傾き 0.99"><figcaption>件数を 1 万〜6 万 3 千に変えたときの中央値（両軸とも対数）。Before は傾き 2.07、After は 0.99</figcaption></figure>

| 件数 | Before 中央値（最小〜最大） | After 中央値（最小〜最大） |
|---|---|---|
| 10,000 | 1.729 秒（1.717〜1.750） | 0.011 秒（0.010〜0.012） |
| 20,000 | 7.203 秒（7.129〜7.229） | 0.022 秒（0.021〜0.023） |
| 40,000 | 30.356 秒（30.238〜30.484） | 0.044 秒（0.042〜0.048） |
| 63,000 | 78.142 秒（77.721〜104.748） | 0.070 秒（0.069〜0.072） |

Before は件数が 2 倍になるたびに約 4 倍（1.729 → 7.203 → 30.356 秒）、傾きは 2.07 で、件数の 2 乗に比例しています。After は 2 倍で 2 倍、傾き 0.99 で、件数に比例しています。1 万件なら Before でも 1.7 秒なので、小さなテストデータでは「少し遅い」程度にしか見えないことも分かります。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:gta-json-quadratic-fig-how-measured.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-how-measured.svg" alt="計測の方法"><figcaption>計測の手順と、Before 10 回のばらつき。外れ値が 2 回あった</figcaption></figure>
<!-- /fig -->

<!-- fig:gta-json-quadratic-fig-shows-and-not.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-shows-and-not.svg" alt="示すこと・示さないこと"><figcaption>今回の計測が示すことと、示さないこと</figcaption></figure>
<!-- /fig -->

- 方法: `bench.py` がバイナリをプロセスとして起動し、起動から終了までの壁時計時間を測ります（ファイルを 1 回読んでメモリ上のキャッシュに載せてから）。速いバイナリは 1 回空回ししてから 10 回、80 秒近くかかる 2 つは空回しなしで 10 回です（サンドボックスは 1 手順を 600 秒で打ち切るので、5 回ずつ 2 つの手順に分け、まとめて集計）。比較回数と sscanf に渡した長さは 10 回とも同じ値で、違えばスクリプトが止まるようにしてあります。
- **2 つの原因の大きさは、ここでは大きく違った**: sscanf を直すと 78.142 秒 → 0.612 秒で、約 77.5 秒減りました。重複チェックを直すと 78.142 → 77.460 秒、または 0.612 → 0.070 秒で、どちらも約 0.5〜0.7 秒減っただけです。20 億回の比較は、今の CPU では 1 秒かかりません。一方、4.8 TB 分の長さ数えは、1 秒あたり約 62 GB という速さでも 77 秒以上かかります。記事の筆者の 2021 年の PC（AMD FX-8350）では重複チェックだけで約 1 分半縮んでいたので、**2 つの原因の比率は機械によって大きく変わる** ことになります。比較の 1 回 1 回が今の CPU では速くなった（キャッシュに乗りやすい小さな配列を順に読む処理は特に速い）のに対し、長さ数えは 10 MB を毎回メモリから読むので、メモリの速さで頭打ちになるためだと考えられます（この理由づけは推測で、確かめてはいません）。
- **対照**: 対照版（新しい方から逆順に全件比較）は、比較回数が sscanf だけ直した版と 1 回も違わない（1,984,468,500 回）のに、中央値は 0.612 秒に対して 0.702 秒と約 15% 遅くなりました。手間の量（比較回数）は同じで、増えたのは 1 回あたりの速さです。逆向きのループでコンパイラが作る機械語が変わったためと思われますが、機械語までは読んでいません。いずれにせよ、ハッシュ表に替えたときの約 9 分の 1（0.612 → 0.070 秒）という差に比べれば小さく、「探す向きを変える」程度の工夫では 2 乗の処理は直らないことを示しています。
- **ばらつき**: 最小と最大の差は、1 秒以上かかる条件では中央値の 2% 以内、1 秒未満の条件（After、sscanf だけ直した版、対照）では 4〜16% でした（短い条件ではプロセスの起動など、毎回ほぼ一定の時間の揺れが相対的に大きく見えます）。例外は Before の 6 万 3 千件で、10 回のうち 2 回が 91.381 秒と 104.748 秒でした（ほかの 8 回は 77.721〜78.226 秒）。同じ Mac で並行して動いていた別の作業の影響と考えていますが、確かめてはいません。中央値を使っているのはこのためです。
- **sscanf の中で長さを数えていること**: これはプログラムの中で直接見たのではなく、数字からの推定です。sscanf の呼び出し回数は Before と After で同じ 900,830 回で、違うのは渡した文字列の長さだけなのに、時間は 78.142 秒から 0.612 秒（重複チェックは同じ）まで変わりました。件数を変えた Before の 4 条件でも、時間は「渡した長さの合計」にほぼ比例していました（1 秒あたり 1 万件で約 70 GB、6 万 3 千件で約 62 GB）。
- **示さないこと**: GTA Online そのものの読み込み時間ではありません。記事の約 6 分にはゲーム全体の起動が含まれ、今回はその中の 2 つの処理を、自分で書いた似たコードで再現しただけです。ゲームの実際のコードも、JSON の正確な形も知りません。商品の中身は合成で、項目の数や長さを変えれば絶対値は変わります。Windows の C ライブラリ（記事の環境）では試していません。After の「512 バイトの写し」は今回のデータの値がどれも 512 バイトより短いから成り立つ直し方で、長い値があれば止まるようにしてあります。
- 動かしたのは Apple Silicon の Mac 上の Linux コンテナ（arm64、CPU 2 個）です。絶対値は機械しだいです。

## まとめ

<!-- fig:gta-json-quadratic-fig-summary.svg -->
<figure class="diagram"><img src="../../media/gta-json-quadratic-fig-summary.svg" alt="まとめ"><figcaption>学びと限界。全部をなめる処理をやめると約 1115 倍速くなった</figcaption></figure>
<!-- /fig -->

- 記事が挙げた 2 つの原因は、どちらも小さな C で再現でき、件数の 2 乗で遅くなりました（傾き 2.07）。6 万 3 千件・10.7 MB で、Before は中央値 78.142 秒、After は 0.070 秒です。
- ただし今の機械の上では、ほぼすべてが「sscanf が毎回残り全部の長さを数える」側で、重複チェックの 20 億回の比較は 0.5〜0.7 秒でした。記事の PC では重複チェックも約 1 分半を占めていたので、どちらが重いかは機械によって変わります。
- 「探す向きを変える」対照版は手間を減らさず、時間もほとんど変わりませんでした。効いたのは、毎回全部をなめる処理そのものをやめることでした。
- 小さなデータでは 2 乗の処理は目立ちません（1 万件なら 1.7 秒）。本番の大きさのデータで、件数を変えながら測ると見つけられます。

## 再現方法

```sh
uv run digest term gta-json-quadratic        # 合成 → ビルド → 計測（ネットワークなし、40 分ほど）→ 録画 → グラフ
cat sandbox/out/gta-json-quadratic/run.json  # 手順ごとの出力・終了コード・時間
ls sandbox/out/gta-json-quadratic/results/   # 条件ごとの 10 回分の時間と数えた値
```

手元で 1 つだけ試すなら、gcc のある Linux で次のようにします（glibc を使う環境で）。

```sh
cd experiments/gta-json-quadratic
python3 gen.py 20000 c20000.json
gcc -O2 -DPARSE=0 -DDEDUP=0 -o before src/catalog.c && time ./before c20000.json
gcc -O2 -DPARSE=1 -DDEDUP=1 -o after  src/catalog.c && time ./after  c20000.json
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
