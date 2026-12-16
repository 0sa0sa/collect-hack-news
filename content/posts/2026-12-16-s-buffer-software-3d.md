+++
title = "Python だけで 3D を描く: S バッファで塗り重ねを消すと 1 フレームが 28.8 ms から 11.2 ms に"
date = 2026-12-16
tags = ["python", "graphics", "performance", "algorithm", "hands-on"]
summary = "インタプリタ言語で Quake 風の 3D を動かした記事の中心の工夫、「BSP 木で手前から処理し、S バッファで描画済みの区間を飛ばす」を、標準ライブラリだけの Python で作り直して測った。部屋を 4〜64 個に増やした同じシーン・同じ 100 フレームの経路で、奥から全部塗る方式は 1 画素を（100 フレームの中央値で）1.39〜2.47 回塗り、64 部屋で 1 フレーム 28.8 ms。S バッファ版はどのフレームも 1.00 回で 11.2 ms（2.56 倍）。400 フレームの画素はすべて一致した。"
video = "s-buffer-software-3d-explainer.mp4"
poster = "s-buffer-software-3d-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:s-buffer-software-3d-fig-pixel-by-pixel.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-pixel-by-pixel.svg" alt="Python で画素を塗る"><figcaption>Python は命令を 1 つずつ解釈するので、画素を塗る手間が重い</figcaption></figure>
<!-- /fig -->

<!-- fig:s-buffer-software-3d-fig-what-is-overdraw.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-what-is-overdraw.svg" alt="塗り重ねというムダ"><figcaption>画家のアルゴリズム。奥から順に塗り、手前の面で上書きする</figcaption></figure>
<!-- /fig -->

この記事は、3D グラフィックスの仕組みに詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**ソフトウェア描画。** ふつう 3D のゲームは、GPU（画像処理専用の装置）に三角形を渡して描かせます。ソフトウェア描画は、GPU を使わず、CPU で動くプログラムが画面の 1 画素ずつの色を計算して、**フレームバッファ**（画面 1 枚分の色を並べたメモリ）に書き込む方式です。1990 年代の Doom や Quake はこの方式でした。

**インタプリタ言語。** Python は、ソースコードを実行のたびに読みながら動かす言語です（正確には、一度バイトコードという中間の形に変換し、それを 1 命令ずつ解釈して実行します）。C や Rust のように前もって機械語のバイナリにしておく言語より、1 つ 1 つの計算がずっと遅くなります。だから、画素を 1 つ塗る手間がそのまま重く、**同じ画素を何度も塗るムダ** がはっきり時間に出ます。

**ポリゴンとラスタライズ。** 3D の場面は、壁・床・天井といった平らな面（ポリゴン）の集まりで表します。カメラから見た面を画面の上に写し、その面が覆う画素を求める処理を **ラスタライズ** と呼びます。この記事のプログラムは、画面の横 1 行ごとに「この面は x=40 から x=170 まで」という区間（**スパン**）を求め、その区間の画素を塗ります。

**テクスチャ。** 面に貼る模様の画像です。今回は 64×64 画素のレンガ・床タイル・天井・石の模様をプログラムで作りました。画素ごとに「この画素は模様のどこに当たるか」を遠近に合わせて計算する（**パースペクティブ補正**）ので、1 画素を塗るのに割り算と掛け算が何回か要ります。

**塗り重ね（オーバードロー）。** 手前の壁の後ろに別の部屋の壁があると、奥の壁を塗ったあとで手前の壁が上から塗りつぶします。このとき奥の壁を塗った手間はムダです。この記事では **塗り重ね率 = 1 フレームで書き込んだ画素数 ÷ 画面の画素数** で測ります。1.00 なら全画素を 1 回ずつ、2.47 なら平均 2.47 回塗っています。

**画家のアルゴリズム（Before）。** 絵の具で風景を描くときのように、**奥のものから順に塗り、手前のもので上書きする** 方式です。順番さえ正しければ必ず正しい絵になりますが、隠れる部分も全部塗るので、塗り重ねが起きます。

