+++
title = "30 バイトの画像は本当か: JPEG XL の「木」で描いた画像を、同じ画素の PNG・WebP・JXL と比べた"
date = 2026-12-15
tags = ["jpeg-xl", "image", "compression", "cli", "hands-on"]
summary = "JPEG XL には、画素の予測の規則（MA ツリー）だけを書いたファイルで画像を表す「JXL art」という遊び方がある。自作の 5 つの木から 1024×1024 の画像を作ったところ、ファイルは 27〜50 バイト。同じ画素を PNG（oxipng）・可逆 WebP・可逆 JXL（cjxl）で保存すると最小でも 442〜145,538 バイトで、10〜4,695 倍の差になった。4096×4096 にしても木のファイルは 70〜93 バイトまでしか増えない。規則のないノイズ（対照）はどの形式でも元の大きさのまま縮まなかった。画素は別実装の 2 つの展開器で 1 ビットも違わないことを確かめた。"
video = "jxl-art-tiny-files-explainer.mp4"
poster = "jxl-art-tiny-files-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:jxl-art-tiny-files-fig-prediction.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-prediction.svg" alt="予測して差だけを書く"><figcaption>可逆圧縮の考え方。予測が当たるほど差は 0 になり、短く書ける</figcaption></figure>
<!-- /fig -->

<!-- fig:jxl-art-tiny-files-fig-ma-tree.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-ma-tree.svg" alt="木だけで画像を描く"><figcaption>MA ツリーの例と、普通の圧縮と JXL art でファイルに入るものの違い</figcaption></figure>
<!-- /fig -->

この記事は、画像の形式や圧縮の仕組みに詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**画像ファイルと圧縮。** 画面の画像は、小さな点（画素、ピクセル）の並びです。1 画素は赤・緑・青（RGB）の 3 つの数（それぞれ 0〜255、1 バイト）で表すので、1024×1024 の画像をそのまま書くと 1024 × 1024 × 3 = 3,145,728 バイト（約 3 MB）になります。PNG や WebP、JPEG XL（JXL）といった画像形式は、この数の並びを小さく詰めて（圧縮して）保存します。

**可逆と非可逆。** 圧縮には、元の画素に 1 ビットも違わず戻せる「可逆（ロスレス）」と、人の目に分かりにくい部分を捨てて小さくする「非可逆」があります。写真によく使う JPEG は非可逆です。この記事で比べるのは、すべて可逆のほうです。PNG は昔からある可逆の形式、WebP は Google が作った形式で可逆のモードを持ち、JPEG XL は 2021 年に仕様が固まった新しい形式で、可逆と非可逆の両方を持ちます。

**予測と残差。** 可逆圧縮の多くは「次の画素の値を、すでに読んだ周りの画素から予測し、予測との差（残差）だけを書く」という作りです。たとえば「左の画素と同じはず」と予測すれば、なだらかな画像では差がほとんど 0 になります。0 ばかりの並びは短く書けます。出やすい値ほど短い符号で書く仕組みを **エントロピー符号化** といい、全部が同じ値なら 1 画素あたりほぼ 0 ビットで書けます。

**MA ツリー。** JPEG XL の可逆圧縮には、「どの予測のしかたを使うか」を画素ごとに選ぶための決定木（はい/いいえの分かれ道を重ねた図）があります。これを MA ツリー（meta-adaptive、文脈に応じて切り替わる、の意味）と呼びます。木の分かれ道では「上の画素の値が 128 より大きいか」「x 座標が 0 より大きいか」などを調べ、たどり着いた葉に「左の画素 + 5」のような予測のしかたが書いてあります。普通の圧縮では、エンコーダ（圧縮する側のプログラム）が画像に合う木を探して、残差と一緒にファイルに入れます。

**JXL art。** 逆に、人が木を手で書き、残差を全部 0 にしてしまうと、木の規則だけで画像が決まります。ファイルには木と「残差は全部 0」という情報しか入らないので、とても小さくなります。これが「JXL art」です。木から画像を作る道具が、libjxl（JPEG XL の参照実装）に入っている `jxl_from_tree` です。

