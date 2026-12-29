+++
title = "古い絵のひび割れを消す Uncraq を、正解付きの 20 枚で採点した: PSNR 32.09 dB で古典的な穴埋めより 3.44 dB 高いが、太く濃いひびは残った"
date = 2026-12-30
tags = ["machine-learning", "onnx", "image-restoration", "webassembly", "opencv", "benchmark", "hands-on"]
summary = "絵画のひび割れ（クラクリュール）をブラウザで消すモデル Uncraq を、作者のページが配る ONNX の重みのまま、パブリックドメインの名画 5 枚から切り出した 20 枚に合成ひびを入れて採点した。元の絵との近さ（PSNR）の平均は、何もしないと 25.40 dB、ひびを画像処理で見つけて OpenCV の Telea 法で埋めると 28.65 dB、Uncraq は 32.09 dB で、20 枚中 19 枚で Uncraq が上だった。ひびのない所を変えてしまう量は Telea の 2.19 に対し 0.44（0〜255 の差）。ただし太く濃いひびでは、ひびの上に残る誤差が Telea より大きかった（18.84 対 16.50）。512×512 の 1 枚は、ブラウザの WebAssembly で 9.47 秒、onnxruntime の CPU 版 2 スレッドで 2.41 秒。"
video = "uncraq-craquelure-explainer.mp4"
poster = "uncraq-craquelure-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:uncraq-craquelure-fig-premise-crack.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-premise-crack.svg" alt="ひびと穴埋め"><figcaption>ひび・マスク・穴埋めの関係</figcaption></figure>
<!-- /fig -->

<!-- fig:uncraq-craquelure-fig-premise-metrics.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-premise-metrics.svg" alt="正解付きで採点する"><figcaption>合成ひびで正解付きのテスト画像を作り、3つの物差しで測る</figcaption></figure>
<!-- /fig -->

この記事は、画像処理や機械学習を少し聞いたことはあるけれど、自分で画像の復元を試したことはない、という人に向けて書いています。

**クラクリュール（craquelure）。** 古い油絵の表面にできる、細かいひびの網目です。絵の具やニスの層が、年月とともに乾いて縮んだり、キャンバスが伸び縮みしたりして割れます。写真に撮ると、絵の上に黒っぽい（ときに白っぽい）線の網がかぶって見えます。実物を修復するのは専門家の仕事で、やり方によってはひびを悪化させることもあります。画像の上だけで消す「デジタル修復」なら、実物には触れません。

**インペインティング（穴埋め）。** 画像の一部が欠けているとき、その周りの色から欠けた所を推し量って埋める処理です。「どこを埋めるか」を白黒で示した画像を **マスク** と呼びます。今回の比較相手は、画像処理ライブラリ OpenCV に入っている **Telea 法**（2004 年に発表された方法で、穴の縁から内側へ向かって、近い画素の色を少しずつ流し込んでいく）です。速くて手軽ですが、マスクは自分で用意する必要があります。

**ブラックハット変換。** マスクを画像から自動で作るための、古典的な画像処理です。画像を少しだけ「ぼかして暗い細線を消した版」（クロージングという処理）を作り、元の画像との差をとると、周りより暗い細い線だけが浮き出ます。その差がある値（閾値）より大きい所を「ひび」とみなします。暗い筆の跡も一緒に拾ってしまうのが弱点です。

**NAFNet と追加学習。** NAFNet は、写真のノイズやぼけを取るために作られた、比較的小さなニューラルネットワーク（画像を入れると画像を返す、学習で中身の数値を決める計算の網）です。Uncraq の作者は、これを「ひびを消す」用途に **追加学習（ファインチューニング）** しました。追加学習とは、すでに学習済みのモデルを出発点にして、目的に合わせたデータでさらに学習させることです。Uncraq はマスクを受け取りません。絵だけを見て、どこがひびかも自分で判断します。

**ONNX と ONNX Runtime。** ONNX は、学習済みモデルを保存するための共通のファイル形式です。ONNX Runtime は Microsoft が作っている、ONNX のモデルを動かすためのプログラムです。Python から使う CPU 版（`onnxruntime`、中身は C++ で、あらかじめ機械語にコンパイルされている）と、ブラウザの中で動く Web 版（ONNX Runtime Web）があります。Web 版は、計算を **WebAssembly（WASM）**（ブラウザの中で機械語に近い速さで動く命令の形式）か、GPU を使う **WebGPU** で行います。

**PSNR と SSIM。** 直した画像が「本当の元の絵」にどれだけ近いかを測る、画像復元でよく使う 2 つの物差しです。PSNR（dB）は画素ごとの差の大きさから計算し、高いほど近く、差が半分になるとおよそ 6 dB 上がります。SSIM は明るさ・コントラスト・模様の似かたを局所的に比べる指標で、1 が完全一致です。どちらも **正解の画像が手元にある** ときにしか測れません。そこで今回は、ひびのない絵にひびを合成して、正解付きのテスト画像を作りました。

**平均絶対差（0〜255）。** 画素の色は 0〜255 の整数で表されます。2 枚の画像の同じ位置の値の差の絶対値を平均したものです。1 なら、平均して 1 段階ずれている、という意味です。今回は「ひびの上」と「ひびの外」で分けて測りました。ひびの外の差は、筆の跡などの、ひびでない細部をどれだけ壊したかの目安です。

## 何を試したか

<!-- fig:uncraq-craquelure-fig-what-is-uncraq.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-what-is-uncraq.svg" alt="アンクラックとは"><figcaption>アンクラックの成り立ちと、今回の問い</figcaption></figure>
<!-- /fig -->