**BSP 木。** Binary Space Partitioning（空間の 2 分割）の木です。場面を 1 枚の面の平面で「表側」と「裏側」に分け、それぞれをまた分け……と繰り返して木にしておくと、どこにカメラがあっても「カメラと同じ側を先に、反対側を後に」たどるだけで、面を **手前から順に（または奥から順に）** 並べられます。Doom や Quake が使った方法で、今回は Before も After も同じ木を使い、たどる向きだけが逆です。

**S バッファ（After）。** Span buffer の略で、画面の各行に「もう塗り終わった区間」の一覧を持つ仕組みです。面を **手前から** 処理し、新しいスパンを塗る前に一覧と突き合わせ、まだ塗られていない隙間だけを塗って一覧に足します。手前のものが先に塗られているので、後から来る奥の面は隠れた部分を塗らずに済みます。1 画素はちょうど 1 回だけ塗られます。

**中央値と最小〜最大。** 同じ計測を 10 回繰り返して小さい順に並べた真ん中の値が中央値です。たまたま 1 回遅かった、という外れ値に引きずられにくい代表値です。最小〜最大はそのばらつきの幅です。

## 何を試したか

<!-- fig:s-buffer-software-3d-fig-experiment-setup.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-experiment-setup.svg" alt="部屋を増やして比べる"><figcaption>部屋数を 4 段階に変え、カメラは同じ経路を歩かせる</figcaption></figure>
<!-- /fig -->