**ビルド。** libjxl や libwebp は C/C++ で書かれていて、使う前にソースコードを機械語のプログラムに変換（コンパイル）する必要があります。今回は CMake という道具でビルドの手順を作り、コンテナの中でコンパイルしました。

## 何を試したか

<!-- fig:jxl-art-tiny-files-fig-experiment-setup.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-experiment-setup.svg" alt="試した手順"><figcaption>実験の流れ。同じ画素を普通の 3 形式と、木そのものの JXL で保存する</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/jxl-art-tiny-files-gallery.jpg" alt="今回の 6 枚の画像。上段左からグラデーション、格子じま、シェルピンスキーの三角形。下段左から斜めじま、模様（細かいざらつきのある暗い赤と、明るい赤の三角形）、ノイズ"><figcaption>今回使った 1024×1024 の 6 枚（4 画素ごとに 1 画素を取って縮小）。上段左からグラデーション・格子じま・シェルピンスキー、下段左から斜めじま・模様・ノイズ（対照）。模様の暗い赤の部分には、縮小では見えない細かいざらつきがある（赤の値が 211 通り）</figcaption></figure>

2026-12-14 に Lobsters に載った [JXL Art Gallery – JPEG XL](https://jpegxl.info/art/)（[Lobsters のスレッド](https://lobste.rs/s/sc7ltz/jxl_art_gallery_jpeg_xl)）は、JPEG XL の公式コミュニティサイトにある JXL art の作品集です。2022 年のデモパーティー（プログラムで作品を競うイベント）で優勝した「Iceberg」は 34 バイト、ほかにも 73 バイトや 81 バイトの作品が並んでいます。ページは小ささの理由を「強力な MA ツリーの文脈モデル、小さなヘッダー、そして残差が 0 の画素を文字どおり 0 ビットで書けるエントロピー符号化」と説明しています。

ただ、ページには作品のバイト数しかなく、「同じ画素を普通の形式で保存したら何バイトか」は書いてありません。そこで次の実験をしました。

| | 中身 |
|---|---|
| 画像 | 自分で書いた 5 つの木（グラデーション、格子じま、シェルピンスキーの三角形、斜めじま、模様）。大きさは 256・1024・4096 の 3 通り。対照として、規則のない乱数のノイズ画像 |
| Before | 木から作った画素を、普通の可逆圧縮で保存する。PNG（`oxipng -o 4 --strip all` で最適化）、可逆 WebP（`cwebp -lossless -z 9`、いちばん強い設定）、可逆 JXL（`cjxl -d 0 -e 7`、既定の強さ） |
| After | 木そのものを JXL ファイルにする（`jxl_from_tree`） |

測ったのは 4 つです。(1) ファイルのバイト数、(2) 画像を大きくしたときのバイト数の増え方、(3) 展開して元と同じ画素に戻るか（全ファイル）、(4) 展開にかかる時間。

## なぜ選んだか

<!-- fig:jxl-art-tiny-files-fig-why-tried.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-why-tried.svg" alt="なぜ試したか"><figcaption>作品集には作品のバイト数だけがあり、比べる相手がない</figcaption></figure>
<!-- /fig -->

この日の候補の中で、「手元で同じことを起こして数を比べられる」ものだったからです。ギャラリーの数字は作品のバイト数だけで、比べる相手がいません。「小さい」と言うなら、同じ画素を PNG や WebP にしたときの大きさと並べて初めて、どのくらい小さいのかが分かります。

評価指標は、手順書（triage）の案を少し変えました。案では「1 画素あたりのビット数（bpp）」を 3 つの大きさで見ることになっていましたが、木のファイルは bpp にすると 0.000033 のような読みにくい数になるので、記事ではバイト数と倍率を中心にし、bpp は JSON に残しました。展開時間には、各展開器の起動だけにかかる時間（1×1 画素の画像の展開時間）を足して、差のどこまでが起動の分かを見えるようにしました。画素の一致は、libjxl の `djxl` だけでなく、Rust で別に書かれた展開器 jxl-oxide でも確かめています。同じ libjxl の中だけで作って戻すと、同じ間違いが両側にあっても気づけないからです。

ギャラリーの作品そのものは使っていません。他人の作品なので、木はすべてこの実験のために書きました。

## 環境（サンドボックス）

すべて `uv run digest term jxl-art-tiny-files` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64、Python 3.12.3）。Apple Silicon の Mac 上の Docker Desktop の仮想マシンの中です。CPU の周波数は固定していません。
- 道具（すべて版を固定し、ソースからビルド）:
  - libjxl v0.13.0（タグのコミット 5a7da83 を確認）: `jxl_from_tree`・`cjxl`・`djxl`。Ubuntu 24.04 のパッケージ（libjxl-tools 0.7.0）には `jxl_from_tree` が入っていないため、公式リポジトリからビルドしました
  - libwebp v1.6.0（コミット 4fa2191 を確認）: `cwebp`・`dwebp`
  - oxipng 10.2.1、jxl-oxide-cli 0.12.6（crates.io から `cargo install --locked`）
  - ビルド用の CMake 3.31.12（Kitware の公式配布物。SHA-256 を照合してから使用）
  - PNG の展開は、自作の 30 行の C プログラム（`pngdec.c`）がイメージに入っている Ubuntu の libpng 1.6.43 を呼びます
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 開けたのは、上の道具をダウンロードしてビルドする `fetch.sh` の段階だけです。実験の手順はすべて `--network none` で動かしました。
- 安全性の確認: 実行前にギャラリーのページを読み、他人のシステムに触れないこと、アカウントや大きなダウンロード（今回はソースとビルド用の道具で数百 MB）が要らないことを確かめました。インストール時に別のコードを取ってきて実行するような手順はありません。扱う画像はすべて手元で作ったものです。

## コードの Before / After

<!-- fig:jxl-art-tiny-files-fig-sierpinski-rule.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-sierpinski-rule.svg" alt="11 行の木が描く図形"><figcaption>シェルピンスキーの木の規則。左上と上の画素が違えば明るく、同じなら暗く</figcaption></figure>
<!-- /fig -->

Before は「画素があって、それを普通の形式で保存する」書き方です。After は木の記述そのものがファイルの中身になります。下の After はシェルピンスキーの三角形の木で、「上の行と左上の画素が違えば明るく、同じなら暗く」という規則だけで、フラクタル（どこを拡大しても同じ形が出てくる図形）が描けます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def encode(out: str) -&gt; None:
    meta = json.loads((RUN / &quot;source.json&quot;).read_text())
    rows = []
    for key, m in meta.items():
        img, size = m[&quot;image&quot;], m[&quot;size&quot;]
        ppm, png = name_of(img, size, &quot;ppm&quot;), name_of(img, size, &quot;src.png&quot;)
        cmds = {
            &quot;png&quot;: [tool(&quot;oxipng&quot;), &quot;-o&quot;, &quot;4&quot;, &quot;--strip&quot;, &quot;all&quot;, &quot;-q&quot;, &quot;--out&quot;, str(name_of(img, size, &quot;png&quot;)), str(png)],
            &quot;webp&quot;: [tool(&quot;cwebp&quot;), &quot;-lossless&quot;, &quot;-z&quot;, &quot;9&quot;, &quot;-quiet&quot;, str(ppm), &quot;-o&quot;, str(name_of(img, size, &quot;webp&quot;))],
            &quot;jxl&quot;: [tool(&quot;cjxl&quot;), str(ppm), str(name_of(img, size, &quot;jxl&quot;)), &quot;-d&quot;, &quot;0&quot;, &quot;-e&quot;, &quot;7&quot;, &quot;--quiet&quot;],
        }</code></pre></div>
<div class="compare-after"><pre><code>Width 1024
Height 1024
if y &gt; 0
  if NW-N &gt; 0
    - Set 220
    if NW-N &gt; -1
      - Set 0
      - Set 220
  if x &gt; 0
    - Set 0
    - Set 220</code></pre></div>
<figcaption>Before: 同じ画素（PPM と PNG）を 3 つの形式で保存する部分（bench.py 152〜162 行）。After: trees/sierpinski.tree。「if 条件」の下の 1 つ目が「はい」、2 つ目が「いいえ」の枝。NW-N は「左上の画素 − 上の画素」、Set 220 は「値を 220 にする」葉。1 行目（y = 0）は左端だけ 220、ほかは 0</figcaption>
</figure>

この 11 行の木が、1024×1024 の画像で 31 バイトのファイルになります。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（0.7 秒を超える待ちは早送りして、画面下に実時間を出しています）。Before は 5 手順（道具の版 → 元の画素を作る → 3 形式で保存 → 画素の照合 → 展開時間）、After も 5 手順（木を見る → 木から JXL を 3 回作る → 2 つの展開器で照合 → 展開時間 → まとめの表）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/jxl-art-tiny-files-term-before.mp4" poster="../../media/jxl-art-tiny-files-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/jxl-art-tiny-files-term-after.mp4" poster="../../media/jxl-art-tiny-files-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 49 秒）、右が After（約 50 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 43 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（バイト数の表の行や、不一致の件数の行など）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/jxl-art-tiny-files-demo.mp4" poster="../../media/jxl-art-tiny-files-demo.jpg" width="100%"></video>

## 結果の Before / After

### バイト数（1024×1024）

<!-- fig:jxl-art-tiny-files-fig-result-sizes.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-result-sizes.svg" alt="結果: 10〜4,695 倍の差"><figcaption>木の JXL と、普通の 3 形式で最小のものを比べたバイト数</figcaption></figure>
<!-- /fig -->

同じ画素を保存したときのバイト数です。手順の出力をそのまま並べました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I bench.py encode before/results/sizes.json
bytes at 1024x1024 (raw RGB = 3.15 MB)
image         PNG (oxipng)   WebP lossless   JXL cjxl -d 0
gradient             4,614             442           1,477
plaid                4,796             512           2,435
sierpinski           3,766           3,700             578
stripes              4,843           1,318           1,303
texture            409,935         386,056         145,538
noise            3,147,080       3,145,808       3,415,225
[exit 0 · 142.2 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I bench.py tree after/results/tree.json
image       size   bytes        bpp  identical in 3 runs
gradient     256      26   0.003174  yes
gradient    1024      27   0.000206  yes
gradient    4096      70   0.000033  yes
plaid        256      49   0.005981  yes
plaid       1024      50   0.000381  yes
plaid       4096      93   0.000044  yes
sierpinski   256      30   0.003662  yes
sierpinski  1024      31   0.000237  yes
sierpinski  4096      74   0.000035  yes
stripes      256      33   0.004028  yes
stripes     1024      34   0.000259  yes
stripes     4096      77   0.000037  yes
texture      256      30   0.003662  yes
texture     1024      31   0.000237  yes
texture     4096      74   0.000035  yes
[exit 0 · 50.5 s]</code></pre></div>
<figcaption>Before: 普通の 3 形式（18 枚 × 3 形式を保存するのに 142.2 秒）。After: 木から作った JXL。15 個のどれも、3 回作って 3 回とも同じバイト列だった（identical in 3 runs）</figcaption>
</figure>

<figure class="diagram"><img src="../../media/jxl-art-tiny-files-chart-sizes.svg" alt="1024×1024 でのバイト数の点グラフ（対数目盛）。木の JXL は 27〜50 バイト、普通の形式の最小は 442 バイト（グラデーション）から 145,538 バイト（模様）。ノイズは 3 形式とも約 3.1〜3.4 MB"><figcaption>1024×1024 のバイト数（対数目盛）。ひし形が木の JXL、丸が普通の 3 形式。破線は生の RGB（3,145,728 バイト）</figcaption></figure>

| 画像 | 木の JXL | PNG（oxipng） | 可逆 WebP | 可逆 JXL（cjxl） | 普通の形式の最小 ÷ 木 |
|---|---|---|---|---|---|
| グラデーション | **27** | 4,614 | 442 | 1,477 | 16 倍 |
| 格子じま | **50** | 4,796 | 512 | 2,435 | 10 倍 |
| シェルピンスキー | **31** | 3,766 | 3,700 | 578 | 19 倍 |
| 斜めじま | **34** | 4,843 | 1,318 | 1,303 | 38 倍 |
| 模様 | **31** | 409,935 | 386,056 | 145,538 | 4,695 倍 |
| ノイズ（対照） | 作れない | 3,147,080 | 3,145,808 | 3,415,225 | — |

（単位はバイト。生の RGB は 3,145,728 バイト。）

- **木の JXL は 27〜50 バイト**でした。ギャラリーの 34 バイトや 73 バイトという数字と同じくらいで、生の RGB の約 6 万〜12 万分の 1 です。
- **普通の形式で最も小さいものと比べても 10〜4,695 倍小さい**。グラデーションや格子じまのような単純な模様では、可逆 WebP が 442 バイト・512 バイトとかなり健闘していて、差は 10〜16 倍です。
- **差が極端に開いたのは「模様」（31 バイト対 145,538 バイト）**です。この画像は、木の葉に Weighted（JPEG XL の予測のしかたの 1 つで、過去の予測の外れ方を覚えて重みを変える）と「+5」「−9」のようなずらしを入れたもので、赤の値が 211 通りにばらつく細かいざらつきになっています。規則で決まっているのに、外から見るとほとんど乱数に見えるので、普通のエンコーダは規則を見つけられません。逆に言えば、この 4,695 倍は「規則を知っている人が書いた木」と「画素だけを見たエンコーダ」の差で、画像一般の圧縮率ではありません。
- **cjxl（普通の JXL の可逆圧縮）も、シェルピンスキーと斜めじまでは 3 形式の中で最小**でした（578 バイト、1,303 バイト）。cjxl も中で MA ツリーを作って使うので、規則のある画像には強いのですが、画素から木を探すのには限りがあり、手で書いた木（31 バイト、34 バイト）には届きません。

### 画像を大きくしたとき

<!-- fig:jxl-art-tiny-files-fig-result-scaling.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-result-scaling.svg" alt="画像を大きくすると"><figcaption>一辺を 256 から 4096 にしたときのバイト数（シェルピンスキー、両対数）</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/jxl-art-tiny-files-chart-scaling.svg" alt="一辺 256・1024・4096 画素でのバイト数の折れ線（両対数）を画像ごとに 6 枚。木の JXL は 26〜49 バイトから 70〜93 バイトへとほぼ横ばい。普通の形式は画素数とともに右上がり。ノイズは 3 形式がほぼ重なって右上がり"><figcaption>一辺の画素数とバイト数（両対数）。木の JXL（ひし形）はほぼ横ばいで、普通の形式は右上がり</figcaption></figure>

一辺を 256 → 4096 にすると、画素数は 256 倍になります。

| 画像 | 256 | 1024 | 4096 |
|---|---|---|---|
| グラデーション | 26 / 76（WebP） | 27 / 442（WebP） | 70 / 5,508（WebP） |
| 格子じま | 49 / 134（cjxl） | 50 / 512（WebP） | 93 / 5,960（WebP） |
| シェルピンスキー | 30 / 53（cjxl） | 31 / 578（cjxl） | 74 / 8,892（cjxl） |
| 斜めじま | 33 / 93（cjxl） | 34 / 1,303（cjxl） | 77 / 7,028（WebP） |
| 模様 | 30 / 9,516（cjxl） | 31 / 145,538（cjxl） | 74 / 1,643,314（WebP） |

（「木の JXL / 普通の 3 形式の最小（その形式）」。単位はバイト。）

- **木の JXL は、画素数が 256 倍になっても、5 つとも 44 バイトしか増えませんでした**（26 → 70 など）。256 → 1024 では 1 バイトだけ増えています。木そのものは同じなので、増えたのはおもに画像の大きさの記録と、後で書く「グループ」ごとの小さな情報です。
- **普通の形式は画素数とともに増え**、差は 256 で 1.8〜317 倍、1024 で 10〜4,695 倍、4096 で 64〜22,207 倍と、画像が大きいほど開きました。
- 注意点が 1 つあります。libjxl は画像を 1024×1024 の「グループ」に区切って扱い、木の中の x・y や「上の画素」はグループごとに始まり直します。そのため 4096×4096 の画像は、1024×1024 の模様が 4×4 に並んだものになりました（記事冒頭の図は 1024 の画像です）。普通の形式にも同じ画素を渡しているので比較は公平ですが、「同じ絵を大きくした」わけではありません。

### 規則のない画像（対照）

<!-- fig:jxl-art-tiny-files-fig-noise-control.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-noise-control.svg" alt="対照: ノイズは縮まない"><figcaption>対照のノイズ画像。どの形式でも生の RGB より小さくならない</figcaption></figure>
<!-- /fig -->

ノイズ画像（Python の乱数、種は固定）は、どの形式でもまったく縮みませんでした。生の RGB に対する大きさは、PNG が 1.0002〜1.0017 倍、WebP が 1.0000〜1.0004 倍、cjxl が 1.0856〜1.0861 倍です（3 つの大きさで）。cjxl は約 8.6% 大きくなっています。予測が当たらない画像では、木や予測の情報がそのまま上乗せになるためと考えられます。小ささは「規則で書ける画像」に限った話だということを、対照がはっきり示しています。ノイズを木で書く方法はないので、After の側にはノイズの行がありません。

### 画素は元と同じか

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I bench.py verify before before/results/verify.json
self-test: flipping 1 bit of 1 pixel changes the hash: yes
JXL cjxl -d 0    via djxl        18 files
PNG (oxipng)     via libpng      18 files
WebP lossless    via dwebp       18 files
pixel hash mismatches against the source: 0 of 54
[exit 0 · 7.69 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I bench.py verify after after/results/verify.json
self-test: flipping 1 bit of 1 pixel changes the hash: yes
JXL from tree    via djxl        15 files
JXL from tree    via jxl-oxide   15 files
pixel hash mismatches against the source: 0 of 30
[exit 0 · 8.19 s]</code></pre></div>
<figcaption>全ファイルを展開し、画素の SHA-256（指紋のような値）を元の画素と比べた。不一致は Before 54 件中 0、After 30 件中 0。最初の行は、1 画素の 1 ビットを変えると指紋が変わる（照合が働いている）ことの確認</figcaption>
</figure>

Before の 3 形式は 18 枚すべてで元の画素に戻り（54 件中 0 件の不一致）、After の木の JXL は、libjxl の `djxl` と、Rust で別に実装された jxl-oxide の両方で、同じ画素になりました（30 件中 0 件）。一致しない場合はこの手順が終了コード 1 で止まるように書いてあります。つまり、比べているのは本当に同じ画像です。

### 展開にかかる時間

<!-- fig:jxl-art-tiny-files-fig-decode-time.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-decode-time.svg" alt="小さくても速くはない"><figcaption>展開時間の範囲。木の JXL は PNG や WebP より遅く、普通の JXL より速い</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/jxl-art-tiny-files-chart-decode.svg" alt="1024×1024 の展開時間（ミリ秒）の点グラフ。PNG と WebP は 1.4〜8.7 ミリ秒、cjxl の JXL は 32.7〜60.1、ノイズは 200.5。木の JXL は 25.6〜50.6。1×1 の起動の下限は 0.3〜1.7"><figcaption>1024×1024 を展開する時間（コマンドの起動込み、1 スレッド）。点は 30 回の中央値、横線は最小〜最大。木の JXL と cjxl の JXL は同じ djxl で展開</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I bench.py decode before before/results/decode.json
decode time in ms at 1024x1024, median (min-max) of 30 runs, 1 thread, process start included
image               PNG (oxipng)         WebP lossless         JXL cjxl -d 0
gradient        3.3 (  2.8-  4.0)      4.4 (  3.6-  5.4)     43.1 ( 41.8- 52.2)
plaid           2.8 (  2.1-  3.4)      4.4 (  3.8-  5.4)     60.1 ( 58.1- 63.4)
sierpinski      1.7 (  1.4-  2.8)      1.5 (  1.3-  2.6)     32.7 ( 30.4- 36.6)
stripes         1.5 (  1.2-  2.9)      1.4 (  1.0-  2.4)     43.4 ( 41.2- 50.5)
texture         7.9 (  7.1-  9.4)      8.7 (  7.4- 10.5)     46.1 ( 43.1- 55.2)
noise           2.9 (  2.2-  4.7)      6.4 (  5.7-  8.7)    200.5 (196.9-210.1)
1x1             0.3 (  0.2-  1.0)      0.3 (  0.2-  0.6)      0.8 (  0.7-  1.6)
[exit 0 · 14.8 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I bench.py decode after after/results/decode.json
decode time in ms at 1024x1024, median (min-max) of 30 runs, 1 thread, process start included
image              JXL from tree         JXL cjxl -d 0
gradient       27.6 ( 24.3- 31.6)     57.5 ( 51.8- 78.5)
plaid          25.6 ( 24.4- 28.6)     86.8 ( 82.7- 94.9)
sierpinski     36.1 ( 34.5- 38.4)     45.7 ( 42.2- 49.6)
stripes        29.4 ( 27.7- 32.1)     58.6 ( 55.9- 62.9)
texture        50.6 ( 46.5- 63.2)     63.9 ( 60.6- 68.0)
noise                          -    275.3 (267.0-299.7)
1x1             1.7 (  1.1-  3.1)      1.7 (  1.2-  2.6)
[exit 0 · 23.8 s]</code></pre></div>
<figcaption>展開時間（ミリ秒）。中央値（最小〜最大）、30 回。右の「JXL cjxl -d 0」は Before と同じファイルをもう一度測った対照</figcaption>
</figure>

- **小さいファイルが速く開くわけではありません。** 木の JXL は 25.6〜50.6 ミリ秒で、PNG（1.5〜7.9）や WebP（1.4〜8.7）より数倍〜20 倍ほど遅くなりました。展開するときは、100 万画素のそれぞれで木をたどって予測を計算しなければならないからです。ファイルが 30 バイトでも、仕事の量は画素の数で決まります。
- 起動だけの時間（1×1 の画像）は 0.3〜1.7 ミリ秒なので、この差は起動の違いではありません。
- **同じ djxl で比べると、木の JXL は cjxl の JXL より速い**（同じ実行の中で 0.29〜0.79 倍の時間）。cjxl のファイルには残差がたくさん入っていて、その読み取りにも時間がかかるためと考えられます。
- **ただし、この回の After 側は全体に遅く出ています。** 対照の cjxl の JXL は Before と同じファイルなのに、After 側では 33〜44% 遅くなりました。測定中は同じ Mac の上で他の作業（動画の書き出しなど）も動いていて、測定どうしは排他にしていても、それ以外の負荷は止めていません。そのため、Before 側と After 側をまたいだ比較（たとえば「木の JXL ÷ PNG」）は、この程度ずれうると考えてください。同じ手順をもう 1 回まるごと動かした回（録画の前の実行）では、対照の差は −1.1%〜+0.7% で、木の JXL は 18.1〜36.7 ミリ秒、cjxl の JXL に対する比は 0.31〜0.80 倍と、比はほぼ同じでした。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:jxl-art-tiny-files-fig-limits.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-limits.svg" alt="数字が示すこと"><figcaption>今回の計測から言えることと、言えないこと</figcaption></figure>
<!-- /fig -->

- **方法（バイト数）**: 各ファイルの大きさをそのまま数えました。6 枚 × 3 サイズ × 4 形式（ノイズの木を除く）。2 回のまるごとの実行で、すべてのファイルのバイト数は同じでした。`jxl_from_tree` は 15 個それぞれを 3 回作り、3 回とも SHA-256 が一致することを確かめています。
- **方法（画素の照合）**: PNG は libpng（自作の `pngdec`）、WebP は `dwebp`、JXL は `djxl` で RGB に戻し、画素の SHA-256 を元の画素と比べました。木の JXL は jxl-oxide でも展開しました。jxl-oxide は PNG で書き出すので、それを libpng で読んで比べています。
- **方法（展開時間）**: 展開器のコマンドを 1 回起動して終わるまでの時間です（ファイルは書き出さない、`djxl` は `--num_threads=0` で 1 スレッド）。ファイルごとに 1 回の空回しの後 30 回測り、中央値・最小・最大を出しました。起動の時間とファイルの読み込みを含みます。
- **対照**: (1) ノイズ画像。どの形式でも縮まないことで、小ささが「規則のある画像」に限られることを示しています。(2) cjxl の JXL を Before と After の両方で展開。同じファイルなので、本来は動かない数字です。今回の録画の回では 33〜44% ずれたので、側をまたいだ時間の比較はその程度の幅で見てください。
- **示すこと**: 規則で書ける画像なら、木そのものを書いた JXL は 1024×1024 で 27〜50 バイトに収まり、普通の可逆圧縮（PNG、WebP、cjxl）より 10〜4,695 倍小さい。画像を大きくしても木のファイルはほとんど増えない。規則のない画像では、この小ささはまったく出ない。小さいファイルが速く展開できるわけではない。
- **示さないこと**: 写真やふつうのイラストが小さくなる、という話ではありません。木は「木で書きやすい画像」を選んで手で書いたもので、普通のエンコーダが同じ木を自動で見つけられるわけでもありません。エンコーダの設定は各 1 通りで、いちばん強い設定（`oxipng -Z`、`cjxl -e 10` など）は試していません。ギャラリーの作品そのものは使っておらず、ギャラリーにあるアニメーションやスプライン（滑らかな曲線）も試していません。ブラウザで表示したときの速さも測っていません（今回の時間はコマンドラインの展開器です）。測定は Apple Silicon の Mac 上の仮想マシン 1 台で、周波数は固定していません。

## まとめ

<!-- fig:jxl-art-tiny-files-fig-summary.svg -->
<figure class="diagram"><img src="../../media/jxl-art-tiny-files-fig-summary.svg" alt="まとめ"><figcaption>実験のまとめ。小ささは規則で書ける画像に限られる</figcaption></figure>
<!-- /fig -->

- JXL art の「数十バイトの画像」は本当でした。自作の 5 つの木で、1024×1024 の画像が 27〜50 バイト、4096×4096 でも 70〜93 バイトのファイルになりました。
- 同じ画素を普通の可逆圧縮で保存すると、最小でも 442〜145,538 バイト（1024×1024）。差は単純な模様で 10〜38 倍、乱数のように見える模様で 4,695 倍でした。
- ノイズ（対照）はどの形式でも縮まず、cjxl ではかえって約 8.6% 大きくなりました。小ささは「残差を 0 にできる規則があるとき」だけのものです。
- 小さいファイルでも、展開の仕事は画素の数で決まります。木の JXL の展開は PNG や WebP より遅く、軽いのはファイルの転送や保存のほうです。
- 2 つの別々の展開器（libjxl と jxl-oxide）で、30 バイト前後のファイルから同じ 100 万画素が出てくることを確かめました。仕様が細かく決まっているからこそできる遊び方だと言えます。

## 再現方法

```sh
uv run digest term jxl-art-tiny-files     # 道具のビルド（初回だけネットワークあり）→ 実験（ネットワークなし）→ 録画 → グラフ
cat experiments/jxl-art-tiny-files/trees/sierpinski.tree             # 木の記述
cat sandbox/out/jxl-art-tiny-files/after/results/summary.json        # バイト数・倍率・bpp
cat sandbox/out/jxl-art-tiny-files/before/results/decode.json        # 展開時間（30 回すべて）
```

道具のビルドは `experiments/jxl-art-tiny-files/fetch.sh` で、できたものは `.cache/term/jxl-art-tiny-files/tools/` に残ります（2 回目からはビルドを飛ばします）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
