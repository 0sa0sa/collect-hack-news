+++
title = "QR コードはどこまで絵にできるか: 中央に絵を貼る方法と、読み取りが無視するビットで描く方法を比べた"
date = 2026-12-30
tags = ["qr-code", "python", "reed-solomon", "image", "hands-on"]
summary = "40C3 の講演「youre telling me a QR coded this?」の題材、読める QR アートを、バージョン 7（45×45）の QR と顔の絵で数えた。ふつうの QR の中央に絵を貼る方法（Before）では、誤り訂正をいちばん強い H にしても、顔の円の中で絵と一致したモジュールは 69.0%（20 個の URL の中央値）。URL の終端より後ろのビットは読み取りが無視するので、そこを連立方程式で解いて絵を描く方法（After）では、いちばん弱い L で 94.5% になり、誤り訂正を 1 つも使わないので、あとから傷を足したときの耐性も絵なしの QR と同じだった。誤り訂正を限界まで使うと 96.8% まで上がるが、余力は 0 になる。限界を 1 つ超えた対照は、zbar と zxing-cpp のどちらでも 20 枚すべて読めなかった。部位ごとに崩すと、タイミングパターンは全部反転しても両方で読め、アライメントパターンは zxing-cpp だけが無視した。"
video = "cursed-qr-art-explainer.mp4"
poster = "cursed-qr-art-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:cursed-qr-art-fig-premise-modules.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-premise-modules.svg" alt="QR コードの部品"><figcaption>QR コードは読み取り用の目印と、中身のデータ領域でできている</figcaption></figure>
<!-- /fig -->

<!-- fig:cursed-qr-art-fig-premise-ec.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-premise-ec.svg" alt="誤り訂正のレベル"><figcaption>誤り訂正は 4 段階。ブロックごとに t 個までの間違いを直せる</figcaption></figure>
<!-- /fig -->

この記事は、QR コードの中身を知らない人にも読めるように書いています。2026-12-16 の記事「[QR コードはどこまで傷んでも読めるか](../2026-12-16-qr-damage-limits/)」と同じ用語を使うので、そちらを読んだ人は「何を試したか」まで飛ばしてかまいません。

**モジュールとバージョン。** QR コードは、白と黒の小さな正方形（モジュール）を並べた 2 次元のバーコードです。並べる数は「バージョン」で決まり、今回使うバージョン 7 は 45×45 = 2,025 モジュールです。

**機能パターン。** 中身（データ）ではなく、読み取りのための目印になる部分です。3 つの角の大きな「回」の字（**ファインダーパターン**）、その周りの白い枠、ファインダーどうしを結ぶ白黒交互の点線（**タイミングパターン**）、内側に散らばる小さな「回」の字（**アライメントパターン**）があります。

**形式情報と型番情報。** 誤り訂正のレベルと、後で説明するマスクの番号を 15 ビットにした**形式情報**が、左上と、右上・左下に分けて 2 か所に書かれています。バージョン 7 以上には、バージョン番号を 18 ビットにした**型番情報**も右上と左下の 2 か所にあります。どちらも、少し壊れても直せる符号になっています。

**データ領域と符号語。** 残りの 1,568 モジュールがデータ領域です。8 モジュールで 1 バイト（**符号語**）を表し、バージョン 7 には 196 個の符号語が入ります。中身はまず URL など本来のデータ、その後ろに**誤り訂正**（リード・ソロモン符号）の符号語が続きます。

**誤り訂正のレベルとブロック。** 誤り訂正の量は 4 段階から選べ、規格の目安で直せる割合は L 約 7%、M 約 15%、Q 約 25%、H 約 30% です。実際には、データはいくつかの**ブロック**に分かれていて、ブロックごとに「誤り訂正の符号語が 2t 個あれば、間違った符号語を t 個まで直せる」というしくみです（バージョン 7 では L が 2 ブロックで t = 10、H が 5 ブロックで t = 13）。どれか 1 つのブロックで t を超えると、その QR は読めません。

**終端（ターミネーター）。** データの最後には「ここで終わり」を表す 0000 の 4 ビットを置き、余った場所は決まった埋め草のバイト（0xEC と 0x11 の繰り返し）で埋めます。読み取りのプログラムは終端を見たらそこで読むのをやめるので、**終端より後ろのビットは中身に関係しません**。ただし誤り訂正の符号語は、その埋め草も含めて計算されています。

