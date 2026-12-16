+++
title = "QR コードはどこまで傷んでも読めるか: 長い URL＋誤り訂正 L と、短い URL＋H を 112 通りの傷で比べた"
date = 2026-12-16
tags = ["qr-code", "javascript", "node", "image", "hands-on"]
summary = "印刷した QR コードの傷みを 7 種類 × 16 段階でまねる「QR Torture Lab」の条件を Node で作り直し、同じ 384 px 四方に描いた QR を jsQR と ZXing に読ませた。長い URL を誤り訂正 L で入れた QR（Before）は 2,240 枚中 47.2%（jsQR）・46.2%（ZXing）しか読めず、短い URL を H で入れた QR（After）は 67.4%・66.2% だった。分けて測ると、伸びのほとんどは誤り訂正の強さから来ていて、擦り傷や中央の白い四角に効く。URL を短くしてマス目を大きくすると、ぼかしや斜めからの撮影に効く。暗さ＋ノイズだけは After のほうが早く読めなくなった。22,400 回の読み取りで、違う文字列を返した誤読は 0 回。"
video = "qr-damage-limits-explainer.mp4"
poster = "qr-damage-limits-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:qr-damage-limits-fig-qr-parts.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-qr-parts.svg" alt="QR コードの部品"><figcaption>QR コードの目印とマス目、文字数とマスの大きさの関係</figcaption></figure>
<!-- /fig -->

<!-- fig:qr-damage-limits-fig-ecc-levels.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-ecc-levels.svg" alt="誤り訂正とは"><figcaption>誤り訂正の 4 段階と、直せる割合の目安</figcaption></figure>
<!-- /fig -->

この記事は、QR コードの仕組みを知らない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**QR コードのマス目（モジュール）。** QR コードは、白と黒の小さな正方形（モジュール）を並べた 2 次元のバーコードです。並べる数は「バージョン」で決まり、バージョン 1 は 21×21、バージョンが 1 上がるごとに一辺が 4 マスずつ増えます（バージョン 6 は 41×41）。入れる文字が多いほど大きなバージョンが必要になり、**印刷する大きさが同じなら、1 マスは小さくなります**。

**ファインダーパターン。** 3 つの角にある大きな「回」の字の形の目印です。読み取りのプログラムは、まずこれを探して、QR コードがどこにあり、どちらを向いているかを知ります。目印が見つからなければ、中身を読む段階まで進めません。

**誤り訂正（エラー訂正）レベル。** QR コードには、中身と一緒に「壊れた部分を計算で直すための予備のデータ」（リード・ソロモン符号）が入っています。予備をどれだけ入れるかを 4 段階から選べて、規格の目安では、直せる割合が L で約 7%、M で約 15%、Q で約 25%、H で約 30% です。予備を増やすと、同じ文字数でもマスの数が増えます。

**デコーダー。** 画像から QR コードを探し、マスを白か黒かに分けて（二値化）、中身の文字列に戻すプログラムです。今回は JavaScript で書かれた 2 つ、**jsQR** と **ZXing JS**（Java の有名なライブラリ ZXing を TypeScript に移したもの）を使いました。どちらも npm（JavaScript の部品の配布サービス）から入れられ、Node.js（ブラウザの外で JavaScript を動かす実行環境）でそのまま動きます。JavaScript はコンパイルせずに実行できる言語なので、ビルドの手順はありません。

**シード。** 乱数の出発点になる数です。同じシードなら同じ乱数が出るので、ノイズのような「ランダムな傷」も何度でも同じものを作り直せます。

## 何を試したか

<!-- fig:qr-damage-limits-fig-seven-damages.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-seven-damages.svg" alt="7 種類の傷"><figcaption>7 種類の傷の模式図と、読み取り回数の内訳</figcaption></figure>
<!-- /fig -->

