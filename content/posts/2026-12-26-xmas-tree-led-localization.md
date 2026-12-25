+++
title = "クリスマスツリーの LED 1000 個はどこにあるのか: 8 方向の写真から 3D 位置を割り出す計算を、合成データで検算した"
date = 2026-12-26
tags = ["python", "computer-vision", "3d", "numpy", "led", "hands-on"]
summary = "リュブリャナ大学のプログラミングクラブが、1000 個の LED に自分の ID を 2 進数で点滅させ、8 方向から撮って 3D 位置を割り出したツリーを紹介している。クラブが公開している計算（Jelkulator）をそのまま、木も写真も合成した手元のデータに当てて、真の位置との誤差を測った。8 方向・ノイズ中では、クラブの計算の誤差は中央値でツリーの高さの 0.81%（約 1.6 cm）、95 パーセンタイルで 3.13%。カメラをピンホールとして扱い、画素を通る光線の交点を求めるように変えると 0.08% と 0.17% になった。差はほぼすべてこの 1 か所から来ていて、10 倍遠くから望遠で撮った対照ではクラブの計算も 0.14% まで縮む。視点が 2 方向だと葉に隠れて半分の LED が 1 方向からしか見えず、どちらの方法でも 7〜9% の誤差が残った。"
video = "xmas-tree-led-localization-explainer.mp4"
poster = "xmas-tree-led-localization-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:xmas-tree-led-localization-fig-premise-binary.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-premise-binary.svg" alt="2進数で番号を名乗る"><figcaption>全LEDが番号を2進数で同時に点滅し、20枚で読む</figcaption></figure>
<!-- /fig -->

<!-- fig:xmas-tree-led-localization-fig-premise-triangulation.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-premise-triangulation.svg" alt="2方向で奥行きが決まる"><figcaption>1方向では奥行きが決まらず、2方向の線の交点で決まる</figcaption></figure>
<!-- /fig -->

この記事は、プログラミングはするけれど、カメラの写真から物の 3D 位置を求める計算（コンピュータービジョンの一分野）には触れたことがない、という人に向けて書いています。

**アドレス指定できる LED（WS2811）。** 1 本の電線に LED が数珠つなぎになっていて、「何番目の LED を何色に」と 1 個ずつ指定できる部品です。番号（ID）は電線上の順番で決まります。ツリーに巻き付けると、どの番号がツリーのどこにあるかは誰にも分かりません。

**2 進数で点滅させて ID を読む。** 1000 個を 1 個ずつ光らせて撮れば位置は分かりますが、1000 枚の写真が要ります。そこで、全部の LED に自分の ID を 2 進数で同時に点滅させます。1000 は 10 ビット（2 の 10 乗 = 1024）で書けるので、10 枚の写真で全員の ID が読めます。今回は、クラブの 2024 年版の計算と同じく、各ビットの反転（1 と 0 を入れ替えたもの）も撮って 20 枚にしました。「点いている」と「消えている」をそれぞれ確かめられるので、読み違いが減ります。

**しきい値とブロブ。** 写真の明るさ（0〜255）があるしきい値（クラブは 230）以上の画素を「点いている」とみなします。点いている画素がひとかたまりになった部分をブロブと呼び、その重心を LED の画面上の位置とします。

**視点（ビュー）。** 同じツリーを違う向きから撮った写真の組です。ツリーを 45° ずつ回して 8 回撮れば 8 視点です。1 枚の写真では、LED が画面のどこにあるかは分かっても、奥行きは分かりません。2 方向以上から見えれば、奥行きが決まります（三角測量）。

**正射影とピンホールカメラ。** 写真の写り方の 2 つの近似です。正射影は、物が画面に垂直にまっすぐ写ると考えます。遠くても近くても同じ大きさに写ります。ピンホールカメラは、実際のカメラのように、すべての光がレンズの中心という 1 点を通ると考えます。近い物は大きく、遠い物は小さく、画面の中心から離れた方向へずれて写ります。カメラがツリーから十分遠ければ 2 つはほぼ同じですが、部屋の中で 3 m ほど離れて撮ると差が出ます。

**最小二乗法。** 何本かの直線のどれにも、なるべく近い 1 点を探す方法です。各直線までの距離の 2 乗の合計がいちばん小さくなる点を選びます。直線が 3 本以上あると全部はぴったり交わらないので、この「いちばんましな点」を答えにします。