**マスク。** 白か黒が長く続かないように、データ領域全体に 8 種類の決まった模様のどれかを重ねて（白黒を反転して）います。どの模様を使ったかは形式情報に書かれていて、読み取りは同じ模様をもう一度重ねて元に戻します。

**線形（XOR で足し算できる）。** リード・ソロモン符号の誤り訂正のビットは、どれも「データのいくつかのビットの排他的論理和（XOR）」で書けます。データのビットを 1 つ変えると、誤り訂正の決まったビットだけがひっくり返る、ということです。だから「このモジュールを黒にしたい」という願いを集めると、0 と 1 の連立方程式になり、ガウスの消去法で解けます。

**デコーダー。** 画像から QR コードを探して中身の文字列に戻すプログラムです。今回は C で書かれた **zbar**（Linux のディストリビューションによく入っている）と、Java の ZXing を C++ に移した **zxing-cpp** を Python から呼びました。Python はコンパイルせずに実行する言語で、zbar と zxing-cpp はコンパイル済みのライブラリとして配布されているものを使っています。

## 何を試したか

<!-- fig:cursed-qr-art-fig-approaches.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-approaches.svg" alt="Before と After"><figcaption>中央に貼る Before と、自由なビットを解いて描く After</figcaption></figure>
<!-- /fig -->