2026-12-16 に Hacker News に載った「Show HN: QR Torture Lab – 112 simulated QR code stress tests」（[ページ](https://threedollarqrcode.com/qr-print-lab/)）は、QR の画像を渡すと、ブラウザの中で 7 種類の傷（横方向の遠近、影のついた折り目、白い斜めの擦り傷、中央の白い四角、反射光、暗さ＋ノイズ、2 パスのボックスぼかし）を 16 段階の強さ（6.25%〜100%）でつけ、jsQR 1.4.0 と ZXing JS 0.21.3 で読めるかを調べる道具です。7 × 16 = 112 通りです。画像は 384×384 の白い正方形に収め、元の文字列と完全に一致したときだけ合格とします。ページは、これが実際のカメラでの読み取りを保証するものではなく、紙に刷って何台かのスマホで試すよう勧めています。

ページには、傷の強さの具体的な値も、「どういう QR なら強いか」という結果もありません。見本の QR は誤り訂正 M の 2 種類だけです。そこで、ページの条件に沿って傷をつける処理を Node で自分で書き、次の比較をしました（ページのコードそのものは使っていません）。

| | 中身 |
|---|---|
| Before | 長い URL（118 文字、広告の計測用パラメーター付き）を誤り訂正 **L** で。バージョン 6、41×41 マス、1 マス 7.84 px |
| After | 短い URL（21 文字）を誤り訂正 **H** で。バージョン 3、29×29 マス、1 マス 10.38 px |
| 対照 | Before と同じ長さの別の URL を L で。Before と同じ結果になるはず |
| 分解 | 長い URL＋H（バージョン 10、5.91 px）と、短い URL＋L（バージョン 2、11.64 px）。After の伸びが「誤り訂正」と「短さ」のどちらから来るかを分ける |

URL はすべて example.com（説明用に予約されたドメイン）を指していて、どこにも接続しません。5 つの QR を同じ 384 px 四方に描き、112 通りの傷 × 20 シードの画像を作って、2 つのデコーダーで読みました。

<figure class="diagram"><img src="../../media/qr-damage-limits-chart-samples.svg" alt="7 種類の傷を、傷なし・段階 4・8・12・16 でつけた QR の縮小画像。左 5 列が Before（長い URL＋L、細かいマス）、右 5 列が After（短い URL＋H、大きいマス）。各画像の下に jsQR と ZXing で読めたかを ○× で示す"><figcaption>今回の 7 種類の傷（シード 0、段階 4・8・12・16）。左が Before、右が After。J は jsQR、Z は ZXing で、○ は読めた、× は読めなかった</figcaption></figure>

## なぜ選んだか

<!-- fig:qr-damage-limits-fig-why-separate.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-why-separate.svg" alt="なぜ分けて測るのか"><figcaption>URL の短縮と誤り訂正の強化は、マスの大きさを逆向きに変える</figcaption></figure>
<!-- /fig -->

この日の候補の中で、「サンドボックスの中だけで、数で比べられる」ものだったからです。デコーダーは 2 つとも npm にある純粋な JavaScript で、カメラも GPU もいりません。傷も自分で作れるので、第三者のサイトに一切触れずに試せます。

もう 1 つの理由は、「QR は印刷前に、URL を短くして誤り訂正を上げると強くなる」というよく聞く助言を、数で確かめられることです。ただ、この 2 つは同時に変わりがちです。誤り訂正を上げるとマスが増えて 1 マスが小さくなり、URL を短くするとマスが減って 1 マスが大きくなります。どちらが効いているのかを分けるために、分解の 2 つの QR を足しました。

評価指標は、手順書（triage）の案をそのまま使いました。(1) 112 条件 × 20 シードで読めた割合、(2) 傷の種類ごとに、初めて読めなくなった段階（20 シードの中央値）、(3) 一度読めなくなった後、もっと強い段階でまた読めた件数、(4) 1 枚あたりのデコード時間（30 回の中央値）。これに、違う文字列を返してしまった「誤読」の件数を足しました。読めないより、黙って違う URL を返すほうが危ないからです。

## 環境（サンドボックス）

すべて `uv run digest term qr-damage-limits` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64）に入っている Node.js v24.24.0。Apple Silicon の Mac 上の Docker Desktop の仮想マシンの中です。CPU の周波数は固定していません。
- npm の部品（版は `package-lock.json` で固定）: qrcode 1.5.4（QR を作る）、jsqr 1.4.0、@zxing/library 0.21.3、pngjs 7.0.0（記事用の縮小画像を PNG にする）。依存を含めて 34 個で、すべて純粋な JavaScript です。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 開けたのは `npm ci --ignore-scripts` で部品を取ってくる段階だけです。実験の手順はすべて `--network none` で動かしました。
- 安全性の確認: 実行前に元のページを読み、扱うのが自分で作った QR 画像だけで、他人のシステムに触れないこと、アカウントや大きなダウンロードがいらないことを確かめました。手順書の案には画像処理の sharp がありましたが、ビルド済みのネイティブのライブラリ（libvips）を一緒に取ってくるので使わず、傷の処理はすべて JavaScript で書きました。`package-lock.json` に、インストール時にスクリプトを動かす部品がないことも確かめています。

## コードの Before / After

<!-- fig:qr-damage-limits-fig-before-after-spec.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-before-after-spec.svg" alt="比べた 2 つの QR"><figcaption>Before と After の QR の違い。描く大きさは同じ</figcaption></figure>
<!-- /fig -->

Before と After で違うのは、QR に入れる文字列と誤り訂正のレベルだけです。描く大きさ（384 px 四方、周りに 4 マスの余白）、傷のつけ方、読み方はまったく同じです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-javascript">const LONG = &quot;https://example.com/menu/winter-2026/table-card?utm_source=print&amp;utm_medium=table&amp;utm_campaign=winter&amp;lang=ja#specials&quot;;
  &quot;long-L&quot;: { text: LONG, ecc: &quot;L&quot;, role: &quot;Before: 長い URL + 誤り訂正 L&quot; },
// make(): 同じ関数で QR を作る
  const q = QRCode.create(c.text, { errorCorrectionLevel: c.ecc });</code></pre></div>
<div class="compare-after"><pre><code class="language-javascript">const SHORT = &quot;https://example.com/m&quot;;
  &quot;short-H&quot;: { text: SHORT, ecc: &quot;H&quot;, role: &quot;After: 短い URL + 誤り訂正 H&quot; },
// make(): 同じ関数で QR を作る
  const q = QRCode.create(c.text, { errorCorrectionLevel: c.ecc });</code></pre></div>
<figcaption>Before と After の違い（lib/codes.mjs から抜き出し）。errorCorrectionLevel が L か H か、入れる文字列が 118 文字か 21 文字か</figcaption>
</figure>

傷の処理は 7 つとも、画素の明るさ（0 が黒、255 が白）の配列を受け取り、強さ s（段階 ÷ 16）に応じて変えた配列を返します。たとえば中央の白い四角は、QR 本体の一辺の 60% × s の白い正方形で中央を塗りつぶします（ロゴを載せるために中央を空ける使い方に近いものです）。

```javascript
// 4. Central square mask (like a logo pad): white square, side up to 60% of the code.
function mask(img, s, r, code) {
  const span = code.n * code.modulePx; // the code itself, without the quiet zone
  const side = 0.6 * span * s;
  const cx = W / 2 + jitter(r, 4), cy = H / 2 + jitter(r, 4);
  const out = Float32Array.from(img);
  for (let y = Math.max(0, Math.floor(cy - side / 2)); y < Math.min(H, Math.ceil(cy + side / 2)); y++)
    for (let x = Math.max(0, Math.floor(cx - side / 2)); x < Math.min(W, Math.ceil(cx + side / 2)); x++)
      out[y * W + x] = 255;
  return out;
}
```

合否の判定は、デコーダーが返した文字列が元とまったく同じなら 1、何も返さなければ 0、違う文字列なら −1（誤読）です。「初めて読めなくなった段階」は、シードごとに段階 1 から順に見て、最初に 1 でなかった段階です。

```javascript
          for (let s = 0; s < seeds; s++) {
            let ff = LEVELS + 1; // 17 = never failed
            for (let l = 0; l < LEVELS; l++) {
              const v = cell(e, l, s); total++;
              if (v === 1) { pass++; ePass++; if (ff <= LEVELS) recover++; }
              else { if (v === -1) misread++; if (ff > LEVELS) ff = l + 1; }
            }
            firstFail.push(ff);
          }
```

QR を作った結果です。同じ 384 px に描くので、マスの数が少ない After のほうが 1 マスが大きくなります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node bench.mjs make before/results long-L long-L-alt
code         ECC  ver  modules  px/module  chars
long-L       L     6     41      7.84      118
long-L-alt   L     6     41      7.84      118
canvas: 384 x 384 px for every code (same print size)
[exit 0 · 0.13 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node bench.mjs make after/results short-H long-H short-L
code         ECC  ver  modules  px/module  chars
short-H      H     3     29     10.38      21
long-H       H    10     57      5.91      118
short-L      L     2     25     11.64      21
canvas: 384 x 384 px for every code (same print size)
[exit 0 · 0.11 s]</code></pre></div>
<figcaption>QR を作る手順の出力。ver はバージョン、px/module は 1 マスの画素数、chars は文字数。Before 側の long-L-alt は対照、After 側の long-H と short-L は分解用</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（0.7 秒を超える待ちは早送りして、画面下に実時間を出しています）。Before は 6 手順（版の確認 → QR を作る → 健全性チェック → 112 条件 × 20 シード → デコード時間 → 記事用の縮小画像）、After も 6 手順（版の確認 → QR を作る → 112 条件 × 20 シード → デコード時間 → 縮小画像 → Before と並べる）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/qr-damage-limits-term-before.mp4" poster="../../media/qr-damage-limits-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/qr-damage-limits-term-after.mp4" poster="../../media/qr-damage-limits-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 41 秒）、右が After（約 43 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 1 分 51 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（1 マスの画素数、擦り傷の行の `#` の並び、最後の表の読めた割合など）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/qr-damage-limits-demo.mp4" poster="../../media/qr-damage-limits-demo.jpg" width="100%"></video>

測定の前に、作業そのものが正しいかを確かめる手順を入れました。傷のない QR が 5 種類とも 20 通りの位置ずらしで 2 つのデコーダーから正しく読めること、白紙の画像からは何も読めないこと、別の URL の QR を「違う」と判定できること、7 種類の傷がどれも画素を変え、段階 16 のほうが段階 1 より大きく変えること。どれかが崩れると `SANITY FAIL` を出して終了コード 1 で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node bench.mjs sanity long-L long-L-alt short-H long-H short-L
conditions: 7 effects x 16 levels = 112
undamaged long-L: 20/20 seeds exact with jsqr and zxing
undamaged long-L-alt: 20/20 seeds exact with jsqr and zxing
undamaged short-H: 20/20 seeds exact with jsqr and zxing
undamaged long-H: 20/20 seeds exact with jsqr and zxing
undamaged short-L: 20/20 seeds exact with jsqr and zxing
blank image: no read (as it should)
wrong payload: detected as a mismatch (as it should)
every effect changes pixels, more at level 16 than at level 1
sanity: OK
[exit 0 · 0.77 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node bench.mjs compare /work/out/before/results/torture.json after/results/torture.json
code         role                              jsQR    ZXing  either  misread
long-L       Before: 長い URL + 誤り訂正 L      47.2%   46.2%   48.6%  0
long-L-alt   対照: 同じ長さの別の URL + L          47.4%   46.1%   48.0%  0
short-H      After: 短い URL + 誤り訂正 H       67.4%   66.2%   69.7%  0
long-H       分解: 長い URL + H               69.0%   65.2%   70.1%  0
short-L      分解: 短い URL + L               48.9%   48.3%   51.4%  0

first failing level (median of seeds; 17 = never failed), Before -&gt; After
  perspective  jsQR   10 -&gt;   13   ZXing    8 -&gt;   11
  crease       jsQR 15.5 -&gt;   17   ZXing   16 -&gt;   17
  scratch      jsQR    3 -&gt; 12.5   ZXing    3 -&gt;   12
  mask         jsQR    7 -&gt;   11   ZXing    7 -&gt;   11
  glare        jsQR   11 -&gt;   13   ZXing   11 -&gt;   13
  dim-noise    jsQR    6 -&gt;    5   ZXing    7 -&gt;    5
  blur         jsQR    7 -&gt;   11   ZXing    7 -&gt;   10

control (same length, other URL) vs Before: largest gap 0.1 points
[exit 0 · 0.09 s]</code></pre></div>
<figcaption>Before: 健全性チェック（Before 側で 5 種類すべての QR について実行）。After: 最後の手順で Before と並べた表。either はどちらかのデコーダーで読めた割合、misread は誤読の件数</figcaption>
</figure>

## 結果の Before / After

### 読めた割合

<!-- fig:qr-damage-limits-fig-pass-rates.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-pass-rates.svg" alt="読めた割合"><figcaption>5 種類の QR の読めた割合。青は誤り訂正 H、灰色は L</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/qr-damage-limits-chart-passrate.svg" alt="5 種類の QR の読めた割合の点グラフ。Before（長い URL＋L）は jsQR 47.2%・ZXing 46.2%、対照は 47.4%・46.1%、After（短い URL＋H）は 67.4%・66.2%、長い URL＋H は 69.0%・65.2%、短い URL＋L は 48.9%・48.3%"><figcaption>112 条件 × 20 シード（2,240 枚）のうち読めた割合。丸が jsQR、ひし形が ZXing</figcaption></figure>

| QR | jsQR | ZXing | どちらかで読めた | 誤読 |
|---|---|---|---|---|
| Before: 長い URL＋L | 47.2%（1,058 / 2,240） | 46.2%（1,034 / 2,240） | 48.6% | 0 |
| 対照: 別の長い URL＋L | 47.4%（1,061 / 2,240） | 46.1%（1,033 / 2,240） | 48.0% | 0 |
| **After: 短い URL＋H** | **67.4%（1,509 / 2,240）** | **66.2%（1,482 / 2,240）** | **69.7%** | 0 |
| 分解: 長い URL＋H | 69.0%（1,545 / 2,240） | 65.2%（1,460 / 2,240） | 70.1% | 0 |
| 分解: 短い URL＋L | 48.9%（1,096 / 2,240） | 48.3%（1,083 / 2,240） | 51.4% | 0 |

- **After は Before より約 20 ポイント多く読めました**（jsQR 47.2% → 67.4%、ZXing 46.2% → 66.2%）。2 つのデコーダーで伸び方はほぼ同じです。
- **対照は Before とほぼ同じ**でした。差は jsQR で 3 枚、ZXing で 1 枚（最大 0.1 ポイント）。同じ長さ・同じ誤り訂正なら、URL の中身が変わっても結果はほとんど動きません。
- **伸びのほとんどは誤り訂正 H から来ています。** 長い URL のまま H にすると 69.0%・65.2% で、After とほぼ同じでした。URL を短くしただけ（短い URL＋L）では 48.9%・48.3% で、Before から 2 ポイントほどしか伸びません。
- **誤読は 0 件**でした。5 種類 × 2,240 枚 × 2 デコーダー = 22,400 回の読み取りで、違う文字列を返したことは一度もありません。読めないときは「読めない」と返しました。

### 傷の種類ごとに、どこで読めなくなるか

<!-- fig:qr-damage-limits-fig-two-effects.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-two-effects.svg" alt="効く傷が違う"><figcaption>擦り傷とぼかしで読めた割合（jsQR）。効く工夫が逆になる</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/qr-damage-limits-chart-firstfail.svg" alt="傷の種類ごとに初めて読めなくなった段階の中央値を、Before（丸）と After（ひし形）で結んだ図。擦り傷は 3 から 12.5（jsQR）・12（ZXing）へ大きく伸び、暗さ＋ノイズだけは 6 から 5、7 から 5 へ下がる"><figcaption>初めて読めなくなった段階（20 シードの中央値）。右ほど強い傷まで耐えた。17 は最後まで読めたことを表す</figcaption></figure>

<figure class="diagram"><img src="../../media/qr-damage-limits-chart-heat.svg" alt="傷の種類 7 行 × 段階 16 列のマス目を 4 枚。Before と After、jsQR と ZXing。濃い青ほど 20 シードのうち多く読めた。After は擦り傷・中央の四角・ぼかしで濃い青が右へ伸びる。暗さ＋ノイズは After のほうが早く薄くなる"><figcaption>傷の種類 × 段階ごとに、20 シードのうち読めた数。濃いほど多く読めた</figcaption></figure>

ターミナルにも、同じ内容を文字で出しています。1 行が 1 種類の傷で、左から段階 1〜16。`#` は 20 シードすべてで読めた、`+` は 10 以上、`-` は 1〜9、`.` は 1 つも読めなかった段階です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node bench.mjs torture before/results/torture.json 20 long-L long-L-alt

long-L  (v6, 41x41, 7.8 px/module)   # 20/20  + &gt;=10  - 1-9  . 0
  perspective  jsQR #########-......   ZXing #####+++-.......
  crease       jsQR #############++.   ZXing ###########++++.
  scratch      jsQR #+--............   ZXing #+--............
  mask         jsQR #####+-.........   ZXing #####+-.........
  glare        jsQR #########+......   ZXing #########+......
  dim-noise    jsQR ####+-..........   ZXing ####++..........
  blur         jsQR #####+..........   ZXing ####+++-........
  jsqr   pass 47.2% (1058/2240)  misread 0  re-read after first fail 0
  zxing  pass 46.2% (1034/2240)  misread 0  re-read after first fail 20

long-L-alt  (v6, 41x41, 7.8 px/module)   # 20/20  + &gt;=10  - 1-9  . 0
  perspective  jsQR #########-......   ZXing #####++++-......
  crease       jsQR ############++-.   ZXing ###########++++.
  scratch      jsQR #++-............   ZXing +++-............
  mask         jsQR #####+-.........   ZXing #####+-.........
  glare        jsQR ########++......   ZXing ########++......
  dim-noise    jsQR ####+-..........   ZXing ####++..........
  blur         jsQR #####+-.........   ZXing ####+-.-........
  jsqr   pass 47.4% (1061/2240)  misread 0  re-read after first fail 0
  zxing  pass 46.1% (1033/2240)  misread 0  re-read after first fail 8

images decoded: 4480 (= 2 codes x 112 conditions x 20 seeds), x2 decoders
[exit 0 · 48.45 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node bench.mjs torture after/results/torture.json 20 short-H long-H short-L

short-H  (v3, 29x29, 10.4 px/module)   # 20/20  + &gt;=10  - 1-9  . 0
  perspective  jsQR ###########+....   ZXing ###+++#+#+-.....
  crease       jsQR ################   ZXing ################
  scratch      jsQR ##########++--..   ZXing ##########+---..
  mask         jsQR ##########-.....   ZXing ##########-.....
  glare        jsQR ##########++----   ZXing ########+++++---
  dim-noise    jsQR #++++-..........   ZXing #++++--.........
  blur         jsQR #########+......   ZXing ########+--+-...
  jsqr   pass 67.4% (1509/2240)  misread 0  re-read after first fail 18
  zxing  pass 66.2% (1482/2240)  misread 0  re-read after first fail 62

long-H  (v10, 57x57, 5.9 px/module)   # 20/20  + &gt;=10  - 1-9  . 0
  perspective  jsQR #####++--.......   ZXing ++-----.........
  crease       jsQR ################   ZXing ################
  scratch      jsQR ################   ZXing ################
  mask         jsQR ############-...   ZXing ############-...
  glare        jsQR ################   ZXing ################
  dim-noise    jsQR #####+-.........   ZXing #####+--........
  blur         jsQR ####............   ZXing +++++-..........
  jsqr   pass 69.0% (1545/2240)  misread 0  re-read after first fail 2
  zxing  pass 65.2% (1460/2240)  misread 0  re-read after first fail 42

short-L  (v2, 25x25, 11.6 px/module)   # 20/20  + &gt;=10  - 1-9  . 0
  perspective  jsQR #############-..   ZXing ###########-....
  crease       jsQR #######+++++--..   ZXing #######+++++--..
  scratch      jsQR #+-.............   ZXing #--.............
  mask         jsQR ####+-..........   ZXing ####+-..........
  glare        jsQR ########+-......   ZXing ########+.......
  dim-noise    jsQR #----...........   ZXing #+++-...........
  blur         jsQR ##########+#-...   ZXing ###########+++..
  jsqr   pass 48.9% (1096/2240)  misread 0  re-read after first fail 13
  zxing  pass 48.3% (1083/2240)  misread 0  re-read after first fail 11

images decoded: 6720 (= 3 codes x 112 conditions x 20 seeds), x2 decoders
[exit 0 · 75.81 s]</code></pre></div>
<figcaption>112 条件 × 20 シードの読み取り。Before 側は Before と対照、After 側は After と分解の 2 つ。scratch（擦り傷）の行で、Before は段階 2 から欠け始めて段階 5 以降は 1 枚も読めず、After は段階 10 まで # が続く</figcaption>
</figure>

| 傷の種類 | jsQR（Before → After） | ZXing（Before → After） |
|---|---|---|
| 横方向の遠近 | 10 → 13 | 8 → 11 |
| 影のついた折り目 | 15.5 → 17（最後まで読めた） | 16 → 17 |
| 白い斜めの擦り傷 | **3 → 12.5** | **3 → 12** |
| 中央の白い四角 | 7 → 11 | 7 → 11 |
| 反射光 | 11 → 13 | 11 → 13 |
| 暗さ＋ノイズ | **6 → 5** | **7 → 5** |
| ぼかし | 7 → 11 | 7 → 10 |

（初めて読めなくなった段階の、20 シードでの中央値。17 は段階 16 まで一度も失敗しなかったこと。）

- **いちばん差が出たのは白い擦り傷**でした。Before は段階 3（幅が画像の約 2.6%、10 px ほど）で読めなくなり、After は段階 12〜12.5 まで耐えました。擦り傷が消すのは 1 本の帯の中のマスだけなので、誤り訂正で直せる量の差がそのまま出ています。
- **中央の白い四角も 7 → 11**。ロゴを中央に載せるなら、誤り訂正を上げる効果ははっきりあります。
- **暗さ＋ノイズだけは After のほうが早く読めなくなりました**（中央値で 1〜2 段階）。分解の QR を見ると、マスが大きい QR ほどこの傷に弱く、jsQR で読めた割合は 短い URL＋L 15%、短い URL＋H 24%、長い URL＋L 33%、長い URL＋H 37% の順でした。理由はこの実験では調べていません。
- **折り目はこの設定では弱い傷で**、After は最後まで読め、Before も段階 15.5〜16（中央値）で初めて読めなくなりました。

分解の 2 つを傷の種類ごとに見ると、2 つの変更は違う傷に効いていました（jsQR で読めた割合、`after/results/torture.json`）。

| 傷の種類 | Before（長い＋L） | 長い＋H | 短い＋L | After（短い＋H） |
|---|---|---|---|---|
| 白い擦り傷 | 14% | 100% | 10% | 73% |
| 中央の白い四角 | 38% | 77% | 32% | 63% |
| 反射光 | 61% | 100% | 55% | 76% |
| ぼかし | 37% | 25% | 76% | 60% |
| 横方向の遠近 | 57% | 44% | 84% | 75% |

- **誤り訂正 H は「面で消える傷」に効きます**（擦り傷、中央の四角、反射光）。長い URL＋H は擦り傷と反射光で 1 枚も落としませんでした。
- **URL を短くしてマスを大きくすると、「形が崩れる傷」に効きます**（ぼかし、遠近）。逆に長い URL＋H はマスが 5.91 px まで小さくなり、ぼかしと遠近では Before より悪くなりました。
- **After（短い＋H）は両方の中間で、どの傷でも Before を上回るか同じ**でした（暗さ＋ノイズを除く）。全体の割合では長い＋H とほぼ同じでも、苦手な傷が少ないのは After のほうです。

### 一度読めなくなった後、また読めた件数

傷が強くなるほど読めなくなるはずですが、そうならないことがありました。シードごとに最初に失敗した段階より強い段階で、また読めた件数です。

| QR | jsQR | ZXing |
|---|---|---|
| Before: 長い URL＋L | 0 | 20 |
| 対照 | 0 | 8 |
| After: 短い URL＋H | 18 | 62 |
| 長い URL＋H | 2 | 42 |
| 短い URL＋L | 13 | 11 |

ZXing のほうがこの「読めたり読めなかったり」が多く、After で 62 件ありました（2,240 枚のうち）。図のマス目で、薄い色のマスの右に濃いマスが出ているところです。印刷物を確かめるとき、「段階 8 で読めたから段階 7 も読めるはず」とは言えないということです。

### デコード時間

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ node bench.mjs timing before/results/timing.json 30 long-L
decode time per image, median of 30 runs after 5 warm-up runs (ms)
code          image          jsQR    ZXing
long-L        undamaged       3.75     0.58
long-L        blur@8          3.97     0.74
(all 8 images per code are in timing.json)
[exit 0 · 2.37 s]</code></pre></div>
<div class="compare-after"><pre><code>$ node bench.mjs timing after/results/timing.json 30 short-H
decode time per image, median of 30 runs after 5 warm-up runs (ms)
code          image          jsQR    ZXing
short-H       undamaged       2.92     0.58
short-H       blur@8          2.93     0.40
(all 8 images per code are in timing.json)
[exit 0 · 2.28 s]</code></pre></div>
<figcaption>1 枚あたりのデコード時間（ミリ秒）。5 回の空回しの後 30 回の中央値。表示は傷なしと、ぼかし段階 8 の 2 枚。8 枚すべては timing.json にある</figcaption>
</figure>

| | jsQR | ZXing |
|---|---|---|
| Before 傷なし（録画の回 / 1 回目） | 3.75 / 4.11 ms | 0.58 / 0.68 ms |
| After 傷なし（録画の回 / 1 回目） | 2.92 / 3.15 ms | 0.58 / 0.55 ms |
| 暗さ＋ノイズ段階 8（Before / After、録画の回） | 27.14 / 30.35 ms | 0.88 / 1.15 ms |

- どちらの QR でも、1 枚は数ミリ秒以下で読めます。**傷なしの画像では ZXing が jsQR の 5.0〜6.5 倍速い**結果でしたが、ZXing は「もっと頑張って探す」設定（TRY_HARDER）を切っています。
- jsQR は、ノイズの入った画像で 27〜30 ミリ秒と、傷なしの 7〜10 倍かかりました。見つからない目印を探し続けるためと考えられます。
- 時間は実行ごとにずれます。1 回目と録画の回で、傷なしの中央値は 5〜15% 違いました（ZXing の Before が 0.68 → 0.58 ミリ秒など）。Before と After の差（jsQR で約 0.8〜1 ミリ秒）は、2 回とも同じ向きでした。一方、読めたかどうかは乱数のシードで決まるので、22,400 件の合否は実行ごとにすべて同じでした。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:qr-damage-limits-fig-scope-limits.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-scope-limits.svg" alt="言えること・言えないこと"><figcaption>今回の計測で言えることと、試していないこと</figcaption></figure>
<!-- /fig -->

- **方法（読めた割合）**: 5 種類の QR × 7 種類の傷 × 16 段階 × 20 シード = 11,200 枚を作り、それぞれを jsQR と ZXing で読みました。シードは、QR を画素の格子に対して 1 マス未満だけずらす量、傷の位置の小さなぶれ（同じシードなら 16 段階で同じ）、ノイズの乱数を決めます。jsQR は `inversionAttempts: "dontInvert"`（白黒反転を試さない）、ZXing は `QRCodeReader` と `HybridBinarizer` を設定なしで使い、2 つに同じ 8 ビットの明るさの画像を渡しました。
- **方法（時間）**: 傷なしと、7 種類の傷の段階 8（シード 0）の計 8 枚について、デコーダーの呼び出しだけを 30 回測りました（画素の変換は時間の外）。中央値・最小・最大を JSON に残しています。
- **健全性チェック**: 上に書いたとおり、条件の数（112）、傷なしで全部読めること、白紙で読めないこと、別の中身を不一致と判定できること、傷が画素を変えることを、測定の前に確かめています。
- **対照**: 同じ長さの別の URL＋L。Before との差は最大 3 枚（0.1 ポイント）で、URL の中身による揺れはこの程度です。
- **繰り返しの実行**: `digest term` を 3 回まるごと動かしました（2 回目と 3 回目は、録画の文字を読みやすくするための作り直し）。11,200 枚 × 2 デコーダーの合否は 3 回ともすべて一致しました。時間は、ファイルを残している 1 回目と録画の回（3 回目）の両方を載せています。
- **示すこと**: 同じ印刷の大きさなら、短い URL を誤り訂正 H で入れた QR は、長い URL を L で入れた QR より、今回の 7 種類の傷に強い（読めた割合で約 20 ポイント）。その伸びの大部分は誤り訂正の強さから来ていて、URL を短くすることは、ぼかしや遠近に効く。どちらのデコーダーも、傷んだ QR から違う文字列を返すことはなかった。
- **示さないこと**: 実際の紙・インク・カメラ・レンズでの読み取りではありません。完全にまっすぐ描いた画像に計算で傷をつけただけです。傷の強さの値は自分で決めたもので、元のページの「段階 8」と同じではありません。擦り傷は角度を 20 度にしてファインダーパターンを避けています（調整中の試しの実行で、45 度で左上の目印を横切らせると、After も段階 1 から両方のデコーダーで読めなくなり、誤り訂正の比較にならなかったため）。誤り訂正 M と Q、ほかの大きさ、スマホの読み取りアプリ、ZXing の TRY_HARDER は試していません。暗さ＋ノイズで大きいマスほど弱かった理由も調べていません。

## まとめ

<!-- fig:qr-damage-limits-fig-summary.svg -->
<figure class="diagram"><img src="../../media/qr-damage-limits-fig-summary.svg" alt="まとめ"><figcaption>今回の学び。効く傷の違いと、印刷前の確認の注意</figcaption></figure>
<!-- /fig -->

- 同じ 384 px 四方の QR で、短い URL を誤り訂正 H で入れると、長い URL を L で入れたときより、112 通りの傷で約 20 ポイント多く読めました（jsQR 47.2% → 67.4%、ZXing 46.2% → 66.2%）。
- 伸びのほとんどは誤り訂正 H のおかげで、とくに擦り傷（初めて読めなくなる段階が 3 → 12〜12.5）や中央の白い四角（7 → 11）に効きました。
- URL を短くしてマスを大きくすることは、ぼかしと遠近に効きました。誤り訂正だけを上げてマスが小さくなると、この 2 つではかえって弱くなります。2 つを一緒に変えた After が、苦手な傷がいちばん少ない QR でした。
- 暗さ＋ノイズだけは、マスの大きい QR のほうが早く読めなくなりました。
- 22,400 回の読み取りで誤読は 0 回。読めない QR は「読めない」と返り、違う URL に飛ぶことはありませんでした。
- 傷が強くなっても、読めたり読めなかったりが入れ替わることがあります（After の ZXing で 62 件）。印刷前の確認は、1 つの条件で読めたら終わり、ではなく何通りか試すほうが安全です。

## 再現方法

```sh
uv run digest term qr-damage-limits      # npm ci（ネットワークあり）→ 実験（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/qr-damage-limits/before/results/torture.json   # Before と対照の全合否（[傷][段階][シード]）と集計
cat sandbox/out/qr-damage-limits/after/results/torture.json    # After と分解の 2 つ
cat sandbox/out/qr-damage-limits/after/results/timing.json     # デコード時間（30 回の中央値・最小・最大）
```

傷の処理は `experiments/qr-damage-limits/lib/damage.mjs`、QR の定義は `lib/codes.mjs`、手順は `steps.toml` にあります。1 回目の実行の結果は `sandbox/out/qr-damage-limits/run1/` に残しています。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