**Python と numpy・scipy。** Python はインタプリタ言語なので、コンパイルせずにソースのまま実行できます。numpy は配列の計算を速くするライブラリ、scipy はその上で最適化や画像処理の関数を提供するライブラリです。クラブの計算はこの 2 つで書かれています。

**中央値と 95 パーセンタイル（p95）。** 1000 個の誤差を小さい順に並べたとき、真ん中が中央値、下から 95% の位置が p95 です。中央値は「ふつうの LED」、p95 は「悪いほうの 5%」の目安です。この記事の誤差は、どちらもツリーの高さ 200 cm に対する % で書きます。1% は 2 cm です。

## 何を試したか

<!-- fig:xmas-tree-led-localization-fig-setup.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-setup.svg" alt="合成した木で検算"><figcaption>高さ200cmの円錐にLED千個を巻き、8方向から撮る想定</figcaption></figure>
<!-- /fig -->

<!-- fig:xmas-tree-led-localization-fig-method.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-method.svg" alt="計算だけを入れ替える"><figcaption>BeforeとAfterは同じ検出結果を受け取り、3D計算だけが違う</figcaption></figure>
<!-- /fig -->

2026-12-25 に Hacker News に投稿された [A programmable 3D Christmas tree with 1000 lights inspired by Matt Parker](https://progklub.si/news/programmable-christmas-tree/)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51049564)、取得時点で 22 ポイント・コメント 2 件）は、スロベニアのリュブリャナ大学数学物理学部のプログラミングクラブが 4 年続けている、プログラムで光り方を変えられるツリーの紹介です。記事によると、

- ツリーには 1000 個の RGB LED（WS2811）が付いている。
- 各 LED に ID を 2 進数で点滅させ、8 方向から撮影して、「全部の LED の正確な 3D 位置を計算した」。
- 光り方（パターン）は LED の座標の CSV を読み、各 LED の色を標準出力に書くプログラムで、どの言語でも書ける。

記事には精度の数字がありません。そこで、位置を割り出す計算そのものを手元で動かし、誤差を測りました。ツリーも写真も持っていないので、**真の位置が分かっている木を合成し、そこから写真を描いて、クラブの計算に通しました**。

- 計算の出どころ: クラブの GitHub（[github.com/Jelka-FMF](https://github.com/Jelka-FMF)）にある座標計算のリポジトリ Jelkulator。Jupyter ノートブック（ブロブの検出と ID の読み取り）と、3D 位置を解く `position_calculator.py` からなります。最後のコミットは 2024-12-17 で、500 個だった年の計算です。2026 年の記事が述べる方法（2 進数の点滅、8 方向）と同じなので、これを「クラブの計算」として使い、LED の数とビット数だけ 1000 個・10 ビットに合わせました。
- 合成した木: 高さ 200 cm、底の半径 70 cm の円錐に、1 本の電線を下から 14 周巻いた形。LED は枝の内側にもあるとして、半径の 55〜100% に置きました。裏側の LED は葉に隠れて写りません（ただし 10% は隙間から見え、3% はどの向きでも隠れる）。
- 撮影: ツリーを 45° ずつ回し、幹から 300 cm、高さ 100 cm に置いたスマートフォンで撮る想定です。画面は縦長 540×960 画素で、焦点距離は 1000 画素（クラブのノートブックにあるカメラ校正の値 約 1975 画素を、半分の解像度に合わせたもの）。各視点で 20 枚の点滅フレームを描き、画素ノイズと、LED の明るさのフレームごとのゆらぎを 3 段階で加えました。
- 比べ方: Before と After は**同じ検出結果**（各写真から読んだ「ID と画面上の位置」）を受け取り、3D 位置の計算だけが違います。
  - Before: クラブの計算そのまま。各画素を「視線方向に平行な直線」（正射影）にして、`position_calculator.Smreka` で最小二乗の点を求めます。1 回も読めなかった LED は、ノートブックのとおり番号の前後の LED から埋めます。
  - After: カメラをピンホールとして扱い、カメラの中心から画素を通る光線を引いて、その交点を最小二乗で求めます。あわせて、1 方向からしか見えない LED は補間に回す、3 cm 以上外れた光線を捨てる、補間の重みを直す、の 3 つを 1 つずつ足して効き目を分けました。
- 指標: (1) 真の位置との誤差の中央値と p95（視点 2・4・8、ノイズ 3 段階、木 10 本ずつ）、(2) 画面に写っているのに ID を読めなかった割合、(3) 1000 個を解く時間。

<figure class="diagram"><img src="../../media/xmas-tree-led-localization-frames.png" alt="合成した点滅フレーム 4 枚。左から ID の最上位ビット、2 番目のビット、最上位ビットの反転、2 番目のビットの反転。点いている LED の集まりがフレームごとに入れ替わる"><figcaption>合成した写真（木 1 本、0° の視点、ノイズ中）。左から ID の 1 ビット目、2 ビット目、1 ビット目の反転、2 ビット目の反転。電線を下から巻いているので、番号の大きい上のほうの LED と小さい下のほうの LED が、ビットごとに入れ替わって光る</figcaption></figure>

## なぜ選んだか

「写真から LED の 3D 位置を割り出す」は、ツリーだけでなく、プロジェクションマッピングや、スマートフォンのアプリで位置を取る市販のイルミネーション（スレッドのコメントでも紹介されていました）にも出てくる計算です。記事は「正確な位置」としか書いていませんが、クラブは計算のコードを公開しているので、同じコードを合成データに当てれば、どれくらい正確かを数字で確かめられます。アカウントも GPU も要りません。

triage の案は「視点の数ごとの誤差」「ID を読めなかった割合」「パターンの fps」でした。前の 2 つはそのまま使い、fps はやめました。代わりに、クラブの計算の中で誤差がどこから来るかを分ける比較（正射影かピンホールか、ほかの 3 つの変更）と、2 つの対照を足しました。記事の主張は位置の正確さで、パターンの速さではないからです。

## 環境（サンドボックス）

すべて `uv run digest term xmas-tree-led-localization` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）の Python 3.12.3。numpy 2.2.6、scipy 1.15.3。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 取得の段階（`[fetch]`）だけ開けました。取ったのは、numpy と scipy の wheel（PyPI が公開している SHA-256 を `--require-hashes` で照合、ソースからのビルドやインストールスクリプトはなし）と、クラブの Jelkulator のソース（コミット `06752d281cac` を `git fetch --depth 1`、`position_calculator.py` の SHA-256 も照合）だけです。クラブのパターン用 Docker イメージは使っていません。合成・計算・計測はすべて `--network none` です。
- 安全の確認: 取得の前に、記事、クラブのリポジトリ一覧、Jelkulator のノートブックと `position_calculator.py` をテキストとして読みました。numpy と scipy の計算だけで、通信、外部コマンド、ダウンロードはありません。ノートブックが使う OpenCV と scikit-image は入れず、同じ処理（2 回の膨張、連結成分のラベル付け）を scipy で書きました。
- 健全性チェック: 最初の手順で、(1) 正しい画素から光線を引けば位置がぴったり戻る（誤差 4.97e-14 cm）、(2) クラブの `Smreka` に正射影の正しい直線を渡せば位置が戻る（6.39e-04 cm）、つまり座標の向きの取り決めを合わせて渡せている、(3) ノイズの小さい写真で 612 個中 589 個を読み、位置違いが 0 個、(4) 真っ暗な写真からは何も読まない、を確かめ、外れたら止まるようにしました。

## コードの Before / After

<!-- fig:xmas-tree-led-localization-fig-premise-ortho-pinhole.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-premise-ortho-pinhole.svg" alt="写り方の2つの近似"><figcaption>正射影は平行に写し、ピンホールは中心1点を通して写す</figcaption></figure>
<!-- /fig -->

左はクラブの `position_calculator.py` の一部です（取得したファイルそのまま。コメントはスロベニア語）。`add_line` は、画面上の位置 `(x, z)` を通り、奥行き方向（y 軸）にまっすぐ伸びる直線を作ります。これが正射影です。それをツリーの回転角だけ戻して溜め、`least_squares` で全部の直線に近い点を探します。右は After の光線です。画素の位置を焦点距離で割ってカメラから見た方向にし、回転を戻して、カメラの中心から伸びる光線にします。交点は 3×3 の連立方程式 1 回で求まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">    def add_line(self, x: float, z: float, lucka=0):
        # pravokotno na ravnino kamere (y = y_camera)
        point1 = np.array([[x], [-self.camera[1, 0]], [z]]) + self.camera
        point2 = point1 + np.array([[0], [self.height], [0]])
        point1 = self.inverse_rotation @ point1
        point2 = self.inverse_rotation @ point2

        if lucka not in self.lines:
            self.lines[lucka] = []
        self.lines[lucka].append((point1, point2))

    def calculate(self):
        # Sanja se mi ne zakaj, ampak če uporabljam bounds gre vse v (0, 0, 0)
        # bounds = ((-self.width, -self.width, 0), (self.width, self.width, self.height))
        for lucka in self.lines:
            lines = [(line[0].flatten(), line[1].flatten()) for line in self.lines[lucka]]
            # print(lucka, lines)
            yield lucka, scipy.optimize.least_squares(
                distance,
                np.array([0, 0, 0]),
                args=(lines,),
            )
</code></pre></div>
<div class="compare-after"><pre><code class="language-python">    def ray(self, uv: np.ndarray, angle_deg: float) -&gt; np.ndarray:
        &quot;&quot;&quot;Unit ray directions in the tree frame through pixels uv.&quot;&quot;&quot;
        d = np.stack([(uv[:, 0] - W / 2) / self.f, np.ones(len(uv)), -(uv[:, 1] - H / 2) / self.f], 1)
        a = np.radians(angle_deg)
        rz_inv = np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
        d = d @ rz_inv.T
        return d / np.linalg.norm(d, axis=1, keepdims=True)

def intersect(c: np.ndarray, d: np.ndarray) -&gt; np.ndarray:
    &quot;&quot;&quot;Point minimising the sum of squared distances to lines c_i + t d_i (unit d_i).&quot;&quot;&quot;
    a = np.zeros((3, 3))
    b = np.zeros(3)
    for ci, di in zip(c, d):
        m = np.eye(3) - np.outer(di, di)
        a += m
        b += m @ ci
    return np.linalg.solve(a, b)
</code></pre></div>
<figcaption>左: クラブの position_calculator.py（66〜87 行目）。画素ごとに奥行き方向の平行線を作り、scipy の least_squares で解く。右: After（lab/scene.py の ray と lab/solve.py の intersect）。カメラの中心から画素を通る光線を作り、交点を閉じた式で解く</figcaption>
</figure>

クラブの計算への渡し方は、ノートブックのセル 13 をそのまま写しました（`lab/solve.py` の `club`）。違うのは 1 か所だけで、ノートブックが視点ごとに手で合わせていた幹の画面上の位置 `center_x` には、真の値（画面の中央）を渡しました。クラブの計算に有利な側の変更です。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/xmas-tree-led-localization-term-before.mp4" poster="../../media/xmas-tree-led-localization-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/xmas-tree-led-localization-term-after.mp4" poster="../../media/xmas-tree-led-localization-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>左: 健全性チェック、40 回分の撮影の合成、クラブの計算で 70 通りを解く（約 5 分）。右: 検出結果が同じか確かめ、ピンホールで解き、Before と並べる（実際の実行を再生したもの）</figcaption>
</figure>

次の動画は、同じ実行を手順ごとに区切り、ずんだもんの声で各行の読みどころ（健全性チェック、ノイズごとの読めなかった割合、クラブの計算の木ごとの誤差、検出結果のハッシュの一致、最後の比較表）を説明したものです。

<video controls preload="metadata" src="../../media/xmas-tree-led-localization-demo.mp4" poster="../../media/xmas-tree-led-localization-demo.jpg" width="100%"></video>

## 結果の Before / After

### 1. 8 方向なら、誤差は 10 分の 1

<!-- fig:xmas-tree-led-localization-fig-result-8views.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-result-8views.svg" alt="8方向で誤差は10分の1"><figcaption>8方向・ノイズ中の誤差。中央値もp95も約10分の1以下に</figcaption></figure>
<!-- /fig -->

8 方向・ノイズ中で、木 10 本の中央値です（括弧内は 10 本の最小〜最大）。

| | 誤差の中央値 | 誤差の p95 |
|---|---|---|
| Before（クラブの計算） | 0.81%（0.79〜0.83）≒ 1.6 cm | 3.13%（2.76〜3.35）≒ 6.3 cm |
| After（ピンホールの光線） | 0.08%（0.08〜0.08）≒ 0.16 cm | 0.17%（0.16〜0.18）≒ 0.34 cm |

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>club (Smreka, orthographic): error in % of tree height, median over 10 seeds (min-max)
  low-8   median 0.67 (0.66-0.72)  p95 2.60 (2.36-2.76)  solve 6.01 s
  mid-2   median 6.78 (6.43-7.89)  p95 23.00 (22.49-23.44)  solve 1.82 s
  mid-4   median 1.51 (1.47-1.61)  p95 18.18 (16.99-19.48)  solve 3.15 s
  mid-8   median 0.81 (0.79-0.83)  p95 3.13 (2.76-3.35)  solve 5.10 s
  high-8  median 2.05 (1.88-2.13)  p95 20.45 (17.95-21.27)  solve 3.71 s
  tele-8  median 0.14 (0.13-0.15)  p95 2.61 (0.91-4.69)  solve 5.64 s
  wrongcam-8 median 0.85 (0.82-0.87)  p95 3.17 (2.85-3.38)  solve 5.39 s
wrote before/results/club.json
</code></pre></div>
<div class="compare-after"><pre><code>same detections for all 70 solves
condition    Before median   After median   Before p95   After p95  (% of 200 cm)
low-8                 0.67           0.07         2.60        0.14
mid-2                 6.78           8.52        23.00       36.40
mid-4                 1.51           0.13        18.18        8.25
mid-8                 0.81           0.08         3.13        0.17
high-8                2.05           0.16        20.45       10.29
tele-8                0.14           0.10         2.61        1.85
</code></pre></div>
<figcaption>左: クラブの計算の結果（low/mid/high = ノイズ、-2/-4/-8 = 視点の数、tele = 望遠の対照、wrongcam = 角度ずれの対照）。右: 同じ 70 回分の検出結果をピンホールで解き、並べたもの（after/results/compare.json）</figcaption>
</figure>

1.6 cm は、LED の玉の大きさ（数 mm〜1 cm）より少し大きい程度です。光の帯がツリーを流れるようなパターンなら、目で見て気づく差ではないでしょう。記事の「正確な位置」は、その意味では言い過ぎではありません。ただ、悪いほうの 5% は 6 cm 以上ずれていて、そこはピンホールにすると 0.34 cm まで縮みます。

誤差がどこで大きいかを見ると、原因がはっきりします。

<figure class="diagram"><img src="../../media/xmas-tree-led-localization-chart-scatter.svg" alt="木 1 本の LED 1000 個の誤差と幹からの距離の散布図。Before は幹から離れるほど誤差が大きく、70 cm 付近で 2〜5%。After は距離によらず 0.03〜0.3%"><figcaption>LED ごとの誤差と、幹からの水平距離（木 1 本、8 方向、ノイズ中）。Before（青）は幹から離れた LED ほどずれる。正射影は「カメラに近い LED は大きく、遠い LED は小さく写る」ことを無視するので、幹から遠い、つまりカメラとの距離が視点ごとに大きく変わる LED ほど、8 本の直線が食い違う</figcaption></figure>

### 2. 効いたのは、正射影をやめたことだけ

<!-- fig:xmas-tree-led-localization-fig-controls.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-controls.svg" alt="原因は正射影の近似"><figcaption>望遠でほぼ正射影にすると、クラブの計算の誤差も縮む</figcaption></figure>
<!-- /fig -->

After の 4 つの変更を 1 つずつ足すと、8 方向では最初の 1 つ（光線をピンホールにする）で中央値 0.08%・p95 0.18% になり、残りの 3 つは p95 を 0.17% にしただけでした。8 方向あると、1 方向からしか見えない LED は 10 本の中央値で 8.5 個しかなく、外れた光線もまれだからです。

<figure class="diagram"><img src="../../media/xmas-tree-led-localization-chart-decomp.svg" alt="変更ごとの誤差。クラブの計算 0.81%/3.13%、ピンホール 0.08%/0.18%、以降 0.08%/0.17%。対照: 角度ずれ Before 0.85%/3.17%、After 0.20%/0.73%、望遠 Before 0.14%/2.61%、After 0.10%/1.85%"><figcaption>変更を 1 つずつ足したときの誤差（8 方向、ノイズ中、10 本の中央値）。印が中央値、線の右端が p95。灰色は対照</figcaption></figure>

ここで対照が 2 つ効いてきます。

- **10 倍遠くから望遠で撮る**（3000 cm、焦点距離も 10 倍で、写る大きさは同じ）。こうすると写り方はほぼ正射影になります。クラブの計算の中央値は 0.81% から 0.14% に縮み、After の 0.10% に近づきました。誤差の原因は正射影の近似で、クラブのコードの書き間違いではない、ということです。望遠の p95（2.61% と 1.85%）が大きいのは、ID を読めなかった割合が 29.95%（10 本の中央値。通常の距離では 20.00%）と高く、補間に回る LED が増えたためです。この合成では、望遠にすると「カメラに近い LED ほど明るく写る」効果がなくなり、しきい値を下回る LED が増えます。
- **ツリーを回す角度が最大 2.5° ずれ、焦点距離も 5% ずれていた**場合。After は角度と焦点距離を知っている前提で光線を引くので、これは After に不利な対照です。After の誤差は 0.20%・p95 0.73% に増えましたが、同じ角度ずれのクラブの計算（0.85%・3.17%）よりはまだ小さいままでした。なお、カメラまでの距離や高さだけを測り違えた場合は、全体が拡大・平行移動するだけで、形は変わりません（下の「計測の方法」の位置合わせで消えます）。

### 3. 視点が少ないと、どちらも足りない

<!-- fig:xmas-tree-led-localization-fig-views.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-views.svg" alt="視点が少ないと足りない"><figcaption>視点の数と誤差の中央値。2方向ではAfterのほうが悪い</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/xmas-tree-led-localization-chart-views.svg" alt="視点の数と誤差の中央値。2 方向: Before 6.78%、After 8.52%。4 方向: Before 1.51%、After 0.13%。8 方向: Before 0.81%、After 0.08%"><figcaption>視点の数と誤差の中央値（ノイズ中、10 本）。2 方向では After のほうが悪い</figcaption></figure>

2 方向（0° と 90°）では、裏側が葉に隠れるため、2 方向とも見える LED が少なく、10 本の中央値で 503 個が 1 方向だけ、260.5 個はどちらからも見えませんでした。1 方向だけでは奥行きが決まりません。クラブの計算は、その光線の上で幹にいちばん近い点を答えにし、After は番号の前後から補間します。この条件では前者のほうがましで、誤差の中央値は Before 6.78%、After 8.52% と、After が負けました。2 方向とも見えた LED だけなら、Before 1.00%、After 0.07% です。

4 方向では、1 方向だけの LED が 204.5 個に減り、After の中央値は 0.13% になりました。ただ p95 は 8.25% で、補間に回った LED が悪いほうの 5% を占めます。全部の LED を数 mm で取るには、8 方向くらい要るということです。

### 4. ID を読めない LED

<!-- fig:xmas-tree-led-localization-fig-decode.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-decode.svg" alt="IDを読めないLED"><figcaption>写っているのにIDを読めなかった割合（8方向×木10本）</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="写真,検出結果">
<div class="compare-before"><img src="../../media/xmas-tree-led-localization-frames.png" alt="点滅フレーム 4 枚"></div>
<div class="compare-after"><img src="../../media/xmas-tree-led-localization-decoded.png" alt="0° の視点で、ID を読めた LED を緑、写っているのに読めなかった LED を赤の四角で囲んだ画像"></div>
<figcaption>左: 点滅フレーム。右: 同じ視点で、ID を読めた LED（緑、484 個）と、写っているのに読めなかった LED（赤、126 個）。ノイズ中、木 1 本</figcaption>
</figure>

クラブの読み方は「20 枚すべてで点灯・消灯のパターンが ID とぴったり合う画素」だけを残します。2 個の LED が数画素以内に重なると両方とも読めず、明るさのゆらぎで 1 枚でもしきい値を下回るとその LED は落ちます。

<figure class="diagram"><img src="../../media/xmas-tree-led-localization-chart-decode.svg" alt="写っているのに ID を読めなかった割合。ノイズ小 5.0%、ノイズ中 20.0%、ノイズ大 60.4%"><figcaption>画面に写っているのに ID を読めなかった割合（8 方向 × 10 本）</figcaption></figure>

ノイズ小で 4.99%、中で 20.00%、大で 60.44% でした（10 本の中央値、ログの値）。ノイズ大で 8 方向の誤差が Before 2.05%、After 0.16% と悪くなるのはこのためで、計算の方法より撮影の質が効きます。読めた位置が真の位置から 4 画素以上ずれていた（ID の読み違い）のは、木 1 本の 8 方向あたり、ノイズ小で 2 個、中で 7 個、大で 24.5 個でした（10 本の中央値）。

### 5. 解く時間

1000 個・8 方向で、クラブの計算は 5.10 秒（10 本で 4.95〜5.86 秒）、After は 0.020 秒（0.019〜0.021 秒）でした。クラブの `least_squares` は LED ごとに数値微分で反復します。After は 3×3 の連立方程式を 1 回解くだけです。ただ、位置の計算は 1 回やれば終わりなので、5 秒は実用上の問題ではありません。

## 計測の方法と、数字が示すこと・示さないこと

- **誤差の測り方。** クラブの計算は、画面上の高さからスケールを決めるので、単位も原点も真の座標とは少しずれます。そこで両方の結果を、真の位置にいちばん合う「回転・拡大・平行移動」（鏡映なし）で重ねてから、LED ごとの距離を測りました。重ね方は、2 方向以上から見えた LED で決め、全 LED に当てはめます。同じ手順を両方に使っています。After は重ねなくても中央値 0.18% で、もともとほぼ正しい大きさの答えを出しています。
- **回数。** 条件ごとに木を 10 本（乱数の種 0〜9）作り、各本の中央値と p95 を出して、10 本の中央値と最小〜最大を書きました。木 1 本の中でも 1000 個を数えているので、ばらつきは小さく、8 方向・ノイズ中のクラブの中央値は 10 本で 0.79〜0.83% に収まりました。
- **同じ入力か。** After 側で 3 回分の撮影を描き直し、検出結果のハッシュが Before 側と一致することを確かめ、比べる前にも 70 回分のハッシュを突き合わせました。
- **示すこと。** クラブの方法（2 進数の点滅、8 方向、正射影の最小二乗）は、部屋の中の距離で撮ると、ふつうの LED で 1〜2 cm、悪いほうの 5% で 6 cm ほどずれうること。その大半は正射影の近似から来ていて、ピンホールの光線にすれば数 mm になること。視点を減らすと、計算の方法より「何方向から見えたか」が効くこと。
- **示さないこと。** 数字は私たちが作った木、カメラ、ノイズ、葉の隠れ方のもとでのものです。クラブの実際の写真は公開されていないので、本物のツリーの誤差は分かりません。正射影の誤差はカメラの距離で大きく変わります（望遠の対照）。After はカメラの焦点距離と回転角を知っている前提で、実際には校正の手間がかかります。クラブの 2026 年版の計算が 2024 年版から変わっているかも分かりません。パターンの仕組み（CSV と標準出力）と fps は試していません。

## まとめ

<!-- fig:xmas-tree-led-localization-fig-summary.svg -->
<figure class="diagram"><img src="../../media/xmas-tree-led-localization-fig-summary.svg" alt="まとめと限界"><figcaption>分かったことと、この検算の限界</figcaption></figure>
<!-- /fig -->

- クラブが公開している 3D 位置の計算を、真の位置が分かっている合成データに当てると、8 方向・ノイズ中で誤差の中央値はツリーの高さの 0.81%（約 1.6 cm）、p95 は 3.13% だった。光らせて楽しむには十分な精度。
- 誤差のほとんどは、写真を正射影とみなす近似から来ていた。カメラの中心から画素を通る光線で解くと、0.08%・0.17% になる。10 倍遠くから撮る対照では、クラブの計算も 0.14% まで縮む。
- 2 方向では、葉に隠れて半分の LED が 1 方向からしか見えず、どちらの方法も 7〜9% ずれた。精度を決めるのは、計算の方法の前に、何方向から撮るかと、ID をどれだけ読めるか。

## 再現方法

```sh
uv run digest term xmas-tree-led-localization        # 取得（wheel と Jelkulator）→ --network none で 9 手順、約 6 分＋録画
cat sandbox/out/xmas-tree-led-localization/after/results/compare.json
```

実験の一式は `experiments/xmas-tree-led-localization/` にあります。`steps.toml`（手順）、`fetch.sh`（取得とハッシュの照合）、`lab/scene.py`（木・カメラ・点滅フレーム・クラブの読み方）、`lab/solve.py`（クラブの計算の呼び方とピンホールの解き方）、`lab/run.py`（健全性チェックと集計）、`notes.md`（計測メモ）です。

VOICEVOX:ずんだもん