2026-12-16 の Lobsters に、[Fast Software Rendered 3D Graphics in an Interpreted Language](https://pointersgonewild.com/2026-12-15-fast-software-rendered-3d-graphics-in-an-interpreted-language/)（[Lobsters の議論](https://lobste.rs/s/byaiiw/fast_software_rendered_3d_graphics)）が載りました。筆者は自作のインタプリタ言語 Plush だけで Quake 風のゲームエンジン「Tremor」を書き、GPU なしで 720p・60fps で動かしています。速さの土台の 1 つが、BSP 木で手前の面から処理し、S バッファで描画済みの区間を飛ばす方法です。筆者は「塗り重ねをほぼなくせる。代わりに少し帳簿付けが増える」と書き、この考え方は Python や Ruby、JavaScript にも使えると述べています。

そこで、Tremor そのものではなく、**この手法の効き目だけ** を、標準ライブラリしか使わない Python で確かめました。自分で書いたのは、場面の生成と BSP 木（`render/scene.py`）、2 つの描画方式（`render/raster.py`）、計測と検算のスクリプトで、合わせて約 1,000 行です。

- 場面: 8 m 四方・高さ 3 m の部屋を N × N に並べ、内側の壁には真ん中に出入口（幅 1.6 m・高さ 2.2 m）、各部屋に柱を 1 本立てる。N = 2・4・6・8 で、部屋は 4・16・36・64 個、面は 56・256・600・1088 枚。
- カメラ: どの N でも同じ 100 フレームの経路。部屋 (0,0) から出入口を 1 つくぐって隣の部屋まで歩き、正面（+x）と斜め（+x+z）の間で向きを振る。部屋を増やしても、増えるのは **壁の向こうに隠れた部屋だけ** です。
- 画面: 320×180 画素、水平視野 90 度。テクスチャはパースペクティブ補正つき、明るさは面ごとに一定（テクスチャに焼き込み）。
- 描画方式（どちらも同じ BSP 木、同じ視界の判定、同じラスタライズ、同じ 1 画素の計算）:

| 方式 | たどる順 | 塗り方 |
|---|---|---|
| Before（画家のアルゴリズム） | 奥から | 見える向きの面を全部、まるごと塗る |
| After（S バッファ） | 手前から | 各行の塗り終わり区間と突き合わせ、隙間だけ塗る。画面上の箱が塗り終わり区間に覆われた BSP の枝は、丸ごと飛ばす |
| 切り分け用（S バッファのみ） | 手前から | After から「枝を丸ごと飛ばす」判定だけを外したもの |

## なぜ選んだか

<!-- fig:s-buffer-software-3d-fig-why-try.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-why-try.svg" alt="なぜ試したのか"><figcaption>元の記事の 2 つの主張と、それぞれを確かめる測り方</figcaption></figure>
<!-- /fig -->

この日の記事の中で、**主張の中心を手元で丸ごと検証できる** ものだったからです。

- 手法は CPU だけで動き、GPU も特別な機材も要らない。筆者自身が「Python でも使える」と書いており、それを確かめる意味がある。
- 「塗り重ねがほぼなくなる」「帳簿付けが少し増える」という 2 つの主張が、どちらも数えたり測ったりできる量になる。
- 隠れた面が多いほど効くはずの手法なので、部屋の数を変えれば効き方の変化まで見られる。

指標はトリアージの案をもとに、次の 4 つにしました。

1. **1 フレームの描画時間**（ミリ秒）。100 フレームの経路を 1 回空回ししてから 10 回、部屋数 4 段階のそれぞれで。10 回の中央値と最小〜最大。
2. **塗り重ね率**（書き込んだ画素数 ÷ 画面の画素数）。部屋数 4 段階 × 100 フレーム。時計を使わない数え上げなので、何度やっても同じ値になります。
3. **2 つの方式で色が違う画素の割合**。全 400 フレームで 1 画素ずつ比べる。ここが 0 でなければ、速さの比較に意味がありません。
4. **S バッファの管理にかかった時間の割合**。1 フレームの時間を「画素を塗る」「S バッファ」「面の準備」「枝の箱判定」「その他」に分けて測る。

## 環境（サンドボックス）

すべて `uv run digest term s-buffer-software-3d` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、CPython 3.12.3、arm64、Apple Silicon の Mac 上）。**何もダウンロードしていません**。使ったモジュールは `bisect`・`math`・`zlib`（PNG の書き出し）など標準ライブラリだけで、numpy も Pillow も入れていません（Before / After とも 1 手順目で import の一覧を表示して確かめています）。場面とテクスチャはプログラムが作るので、素材ファイルもありません。
- 隔離: `--network none`、`--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- 安全面の確認: 元の記事の手早い試し方は、リモートのインストールスクリプトを `curl … | sh` でそのまま実行し、Rust の Cargo で Plush をビルドするものです。今回はどちらもしていません。記事の手法の説明を読み、同じ考え方を自分で Python に書き直しただけで、他人のコードやバイナリは 1 つも動かしていません。外部のサービスやアカウントにも触れていません。
- 計測は、ほかの実験と時間をずらすためのロックを取ってから行いました。ただし同じ Mac の上で、ビルドや動画の書き出しなど計測以外の作業は並行して動いていました。

## コードの Before / After

<!-- fig:s-buffer-software-3d-fig-s-buffer-row.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-s-buffer-row.svg" alt="S バッファの仕組み"><figcaption>S バッファの 1 行分。塗り終わりを避けて隙間だけを塗る</figcaption></figure>
<!-- /fig -->

2 つの方式の違いは、BSP 木をたどる関数だけです。Before は奥の側から先にたどり、面のスパンをそのまま `fill`（1 画素ずつ色を計算して書く関数）に渡します。After は手前の側から先にたどり、スパンをいったん `sb_insert` に通して、返ってきた隙間だけを `fill` に渡します。木の枝に入る前に、その枝の箱が画面に写る四角形がすでに塗り終わっていれば（`sb_covered`）、枝ごと飛ばします。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def render_before(root, cam, textures, stats):
    fb = [BG] * (W * H)
    written = 0

    def walk(node):
        nonlocal written
        if node is None or box_rect(node.box, cam) is None:
            return
        front = _in_front(node, cam)
        walk(node.back if front else node.front)
        for poly in node.on:
            s = setup(poly, cam)
            if s is None:
                continue
            sp, g = s
            tex = textures[poly.tex]
            for y, x0, x1 in sp:
                fill(fb, y, x0, x1, g, tex)
                written += x1 - x0
        walk(node.front if front else node.back)

    walk(root)
    stats["written"] = written
    return fb</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def render_after(root, cam, textures, stats, node_test=True):
    fb = [BG] * (W * H)
    rows = [[] for _ in range(H)]
    full = [0]  # rows that are completely covered
    written = 0
    skipped = 0

    def walk(node):
        nonlocal written, skipped
        if node is None or full[0] == H:
            return
        rect = box_rect(node.box, cam)
        if rect is None:
            return
        if node_test and rect != "near" and sb_covered(rows, *rect):
            skipped += 1
            return
        front = _in_front(node, cam)
        walk(node.front if front else node.back)
        for poly in reversed(node.on):
            s = setup(poly, cam)
            if s is None:
                continue
            sp, g = s
            tex = textures[poly.tex]
            for y, x0, x1 in sp:
                row = rows[y]
                if len(row) == 2 and row[0] == 0 and row[1] == W:
                    continue
                for a, b in sb_insert(row, x0, x1):
                    fill(fb, y, a, b, g, tex)
                    written += b - a
                if len(row) == 2 and row[0] == 0 and row[1] == W:
                    full[0] += 1
        walk(node.back if front else node.front)

    walk(root)
    stats["written"] = written
    stats["skipped_nodes"] = skipped
    return fb</code></pre></div>
<figcaption>BSP 木のたどり方。Before は奥から全部塗る、After は手前から S バッファを通して隙間だけ塗る（render/raster.py 168〜191 行 / 243〜282 行）</figcaption>
</figure>

S バッファの本体は、1 行分の「塗り終わり区間」を `[始まり0, 終わり0, 始まり1, 終わり1, …]` と 1 本の並んだリストに持ち、標準ライブラリの `bisect`（並んだリストの中で位置を二分探索で探す）で、新しいスパンの始まりが既存の区間の中か外かを調べます。リストの偶数番目は始まり、奇数番目は終わりなので、「探した位置が奇数か」で中か外かが分かります。

```python
def sb_insert(row, a, b):
    """Clip span [a, b) against the covered spans of one row (a flat sorted list
    [s0, e0, s1, e1, ...] of disjoint, non-touching spans), merge it in, and
    return the uncovered gaps that must be drawn."""
    gaps = []
    k = bisect_right(row, a)
    pos = a
    if k & 1:  # a lies inside a covered span
        pos = row[k]
        k += 1
    nrow = len(row)
    while pos < b:
        if k < nrow and row[k] < b:
            if row[k] > pos:
                gaps.append((pos, row[k]))
            pos = row[k + 1]
            k += 2
        else:
            gaps.append((pos, b))
            pos = b
    if gaps:
        i = bisect_left(row, a)
        if i & 1:
            i -= 1
            s = row[i]
        else:
            s = a
        j = bisect_right(row, b)
        if j & 1:
            e = row[j]
            j += 1
        else:
            e = b
        row[i:j] = [s, e]
    return gaps
```

検算を楽にするため、1 画素の色はその画素の (x, y) だけから計算し、スパンの左端から足し込んでいく形にはしていません。こうすると、同じ面の同じ画素は、スパンのどの切れ端として塗られても同じ色になり、Before と After の画面を 1 画素ずつ比べられます。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/s-buffer-software-3d-term-before.mp4" poster="../../media/s-buffer-software-3d-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/s-buffer-software-3d-term-after.mp4" poster="../../media/s-buffer-software-3d-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（4 手順）、右が After（9 手順、検算・切り分け・内訳・画像づくりを含む）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分）。同じ録画に、いまどのコマンドを打ち、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/s-buffer-software-3d-demo.mp4" poster="../../media/s-buffer-software-3d-demo.jpg" width="100%"></video>

## 結果の Before / After

### 1 フレームで何回塗ったか

64 部屋の場面で、経路の 50 フレーム目を 1 回だけ描いた出力です。画面は 57,600 画素。Before はその約 2 倍の 114,096 画素を書き込み、After はちょうど 57,600 画素です。After は、画面の四角形がすでに覆われていた BSP の枝を 15 個、中に入らずに飛ばしました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 oneframe.py --method before --size 8 --frame 50
before: rooms 64, 1088 faces, frame 50, 320x180
  pixels written 114096 / screen 57600 = overdraw 1.98
  uncovered pixels 0, one cold frame 23.2 ms</code></pre></div>
<div class="compare-after"><pre><code>$ python3 oneframe.py --method after --size 8 --frame 50
after: rooms 64, 1088 faces, frame 50, 320x180
  pixels written 57600 / screen 57600 = overdraw 1.00
  BSP nodes skipped as hidden: 15
  uncovered pixels 0, one cold frame 10.6 ms</code></pre></div>
<figcaption>同じフレームを 1 回描いたときの書き込み画素数。塗り重ね率は 1.98 と 1.00（1 回目の実行なので時間は参考値）</figcaption>
</figure>

同じフレームで、画素ごとに何回書き込んだかを色で表しました。紺 = 1 回、緑 = 2 回、黄 = 3 回、橙 = 4 回、赤 = 5 回以上です。Before は出入口の奥に続く部屋の並びが画面の真ん中に重なり、最も多い画素では 22 回塗っていました。After は全画素が紺（1 回）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><img src="../../media/s-buffer-software-3d-heat-before.png" alt="Before の書き込み回数。画面中央の出入口の奥が赤（5 回以上）、その周りが黄や緑" width="640" height="360"></div>
<div class="compare-after"><img src="../../media/s-buffer-software-3d-heat-after.png" alt="After の書き込み回数。全画素が紺（1 回）" width="640" height="360"></div>
<figcaption>64 部屋・50 フレーム目の書き込み回数。紺 1 回、緑 2 回、黄 3 回、橙 4 回、赤 5 回以上。描かれた絵そのものは下の画像で、両方式で同じ</figcaption>
</figure>

<figure class="diagram"><img src="../../media/s-buffer-software-3d-frame.png" alt="描画結果。手前に柱、正面にレンガの壁と出入口、その奥に部屋が続く" width="640" height="360"><figcaption>同じフレームの描画結果（320×180 を 2 倍に拡大）。Before と After で全画素が同じ</figcaption></figure>

経路の 100 フレームを通して見た動画です。左から、描いた絵、Before の書き込み回数、After の書き込み回数です。正面を向いて出入口の列が見えるときに Before の赤が増え、斜めを向いて壁が近いときは減ります。After は最後まで紺のままです。

<video controls muted playsinline preload="metadata" src="../../media/s-buffer-software-3d-flythrough.mp4" poster="../../media/s-buffer-software-3d-flythrough.jpg" width="100%"></video>

### 部屋を増やしたときの塗り重ね率

<figure class="diagram"><img src="../../media/s-buffer-software-3d-chart-overdraw.svg" alt="塗り重ね率。Before は 4 部屋 1.39、16 部屋 2.08、36 部屋 2.31、64 部屋 2.47。After はすべて 1.00"><figcaption>塗り重ね率（各 100 フレーム、点は中央値、縦線は最小〜最大）。After はどのフレームも 1.00</figcaption></figure>

| 部屋 | 面 | Before 中央値（最小〜最大） | After |
|---|---|---|---|
| 4 | 56 | 1.39（1.09〜1.97） | 1.00 |
| 16 | 256 | 2.08（1.74〜2.45） | 1.00 |
| 36 | 600 | 2.31（1.89〜2.66） | 1.00 |
| 64 | 1088 | 2.47（1.98〜2.82） | 1.00 |

検算の結果、4 段階 × 100 フレーム × 3 方式で **色が違う画素は 0 個（0%）**、どの面にも覆われない画素も 0 個でした。After と切り分け用の版は、すべてのフレームで書き込み画素数がちょうど 57,600 でした。

```text
$ python3 sweep.py --sizes 2,4,6,8 --out results/after/sweep.json
rooms   4 faces    56  overdraw before 1.39 (max 1.97)  after 1.00  differing pixels after 0 sbuf 0  uncovered 0  skipped nodes/frame 1.0
rooms  16 faces   256  overdraw before 2.08 (max 2.45)  after 1.00  differing pixels after 0 sbuf 0  uncovered 0  skipped nodes/frame 5.0
rooms  36 faces   600  overdraw before 2.31 (max 2.66)  after 1.00  differing pixels after 0 sbuf 0  uncovered 0  skipped nodes/frame 8.0
rooms  64 faces  1088  overdraw before 2.47 (max 2.82)  after 1.00  differing pixels after 0 sbuf 0  uncovered 0  skipped nodes/frame 15.0
400 frames x 3 renderers: 0 differing pixels, 0 uncovered
wrote results/after/sweep.json
```

検算の出力（After 側の 4 手順目）。どれか 1 画素でも違えば MISMATCH と出して止まる。

### 1 フレームの時間

<!-- fig:s-buffer-software-3d-fig-ablation.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-ablation.svg" alt="どの工夫が効いたのか"><figcaption>64 部屋の 1 フレーム。縮んだ時間の大半は塗り重ねの解消による</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/s-buffer-software-3d-chart-time.svg" alt="1 フレームの描画時間。Before は 4 部屋 12.7 ms から 64 部屋 28.8 ms、After は 8.7 ms から 11.2 ms"><figcaption>1 フレームの描画時間（100 フレームの経路 × 10 回、点は中央値、縦線は最小〜最大）</figcaption></figure>

| 部屋 | Before 中央値（最小〜最大） | After 中央値（最小〜最大） | 速さの比 |
|---|---|---|---|
| 4 | 12.68 ms（12.52〜12.87） | 8.65 ms（8.61〜8.88） | 1.47 倍 |
| 16 | 20.13 ms（19.76〜20.35） | 9.85 ms（9.64〜10.02） | 2.04 倍 |
| 36 | 24.61 ms（24.16〜24.85） | 10.30 ms（10.23〜10.65） | 2.39 倍 |
| 64 | 28.78 ms（27.72〜34.07） | 11.24 ms（11.09〜11.41） | 2.56 倍 |

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 timing.py --method before --sizes 2,4,6,8 --runs 10 --out results/before/timing.json
before       rooms   4  ms/frame median   12.68  min   12.52  max   12.87  (10 runs x 100 frames)  frames 3b3c85c2aa3e
before       rooms  16  ms/frame median   20.13  min   19.76  max   20.35  (10 runs x 100 frames)  frames 5bc3a053f763
before       rooms  36  ms/frame median   24.61  min   24.16  max   24.85  (10 runs x 100 frames)  frames 501f4e08681c
before       rooms  64  ms/frame median   28.78  min   27.72  max   34.07  (10 runs x 100 frames)  frames 771a11b03521
wrote results/before/timing.json</code></pre></div>
<div class="compare-after"><pre><code>$ python3 timing.py --method after --sizes 2,4,6,8 --runs 10 --out results/after/timing.json
after        rooms   4  ms/frame median    8.65  min    8.61  max    8.88  (10 runs x 100 frames)  frames 3b3c85c2aa3e
after        rooms  16  ms/frame median    9.85  min    9.64  max   10.02  (10 runs x 100 frames)  frames 5bc3a053f763
after        rooms  36  ms/frame median   10.30  min   10.23  max   10.65  (10 runs x 100 frames)  frames 501f4e08681c
after        rooms  64  ms/frame median   11.24  min   11.09  max   11.41  (10 runs x 100 frames)  frames 771a11b03521
wrote results/after/timing.json</code></pre></div>
<figcaption>計測の出力。末尾の frames の値は、10 回の計測のあとで 100 フレームを描き直して取った指紋（SHA-256 の先頭）で、Before と After で同じ</figcaption>
</figure>

部屋を 4 個から 64 個に増やすと、Before は 12.68 → 28.78 ms と 2.3 倍になり、After は 8.65 → 11.24 ms と 1.3 倍でした。Before の伸びは塗り重ね率の伸び（1.39 → 2.47）とほぼ同じ形で、隠れた部屋の壁を塗る手間がそのまま時間に乗っています。After に残る伸びは、面の数が増えて「視界に入る面の準備」と「木をたどる」手間が増えた分です。

64 部屋では、After から「枝を丸ごと飛ばす」判定を外した切り分け用の版が 13.10 ms（12.79〜13.29）でした。S バッファで塗り重ねをなくすだけで 28.78 → 13.10 ms、枝を飛ばす判定を足すと 11.24 ms です。時間の大半は前者、つまり **塗り重ねをなくしたこと** で縮んでいます。

### 帳簿付けはどれだけ重いか

<figure class="diagram"><img src="../../media/s-buffer-software-3d-chart-breakdown.svg" alt="64 部屋の 1 フレームの内訳。Before は 29.6 ms のうち画素を塗る 74%、面の準備 16%。After は 11.5 ms のうち画素を塗る 67%、S バッファ 4.5%、面の準備 18%"><figcaption>1 フレームの時間の内訳（64 部屋、100 フレーム × 3 回の中央値）。棒の長さは計時なしの時間に、計時ありで測った割合を掛けたもの</figcaption></figure>

| 部分 | Before | After |
|---|---|---|
| 画素を塗る（`fill`） | 74.2% | 67.1% |
| S バッファ（`sb_insert`・`sb_covered`） | 0.0% | 4.5% |
| 面の準備（座標変換・切り取り・スパン計算） | 16.1% | 18.2% |
| BSP の枝の箱判定 | 5.7% | 2.6% |
| その他（木をたどるループなど） | 4.2% | 7.5% |

筆者の言う「少しの帳簿付け」は、この実験では 1 フレームの 4.5%（約 0.5 ms）でした（3 回の範囲は 4.48〜4.55%）。それで、Before の時間の 4 分の 3 を占めていた「画素を塗る」部分が、塗る画素数が約 2.5 分の 1 になったぶん小さくなっています。どちらの方式でも、1 画素を塗る処理が時間の 3 分の 2 以上を占めていて、インタプリタでは画素 1 つの重さが支配的だということも分かります。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:s-buffer-software-3d-fig-limits.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-limits.svg" alt="数字が示さないこと"><figcaption>この計測で確かめたことと、まだ分からないこと</figcaption></figure>
<!-- /fig -->

- 方法: `timing.py` は場面と BSP 木を作ったあと、100 フレームを 1 回空回しし、その後 100 フレームを 10 回描きます。時計（`time.perf_counter`）で囲むのは描画の関数呼び出しだけで、1 回分の平均を 1 フレームの時間とし、10 回の中央値と最小〜最大を出しました。塗り重ね率と画素の比較は別の手順（`sweep.py`）で、時計を使わずに数えています。内訳（`breakdown.py`）は、部分ごとの関数を時計つきの関数に差し替えて 3 回測りました。差し替えで 3〜4% 遅くなる（Before 2.96 → 3.07 秒、After 1.15 → 1.19 秒、100 フレームあたり）ので、割合として読んでください。
- **検算**: 2 つの方式の出力は、400 フレームのすべての画素で一致しました。ここが崩れると、After が速いのは「描くべきものを描いていないから」かもしれなくなります。`sweep.py` は 1 画素でも違う、覆われない画素がある、After が同じ画素を 2 回塗る、色の種類が少なすぎる（テクスチャが貼れていない）、Before に塗り重ねがない（場面が想定と違う）のどれかで MISMATCH を出して止まります。時間を測った 10 回の後にも、100 フレームの指紋が両方式で一致することを確かめています。
- **対照**: Before と After は、別々の手順で時間をずらして測りました。その間に機械の状態が変わっていないかを見るため、After 側の手順の中で Before をもう 1 度 10 回測ると、64 部屋で 28.95 ms（28.79〜29.31）で、Before 側で測った 28.78 ms との差は +0.6% でした。2.56 倍という差に比べれば十分小さい値です。
- **ばらつき**: 10 回の最小と最大の差は、ほとんどの条件で中央値の 4.1% 以内でした。例外は Before の 64 部屋で、33.62 ms と 34.07 ms の 2 回が中央値より 17〜18% 遅くなりました（ほかの 8 回は 27.72〜28.93 ms）。同じ Mac で並行して動いていた別の作業の影響と考えていますが、確かめてはいません。中央値を使っているのはこのためです。
- **示さないこと**: Tremor や Plush の速さではありません。測ったのは、同じ考え方を CPython で書いたときの効き目です。場面は 1 種類、カメラの経路も 1 本で、塗り重ね率は場面と経路しだいで大きく変わります（出入口がまっすぐ並ぶ今回の場面は、正面を向くと奥が深く見える、画家のアルゴリズムに不利な形です）。明るさは面ごとに一定で、Tremor のように頂点ごとに色を補間すると 1 画素がもっと重くなり、差はもっと開くと考えられますが、試していません。numpy で画素の計算をまとめて行う場合や、PyPy のように実行中に機械語を作る処理系では、塗る手間と帳簿付けの釣り合いが変わるはずで、これも試していません。
- 動かしたのは Apple Silicon の Mac 上の Linux コンテナ（arm64、CPU 2 個）で、描画は 1 スレッドです。絶対値は機械しだいです。

## まとめ

<!-- fig:s-buffer-software-3d-fig-summary.svg -->
<figure class="diagram"><img src="../../media/s-buffer-software-3d-fig-summary.svg" alt="まとめ"><figcaption>手前から隙間だけを塗り、1 フレームが 2.56 倍速くなった</figcaption></figure>
<!-- /fig -->

- 記事の中心の工夫「BSP 木で手前から処理し、S バッファで描画済みの区間を飛ばす」は、標準ライブラリだけの Python でもそのまま動き、どのフレームでも塗り重ね率をちょうど 1.00 にしました。出力の画素は、奥から全部塗る方式と 400 フレームすべてで一致しました。
- 64 部屋の場面で、1 フレームは 28.78 ms から 11.24 ms（2.56 倍）。隠れた部屋が増えるほど差が開き、4 部屋では 1.47 倍でした。
- 増えた帳簿付けは 1 フレームの 4.5% で、塗り重ねをなくした効果に比べて小さいものでした。「少しの帳簿付けで塗り重ねをなくす」という記事の説明どおりの結果です。
- インタプリタでは 1 画素を塗る処理が時間の 3 分の 2 以上を占めます。だからこそ、塗る画素を減らす工夫がそのまま速さになります。

## 再現方法

```sh
uv run digest term s-buffer-software-3d        # 場面づくり → 計測 → 検算 → 画像づくり（ネットワークなし、5 分ほど）→ 録画 → グラフ
cat sandbox/out/s-buffer-software-3d/run.json  # 手順ごとの出力・終了コード・時間
ls sandbox/out/s-buffer-software-3d/render/results/{before,after}/   # 計測の生データ（JSON）と画像
```

Python 3.12 があれば、コンテナなしでも動きます（外部のパッケージは要りません）。

```sh
cd experiments/s-buffer-software-3d/render
python3 oneframe.py --method before --size 8 --frame 50
python3 oneframe.py --method after  --size 8 --frame 50
python3 sweep.py --sizes 2,4 --out sweep.json   # 検算だけ
```

VOICEVOX:ずんだもん