2026-12-27 に 40C3（ドイツで毎年開かれるハッカーの大会、Chaos Communication Congress）で行われた講演「[youre telling me a QR coded this?](https://media.ccc.de/v/40c3-2813-youre-telling-me-a-qr-coded-this)」（約 39 分、CC BY 4.0、[Lobsters の議論](https://lobste.rs/s/wqjixk/youre_telling_me_qr_coded_this)）は、企業ロゴを真ん中に載せた程度ではない「呪われた」見た目なのに読める QR アートの作り方を、QR のしくみから説明するものです。講演者が公開している QR 作成ツールには、データのモジュールを直接描く、終端を差し込む（injectNull）、誤り訂正に直させる場所を指定する、といった操作が並んでいます。Lobsters では、QR に画像を埋め込む既存の手法（QArt）の裏にある数学の話も出ていました。

**12/16 の記事との違い。** 12/16 の記事は、印刷した後の**偶然の傷**（擦り傷、ぼかし、斜めからの撮影）に、誤り訂正 L の長い URL と H の短い URL がどこまで耐えるかを、jsQR と ZXing JS で比べました。今回は逆に、印刷の前に**わざと絵を描く**側の話です。傷のシミュレーションはせず、きれいな画像のまま、(1) どの部位なら崩しても読めるか、(2) 誤り訂正のレベルごとにどれだけ絵が入るか、(3) 絵を入れた後にどれだけ余力が残るか、を数えました。デコーダーも zbar と zxing-cpp に替えています。

| | 中身 |
|---|---|
| Before | ふつうの QR（マスクは一般的な QR ライブラリ segno の選び方）の、データ領域の中央の円に絵を貼る。読めなくなるまで円を広げ、読めた最後の円で測る。いわゆるロゴを載せるやり方で、絵の分の間違いはすべて誤り訂正が直す |
| After 1（pad） | URL を終端で閉じ、その後ろのビット（ふつうは埋め草）を、マスクを打ち消したうえで絵に合わせる。誤り訂正は計算し直すので、間違いは 0 個。ただし絵に合わせられるのは、埋め草が置かれる場所のモジュールだけ |
| After 2（qart） | 同じ自由なビットを未知数にして、「このモジュールを絵と同じ色に」という式を顔の中心に近い順に積み、ガウスの消去法で解く。誤り訂正の符号語のモジュールも狙えるので、絵を好きな場所に寄せられる。間違いは 0 個 |
| After 3（qart＋誤り訂正） | qart の後、ブロックごとに、絵といちばん食い違う符号語を t/2 個、または t 個だけ絵で上書きする |
| 対照 | 同じく t+1 個上書きする。理屈どおりなら、どのデコーダーでも読めないはず |

URL は `https://example.com/qr-art/00` 〜 `19` の 20 個（どれも 29 バイト、example.com は説明用に予約されたドメイン）です。絵は 45×45 の顔（輪郭の円、2 つの目、口）を円の組み合わせで描いたもので、外部の画像は使っていません。

<figure class="diagram"><img src="../../media/cursed-qr-art-chart-layout.svg" alt="45×45 のマス目を部位ごとに色分けした図。3 隅のファインダー、点線のタイミング、6 つのアライメント、形式情報と型番情報、データ領域は URL（青、248 モジュール）、終端の後ろ（緑、1,000 モジュール）、誤り訂正（橙、320 モジュール）"><figcaption>今回の QR（バージョン 7、誤り訂正 L、29 バイトの URL）の部位。緑の 1,000 モジュールは、読み取りが無視する「終端の後ろ」</figcaption></figure>

## なぜ選んだか

この日の候補の中で、サンドボックスの中だけで、数で確かめられるものだったからです。QR を作るのも読むのも手元の画像で済み、カメラも GPU も、どこかのサイトへの接続もいりません。

12/16 に QR の記事を書いたばかりなので、同じことを繰り返さないかを最初に確かめました。あちらは「傷に強い QR はどれか」で、今回は「絵を描ける場所はどこで、どれだけか」です。誤り訂正のレベルの効き方も逆になると予想しました。傷に対しては H が強いのに対し、自由なビットで絵を描くなら、データの容量が大きい L のほうが描ける量が多いはずだからです。

評価指標は、手順書（triage）の案「破損率ごとの読み取り成功率」から、絵の話に合うように変えました。(1) 顔の円（半径 19 モジュール）の中のデータモジュール 972 個のうち、絵と同じ色になった割合（でたらめなら約 50%）、(2) zbar と zxing-cpp で読めたか、(3) 仕上がった QR に、あと何個ランダムな反転を足しても読めるか（余力）、(4) 部位ごとに 10〜100% を反転したときに読めた割合、(5) 1 枚あたりのデコード時間、です。違う文字列を返す誤読も数えました。

## 環境（サンドボックス）

すべて `uv run digest term cursed-qr-art` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64、Python 3.12.3）。Apple Silicon の Mac 上の Docker Desktop の仮想マシンの中です。
- 読み取り: zbar 0.23.93（Ubuntu 24.04 の `libzbar0t64` 0.23.93-4build3）を pyzbar 0.1.9 から、zxing-cpp 3.2.3 を Python の公式 wheel から。どちらもライブラリの既定の設定で呼んでいます（zxing-cpp は回転・縮小・白黒反転も試す設定が既定で有効）。
- 作る側: QR の部位、符号語、ブロック、ビットを 1 つずつ扱える必要があったので、バージョン 7 のバイトモード専用のエンコーダーを自分で書きました（`lab/qr.py`）。健全性チェックで、segno 1.6.6 が作る QR と 4 レベル × 8 マスクのすべてで 1 モジュールも違わないことを確かめています。数値計算に numpy 2.6.0。
- 画像: 1 モジュール 5 px、周りに 4 モジュールの白い余白、265 px 四方のきれいな画像です。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 開けたのは取得の段階（`fetch.sh`）だけで、実験の手順はすべて `--network none` です。
- 安全性の確認: 実行前に講演のページと作成ツールのページを読み、扱うのが自分で作った example.com の QR だけで、他人のシステムに触れないことを確かめました（スライドのページは 10 MB を超えていて取得していません）。Python の部品は `--only-binary :all: --require-hashes --no-deps` で、ビルドもインストール時のスクリプトも動かさず、SHA-256 で固定しました。libzbar は Ubuntu の公式アーカイブの .deb を、パッケージ一覧の SHA-256 で確かめてから `dpkg-deb -x` で展開しただけで、インストールのスクリプトは動かしていません。

## コードの Before / After

<!-- fig:cursed-qr-art-fig-before-method.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-before-method.svg" alt="Before の測り方"><figcaption>Before は絵を貼る円を広げ、読めた最後の円で測る</figcaption></figure>
<!-- /fig -->

<!-- fig:cursed-qr-art-fig-after-method.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-after-method.svg" alt="After の解き方"><figcaption>After は顔の中心に近い順に式を足し、消去法で解く</figcaption></figure>
<!-- /fig -->

Before は、データ領域のうち中心からの距離が半径以下のモジュールを、絵の色で上書きするだけです。After（qart）は、モジュールを中心に近い順に見て、そのモジュールの色を決める式（自由なビットの XOR）を、ブロックごとの消去法に足していきます。式が前の式と独立なら採用、従属なら（もう色が決まっているので）飛ばします。自由なビットの数だけ式が集まったブロックは、それ以上狙えません。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def logo(base: np.ndarray, radius: float) -&gt; np.ndarray:
    M = base.copy()
    sel = DATA &amp; (DIST &lt;= radius)
    M[sel] = PIC[sel]
    return M


RADII = [x / 2 for x in range(0, 66)]  # 0 .. 32.5 modules, past the corners of the data area</code></pre></div>
<div class="compare-after"><pre><code class="language-python">    controlled = 0
    for rc in PRIORITY:
        i = pos[rc]
        blk, j, bit, _ = info[i]
        B = per_block[blk]
        if len(B[&quot;basis&quot;]) == B[&quot;full&quot;]:
            continue
        p = j * 8 + bit
        v = B[&quot;rows&quot;][p]
        val = int(PIC[rc]) ^ int(MK[rc]) ^ int(B[&quot;const&quot;][p])
        while v:
            h = v.bit_length() - 1
            if h in B[&quot;basis&quot;]:
                bv, bval = B[&quot;basis&quot;][h]
                v ^= bv
                val ^= bval
            else:
                B[&quot;basis&quot;][h] = (v, val)
                controlled += 1
                break</code></pre></div>
<figcaption>Before: lab/art.py の logo()。After: 同じファイルの build() の中心部分。v は「このモジュールの色を決める自由なビットの組」を 1 つの整数のビットで表したもの、val は絵の色・マスク・自由なビットが 0 のときの色の XOR</figcaption>
</figure>

After 3 は、qart で作った QR に対して、ブロックごとに「絵と違うモジュールがいちばん多い符号語」から順に k 個を、絵の色で上書きします（`lab/art.py` の `spend_ec()`）。k = t なら、ちょうど直せる限界まで誤り訂正を使うことになります。

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（0.7 秒を超える待ちは早送りして、画面下に実時間を出しています）。Before は 4 手順（版の確認 → 健全性チェック → 絵を貼る円を広げる → 余力）、After は 7 手順（版の確認 → 部位の地図 → pad・qart・誤り訂正・対照 → 余力 → デコード時間 → 記事用の画像 → Before と並べる）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/cursed-qr-art-term-before.mp4" poster="../../media/cursed-qr-art-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/cursed-qr-art-term-after.mp4" poster="../../media/cursed-qr-art-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 33 秒）、右が After（約 55 秒）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 3 分 13 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（Before の picture shown の列、After の L の qart の行と control t+1 の行、余力の表の qart+ec100 の 0 など）を見ればよいかを重ねています。ナレーションが長い場面では録画を止めて待っています。

<video controls preload="metadata" src="../../media/cursed-qr-art-demo.mp4" poster="../../media/cursed-qr-art-demo.jpg" width="100%"></video>

測定の前に、作業そのものが正しいかを確かめる手順を入れました。自作のエンコーダーが segno と一致すること、部位ごとのモジュール数が規格どおりであること、どのブロックも誤り訂正の検算（シンドローム）が 0 になること、絵なしの QR 80 枚（20 URL × 4 レベル）が両方のデコーダーで正しく読めること、白紙からは何も読めないこと、別の URL の QR を「違う」と判定できること、qart が自由なビットをすべて使い切り、それでも正しい QR になること、そして各ブロックにちょうど t 個の間違いを入れても読めること。どれかが崩れると `SANITY FAIL` を出して終了コード 1 で止まります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 bench.py sanity
ok    our encoder == segno 1.6.6, 4 EC levels x 8 masks: 0 modules differ
ok    layout of version 7: {&#x27;finder&#x27;: 147, &#x27;separator&#x27;: 45, &#x27;format-a&#x27;: 15, &#x27;data&#x27;: 1568, &#x27;version-a&#x27;: 18, &#x27;alignment&#x27;: 150, &#x27;timing&#x27;: 48, &#x27;format-b&#x27;: 15, &#x27;version-b&#x27;: 18, &#x27;dark&#x27;: 1}
ok    every Reed-Solomon block has zero syndromes (0 non-zero)
ok    clean codes: 80/80 (20 payloads x 4 EC) read exactly by zbar and zxing-cpp
ok    blank image: nothing read
ok    another payload is reported as a mismatch (-1)
ok    qart L: 1000/1000 free bits steered, valid RS (0 bad syndromes), read by both
ok    qart M: 744/744 free bits steered, valid RS (0 bad syndromes), read by both
ok    qart Q: 456/456 free bits steered, valid RS (0 bad syndromes), read by both
ok    qart H: 280/280 free bits steered, valid RS (0 bad syndromes), read by both
ok    L: t=10 wrong codewords in each of 2 blocks still read by both
ok    M: t=9 wrong codewords in each of 4 blocks still read by both
ok    Q: t=9 wrong codewords in each of 6 blocks still read by both
ok    H: t=13 wrong codewords in each of 5 blocks still read by both
sanity: OK
[exit 0 · 0.81 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 bench.py compare /work/out/lab/results/before/logo.json results/after/art.json /work/out/lab/results/before/margin.json results/after/margin.json
share of the smiley&#x27;s data modules shown (median of 20 payloads); both = read by zbar and zxing-cpp
EC   Before: logo  best mask    pad   qart  +ec t/2  +ec t  t+1 read
L           55.0%      57.0%  87.1%  94.5%    96.3%  96.8%      0/20
M           60.4%      60.2%  74.7%  87.4%    89.5%  91.2%      0/20
Q           68.5%      67.7%  67.7%  74.5%    80.7%  87.2%      0/20
H           69.0%      73.7%  57.9%  63.8%    75.4%  85.1%      0/20

extra random flips survived (median, worse of the two readers)
EC        clean        logo         pad        qart   qart+ec50  qart+ec100
L            16           5          16          16           8           0
M            24           2          24          24          12           0
Q            32           2          32          32          24           0
H            48           8          56          48          24           0
[exit 0 · 0.24 s]</code></pre></div>
<figcaption>Before 側: 健全性チェック。After 側: 最後の手順で Before と並べた表。上が絵の出た割合、下が余力（あと何個の反転まで読めたか）</figcaption>
</figure>

## 結果の Before / After

### 見た目

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><img src="../../media/cursed-qr-art-code-H-logo.png" alt="誤り訂正 H のふつうの QR の中央に、顔の目と鼻のあたりだけが貼られている。輪郭の円や口はほとんど見えない"></div>
<div class="compare-after"><img src="../../media/cursed-qr-art-code-L-qart.png" alt="誤り訂正 L の QR に、輪郭の円、2 つの目、口の顔がはっきり出ている。右下と下の端には URL の部分の模様が残る"></div>
<figcaption>URL 00 の QR。Before: 誤り訂正 H のふつうの QR に、読める限界の半径 11 モジュールまで絵を貼ったもの（顔の円の中で絵と一致 69%）。After: 誤り訂正 L で、終端の後ろの 1,000 ビットを連立方程式で解いたもの（95%、誤り訂正は 1 つも使っていない）。どちらも zbar と zxing-cpp で読める</figcaption>
</figure>

<figure class="diagram"><img src="../../media/cursed-qr-art-chart-samples.svg" alt="4 行 5 列の QR の縮小画像。行は誤り訂正 L・M・Q・H、列は絵なし、Before（貼る）、終端の後ろ、qart、qart＋誤り訂正 t。L の qart と qart＋誤り訂正は顔がはっきり見え、H では誤り訂正を使った列でやっと顔が見える。20 枚すべて両方のデコーダーで読めた"><figcaption>同じ URL（00）と同じ顔で作った 20 枚。下の数字は顔の円の中で絵と一致した割合。Z = zbar、X = zxing-cpp</figcaption></figure>

L の行では、終端の後ろを使う 2 つの列で顔がはっきり出ます。H の行では、自由なビットが少ないので qart でもまだら（64%）で、誤り訂正を t 個使った列でやっと顔になります（85%）。

### 絵がどれだけ出たか

<!-- fig:cursed-qr-art-fig-art-result.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-art-result.svg" alt="絵の出た割合"><figcaption>貼る方法は H が最良、解いて描く方法は L が最良</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/cursed-qr-art-chart-art.svg" alt="誤り訂正 L・M・Q・H の 4 行の点グラフ。Before（中央に貼る）は 55.0・60.4・68.5・69.0%、pad は 87.1・74.7・67.7・57.9%、qart は 94.5・87.4・74.5・63.8%、qart＋誤り訂正 t は 96.8・91.2・87.2・85.1%"><figcaption>顔の円の中のデータモジュール（972 個）のうち、絵と同じ色になった割合。20 個の URL の中央値</figcaption></figure>

| 誤り訂正 | 自由なビット | Before: 貼る | pad | qart | qart＋t/2 | qart＋t | 対照 t+1 で読めた数 |
|---|---|---|---|---|---|---|---|
| L（t = 10、2 ブロック） | 1,000 | 55.0% | 87.1% | **94.5%** | 96.3% | 96.8% | 0 / 20 |
| M（t = 9、4 ブロック） | 744 | 60.4% | 74.7% | 87.4% | 89.5% | 91.2% | 0 / 20 |
| Q（t = 9、6 ブロック） | 456 | 68.5% | 67.7% | 74.5% | 80.7% | 87.2% | 0 / 20 |
| H（t = 13、5 ブロック） | 280 | **69.0%** | 57.9% | 63.8% | 75.4% | 85.1% | 0 / 20 |

（20 個の URL の中央値。最小〜最大の幅は、Before で最大 8.2 ポイント（H の 62.2〜70.4%）、qart で 3.1 ポイント以内。対照以外の 320 枚はすべて zbar と zxing-cpp の両方で読め、誤読は 0 件。`after/art.json`、`before/logo.json`）

- **Before は誤り訂正が強いほど絵が入り、After は逆に弱いほど絵が入りました。** Before の最良は H の 69.0%（読める限界の半径は 11 モジュール）、After（qart）の最良は L の 94.5% です。L は誤り訂正が少ない分、データの容量が大きく、29 バイトの URL の後ろに 1,000 ビットの自由が残ります。H では 280 ビットしか残りません。
- **qart は pad より、どのレベルでも 5.9〜12.7 ポイント多く絵を出しました**（自由なビットの数は同じ）。pad は埋め草が置かれる場所でしか絵に合わせられませんが、qart は同じ数の自由を、顔の円の中の、誤り訂正の符号語も含むモジュールに振り向けられるからです。
- **誤り訂正を t 個まで使うと、どのレベルでも 85% 以上になりました。** H では t = 13 と多いので伸びが大きく（63.8% → 85.1%）、L では伸びが小さい（94.5% → 96.8%）。
- **t+1 個の対照は、4 レベル × 20 枚のどれも、どちらのデコーダーでも読めませんでした。** 間違った文字列を返すこともありませんでした。限界は理屈どおり「ブロックごとに t 個」で、2 つのデコーダーで同じでした。
- **マスクを 8 通りから選んでも、Before はあまり伸びません。** 読める半径がいちばん大きくなるマスクを選ぶと、H で 69.0% → 73.7%、L で 55.0% → 57.0%。M（60.4% → 60.2%）と Q（68.5% → 67.7%）はわずかに下がりました（絵の一致ではなく、読める半径を優先して選んだため）。
- 絵を貼る Before では、2 つのデコーダーが読めなくなる半径は 80 通り（20 URL × 4 レベル）すべてで同じでした。データ領域の絵では、限界を決めるのはデコーダーではなく誤り訂正の数です。

### 絵を入れた後の余力

<!-- fig:cursed-qr-art-fig-margin.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-margin.svg" alt="絵を入れた後の余力"><figcaption>誤り訂正を使わない qart は、絵なしと同じ余力が残る</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/cursed-qr-art-chart-margin.svg" alt="4 行の点グラフ。絵なしの QR は 16・24・32・48 個、Before は 5・2・2・8 個、pad は 16・24・32・56 個、qart は 16・24・32・48 個、qart＋誤り訂正 t はどのレベルでも 0 個"><figcaption>仕上がった QR に、データ領域のランダムなモジュールの反転をあと何個足しても読めたか（20 シードの中央値、2 つのデコーダーの悪いほう）</figcaption></figure>

| 誤り訂正 | 絵なし | Before: 貼る | pad | qart | qart＋t/2 | qart＋t |
|---|---|---|---|---|---|---|
| L | 16 | 5（0〜8） | 16 | **16**（16〜16） | 8 | **0**（0〜2） |
| M | 24 | 2（0〜8） | 24 | 24 | 12 | 0 |
| Q | 32 | 2（0〜6） | 32 | 32 | 24 | 0 |
| H | 48 | 8（1〜16） | 56 | 48 | 24 | 0 |

（反転の数は 0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128 の段階で増やし、初めて読めなくなる前の段階を数えた。zbar と zxing-cpp は全条件で同じ中央値だった。`before/margin.json`、`after/margin.json`）

- **qart と pad は、絵なしの QR と同じだけ余力が残りました。** 誤り訂正を 1 つも使っていないので当然ですが、「L で 94.5% の絵」と「絵なしの L」が、あとからの傷に対して同じ強さだということです。
- **Before と、誤り訂正を t 個使った After は、余力がほとんどありません。** Before は中央値で 2〜8 個、qart＋t は 0 個（20 枚の最大でも 2 個）でした。画面上できれいに読めても、印刷のにじみや汚れが少し加われば読めなくなる、ということです。t/2 個にとどめると、余力は絵なしの半分〜4 分の 3 が残りました（L 8 個、M 12 個、Q 24 個、H 24 個）。

### どの部位なら崩してよいか

<!-- fig:cursed-qr-art-fig-regions.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-regions.svg" alt="崩してよい部位"><figcaption>部位ごとの崩しやすさ。2 つのデコーダーで答えが違う部位がある</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/cursed-qr-art-chart-regions.svg" alt="15 行 × 4 列 × 2 デコーダーの表。タイミングパターンと型番情報の片方と常に黒の 1 マスは 100% 反転しても両方で読める。アライメントパターンは zxing-cpp だけが 100% 反転でも読める。形式情報は左上の写しを全部反転すると読めず、右上・左下の写しは全部反転しても読める。ファインダーは 10% でも zxing-cpp は読めない。データ領域は 10% でも読めない"><figcaption>誤り訂正 M で、1 つの部位だけを反転したときに読めた割合（%）。10〜50% は反転するモジュールを変えた 20 シード、100% は 1 通り</figcaption></figure>

ここは 2 つのデコーダーの違いがはっきり出た部分です。4 つのレベルで傾向は同じでした（`after/regions.json`）。

- **タイミングパターンは、全部反転しても 4 レベルとも両方で読めました。** 白黒交互の点線は、絵の線で塗りつぶしてもかまわないということです。
- **アライメントパターンは、zxing-cpp は全部反転しても読み、zbar は読めませんでした**（zbar は 25% 反転で 35〜60%、全部で 0%）。zxing-cpp で読めるからといってアライメントを絵にすると、zbar では読めない QR になります。
- **ファインダーパターンは、どちらにとっても譲れない部分です。** 147 モジュールのうち 10% を反転しただけで、zxing-cpp は 4 レベルとも 20 枚中 0 枚、zbar も 25〜60% しか読めませんでした。白い枠（セパレーター）も、zxing-cpp は 10% で 20〜80% に落ちます。
- **形式情報には非対称がありました。** 左上の写しを全部反転すると両方とも読めず、右上・左下の写しを全部反転しても両方とも読めました。形式情報の 15 ビットを全部反転すると、別の正しい形式情報（レベルの 2 ビットとマスクの 3 ビットがすべて反転したもの）になります（32 通りすべてで計算して確かめました）。読み取りは「壊れた形式情報」ではなく「正しいが別の設定」を受け取るわけです。そのうえで 2 つのデコーダーが左上の写しを先に信じるためと考えられます（この部分はデコーダーのソースを読んで確かめてはいません）。形式情報と型番情報は、片方の写しなら全部を絵にでき、両方を半分崩すと読めませんでした。
- **データ領域は、そのまま描くと 10% でも読めません。** 誤り訂正 L で終端の後ろの 1,000 モジュールの 10%（100 個）を反転すると、どちらのデコーダーでも 0%。描くなら、After のように誤り訂正を計算し直す必要があります。
- 全体を白黒反転した QR（暗い地に明るいモジュール）は zxing-cpp だけが読み、zbar は読みませんでした。左右を鏡に映した QR は両方が読みました。

### デコード時間

| 画像 | zbar | zxing-cpp |
|---|---|---|
| 絵なし L / H | 0.62 / 0.60 ms | 0.08 / 0.09 ms |
| Before 限界 L / H | 0.60 / 0.60 ms | 0.09 / 0.18 ms |
| qart＋t L / H | 0.55 / 0.59 ms | 0.08 / 0.11 ms |

（URL 00、5 回の空回しの後 30 回の中央値、`after/timing.json`）どの画像も 1 ミリ秒未満で、絵を入れても遅くはなりませんでした。265 px の小さな画像なので、この差は実用上の意味はほとんどありません。

## 計測の方法と、数字が示すこと・示さないこと

- **方法（絵）**: 20 個の URL × 4 レベルで、Before は半径 0〜32.5 モジュールを 0.5 刻みで広げ、両方のデコーダーで読めた最後の半径の QR を測りました（マスクは segno の選び方と、8 通りから最良の 2 種類）。After は pad、qart、qart＋t/2、qart＋t、対照 t+1 の 5 種類です。絵の一致は、顔の円（中心から半径 19 モジュール）の中のデータモジュール 972 個で数えました。機能パターンには絵を描いていません。
- **方法（余力）**: 仕上がった QR のデータ領域から、シードで決めたランダムな順にモジュールを反転していき、各段階で読めるかを確かめました。
- **方法（部位）**: URL 00 の QR で、1 つの部位のモジュールを 10・25・50・100% だけ反転しました。どのモジュールを選ぶかは 20 シードで変えています。
- **健全性チェックと対照**: 上に書いたとおりです。t 個の間違いは読めて、t+1 個は 80 枚すべて読めない、という境目が理屈どおりに出たことが、測り方が正しい一番の確認になっています。
- **繰り返し**: 合否と一致の割合はシードで決まるので、実行のたびに同じ値になります（絵の一致と部位の表は、開発中の試しの実行と本番の実行で同じ値でした。余力は段階を細かくしてから 1 回だけ測っています）。時間だけは実行ごとに揺れます。
- **示すこと**: バージョン 7 の QR に絵を入れるとき、ふつうの QR に絵を貼る方法では誤り訂正 H でも絵と一致するのは顔の 7 割ほどで、余力もほとんど残らない。終端の後ろのビットを解いて描く方法なら、誤り訂正 L で 9 割を超え、余力は絵なしと同じ。誤り訂正の予算を使えばさらに絵は増えるが、使った分だけ余力が減り、限界の t を 1 つでも超えると読めない。部位では、タイミングパターン、形式情報・型番情報の片方の写し、常に黒の 1 マスは両方のデコーダーで崩してよく、アライメントパターンは zxing-cpp だけが無視する。
- **示さないこと**: 印刷、カメラ、ぼかし、斜めの撮影は試していません（それは 12/16 の記事の範囲です）。スマホの読み取りアプリ（iOS のカメラや、講演で勧められていた Android の Binary Eye など）も試していません。絵は 1 種類、URL は 29 バイト、バージョンは 7 だけで、絵の一致の割合は「顔の円の中」という自分で決めた範囲の値です。Before は中央に円で貼るやり方で、絵のどこから貼るかを工夫すれば数字は変わります。ただし誤り訂正の予算を超えられない点は変わりません。講演のスライドは取得できなかったので、講演の手法そのものを再現したかどうかは確かめていません。ここで試したのは、講演のツールにある「終端を差し込む」「誤り訂正に直させる」という考え方と、議論で触れられていた QArt の考え方です。

## まとめ

<!-- fig:cursed-qr-art-fig-summary.svg -->
<figure class="diagram"><img src="../../media/cursed-qr-art-fig-summary.svg" alt="まとめ"><figcaption>分かったことと、まだ試していないこと</figcaption></figure>
<!-- /fig -->

- 同じ 45×45 の QR と同じ顔の絵で、ふつうの QR の中央に絵を貼る Before は、誤り訂正 H で顔の 69.0% まで。URL の終端の後ろのビットを連立方程式で解く After は、誤り訂正 L で 94.5%、しかも誤り訂正を使わないので余力は絵なしの QR と同じ（16 個の反転まで読める）でした。
- 絵の量で見ると、誤り訂正のレベルの効き方は Before と After で逆でした。貼るなら H、描くなら L です。
- 誤り訂正を限界 t まで使うと絵は 85〜97% まで増えますが、余力は 0 になります。t+1 個にすると、80 枚すべてが zbar でも zxing-cpp でも読めなくなりました。誤読は一度もありませんでした。
- 機能パターンでは、タイミングパターンは全部を絵にしても両方で読め、アライメントパターンは zxing-cpp だけが無視し、ファインダーパターンは 10% の反転でも zxing-cpp が読めなくなりました。1 つのデコーダーで読めた QR アートが、別のデコーダーでも読めるとは限りません。
- おまけ: 比較に使った segno 1.6.6 は、データがちょうどバイトの境目で終わるとき（バイトモードでは毎回）、終端の後ろに 0x00 を 1 バイト余分に入れていました。終端の後ろなので読み取りには影響しません。

## 再現方法

```sh
uv run digest term cursed-qr-art      # 部品の取得（ネットワークあり）→ 実験（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/cursed-qr-art/lab/results/before/logo.json     # Before: URL・レベル・マスクごとの限界の半径と絵の一致
cat sandbox/out/cursed-qr-art/lab/results/after/art.json       # After: pad / qart / 誤り訂正 / 対照の一致と合否
cat sandbox/out/cursed-qr-art/lab/results/after/regions.json   # 部位ごとの反転と合否
cat sandbox/out/cursed-qr-art/lab/results/after/margin.json    # 余力（before/margin.json に絵なしと Before）
```

QR のエンコーダーは `experiments/cursed-qr-art/lab/qr.py`、絵の入れ方は `lab/art.py`、手順は `steps.toml`、部品の取得は `fetch.sh` にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
