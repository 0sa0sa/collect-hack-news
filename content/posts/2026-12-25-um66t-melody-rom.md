+++
title = "UM66T のメロディ ROM を計算し直して鳴らした: セントの表は合い、start 列は 1 つの LFSR で説明できた"
date = 2026-12-25
tags = ["um66t", "lfsr", "audio", "retro", "python", "hands-on"]
summary = "Hacker News のクリスマスのスレッドに載った、メロディ IC「UM66T」の ROM の「再構成」を、保存した投稿 1 件だけから確かめた。32768/N から計算し直したセントのずれは、投稿の表と最大 0.042 セントの差で一致し、C6 の +17.3 セントも再現した。N は 11 音すべてで目標にいちばん近い整数で、C6 のずれは整数で割る方式の限界だった。表の start 列は、7 ビット LFSR 2032 通りのうち 1 つの回路（とその左右反転）だけで説明でき、入れ替えた表 10000 通りは 1 つも合わなかった。旋律は、Jingle Bells が楽譜と音名で 7.7%（2 手）、We Wish You a Merry Christmas は 41.7%（10 手）違い、コメントの「2 音目の長さが違う」も再現した。"
video = "um66t-melody-rom-explainer.mp4"
poster = "um66t-melody-rom-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:um66t-melody-rom-fig-chip-and-rom.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-chip-and-rom.svg" alt="メロディICとロム"><figcaption>UM66T の中のロムと、6 ビットの語の読み方</figcaption></figure>
<!-- /fig -->

<!-- fig:um66t-melody-rom-fig-freq-and-cents.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-freq-and-cents.svg" alt="周波数とセント"><figcaption>32768 Hz を N で割って音を作り、ずれをセントで測る</figcaption></figure>
<!-- /fig -->

この記事は、プログラムを少し書いたことがある人なら読めるように書いています。電子工作や音律に詳しい人は「何を試したか」まで飛ばしてください。

**UM66T。** 1980 年代からある、足が 3 本しかない小さなメロディ IC です。電池をつなぐだけでクリスマスの曲などを鳴らし、音の出るカードやおもちゃに使われてきました。中には、曲のデータを焼き込んだ ROM と、音を作る回路が入っています。

**ROM とビットと語。** ROM（読み出し専用メモリ）は、作るときに中身を決めて、あとは読むだけのメモリです。中身は 0 と 1（ビット）の並びで、決まった本数ずつまとめて「語」として読みます。今回の投稿では 1 語が 6 ビットで、上の 4 ビットが音の高さの番号（音コード）、下の 2 ビットが長さ（00 = 8 分音符、01 = 4 分音符、10 = 2 分音符）です。

**音名と周波数。** 音の高さは、1 秒間に空気が振動する回数（周波数、単位 Hz）で決まります。音名の後ろの数字はオクターブで、A4（ピアノの真ん中あたりのラ）が 440 Hz、1 オクターブ上がると周波数は 2 倍です。今回の音は G4（約 392 Hz）から C6（約 1047 Hz）までの 11 個です。

**平均律とセント。** いまの楽器のふつうの調律（平均律）では、1 オクターブを 12 の半音に、周波数の比が等しくなるように分けます。ずれの大きさは「セント」で表し、半音 1 つが 100 セントです。周波数 f と正しい周波数 f₀ のずれは 1200 × log₂(f / f₀) セントです。+17 セントは半音の 6 分の 1 ほど高いということで、耳のよい人なら単音でも気づくかもしれない程度です。

**分周。** 小さなチップは、決まった速さの時計（クロック）を持っています。投稿によると UM66T のクロックは 32768 Hz で、その刻みを N 回数えるたびに出力を 1 往復させれば、周波数は 32768 / N Hz になります。N は整数なので、出せる周波数はとびとびです。

**LFSR。** 線形帰還シフトレジスタの略で、ビットの列を 1 刻みごとに 1 つずらし、空いた端に「決まった位置のビットの XOR（排他的論理和: 1 の個数が奇数なら 1）」を入れる回路です。状態は決まった順に巡るので、「この状態から始めて、あの状態に着くまで」を数えれば、足し算の回路なしでカウンタとして使えます。7 ビットなら、うまく位置を選ぶと 0 以外の 127 状態をすべて巡ります（最大長）。投稿の表の start 列は、各音でこのレジスタに最初に入れる 7 ビットの値です。

**FFT。** 波形を、どの周波数がどれだけ含まれるかに分解する計算（高速フーリエ変換）です。いちばん強い山の位置から、音の高さを測れます。