<!-- fig:uncraq-craquelure-fig-method.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-method.svg" alt="比べた4つのやり方"><figcaption>20枚のテスト画像と、比べた4つのやり方</figcaption></figure>
<!-- /fig -->

2026-12-29 に Hacker News に投稿された [Uncraq: Put Humpty Dumpty back together with AI in your browser](https://omalled.com/projects/apps/uncraq/)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51096951)）は、絵画の画像からクラクリュールを消すモデルを、ブラウザだけで動かせるようにしたページです。ページに書かれている要点は次のとおりです。

- NAFNet を追加学習したモデルで、ひびを消しつつ、刺繍や筆の跡のような細部を残すことを目指している。もとの NAFNet はひびを薄くするだけで、絵全体がぼけた。
- 「古くなる前と後」の同じ絵の写真は存在しないので、古い絵からひびの模様を取り出し、ひびの少ない最近の絵に重ねた合成画像で学習した。ひび模様の種類を増やすことが、いちばん効いた。
- 学習に使っていない 3 枚の絵のうち、2 枚はうまくいき、3 枚目はひびを消しきれなかった。
- ブラウザは 16 ビットの重みをダウンロードし、ONNX Runtime Web で WebGPU か WebAssembly の上で計算する。

ページには見比べる画像はありますが、数字はありません。そこで、**正解が分かっている画像で、Uncraq がどれだけ元に戻せるかを、古典的な方法と同じ物差しで測りました。**

- テスト画像: Wikimedia Commons のパブリックドメインの絵 5 枚（下の「環境」に一覧）。長い辺を 2048 画素に縮め、重ならない 512×512 のマス目に切り、細かい模様が多い 4 マスずつ、計 20 枚。それぞれに、自作のプログラムでひび模様を合成しました。ひびの太さは 3 種類（細い・中くらい・太く濃い）を順番に割り当て、ひびの画素は 1 枚の 8.9〜10.5% です。ひびの位置（正解のマスク）も保存しておきます。
- Before（古典的な方法）: ブラックハット変換でひびを見つけてマスクを作り、OpenCV の Telea 法で埋める。
- After（記事の方法）: 作者のページが配っている Uncraq の ONNX モデルに、ひび入りの画像だけを渡す。ページの `inference.js` と同じ切り分け方（384×384 のタイルに分け、重なりをなめらかにつなぐ）を Python に移して、onnxruntime の CPU 版で動かしました。
- 参考の行: 「何もしない」（ひび入りのまま）と、「Telea＋正解マスク」（ひびの位置を正確に知っている場合。実物の絵では手に入らないので、Telea の上限の目安）。
- 対照: ひびのない 20 枚をそれぞれの方法に通し、どれだけ絵を変えてしまうかを測る。理想は 0 です。
- 実物のひび: フェルメール『真珠の耳飾りの少女』の顔の一部（768×768、原寸）。正解がないので数字は出さず、見た目と「どこを変えたか」の図だけです。
- 速さ: 512×512 の 1 枚（タイル 4 枚）を、onnxruntime の CPU 版（1 スレッドと 2 スレッド）と、ヘッドレスの Chromium の中でページと同じ `inference.js`（WebAssembly、1 スレッド）で、それぞれ空打ち 1 回＋10 回。

## なぜ選んだか

「AI で修復した」という画像は、見た目がきれいでも、元の絵にどれだけ忠実かは分かりません。作者自身も、画像生成モデルはひび以外の筆の跡まで消してしまい「修復というより描き直し」だった、と書いています。忠実さは、正解のある画像を使えば数字で測れます。モデルは 58 MB ほどで、CPU だけで動き、アカウントも GPU も要らないので、サンドボックスの中で全部を再現できました。

指標は、triage が出した案（PSNR、SSIM、1 枚あたりの時間、ひびのない所の変化）をそのまま使い、3 つ足しました。1 つは **ひびの上に残った誤差** で、PSNR が上がった理由が「ひびを消したから」なのか「ほかを壊さなかったから」なのかを分けるためです。2 つ目は **ひびの太さ別** の集計で、作者が「ひどいひびはまだ難しい」と書いている点を確かめるためです。3 つ目は、**ブラウザの出力と Python の出力の画素の照合** です。この記事の画質の数字はすべて Python 版で測っているので、それがページと同じ結果を出していることを確かめておく必要がありました。

## 環境（サンドボックス）

すべて `uv run digest term uncraq-craquelure` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、Playwright 1.58 の公式イメージがもと）の Python 3.12.3。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、**メモリ 2 GB、CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- Python のパッケージ: onnxruntime 1.31.1、opencv-python-headless 5.1.0.95、scikit-image 0.26.0、numpy 2.6.0 と、その依存。すべて PyPI の公式 wheel で、`requirements.txt` に版と sha256 を固定し、`pip install --require-hashes --no-index` で入れています。
- モデル: 作者のページがブラウザに読ませている `model/float.onnx`（155,083 バイト、sha256 `7d3610e0…`）と `model/weights.bin`（58,319,430 バイト、sha256 `45d1944b…`）。ページの `inference.js`（sha256 `bd2937a1…`）も取得し、ブラウザの計測では書き換えずに使いました。
- ONNX Runtime Web: npm の `onnxruntime-web` 1.31.1 の tarball（npm の integrity の sha512 を照合）から、`ort.min.mjs` と WebAssembly の 2 ファイルだけを取り出しました。作者のページの `runtime/` にある同名の 3 ファイルと、バイト単位で同じでした（sha256 一致）。
- 絵の画像: Wikimedia Commons の原寸ファイル 6 枚（下の表）。どれも Commons で「Public domain」と表示されているもので、Commons の sha1 と、こちらで記録した sha256 の両方を照合しています。

| 絵 | 用途 | Commons のページ |
|---|---|---|
| サージェント『カーネーション、リリー、リリー、ローズ』（1885 年ごろ） | 合成ひび 4 枚 | [File:John Singer Sargent - Carnation, Lily, Lily, Rose - Google Art Project.jpg](https://commons.wikimedia.org/wiki/File:John_Singer_Sargent_-_Carnation,_Lily,_Lily,_Rose_-_Google_Art_Project.jpg) |
| モネ『睡蓮』（1906 年） | 合成ひび 4 枚 | [File:Claude Monet - Water Lilies - 1906, Ryerson.jpg](https://commons.wikimedia.org/wiki/File:Claude_Monet_-_Water_Lilies_-_1906,_Ryerson.jpg) |
| ゴッホ『カラスのいる麦畑』（1890 年） | 合成ひび 4 枚 | [File:Vincent van Gogh - Wheatfield with crows - Google Art Project.jpg](https://commons.wikimedia.org/wiki/File:Vincent_van_Gogh_-_Wheatfield_with_crows_-_Google_Art_Project.jpg) |
| カイユボット『パリの通り、雨』（1877 年） | 合成ひび 4 枚 | [File:Gustave Caillebotte - Paris Street; Rainy Day - Google Art Project.jpg](https://commons.wikimedia.org/wiki/File:Gustave_Caillebotte_-_Paris_Street;_Rainy_Day_-_Google_Art_Project.jpg) |
| カサット『湯浴み』（1893 年） | 合成ひび 4 枚 | [File:Mary Cassatt - The Child's Bath - Google Art Project.jpg](https://commons.wikimedia.org/wiki/File:Mary_Cassatt_-_The_Child%27s_Bath_-_Google_Art_Project.jpg) |
| フェルメール『真珠の耳飾りの少女』（1665 年ごろ） | 実物のひび（見た目だけ） | [File:Meisje met de parel.jpg](https://commons.wikimedia.org/wiki/File:Meisje_met_de_parel.jpg) |

- ネットワーク: wheel・モデル・ONNX Runtime Web・絵を取る段階（`[fetch]`）だけ開け、インストール・テスト画像作り・計測・ブラウザはすべて `--network none` で動かしました。ブラウザの計測では、コンテナの中の 127.0.0.1 に小さな HTTP サーバーを立てて、そこからページの部品を読ませています。
- 安全面の確認: 取得の前にページの `main.js` と `inference.js` を読み、画像がワーカー（ブラウザの裏で動く別スレッド）の外へ送られないこと、読み込むのは `./model/weights.bin` だけであることを確かめました。インストール時に何かをダウンロードして実行するスクリプトはなく、アカウントや API キー、GPU も使いません。取得したのは合計 86.5 MB（ほかに wheel が 129 MB）です。
- 重みの扱い: ページの `model/` には NAFNet の MIT ライセンス（と BasicSR の Apache-2.0）の文面が置かれていますが、追加学習した Uncraq の重みそのものの利用条件は書かれていません。はっきりしないので、**重みは手元の計測にだけ使い、リポジトリにもこのサイトにも置いていません。** 載せている画像は、すべてこちらで計算した出力です。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業が動いていることがあり、完全に静かな機械ではありません。

## コードの Before / After

<!-- fig:uncraq-craquelure-fig-before-mask.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-before-mask.svg" alt="推定マスクの弱点"><figcaption>推定マスクはひびの61%しか拾わず、絵の16.3%を覆う</figcaption></figure>
<!-- /fig -->

Before はマスクを作る 2 行と、Telea 法を呼ぶ 1 行だけです（`bench/baseline.py`）。After は、ページの `inference.js` がやっている「タイルに切ってモデルに通し、重なりをなめらかにつなぐ」を、Python に 1 行ずつ移したものです（`bench/common.py`）。モデルに渡すのは、ひび入りの画像だけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">KERNEL = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
THRESH, RADIUS = 45, 3


def estimate_mask(rgb: np.ndarray) -&gt; np.ndarray:
    hat = cv2.morphologyEx(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), cv2.MORPH_BLACKHAT, KERNEL)
    return cv2.dilate((hat &gt; THRESH).astype(np.uint8), np.ones((3, 3), np.uint8))


def telea(rgb: np.ndarray, mask: np.ndarray) -&gt; np.ndarray:
    return cv2.inpaint(rgb, mask.astype(np.uint8), RADIUS, cv2.INPAINT_TELEA)</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def uncraq(sess, rgb: np.ndarray) -&gt; np.ndarray:
    h, w, _ = rgb.shape
    acc = np.zeros((h, w, 3), np.float32)
    wsum = np.zeros((h, w), np.float32)
    for y in range(-64, h - 64, STRIDE):
        rows = reflect(np.arange(y, y + SIZE), h)
        for x in range(-64, w - 64, STRIDE):
            cols = reflect(np.arange(x, x + SIZE), w)
            tile = rgb[rows][:, cols].astype(np.float32) / 255
            out = sess.run(None, {&quot;image&quot;: np.ascontiguousarray(tile.transpose(2, 0, 1)[None])})[0][0]
            if not np.isfinite(out).all():
                raise SystemExit(&quot;FAIL: the model returned a non-finite pixel&quot;)
            i0, i1, j0, j1 = max(0, -y), min(SIZE, h - y), max(0, -x), min(SIZE, w - x)
            wt = WEIGHT[i0:i1, j0:j1]
            acc[y + i0:y + i1, x + j0:x + j1] += out[:, i0:i1, j0:j1].transpose(1, 2, 0) * wt[..., None]
            wsum[y + i0:y + i1, x + j0:x + j1] += wt
    return np.clip(np.rint(255 * acc / wsum[..., None]), 0, 255).astype(np.uint8)</code></pre></div>
<figcaption>左: Before。ブラックハット変換（5×5 の楕円）で周りより 45 段階以上暗い細線を拾い、1 画素広げてマスクにし、Telea 法（半径 3）で埋める。右: After。384×384 のタイルを、-64 画素の位置から 256 画素おきに、はみ出した所は鏡のように折り返して切り出し、0〜1 の RGB でモデルに渡す。戻ってきたタイルは、縁ほど軽くなる重み（sin の 2 乗）を掛けて足し合わせる</figcaption>
</figure>

Before のカーネルの大きさ（5 画素）と閾値（45）は、3 通り×5 通りの 15 の組み合わせを同じ 20 枚で試し、平均の PSNR がいちばん高かったものです。テスト画像そのもので選んでいるので、**Before に有利な設定** です（実物の絵では、こうして選ぶことはできません）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>kernel  閾値  PSNR平均   マスク面積  正解ひびの捕捉率
   5px    18   26.48 dB    40.2 %   0.857
   5px    25   27.66 dB    31.5 %   0.800
   5px    35   28.49 dB    22.7 %   0.714
   5px    45   28.65 dB    16.3 %   0.610
   5px    60   27.94 dB     9.3 %   0.409
   7px    18   24.89 dB    46.4 %   0.893
   7px    25   26.26 dB    37.0 %   0.844
   7px    35   27.51 dB    27.5 %   0.771
   7px    45   28.14 dB    20.4 %   0.686
   7px    60   28.00 dB    12.4 %   0.509
   9px    18   23.36 dB    51.8 %   0.917
   9px    25   24.76 dB    41.7 %   0.872
   9px    35   26.20 dB    31.8 %   0.807
   9px    45   27.11 dB    24.2 %   0.732
   9px    60   27.47 dB    15.3 %   0.579
best: kernel 5 px, threshold 45 (baseline.py uses 5 px, 45)
wrote /work/out/results/before/sweep.json</code></pre></div>
<div class="compare-after"><pre><code>input image [1, 3, 384, 384] tensor(float) / output result [1, 3, 384, 384] tensor(float)
sargent-0: ひびの中の誤差 23.45 → 8.41、ひびのない版を通したときの変化 0.01
sanity OK: cracks shrink, crack-free picture stays</code></pre></div>
<figcaption>左: Before の設定選び。閾値を下げるとひびを多く拾う（捕捉率が上がる）が、筆の跡まで消すので PSNR は下がる。いちばん良い 5 画素・45 でも、正解のひびの 61% しか拾えず、絵の 16.3% をマスクにしている（本当のひびは約 10%）。右: After の点検。モデルの入出力の名前と形がページのものと同じで、1 枚目ではひびの上の誤差が 23.45 から 8.41 に減り、ひびのない版はほぼ動かない（0.01）。どれかが外れれば止まる</figcaption>
</figure>

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/uncraq-craquelure-term-before.mp4" poster="../../media/uncraq-craquelure-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/uncraq-craquelure-term-after.mp4" poster="../../media/uncraq-craquelure-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>左: wheel を入れ、テスト画像 20 枚を作り、マスクの設定を選んで、Telea で埋めて採点する。右: モデルを点検し、同じ 20 枚を Uncraq で直して採点し、CPU 版とブラウザで時間を測ってまとめる（実際の実行を再生したもの）</figcaption>
</figure>

次の動画は、同じ実行を手順ごとに区切り、ずんだもんの声で各行の読みどころ（20 枚のテスト画像、マスクの設定選び、Telea の平均 28.65 dB、モデルの点検、Uncraq の平均 32.09 dB、1 枚 2.41〜9.47 秒、まとめの表）を説明したものです。

<video controls preload="metadata" src="../../media/uncraq-craquelure-demo.mp4" poster="../../media/uncraq-craquelure-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:uncraq-craquelure-fig-psnr-result.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-psnr-result.svg" alt="元の絵への近さ"><figcaption>PSNR平均。アンクラックはテレア＋推定より3.44dB高い</figcaption></figure>
<!-- /fig -->

<!-- fig:uncraq-craquelure-fig-by-style.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-by-style.svg" alt="ひびの太さ別"><figcaption>太く濃いひびだけ、アンクラックがテレアより悪い</figcaption></figure>
<!-- /fig -->

まず、テスト画像です。左が元の絵（正解）、右がひびを合成した入力です。上のタブで、細いひび・太く濃いひび・中くらいのひびの例を切り替えられます。

<figure class="compare" data-variants="細いひび（カサット）,太く濃いひび（モネ）,中くらい（カイユボット）" data-labels="元の絵（正解）,ひびを合成した入力">
  <div class="compare-before" data-variant="細いひび（カサット）"><img src="../../media/uncraq-craquelure-cassatt-2-clean.jpg" alt="カサット『湯浴み』の一部。ひびのない元の絵" width="512" height="512" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="細いひび（カサット）"><img src="../../media/uncraq-craquelure-cassatt-2-cracked.jpg" alt="同じ所に細いひびを合成したもの" width="512" height="512" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="太く濃いひび（モネ）"><img src="../../media/uncraq-craquelure-monet-1-clean.jpg" alt="モネ『睡蓮』の一部。ひびのない元の絵" width="512" height="512" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="太く濃いひび（モネ）"><img src="../../media/uncraq-craquelure-monet-1-cracked.jpg" alt="同じ所に太く濃いひびを合成したもの" width="512" height="512" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="中くらい（カイユボット）"><img src="../../media/uncraq-craquelure-caillebotte-1-clean.jpg" alt="カイユボット『パリの通り、雨』の一部。ひびのない元の絵" width="512" height="512" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="中くらい（カイユボット）"><img src="../../media/uncraq-craquelure-caillebotte-1-cracked.jpg" alt="同じ所に中くらいのひびを合成したもの" width="512" height="512" loading="lazy" decoding="async"></div>
  <figcaption>512×512 のテスト画像の例。ひびはゆがんだ多角形の網目で、ところどころ途切れ、濃さも場所によって変わる。20 枚のうち細い 7 枚・中くらい 7 枚・太く濃い 6 枚</figcaption>
</figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>  fine     7 枚  ひびの画素 9.6-10.3 %
  medium   7 枚  ひびの画素 9.7-10.5 %
  wide     6 枚  ひびの画素 8.9-9.7 %
20 crops of 512x512 from 5 paintings + 1 real-crack crop (Vermeer, 768x768, full resolution)
wrote /work/out/dataset/index.json</code></pre></div>
<div class="compare-after"><pre><code>uncraq PSNR 平均 32.09 dB  SSIM 0.9413  ひびの中の誤差 13.04  ひびの外の誤差 0.44
対照: ひびのない絵に Uncraq → 変化 0.10（0 が理想）、PSNR 54.55 dB
wrote /work/out/results/after/metrics.json</code></pre></div>
<figcaption>左: テスト画像作り。20 枚、ひびの画素はどの種類も 9〜10% 前後。右: Uncraq で直した 20 枚の最後の 1 枚と平均。ひびのない 20 枚を通したときの変化は平均 0.10</figcaption>
</figure>

次に、同じ所を拡大して Before と After を比べます（192×192 画素を 3 倍に拡大）。

<figure class="compare" data-variants="細いひび（カサット）,太く濃いひび（モネ）,中くらい（カイユボット）" data-labels="Before: Telea＋推定マスク,After: Uncraq">
  <div class="compare-before" data-variant="細いひび（カサット）"><img src="../../media/uncraq-craquelure-cassatt-2-telea-zoom.jpg" alt="Telea で埋めた結果の拡大。ひびは消えたが肌の筆の跡も平らになった" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="細いひび（カサット）"><img src="../../media/uncraq-craquelure-cassatt-2-uncraq-zoom.jpg" alt="Uncraq の結果の拡大。ひびがほぼ消え、筆の跡が残っている" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="太く濃いひび（モネ）"><img src="../../media/uncraq-craquelure-monet-1-telea-zoom.jpg" alt="Telea で埋めた結果の拡大。ひびは点々と残り、周りの絵の具の凹凸がぼやけた" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="太く濃いひび（モネ）"><img src="../../media/uncraq-craquelure-monet-1-uncraq-zoom.jpg" alt="Uncraq の結果の拡大。太く濃いひびがほとんどそのまま残っている" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="中くらい（カイユボット）"><img src="../../media/uncraq-craquelure-caillebotte-1-telea-zoom.jpg" alt="Telea で埋めた結果の拡大" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="中くらい（カイユボット）"><img src="../../media/uncraq-craquelure-caillebotte-1-uncraq-zoom.jpg" alt="Uncraq の結果の拡大" width="576" height="576" loading="lazy" decoding="async"></div>
  <figcaption>細いひびでは、Uncraq はひびを消しつつ絵の具の凹凸を残し、Telea は凹凸ごと平らにする。太く濃いひびでは、Uncraq はひびをほとんど消せず、Telea は消すが周りをぼかす</figcaption>
</figure>

20 枚の平均です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>  cassatt-3      medium PSNR 入力 24.75 → Telea(推定マスク) 32.18 / Telea(正解マスク) 40.15 dB
input         PSNR 平均 25.40 dB  SSIM 0.8390  ひびの中の誤差 35.07  ひびの外の誤差 0.00
telea_est     PSNR 平均 28.65 dB  SSIM 0.8646  ひびの中の誤差 14.44  ひびの外の誤差 2.19
telea_oracle  PSNR 平均 36.76 dB  SSIM 0.9677  ひびの中の誤差 8.56  ひびの外の誤差 0.00
対照: ひびのない絵に Telea(推定マスク) → ひびの外の誤差 2.19（0 が理想）
Telea(推定マスク) 1 枚 16.7 ms（中央値、10 回、1 スレッド）
wrote /work/out/results/before/metrics.json</code></pre></div>
<div class="compare-after"><pre><code>                           PSNR(dB) 平均[最小-最大]     SSIM    ひびの中  ひびの外
そのまま（ひび入り）              25.40 [22.53-28.15]  0.8390   35.07    0.00
Telea＋推定マスク             28.65 [20.67-34.18]  0.8646   14.44    2.19
Uncraq（マスクなし）           32.09 [25.88-37.64]  0.9413   13.04    0.44
Telea＋正解マスク（参考）         36.76 [31.05-41.67]  0.9677    8.56    0.00
Uncraq が Telea＋推定マスクより PSNR が高かった画像: 19 / 20
ひびの種類ごと（そのまま / Telea＋推定マスク / Uncraq / Telea＋正解マスク）
  fine   7 枚  PSNR 25.84 / 29.78 / 34.76 / 37.51   ひびの中 33.57 / 12.63 /  8.53 /  7.77
  medium 7 枚  PSNR 25.04 / 28.11 / 31.64 / 36.20   ひびの中 35.57 / 14.47 / 12.58 /  9.05
  wide   6 枚  PSNR 25.29 / 27.95 / 29.51 / 36.54   ひびの中 36.23 / 16.50 / 18.84 /  8.91
対照（ひびのない絵を通したときの変化）: Telea＋推定マスク 2.19、Uncraq 0.10（0〜255 の平均絶対差）
1 枚（512×512）の時間 中央値: Telea 16.7 ms / onnxruntime 1 スレッド 4.54 秒 / 2 スレッド 2.41 秒 / ブラウザ WASM 9.47 秒
実物のひび（Vermeer）: 元の絵からの平均変化 Uncraq 4.33、Telea 4.48
wrote /work/out/results/after/compare.json</code></pre></div>
<figcaption>左: Before の 20 枚の最後の 4 枚と平均、ひびのない絵での対照、時間。右: まとめ。PSNR・SSIM・ひびの中と外の誤差、ひびの種類別、対照、1 枚あたりの時間</figcaption>
</figure>

<figure class="diagram"><img src="../../media/uncraq-craquelure-chart-psnr.svg" alt="20 枚の PSNR。何もしない 25.40 dB、Telea＋推定マスク 28.65 dB、Uncraq 32.09 dB、Telea＋正解マスク 36.76 dB"><figcaption>PSNR（点が 1 枚ずつ、縦線が平均）。Telea＋推定マスクは、モネの 4 枚で何もしないより下がった（筆の跡までひびとみなして埋めたため）</figcaption></figure>

| | PSNR（dB）平均［最小〜最大］ | SSIM 平均 | ひびの上の誤差 | ひびの外の誤差 |
|---|---|---|---|---|
| 何もしない（ひび入りのまま） | 25.40［22.53〜28.15］ | 0.8390 | 35.07 | 0.00 |
| Before: Telea＋推定マスク | 28.65［20.67〜34.18］ | 0.8646 | 14.44 | 2.19 |
| **After: Uncraq（マスクなし）** | **32.09［25.88〜37.64］** | **0.9413** | **13.04** | **0.44** |
| 参考: Telea＋正解マスク | 36.76［31.05〜41.67］ | 0.9677 | 8.56 | 0.00 |

（20 枚の平均。誤差は 0〜255 の平均絶対差。「ひびの外」は正解のマスクを 2 画素広げた外側）

- **元の絵への近さ**: Uncraq は平均 32.09 dB で、Before の 28.65 dB より 3.44 dB 高く、20 枚中 19 枚で上でした。負けた 1 枚はカイユボットの太く濃いひびの 1 枚（Telea 31.09 dB、Uncraq 30.17 dB）です。SSIM も 0.8646 に対して 0.9413 でした。ただし、ひびの位置を正確に知っている Telea（36.76 dB）には届きません。
- **ひびの外を壊さないこと**: ひびの外の誤差は、Telea＋推定マスクが 2.19、Uncraq が 0.44 でした。Telea の推定マスクは絵の 16.3% を「ひび」とみなしていて（本当のひびは約 10%）、その分の筆の跡を埋めてしまいます。

<figure class="diagram"><img src="../../media/uncraq-craquelure-chart-clean.svg" alt="ひびでない所の変化。ひび入り 20 枚のひびの外で Telea 2.19、Uncraq 0.44。ひびのない 20 枚で Telea 2.19、Uncraq 0.10"><figcaption>ひびでない所をどれだけ変えたか。対照（ひびのない 20 枚）でも、Telea は平均 2.19（最大 10.55）、Uncraq は 0.10（最大 0.47）</figcaption></figure>

- **対照**: ひびのない 20 枚を通すと、Uncraq の変化は平均 0.10（最大 0.47）、元の絵との PSNR は平均 54.55 dB で、ほとんど何もしませんでした。Telea＋推定マスクは平均 2.19（最大 10.55）変えました。ひびがなくても、暗い筆の跡を拾って埋めてしまうからです。
- **ひびの太さ別**: 細いひびでは、ひびの上の誤差が Uncraq 8.53 で、正解マスクの Telea（7.77）に近づきました。ところが太く濃いひびでは、Uncraq は 18.84 で、Telea＋推定マスクの 16.50 より悪く、何もしない場合（36.23）の半分ほどしか消せていません。拡大図のモネのように、太く濃いひびはほとんどそのまま残りました。PSNR では、太く濃いひびでも Uncraq（29.51 dB）が Telea（27.95 dB）を上回っていますが、それはひびを消したからではなく、ひびの外を壊さなかったからです。

<figure class="diagram"><img src="../../media/uncraq-craquelure-chart-styles.svg" alt="ひびの上に残った誤差。細いひび: Telea 12.63、Uncraq 8.53。中くらい: 14.47、12.58。太く濃いひび: 16.50、18.84"><figcaption>ひびの上に残った誤差を、ひびの太さ別に。太く濃いひびだけ、Uncraq が Telea＋推定マスクより悪い</figcaption></figure>

最後に、合成ではない本物のひびです。フェルメールの原寸の一部で、正解はないので見た目だけを比べます。

<figure class="compare" data-variants="拡大,全体" data-labels="元の絵（本物のひび）,Uncraq">
  <div class="compare-before" data-variant="拡大"><img src="../../media/uncraq-craquelure-vermeer-original-zoom.jpg" alt="真珠の耳飾りの少女の額の一部。細かいひびの網目が見える" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="拡大"><img src="../../media/uncraq-craquelure-vermeer-uncraq-zoom.jpg" alt="Uncraq を通したもの。ひびの網目がほぼ消えている" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="全体"><img src="../../media/uncraq-craquelure-vermeer-original.jpg" alt="真珠の耳飾りの少女のターバンと額と目の一部（768×768）" width="768" height="768" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="全体"><img src="../../media/uncraq-craquelure-vermeer-uncraq.jpg" alt="Uncraq を通したもの" width="768" height="768" loading="lazy" decoding="async"></div>
  <figcaption>本物のひびは細く、Uncraq はよく消している。合成の細いひびでの結果と合う</figcaption>
</figure>

<figure class="compare" data-variants="変えた所,拡大" data-labels="Before: Telea＋推定マスク,After: Uncraq">
  <div class="compare-before" data-variant="変えた所"><img src="../../media/uncraq-craquelure-vermeer-telea-change.jpg" alt="Telea が変えた所の図。ひびは途切れ途切れで、ターバンの縁にも点々と濃い所がある" width="768" height="768" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="変えた所"><img src="../../media/uncraq-craquelure-vermeer-uncraq-change.jpg" alt="Uncraq が変えた所の図。細いひびまで網目の形がつながって浮かぶ" width="768" height="768" loading="lazy" decoding="async"></div>
  <div class="compare-before" data-variant="拡大"><img src="../../media/uncraq-craquelure-vermeer-telea-zoom.jpg" alt="Telea で埋めたものの拡大" width="576" height="576" loading="lazy" decoding="async"></div>
  <div class="compare-after" data-variant="拡大"><img src="../../media/uncraq-craquelure-vermeer-uncraq-zoom.jpg" alt="Uncraq の拡大" width="576" height="576" loading="lazy" decoding="async"></div>
  <figcaption>「変えた所」は、元の絵との差を 4 倍に強めて黒で表したもの（白 = 変えていない）。元の絵からの平均の変化は Telea 4.48、Uncraq 4.33 とほぼ同じだが、中身が違う。Uncraq はひびの網目を、細いものまでつながった線として変えている。Telea はひびを途切れ途切れにしか拾わず、ターバンの縁のような暗い絵の具の境目にも点々と手を入れている。右の暗い青の部分は、どちらもあまり変えていない</figcaption>
</figure>

### 速さ

<figure class="compare" data-labels="CPU 版（onnxruntime）,ブラウザ（WebAssembly）">
<div class="compare-before"><pre><code>onnxruntime CPU 1 スレッド: 1 枚 4.54 秒（中央値、4.33-5.57、10 回）
onnxruntime CPU 2 スレッド: 1 枚 2.41 秒（中央値、2.36-2.49、10 回）
wrote /work/out/results/after/timing.json</code></pre></div>
<div class="compare-after"><pre><code>browser vs Python port, same crop: max 1 levels, mean 0.0000, 0.000 % of values differ by more than 1
Chromium 145.0.7632.0 WebAssembly 1 スレッド: 1 枚 9.47 秒（中央値、9.15-10.63、10 回）、モデル読み込み込み 10.63 秒
wrote /work/out/results/after/browser.json</code></pre></div>
<figcaption>左: onnxruntime の CPU 版。512×512 の 1 枚（タイル 4 枚）に 1 スレッドで 4.54 秒、2 スレッドで 2.41 秒。右: ヘッドレス Chromium でページと同じ inference.js を動かした時間。9.47 秒。出力の画素は Python 版と最大 1 段階しか違わない</figcaption>
</figure>

<figure class="diagram"><img src="../../media/uncraq-craquelure-chart-speed.svg" alt="512×512 の 1 枚の時間。Telea 16.7 ミリ秒、onnxruntime 2 スレッド 2.41 秒、1 スレッド 4.54 秒、ブラウザ WASM 9.47 秒"><figcaption>1 枚にかかる時間（10 回の中央値）。Uncraq は Telea の数百倍遅いが、1 枚数秒〜10 秒で、手元で試すには十分</figcaption></figure>

- **ブラウザ（ページと同じ経路）**: 1 枚 9.47 秒（10 回の 9.15〜10.63 秒）。モデルの読み込み（127.0.0.1 から 58 MB）を含めると 10.63 秒です。ページは毎回新しいワーカーを作るので、この読み込みは「ひびを消す」ボタンを押すたびにかかります（実際のサイトでは、2 回目以降はブラウザのキャッシュから読むはずです）。
- **CPU 版**: 同じ 1 スレッドで 4.54 秒（4.33〜5.57）、ブラウザの約 2 分の 1 です。2 スレッドでは 2.41 秒（2.36〜2.49）。
- **Telea**: 16.7 ミリ秒（16.2〜17.3）。マスク作りを含めても、Uncraq の数百分の 1 です。
- **ブラウザと Python 版の出力**: 同じ画像で、最大 1 段階（0〜255 の）しか違いませんでした。1 段階を超えて違う値は 0% です。画質の数字を Python 版で測ったことは、ページの結果を測ったのと同じとみなせます。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:uncraq-craquelure-fig-limits.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-limits.svg" alt="示すこと・示さないこと"><figcaption>今回の数字で言えることと、言えないこと</figcaption></figure>
<!-- /fig -->

**示すこと。** 同じ 20 枚、同じ物差し、同じコンテナ（CPU 2 個・メモリ 2 GB）で、ひびの位置を教えずに直させると、Uncraq は、画像処理でひびを見つけて Telea で埋めるやり方より元の絵に近く（PSNR で平均 3.44 dB、20 枚中 19 枚）、ひびでない所をほとんど変えませんでした（ひびのない絵での変化 0.10）。作者の「細部を残しながらひびを減らす」という説明は、細いひびと中くらいのひびについては数字でも裏付けられました。

**ばらつき。** 画質の数字は、同じ入力・同じモデルなら毎回同じ値になります（本番の前に一度全体を流した試しの実行でも、PSNR・SSIM・誤差はすべて小数点以下まで同じでした）。時間は揺れます。試しの実行（排他ロックなし、ブラウザは 2 回だけ）では、CPU 版 1 スレッドが 4.86 秒、2 スレッドが 2.92 秒、ブラウザが 10.48 秒で、本番より 1〜2 割遅く出ました。本番のブラウザの 10 回も、9.15 秒から 10.63 秒へだんだん遅くなっています。時間は「数秒〜10 秒」の桁として読んでください。

**示さないこと。**
- **ひびは自作の合成で、作者の合成とは違う。** Uncraq は「本物の絵から取り出したひび模様」を重ねたデータで学習しています。今回のひびは、こちらが多角形の網目から作ったもので、色はほぼ黒に近い茶色です。太く濃いひびが残ったのは、こうした濃さ・太さのひびを学習で見ていないからかもしれません。本物のひびで同じことが起きるかは、正解がないので測れていません（フェルメールの細いひびはよく消えました）。
- **Before は「考えうる最良」ではない。** Telea 法とブラックハット変換は、手軽な古典的な方法の 1 つです。設定はテスト画像で選んだので Before に有利ですが、もっと賢いマスク作りや、別の穴埋め（OpenCV の Navier–Stokes 法、パッチを貼り合わせる方法など）は試していません。
- **ほかの AI とは比べていない。** 作者が比べている画像生成モデルや、追加学習する前の NAFNet は、重みが手元にないか、API キーが要るので外しました。
- **PSNR と SSIM は見た目の良さそのものではない。** どちらも「正解との画素の近さ」で、ひびの跡がうっすら残るのと、周りがわずかにぼけるのとで、どちらが目立つかまでは表しません。拡大図と合わせて読んでください。
- **解像度は 1 つだけ。** 絵を長い辺 2048 画素に縮めてから切り出しています。同じひびでも、画像を大きく撮ればひびは太く写り、小さく撮れば細く写ります。どの解像度で通すかで結果は変わるはずですが、試していません。
- **WebGPU は測っていない。** サンドボックスに GPU はないので、ブラウザは WebAssembly の 1 スレッドだけです。GPU のあるパソコンでは、ページはまず WebGPU を使います。
- **ホストは完全に静かではない。** 他の計測とは排他ロックで重ならないようにしていますが、Mac ではほかの作業が動いていることがあります。

## まとめ

<!-- fig:uncraq-craquelure-fig-summary.svg -->
<figure class="diagram"><img src="../../media/uncraq-craquelure-fig-summary.svg" alt="まとめ"><figcaption>アンクラックの強み・弱み・速さ</figcaption></figure>
<!-- /fig -->

- パブリックドメインの名画 5 枚から切り出した 20 枚に合成ひびを入れて採点すると、Uncraq は元の絵との近さ（PSNR）が平均 32.09 dB で、ひびを画像処理で見つけて OpenCV の Telea 法で埋める方法（28.65 dB）より 3.44 dB 高く、20 枚中 19 枚で上でした。SSIM は 0.9413 対 0.8646 です。
- 強みは、ひびでない所をほとんど変えないことです。ひびのない絵を通したときの変化は 0.10 で、Telea＋推定マスクの 2.19 の約 20 分の 1 でした。
- 弱みは、太く濃いひびです。ひびの上に残る誤差は 18.84 で、Telea（16.50）より大きく、見た目にもほとんど消えませんでした。作者が「ひどいひびはまだ難しい」と書いていることと合います。
- 512×512 の 1 枚は、ページと同じブラウザの WebAssembly で 9.47 秒、onnxruntime の CPU 版で 4.54 秒（1 スレッド）・2.41 秒（2 スレッド）。ブラウザの出力は Python 版と最大 1 段階しか違いませんでした。

## 再現方法

```sh
uv run digest term uncraq-craquelure   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/uncraq-craquelure/run.json                         # 手順ごとの出力・終了コード・時間
cat sandbox/out/uncraq-craquelure/results/after/compare.json       # 表・ひびの種類別・対照・時間
ls sandbox/out/uncraq-craquelure/results/after/fig/                # 記事の画像（出力そのもの）
```

計測のコードは `experiments/uncraq-craquelure/bench/`、取得するファイルと sha256 は `sources.json`、Python の版とハッシュは `requirements.txt` にあります。ひびの合成は `bench/prepare.py` で、乱数の種を固定しているので、毎回同じ 20 枚ができます（できた画像の sha256 は `dataset/index.json` に記録し、採点の前に照合します）。Uncraq の重みは作者のページから取得するもので、このリポジトリには入っていません。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