**編集距離。** 2 つの列を同じにするのに必要な、1 個の挿入・削除・置き換えの最小回数です。ここでは「ROM から読んだ音の列」と「楽譜の音の列」の違いを数えるのに使いました。

**Python。** 今回の計算はすべて Python で書きました。Python はインタプリタ言語なので、コンパイルせずに `python3` でソースをそのまま実行します。FFT には数値計算ライブラリの numpy を使いました。

**パブリックドメイン。** 著作権が切れたか、もともとない作品です。Jingle Bells（1857 年）と We Wish You a Merry Christmas（イングランドの伝承曲）はこれに当たります。投稿の 2 曲目の Santa Claus Is Coming to Town は 1934 年の曲で、多くの国でまだ著作権が残っているので、楽譜を書き写すことも音を鳴らすこともしていません。

**なぜ気にするのか。** 古いチップの「中身」と称するデータは、ネットに出回るうちに、本物の読み出しなのか、誰かが曲から逆に作ったものなのか、分からなくなりがちです。数字が自分の中で矛盾していないか、手元の計算だけで確かめられる部分は確かめておくと、どこまで信じてよいかの目安になります。

## 何を試したか

<!-- fig:um66t-melody-rom-fig-how-checked.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-how-checked.svg" alt="投稿をどう確かめたか"><figcaption>表を読むだけの Before と、計算し直す After の 4 手順</figcaption></figure>
<!-- /fig -->

2026-12-24 に Hacker News に立った [Tell HN: Merry Christmas](https://news.ycombinator.com/item?id=51039205) の本文には、UM66T のメロディ ROM の書き出しが載っています。本文自身が「reconstruction（再構成）」と書いていて、出典として「Reverse-engineering a tiny 1980s chip that plays Christmas tunes」という解析記事を挙げています。本文の主張は次のとおりです。

1. ROM は 6 ビットの語 64 個。先頭と末尾が開始とループの印で、その間に Jingle Bells、Santa Claus Is Coming to Town、We Wish You a Merry Christmas の 3 曲が並ぶ。
2. 音階 ROM は 11 行。各音で LFSR を N 回シフトし、周波数は 32768 / N。平均律からのずれがいちばん大きいのは C6 の +17.3 セント。
3. 各行に、LFSR に入れる 7 ビットの start 値がある。

スレッドのコメントでは、2 曲目は跳躍の大きい上昇の型を繰り返しているだけで本物の旋律ではない、3 曲目は 2 音目の長さが違う、という指摘が出ていました。

取ったのは投稿 1 件の本文だけです（Hacker News の公式 API から 1 回保存し、以後はその写しだけを読みました）。解析記事そのものも、実物のチップも見ていません。

- **Before**: 投稿に書かれたとおりに読む。2 つの表を読み取り、各語のラベル（「E5 eighth」など）が、その語のビットから読める内容と一致するかを確かめ、主張を並べる。
- **After**: 自分で計算し、鳴らして、比べる。32768 / N とセントを計算し直す。start 列が 1 つの LFSR で説明できるかを総当たりで調べる。その LFSR を 1 刻みずつ動かして音を作り、FFT で周波数を測る。復元した旋律を、パブリックドメインの楽譜と編集距離で比べる。

指標は 4 つです。

1. 計算し直したセントと投稿の表の差の最大値（セント）。C6 の約 17 セントが再現するか。
2. start 列に合う 7 ビット LFSR の数（2032 通り中）と、start 値を別の音に入れ替えた対照の表で合った数（10000 通り中）。
3. LFSR を動かして作った波形を FFT で測った周波数と、32768 / N の差（Hz）。
4. 曲ごとの、楽譜との編集距離を楽譜の音の数で割った割合（音名だけ／音名と長さ）。

## なぜ選んだか

この日の収集データで、このスレッドの fit スコアは 0.5、97 件中 41 位で、関心のあるトピックとは一致していませんでした。選んだのは、自動選別（triage v2）が「手元の計算だけで検算できる」として実行候補に挙げたからです。

確かめたかったのは、ネットに出回る「チップの中身」がどこまで信用できるかです。本文は数字が具体的で、セントの表は電卓で検算できます。コメントの指摘も、楽譜と並べれば数にできます。

指標は triage の案（セントの差・FFT・編集距離）に、2 の「start 列に合う LFSR があるか」を足しました。セントの表は 32768 / N から誰でも計算できるので、合っていても「再構成が実物どおり」の証拠にはなりません。start 列は、本当に 1 つの回路から来た値なら、すべての行が同じ規則に従っているはずで、適当に書いた数字ならまず合いません。表が作り物かどうかを見るには、こちらのほうが効くと考えました。逆に 3 の FFT は、自分で作った波形を自分で測るだけなので、計算の道具が正しく動いていることの確認と位置づけました。

## 環境（サンドボックス）

- Docker コンテナ（Ubuntu 24.04 ベース、aarch64、CPU 2 個、メモリ 2 GB）。隔離は `--cap-drop=ALL` と `--security-opt no-new-privileges` で、ホームディレクトリや認証情報はマウントしていません。
- Python 3.12.3（コンテナに入っていたもの）と numpy 2.3.5。numpy は PyPI の wheel を SHA-256 で固定し、`pip install --require-hashes` で入れました。
- 入力は Hacker News の投稿 51039205 の JSON 1 件です。公式 API（hacker-news.firebaseio.com）から 1 回だけ取って保存し、SHA-256（`01f19fe6…0784`）を `fetch.sh` に固定しました。2 回目以降の取得の段階は、保存した写しのハッシュを確かめるだけです。
- ネットワークを使ったのは取得の段階だけで（投稿と wheel で約 15 MB）、計測の手順はすべて `--network none` で動かしました。外部のプログラムは何も動かしていません。

## 仕組みの Before / After

<!-- fig:um66t-melody-rom-fig-what-is-lfsr.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-what-is-lfsr.svg" alt="LFSRというカウンタ"><figcaption>7 ビットを右へずらし、下 2 ビットの XOR を左端へ戻す</figcaption></figure>
<!-- /fig -->

左は、語のビットから音名と長さを出す関数です。ラベルの文字は使わず、上 4 ビットを音階 ROM の音コードで引き、下 2 ビットを長さにします。Before では、この結果がラベルと一致するかを見ます。右は、7 ビット LFSR を 1 回シフトする関数です。よく使われる 4 つの形（フィボナッチ型とガロア型、右シフトと左シフト）を 1 つにまとめ、帰還の位置（taps、127 通り）と XOR / XNOR を引数にしました。After では、この関数で 2032 通りを総当たりします。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def decode(words: list, scale: list) -&gt; list:
    &quot;&quot;&quot;Melody words -&gt; notes, using only the bits: pitch code = top 4 bits, looked up in the
    scale ROM by its code; duration = low 2 bits.&quot;&quot;&quot;
    by_code = {int(s[&quot;code&quot;], 2): s for s in scale}
    out = []
    for w in words:
        if w[&quot;start&quot;]:
            continue
        p, d = int(w[&quot;bits&quot;][:4], 2), w[&quot;bits&quot;][4:]
        if p not in by_code:
            die(f&quot;w{w[&#x27;i&#x27;]:02d}: pitch code {p} is not in the scale ROM&quot;)
        if d not in DUR:
            die(f&quot;w{w[&#x27;i&#x27;]:02d}: duration bits {d} are not 00/01/10&quot;)
        out.append({&quot;i&quot;: w[&quot;i&quot;], &quot;song&quot;: w[&quot;song&quot;], &quot;code&quot;: p, &quot;note&quot;: by_code[p][&quot;note&quot;], &quot;dur&quot;: DUR[d],
                    &quot;n&quot;: by_code[p][&quot;n&quot;], &quot;start&quot;: by_code[p][&quot;start&quot;],
                    &quot;label_note&quot;: w[&quot;label_note&quot;], &quot;label_dur&quot;: w[&quot;label_dur&quot;]})
    return out</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def nxt(model: str, taps: int, xnor: int, s: int) -&gt; int:
    if model == &quot;fib-right&quot;:
        return (s &gt;&gt; 1) | ((par(s &amp; taps) ^ xnor) &lt;&lt; 6)
    if model == &quot;fib-left&quot;:
        return ((s &lt;&lt; 1) &amp; 127) | (par(s &amp; taps) ^ xnor)
    if model == &quot;gal-right&quot;:
        return ((s &gt;&gt; 1) ^ taps) if (s &amp; 1) ^ xnor else s &gt;&gt; 1
    hi, s = (s &gt;&gt; 6) &amp; 1, (s &lt;&lt; 1) &amp; 127
    return s ^ taps if hi ^ xnor else s</code></pre></div>
<figcaption>左: lab/common.py の decode（語のビットだけから音名と長さを出す。Before で使う）。右: 同じファイルの nxt（7 ビット LFSR を 1 回シフトする。形 4 種を 1 つの関数で表す。After で使う）</figcaption>
</figure>

測る前に 2 つ確かめました。保存した投稿のハッシュが固定した値と同じか。そして、わざと 1 語（w08）のビットだけを書き換えた写しを読ませたとき、ラベルとの食い違いを見つけて止まるか。読み取りを取り違えていれば、ここで分かります。

<figure class="compare" data-labels="保存した投稿,わざと壊した写し">
<div class="compare-before"><pre><code>$ sha256sum /work/cache/hn-51039205.json &amp;&amp; ls /work/cache/py | grep dist-info
01f19fe68d06be3c425882f8a2d60ed6c1a2814cd72c7abe517b3f959dab0784  /work/cache/hn-51039205.json
numpy-2.3.5.dist-info
[exit 0 · 0.002 s]</code></pre></div>
<div class="compare-after"><pre><code>$ sed &#x27;s/w08: 100100/w08: 101000/&#x27; /work/cache/hn-51039205.json &gt; /tmp/broken.json &amp;&amp; UM66T_POST=/tmp/broken.json python3 -I claims.py /tmp/broken-claims.json
SANITY FAIL: 1 words whose bits do not match their label, first w08
[exit 1 · 0.013 s]</code></pre></div>
<figcaption>左: 保存した投稿のハッシュが fetch.sh に固定した値と同じか。右: 確認の手順。w08 のビットだけを書き換えた写しを読ませると、ラベルと合わないことを見つけて終了コード 1 で止まる</figcaption>
</figure>

## ターミナルの Before / After

コンテナで実際に動かした手順の録画です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/um66t-melody-rom-term-before.mp4" poster="../../media/um66t-melody-rom-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/um66t-melody-rom-term-after.mp4" poster="../../media/um66t-melody-rom-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が投稿の表をそのまま読む Before（3 手順）、右が計算し直して比べる After（5 手順）</figcaption>
</figure>

同じ録画を手順ごとに区切り、どの行を見ればよいかをずんだもんが解説する版です。

<video controls preload="metadata" src="../../media/um66t-melody-rom-demo.mp4" poster="../../media/um66t-melody-rom-demo.jpg" width="100%"></video>

## 結果の Before / After

### セントの表は 0.042 セント以内で再現。C6 の +17.3 は整数で割る方式の限界

<!-- fig:um66t-melody-rom-fig-cents-result.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-cents-result.svg" alt="C6のずれは整数の限界"><figcaption>C6 は N=31 で +17.33、N=32 では −37.63 セント</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/um66t-melody-rom-chart-cents.svg" alt="11 音の平均律からのずれ。計算し直した値は G4 -8.41、A4 +11.02、B4 +9.10、C5 -10.37、D5 -6.46、E5 -10.26、F5 -3.14、G5 -8.41、A5 +11.02、B5 +9.10、C6 +17.33 セントで、投稿の値と最大 0.042 セントの差"><figcaption>棒が 32768/N から計算し直したずれ、黒い横線が投稿の表の値。11 音とも重なる</figcaption></figure>

32768 / N を計算し直すと、11 音すべてで投稿の表と一致しました。セントの差は最大 **0.042 セント**、周波数の差は最大 0.043 Hz で、投稿が小数 1 桁に丸めた分の差です。いちばん大きいずれは C6 の **+17.33 セント**で、投稿の +17.3 と同じでした。

さらに、各音で「目標の周波数にいちばん近くなる整数 N」を探すと、**11 音すべて**で投稿の N と同じでした。C6 は N = 31 で +17.33 セント、1 つ増やした N = 32 だと -37.63 セントになります。32768 Hz を整数で割る限り、C6 はこれ以上合わせられません。G4 と G5、A4 と A5、B4 と B5 のずれがそれぞれ同じなのは、N がちょうど半分（84 と 42、74 と 37、66 と 33）だからです。C5 の N = 63 は奇数で半分にできず、C6 は 31 で妥協したので、C5 と C6 だけずれ方が違います。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 -I claims.py results/before/claims.json
melody ROM: 64 words of 6 bits = 4-bit pitch code + 2-bit duration
  Jingle Bells                    24 notes, w01-w24
  Santa Claus Is Coming to Town   16 notes, w25-w40
  We Wish You a Merry Christmas   22 notes, w41-w62
labels agree with bits: 62/62 words

scale ROM as printed (claimed):  f = 32768 / N
  note  start     N    f_out   cents off
  G4    1001010   84    390.1    -8.4
  A4    0000101   74    442.8   +11.0
  B4    0100011   66    496.5    +9.1
  C5    0100100   63    520.1   -10.4
  D5    0110110   56    585.1    -6.5
  E5    1011010   50    655.4   -10.3
  F5    1111011   47    697.2    -3.1
  G5    0011011   42    780.2    -8.4
  A5    1011000   37    885.6   +11.0
  B5    0100101   33    993.0    +9.1
  C6    1101001   31   1057.0   +17.3
largest claimed deviation: C6 +17.3 cents
wrote results/before/claims.json
[exit 0 · 0.012 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 -I cents.py results/after/cents.json
note    N   target Hz   32768/N   cents  claimed   diff   best N
G4     84     392.00    390.10   -8.41    -8.4  -0.01   84 ok
A4     74     440.00    442.81  +11.02   +11.0  +0.02   74 ok
B4     66     493.88    496.49   +9.10    +9.1  -0.01   66 ok
C5     63     523.25    520.13  -10.37   -10.4  +0.03   63 ok
D5     56     587.33    585.14   -6.46    -6.5  +0.04   56 ok
E5     50     659.25    655.36  -10.26   -10.3  +0.04   50 ok
F5     47     698.46    697.19   -3.14    -3.1  -0.04   47 ok
G5     42     783.99    780.19   -8.41    -8.4  -0.01   42 ok
A5     37     880.00    885.62  +11.02   +11.0  +0.02   37 ok
B5     33     987.77    992.97   +9.10    +9.1  -0.01   33 ok
C6     31    1046.50   1057.03  +17.33   +17.3  +0.03   31 ok
max |recomputed - claimed|: 0.042 cents, 0.043 Hz (the post prints 0.1 cent / 0.1 Hz)
largest deviation: C6 +17.33 cents (claimed +17.3)
C6: N=31 gives +17.33 cents, N=32 would give -37.63
N is the closest integer for 11/11 notes
wrote results/after/cents.json
[exit 0 · 0.013 s]</code></pre></div>
<figcaption>左: Before。投稿の 2 つの表をそのまま読み、62 語すべてでラベルとビットが一致した。右: After。32768/N とセントを計算し直し、投稿の値との差（diff）と、いちばん近い整数 N（best N）を並べた</figcaption>
</figure>

### start 列は、1 つの 7 ビット LFSR で説明できた

<!-- fig:um66t-melody-rom-fig-lfsr-result.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-lfsr-result.svg" alt="スタート列は1つの回路"><figcaption>2032 通り中、合う回路は 1 つ。入れ替えた表は 0 通り</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/um66t-melody-rom-chart-lfsr.svg" alt="11 音の start 値を、終点 1000000 までの残りシフト回数の位置に並べた図。どの音も start から N 回で終点に着く。2032 通り中で合うのは 1 つの回路とその左右反転だけで、入れ替えた表 10000 通りは 0 通り"><figcaption>どの音の start 値も、同じ LFSR の終点からちょうど N 歩手前にある</figcaption></figure>

「start 値を入れて 1 刻みごとにシフトし、決まった終点の状態になったら入れ直す」という仕組みなら、11 行すべてで、start から N 回シフトしたときに初めて同じ終点に着くはずです。2032 通りを総当たりすると、合ったのは **2 通り**でした。右シフトで、下位 2 ビットの XOR を最上位に入れる LFSR（終点 1000000、周期 127 の最大長）と、そのビットの並びを左右反転しただけのもので、回路としては 1 つです。この LFSR を 1 刻みずつ動かすと、11 音とも N 回ちょうどで終点に着きました。

対照として、同じ 11 個の start 値を別の音に入れ替えた表を 10000 通り作り、同じ条件で調べました。合ったのは **0 通り**です（「N 回目より前に終点に着かない」の条件を外した緩い判定でも 36 通り）。11 個の 7 ビット値がたまたま 1 つの回路にそろう見込みは小さく、start 列は、誰かが 1 つの LFSR から計算した（または実物から読んだ）値だと考えられます。

<pre><code>$ python3 -I lfsr.py results/after/lfsr.json
configurations tried: 1016 x 2 bit orders = 2032
FIT: Fibonacci, shift right, taps 0000011, XOR, start read msb-first, end state 1000000, period 127
FIT: Fibonacci, shift left, taps 1100000, XOR, start read lsb-first, end state 0000001, period 127
control: 0 of 10000 shuffled start columns fit (strict), 36 (loose)
simulated shifts to the end state = N for all 11 notes: G4:84 A4:74 B4:66 C5:63 D5:56 E5:50 F5:47 G5:42 A5:37 B5:33 C6:31
wrote results/after/lfsr.json
[exit 0 · 0.812 s]</code></pre>

### 32768/N の音を作り、FFT で測る

<!-- fig:um66t-melody-rom-fig-fft-result.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-fft-result.svg" alt="鳴らして測る"><figcaption>自作の波形は 32768/N で鳴るが、実物の出力の形は未確認</figcaption></figure>
<!-- /fig -->

見つかった LFSR を 32768 Hz で 1 刻みずつ動かし、終点で入れ直すたびに出力を 1 往復させる波形を作りました（前半 N÷2 刻みを 1、残りを 0 にしました。この形は仮定です）。その波形と、44.1 kHz の WAV に直したものを FFT で測ると、32768 / N との差は最大 **0.0001 Hz** でした。正しい平均律の周波数で作った方形波を同じ方法で測る対照は、差が最大 0.0000 Hz で、測り方そのものの誤差は無視できます。

これで分かるのは、「LFSR の入れ直しの周期が N 刻みで、1 周期が 1 往復なら、音は 32768 / N Hz になる」という投稿の説明が、計算として筋が通っていることまでです。実物のチップが 1 周期で出力を 1 往復させるのか、入れ直しのたびに出力を反転させる（それなら 1 オクターブ下の 16384 / N Hz）のかは、投稿だけでは確かめられません。

<pre><code>$ python3 -I tone.py results/after/lfsr.json results/after/tone.json results/after/wav
note    N   32768/N   FFT 32768Hz   FFT 44.1kHz   control(ET)
G4     84   390.095      390.095       390.095    -0.0000 Hz
A4     74   442.811      442.811       442.811    -0.0000 Hz
B4     66   496.485      496.485       496.485    -0.0000 Hz
C5     63   520.127      520.127       520.127    +0.0000 Hz
D5     56   585.143      585.143       585.143    +0.0000 Hz
E5     50   655.360      655.360       655.360    +0.0000 Hz
F5     47   697.191      697.191       697.192    +0.0000 Hz
G5     42   780.190      780.190       780.190    +0.0000 Hz
A5     37   885.622      885.622       885.622    -0.0000 Hz
B5     33   992.970      992.970       992.970    +0.0000 Hz
C6     31  1057.032     1057.032      1057.032    -0.0000 Hz
max |FFT - 32768/N|: 0.0000 Hz (tick stream), 0.0001 Hz (44.1 kHz WAV); control 0.0000 Hz
max |cents from the WAV - claimed cents|: 0.042
wrote results/after/wav/song1.wav (24 notes, 5.76 s)
wrote results/after/wav/song3.wav (22 notes, 4.96 s)
song 2 (1934, in copyright in many places): no audio rendered
wrote results/after/tone.json
[exit 0 · 0.925 s]</code></pre>

### 旋律: Jingle Bells は近い。We Wish は 2 つ目のフレーズから崩れる

<!-- fig:um66t-melody-rom-fig-melody-result.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-melody-result.svg" alt="旋律は曲で差がある"><figcaption>Jingle Bells は 7.7%、We Wish は 41.7% 楽譜と違う</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/um66t-melody-rom-chart-melody.svg" alt="楽譜との編集距離の割合。Jingle Bells は音名だけで 7.7%（2 手）、長さも含めて 23.1%（6 手）。We Wish You a Merry Christmas は音名だけで 41.7%（10 手）、長さも含めて 54.2%（13 手）"><figcaption>パブリックドメインの 2 曲と楽譜の編集距離。We Wish は Jingle Bells の 5 倍以上違う</figcaption></figure>

楽譜は、Jingle Bells はよく知られたサビ（C 長調の 26 音）、We Wish You a Merry Christmas は最初の 3 フレーズ（F 長調の 24 音）を、ROM と同じ調・同じオクターブで書きました。

- **Jingle Bells**: 音名だけの違いは **2 手（7.7%）** で、「ride in a one」のあたりの E が 2 つ足りないだけでした。長さも含めると 6 手（23.1%）です。楽譜の付点 8 分音符と 16 分音符は、ROM に無いので 8 分音符として数えています。それでも残る違いは、ROM が 4 分音符にしている F・E・D が 1 つずつと、最後の G が 2 分音符になっていることです。
- **We Wish You a Merry Christmas**: 音名だけで **10 手（41.7%）**、長さも含めると 13 手（54.2%）違いました。コメントの指摘どおり、2 音目（w42）は ROM が 8 分音符、楽譜は 4 分音符です。もっと大きいのは 2 つ目のフレーズで、楽譜は「D G G A G F E C」と 1 音上で歌い直すところを、ROM は「C F F G F E E E」と 1 つ目の型をほぼ繰り返しています。3 つ目のフレーズに出てくる B♭5 は、音階 ROM の 11 音に入っていないので、この ROM では楽譜どおりには鳴らせません。
- **Santa Claus Is Coming to Town**: 楽譜とは比べていません。ROM の中だけを見ると、16 音は「5 音のフレーズ 3 つと、最後の 2 分音符 1 つ」で、2 つ目と 3 つ目のフレーズは、前のフレーズの 5 音すべてを音コードで 1 つずつ上げたものでした。「上昇の型を繰り返しているだけ」というコメントの描写と合います。

<pre><code>$ python3 -I melody.py results/after/melody.json
Jingle Bells: ROM 24 notes, score 26 notes
  ROM:   E5/8 E5/8 E5/4 E5/8 E5/8 E5/4 E5/8 G5/8 C5/8 D5/8 E5/2 F5/8 F5/8 F5/8 F5/4 F5/8 E5/8 E5/4 E5/8 D5/8 D5/4 E5/8 D5/4 G5/2
  score: E5/8 E5/8 E5/4 E5/8 E5/8 E5/4 E5/8 G5/8 C5/8. D5/16 E5/2 F5/8 F5/8 F5/8. F5/16 F5/8 E5/8 E5/8 E5/16 E5/16 E5/8 D5/8 D5/8 E5/8 D5/4 G5/4
  edit distance  pitch: 2 (7.7%)   pitch+length: 6 (23.1%)
We Wish You a Merry Christmas: ROM 22 notes, score 24 notes
  ROM:   C5/4 F5/8 F5/8 G5/8 F5/8 E5/8 D5/4 D5/4 C5/4 F5/8 F5/8 G5/8 F5/8 E5/8 E5/4 E5/4 G5/8 G5/8 A5/8 G5/8 F5/8 E5/2
  score: C5/4 F5/4 F5/8 G5/8 F5/8 E5/8 D5/4 D5/4 D5/4 G5/4 G5/8 A5/8 G5/8 F5/8 E5/4 C5/4 C5/4 A5/4 A5/8 Bb5/8 A5/8 G5/8 F5/4 D5/4
  edit distance  pitch: 10 (41.7%)   pitch+length: 13 (54.2%)
  notes in the score that the scale ROM cannot play: Bb5
We Wish, 2nd note (w42): ROM eighth, score quarter
Santa Claus (ROM only, 16 notes): 3 phrases of [5, 5, 5] notes + 1 closing note (half); pitch-code shift between phrases [[1, 1, 1, 1, 1], [1, 1, 1, 1, 1]]
  -&gt; each phrase is the previous one moved up one scale step
wrote results/after/melody.json
[exit 0 · 0.012 s]</code></pre>

1 曲目と 3 曲目は、LFSR の波形から 44.1 kHz の WAV にしました（8 分音符 0.16 秒。テンポは投稿に無いので筆者が決めました）。2 曲目は著作権が残る曲なので、音にしていません。

<pre><code>$ python3 -I summary.py results/after results/after/summary.json
cents: max |recomputed - claimed|         0.042 cents
largest deviation (claimed C6 +17.3)      C6 +17.33 cents
N is the closest integer                  11/11 notes
start column fits one 7-bit LFSR          2 of 2032 configurations (period 127)
control: shuffled start columns that fit  0/10000
FFT - 32768/N, 44.1 kHz WAV               max 0.0001 Hz
FFT control (exact ET square wave)        max 0.0000 Hz
Jingle Bells vs score (pitch / +length)   7.7% / 23.1%
We Wish vs score (pitch / +length)        41.7% / 54.2%
We Wish 2nd note: ROM vs score            eighth vs quarter
Santa Claus: phrases moved up 1 step      yes
wrote results/after/summary.json
[exit 0 · 0.011 s]</code></pre>

| 確かめたこと | 投稿の主張・コメント | 測った結果 |
|---|---|---|
| セントのずれ | 表の 11 音、C6 が最大 +17.3 | 差は最大 0.042 セント。C6 は +17.33 |
| N の選び方 | （記載なし） | 11/11 音で目標にいちばん近い整数 |
| start 列 | 各音の LFSR の初期値 | 2032 通り中 1 つの回路（と左右反転）で説明できる。入れ替えた表は 0/10000 |
| 周波数 | f = 32768 / N | 自作の LFSR 波形の FFT で差は最大 0.0001 Hz（対照 0.0000 Hz） |
| Jingle Bells | 1 曲目 | 楽譜と音名で 2/26（7.7%）、長さ込みで 6/26（23.1%） |
| We Wish You a Merry Christmas | 3 曲目。「2 音目の長さが違う」 | 音名で 10/24（41.7%）、長さ込みで 13/24（54.2%）。2 音目は 8 分音符で、指摘どおり |
| Santa Claus Is Coming to Town | 2 曲目。「上昇の型の繰り返し」 | 5 音のフレーズを 1 音ずつ上げて 3 回。楽譜とは比べていない |

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:um66t-melody-rom-fig-wrap-up.svg -->
<figure class="diagram"><img src="../../media/um66t-melody-rom-fig-wrap-up.svg" alt="分かったことと限界"><figcaption>検算で分かったことと、投稿 1 件からは言えないこと</figcaption></figure>
<!-- /fig -->

- **入力**: 投稿の本文 1 件だけです。解析記事も、実物の UM66T も、ほかのコメントの本文も見ていません。コメントの指摘は、このブログの要約に書いた内容を使いました。
- **セント**: A4 = 440 Hz の平均律を基準に、1200 × log₂(32768 / N ÷ 目標の周波数) を計算しました。投稿の数字と合うことは、投稿の計算が正しいことを示すだけで、32768 Hz というクロックや N の値が実物どおりかは示しません。
- **LFSR**: 試したのは「start を入れてシフトし、決まった終点で入れ直す」という仕組みと、よく使われる 4 つの形だけです。ほかの仕組み（決まった値から始めて、表の値になったら止める、など）は試していません。表が内部で矛盾していないことは強く示しますが、実物から読んだ値か、誰かが同じ規則で計算した値かは区別できません。
- **FFT**: 2 秒分の波形に窓（ハン窓）をかけ、2²¹ 点まで 0 を足して FFT し、山の頂点を放物線で補いました。自分で作った波形を測っているので、示すのは計算の道具が正しいことと、投稿の説明が計算として筋が通っていることだけです。出力の波形の形（デューティ比 50%）も仮定です。
- **編集距離**: 挿入・削除・置き換えをどれも 1 手として数え、楽譜の音の数で割りました。楽譜は今よく見る形を 1 つ選んで手で書いたもので、編曲によって細部（Jingle Bells の 16 分音符など）は違います。長さ込みの割合は、とくにこの選び方で動きます。
- **繰り返し**: 計算はどれも乱数を使わない（対照の入れ替えも種を固定した）決まった処理です。録画した 1 回のほかに、同じコンテナで全手順をさらに 3 回通し、結果の JSON と WAV がバイト単位で同じことを確かめました。時間は測っていません。
- **示さないこと**: 本物の UM66T の ROM がこの表と同じかどうか。2 曲目の旋律がどれだけ本物と違うか（著作権のため楽譜と比べていません）。

## まとめ

- 投稿のセントの表は、32768 / N から計算し直すと 11 音すべてで一致し（差は最大 0.042 セント）、C6 の +17.3 セントも再現しました。N はどれも目標にいちばん近い整数で、C6 のずれは 32768 Hz を整数で割る方式ではそれ以上縮まりません。
- 表の start 列は、2032 通りの LFSR のうち 1 つの回路だけで説明でき、入れ替えた表 10000 通りは 1 つも合いませんでした。「再構成」は、少なくとも内部では矛盾のない、1 つの規則から作られた表です。
- 旋律は曲によって違いました。Jingle Bells は楽譜と音名で 2 手（7.7%）の違いですが、We Wish You a Merry Christmas は 10 手（41.7%）違い、2 つ目のフレーズで 1 つ目の型を繰り返しています。2 音目の長さが違うというコメントの指摘も再現しました。音の高さの表と旋律の表は、確からしさがまったく違います。

## 再現方法

```sh
uv run digest term um66t-melody-rom
# 取得（ネットワークあり）: experiments/um66t-melody-rom/fetch.sh
#   Hacker News の投稿 51039205 の JSON（1 回だけ保存）と numpy 2.3.5 の wheel を、どちらも SHA-256 で固定
# 結果: sandbox/out/um66t-melody-rom/lab/results/{before,after}/
#   before/claims.json  after/{cents,lfsr,tone,melody,summary}.json  after/wav/song{1,3}.wav
```

手順は `experiments/um66t-melody-rom/steps.toml`、投稿の読み取りと LFSR の関数は `lab/common.py`、各計算は `lab/cents.py`・`lab/lfsr.py`・`lab/tone.py`・`lab/melody.py` です。

VOICEVOX:ずんだもん
