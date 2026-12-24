+++
title = "フォントの中のシェルは bash と同じ答えを返すか: Shellvetica を HarfBuzz で動かして測った"
date = 2026-12-24
tags = ["font", "harfbuzz", "opentype", "shell", "benchmark", "hands-on"]
summary = "フォントファイルだけで動く「シェル」Shellvetica に、本物の bash と同じ 10 個のコマンドを打ち込んだ。HarfBuzz で整形して画面を読み取ると、30 回中 27 回（90%）が bash と 1 文字も違わなかった。違ったのは wc -l がファイル名を出さない 1 種類だけ。セッションを長くすると、フォント自身が「Out of memory」を描いて止まる。何行で止まるかは打つ内容で決まり、true の繰り返しなら 20 行目、記事向けの 10 コマンドなら 8 行目だった。HarfBuzz の演算上限を 256 倍にしても止まる行は同じで、HarfBuzz の安全装置は原因ではなかった。"
video = "shellvetica-font-shell-explainer.mp4"
poster = "shellvetica-font-shell-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:shellvetica-font-shell-fig-what-is-shaping.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-what-is-shaping.svg" alt="フォントと整形"><figcaption>整形は、打った文字を表の規則でグリフの並びに変える処理</figcaption></figure>
<!-- /fig -->

<!-- fig:shellvetica-font-shell-fig-lookups-compute.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-lookups-compute.svg" alt="規則が計算機になる"><figcaption>ルックアップを順に適用する仕組みは、並べると計算ができる</figcaption></figure>
<!-- /fig -->

この記事は、ターミナルでコマンドを打ったことがある人なら読めるように書いています。フォントの仕組みを知っている人は「何を試したか」まで飛ばしてください。

**フォントファイル。** 文字の形（グリフ）を集めたファイルです。`.ttf` や `.otf` がよく使われます。中身は「表（テーブル）」の集まりで、形そのものを入れる表のほかに、並べ方の規則を入れる表もあります。

**シェーピング（整形）。** 打たれた文字の並びを、表示するグリフの並びと位置に変える処理です。たとえば「f」と「i」が続いたら 1 つの合字に置き換える、アラビア文字を前後の文字に合わせてつながった形にする、といった仕事をします。規則はフォントの中の GSUB 表（どのグリフに置き換えるか）と GPOS 表（どこに置くか）に書かれています。

**HarfBuzz。** シェーピングをするオープンソースのライブラリです。Chrome、Firefox、Android、LibreOffice などが使っています。今回は Python から呼べる uharfbuzz を使いました。HarfBuzz は C++ で書かれていて、uharfbuzz はそれをコンパイル済みの形で配っています。

**ルックアップ。** GSUB や GPOS の中の、1 つ 1 つの規則のまとまりです。「この並びが来たら、このグリフに置き換える」といった処理を順番に適用します。前後の文字を見て置き換え方を変えることもできるので、たくさん並べると小さな計算機のように振る舞わせることができます。

**シェルとパイプ。** シェル（今回は bash）は、打たれたコマンドを解釈して実行するプログラムです。`echo hello world | cut -d " " -f 2` の `|` はパイプで、左のコマンドの出力を右のコマンドの入力に流します。`cut`・`grep`・`sort`・`wc` などは GNU coreutils などに入っている小さな道具です。

**なぜ気にするのか。** フォントは文書や Web ページと一緒に配られ、開いただけで処理されるファイルです。その中にどこまでの「計算」が入るのか、重いフォントがアプリにどんな負担をかけるのかは、作る人にも使う人にも関係があります。

## 何を試したか

<!-- fig:shellvetica-font-shell-fig-what-is-shellvetica.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-what-is-shellvetica.svg" alt="シェルヴェティカとは"><figcaption>フォント 1 つで動くシェル。Enter の代わりに空白とバックスラッシュ</figcaption></figure>
<!-- /fig -->

2026-12-23 に Hacker News に投稿された [Shellvetica](https://eieio.games/shellvetica/)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51025885)）は、「フォントの中で動く Unix 風の OS」です。配布物は `Shellvetica.ttf` 1 つだけで、エディタのフォントにこれを選び、`$ ` に続けてコマンドを打つと結果が表示されます。Enter の代わりに「空白とバックスラッシュ」（` \`）を打ちます。紹介ページには「cut や grep で簡単なデータ処理ができる」「20 行を超える長いセッションでは、エディタの制限でメモリが足りなくなることがある」とあり、数字はありません。

そこで、同じコマンドを本物のシェルとフォントの両方に与えて比べました。

- **Before**: コンテナの中の bash 5.2.21 と GNU coreutils 9.4 で 10 個のコマンドを実行する。
- **After**: 同じ 10 個を「`$ コマンド \`」の形の文字列にしてフォントに与え、HarfBuzz で整形する。出てきたグリフの名前と位置から、画面に描かれる文字を読み取る。

指標は 4 つです。

1. 出力の一致率: bash の出力と 1 文字も違わなかった割合（10 コマンド × 各 3 回）。
2. 壊れる行数: コマンドを 1 行ずつ足していき、出力が初めて壊れる行。
3. 整形時間: セッションの長さ（1・5・10・20・40 行）ごとの `hb.shape()` の時間（各 20 回の中央値）。
4. メモリ: フォントを読んで 1 回整形したときに増えたメモリ（各 5 回の中央値）。

## なぜ選んだか

この日の収集データで、この記事の fit スコアは 0.5 でした。77 件中 18 位で、同じ点が 7 件あります。読者の興味の話題とは重なりませんが、2 つの理由で選びました。

- 配布物はフォントファイル 1 つで、HarfBuzz にかければコマンドを打って出力を取り出せます。GUI のエディタがなくても、「本物と同じ答えか」を数字にできます。
- 「20 行を超えるとメモリが足りなくなる」という主張は、行数を変えて測れます。原因がエディタなのか、HarfBuzz なのか、フォント自身なのかも切り分けられます。

一致率は「データ処理ができる」という主張をそのまま確かめる指標です。壊れる行数・時間・メモリは、「長いセッションは苦しい」という主張を 3 つの面から見るために選びました。

## 環境（サンドボックス）

- Docker コンテナの中で、Python 3.12.3、uharfbuzz 0.57.0（HarfBuzz 15.0.0）、fontTools 4.69.1 を使いました。CPU は 2 個、メモリは 2 GB、アーキテクチャは aarch64 です。
- 隔離は `--cap-drop=ALL` と `--security-opt no-new-privileges`。ホームディレクトリや認証情報はマウントしていません。
- ネットワークを使ったのは取得の段階だけです。フォントとライセンス文（SIL Open Font License）は作者の公式ページから取り、専用のディレクトリに置きました。フォントの SHA-256 は `7b4e6ae7…608a` で、先頭 8 桁はページ側の `?v=7b4e6ae7` と一致します。wheel 2 つと HarfBuzz のソース（uharfbuzz 0.57.0 のソース配布物）も、バージョンと SHA-256 を固定して取りました。
- 計測の手順はすべて `--network none` で動かしました。フォントは HarfBuzz がデータとして読むだけで、OS がフォントの中身を実行することはありません。Shellvetica の「ファイル」もフォントに組み込まれた作り物で、ディスクには何も書きません。

## 仕組みの Before / After

<!-- fig:shellvetica-font-shell-fig-procedure.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-procedure.svg" alt="同じ10コマンドで比較"><figcaption>bash とフォントに同じ 10 コマンドを与え、4 つの指標で比べた</figcaption></figure>
<!-- /fig -->

打つコマンドは両側で同じです。フォント側では、コマンドの後ろに ` \` を付けてつなげた 1 本の文字列を作ります。エディタで人が打つのと同じ文字列です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">COMMANDS = [
    &quot;echo hello world&quot;,
    &#x27;echo hello world | cut -d &quot; &quot; -f 2&#x27;,
    &quot;echo shellvetica | tr a-z A-Z&quot;,
    &quot;seq 5 7 | head -2&quot;,
    &quot;grep 81 data/unsorted.csv&quot;,
    &quot;grep -c 2 data/to-dedup.csv&quot;,
    &quot;sort -n data/unsorted.csv | tail -2&quot;,
    &quot;sort data/to-dedup.csv | uniq | wc -l&quot;,
    &quot;cut -d , -f 3 data/finances.csv | tail -1&quot;,
    &quot;wc -l data/unsorted.csv&quot;,
]</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def session_text(cmds: list[str]) -&gt; str:
    for c in cmds:
        if &quot; \\&quot; in c or &quot;\n&quot; in c:
            raise ValueError(f&quot;a command cannot contain &#x27; \\&#x27; or a newline: {c!r}&quot;)
    return &quot;$ &quot; + &quot;&quot;.join(c + &quot; \\&quot; for c in cmds)</code></pre></div>
<figcaption>左: lab/workload.py の 10 コマンド。bash にはこれをそのまま渡す。右: lab/sv.py。フォントにはこれでつないだ 1 本の文字列を渡す</figcaption>
</figure>

10 個はどれも出力が 2 行以内です。Shellvetica は長い出力を 1 画面ずつ見せ、続きはもう一度 ` \` を打つまで出しません。そうなると「1 コマンド = 1 行」が崩れるので、短い出力のものに絞りました。

整形の結果は、グリフ名の並びとして返ってきます。打った文字は名前が `.on` で終わるグリフ（`e.on`、`c.on` …）になり、出力はその下に GPOS のずらし量で描かれます。出力のグリフ名は `Sw.h`（白い h）、`Sb.x2F`（青い `/`）のような形で、色と文字が名前から読めます。`prow` はプロンプト行の始まり、`row` は出力の改行です。lab/sv.py はこの名前と横位置（1 文字 = 150 単位）から画面の文字を組み立てます。コマンドの意味は何も知りません。

bash に読ませるファイルは、フォントの中から取り出しました。フォントの `cat` で `data/*.csv` を表示させて読み取り、フォント自身の `wc -c` と `wc -l` の答えと突き合わせました。3 つとも合いました。

<pre><code>$ python3 lab/dumpfs.py /tmp/fs
font: ls data -&gt; finances.csv to-dedup.csv unsorted.csv
data/finances.csv: 6 lines, 49 bytes, sha256 3df00ac78427 | font wc -l [&#x27;6&#x27;] wc -c [&#x27;49&#x27;] -&gt; ok
data/to-dedup.csv: 8 lines, 16 bytes, sha256 db99c2d3f697 | font wc -l [&#x27;8&#x27;] wc -c [&#x27;16&#x27;] -&gt; ok
data/unsorted.csv: 7 lines, 16 bytes, sha256 8c085371c2f4 | font wc -l [&#x27;7&#x27;] wc -c [&#x27;16&#x27;] -&gt; ok
dump checked against the font&#x27;s wc
[exit 0 · 0.118 s]</code></pre>

## ターミナルの Before / After

コンテナで実際に動かした手順の録画です。長い待ちは早送りしています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/shellvetica-font-shell-term-before.mp4" poster="../../media/shellvetica-font-shell-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/shellvetica-font-shell-term-after.mp4" poster="../../media/shellvetica-font-shell-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が bash（3 手順）、右がフォント（7 手順）</figcaption>
</figure>

同じ録画を手順ごとに区切り、どの行を見ればよいかをずんだもんが解説する版です。ファイルの取り出しと検算、bash との突き合わせ、8 コマンド目で止まる画面、2 通りのビルドでの上限探し、整形時間の計測の順に進みます。

<video controls preload="metadata" src="../../media/shellvetica-font-shell-demo.mp4" poster="../../media/shellvetica-font-shell-demo.jpg" width="100%"></video>

## 結果の Before / After

### 出力は 30 回中 27 回が同じ

<!-- fig:shellvetica-font-shell-fig-match-result.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-match-result.svg" alt="30回中27回が一致"><figcaption>10 コマンド中 9 個が一致。wc -l だけファイル名が出ない</figcaption></figure>
<!-- /fig -->

同じ 10 コマンドの出力です。左が bash、右がフォントの画面から読み取った文字です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/real.py /tmp/fs --reps 3 --out results/before/outputs.json
$ echo hello world
hello world
$ echo hello world | cut -d &quot; &quot; -f 2
world
$ echo shellvetica | tr a-z A-Z
SHELLVETICA
$ seq 5 7 | head -2
5
6
$ grep 81 data/unsorted.csv
81
$ grep -c 2 data/to-dedup.csv
4
$ sort -n data/unsorted.csv | tail -2
19
81
$ sort data/to-dedup.csv | uniq | wc -l
5
$ cut -d , -f 3 data/finances.csv | tail -1
27
$ wc -l data/unsorted.csv
7 data/unsorted.csv
10 commands x 3 runs -&gt; results/before/outputs.json
[exit 0 · 0.034 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/font.py --reps 3 --out results/after/outputs.json
$ echo hello world
hello world
$ echo hello world | cut -d &quot; &quot; -f 2
world
$ echo shellvetica | tr a-z A-Z
SHELLVETICA
$ seq 5 7 | head -2
5
6
$ grep 81 data/unsorted.csv
81
$ grep -c 2 data/to-dedup.csv
4
$ sort -n data/unsorted.csv | tail -2
19
81
$ sort data/to-dedup.csv | uniq | wc -l
5
$ cut -d , -f 3 data/finances.csv | tail -1
27
$ wc -l data/unsorted.csv
7
10 commands x 3 runs, 0 broken -&gt; results/after/outputs.json
[exit 0 · 0.259 s]</code></pre></div>
<figcaption>左: bash。右: Shellvetica を HarfBuzz で整形した画面。最後の wc -l だけが違う</figcaption>
</figure>

1 行ずつ突き合わせると、30 回中 27 回（**90%**）が完全に一致しました。

<pre><code>$ python3 lab/compare.py /work/out/results/before/outputs.json results/after/outputs.json --out results/after/match.json
same 3/3  $ echo hello world
same 3/3  $ echo hello world | cut -d &quot; &quot; -f 2
same 3/3  $ echo shellvetica | tr a-z A-Z
same 3/3  $ seq 5 7 | head -2
same 3/3  $ grep 81 data/unsorted.csv
same 3/3  $ grep -c 2 data/to-dedup.csv
same 3/3  $ sort -n data/unsorted.csv | tail -2
same 3/3  $ sort data/to-dedup.csv | uniq | wc -l
same 3/3  $ cut -d , -f 3 data/finances.csv | tail -1
DIFF 0/3  $ wc -l data/unsorted.csv
      bash: [&#x27;7 data/unsorted.csv&#x27;]
      font: [&#x27;7&#x27;]
exact match: 27/30 = 90%
[exit 0 · 0.014 s]</code></pre>

違ったのは `wc -l data/unsorted.csv` だけです。GNU の `wc` はファイル名を引数で渡すと `7 data/unsorted.csv` と名前も出しますが、フォントは `7` だけを出しました。数そのものは合っています。パイプでつないだ `sort | uniq | wc -l` は、どちらも `5` でした。3 回の繰り返しで答えが変わることは、両側ともありませんでした。

### 8 コマンド目でフォントが「Out of memory」を描く

<!-- fig:shellvetica-font-shell-fig-break-limit.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-break-limit.svg" alt="何行目で止まるか"><figcaption>何を打つかで止まる行が変わる。true でも 20 行目で止まる</figcaption></figure>
<!-- /fig -->

1 回ずつなら全部動きます。では、同じセッションに続けて打つとどうなるか。フォントの画面を、fontTools でグリフの形と色をそのまま描きました。エディタの幅は 60 文字としています。

<figure class="compare" data-labels="7 コマンド,8 コマンド">
<div class="compare-before"><img src="../../media/shellvetica-font-shell-screen-7.svg" alt="Shellvetica に 7 コマンドを打った画面。すべて正しい出力"></div>
<div class="compare-after"><img src="../../media/shellvetica-font-shell-screen-8.svg" alt="8 コマンド目を足した画面。8 コマンド目は出力がなく、赤い Out of memory と Kernel panic が描かれる"></div>
<figcaption>左: 7 コマンドまでは全部正しい。右: 8 コマンド目（sort | uniq | wc -l）を足すと、その出力は空になり、フォントが赤字で「Out of memory」「Kernel panic」を描く</figcaption>
</figure>

赤い 3 行は HarfBuzz のエラーではありません。フォントのグリフとして描かれた文字です。つまり Shellvetica は、自分の中に「メモリ」の上限を持っていて、超えると Linux のカーネルパニックの真似をします。

何行目で止まるかを、打つ内容を変えて調べました。コマンドを 1 行ずつ足し、フォントが「Out of memory」を描くか、どれかのコマンドの出力が 1 回だけ打ったときと違ったら「壊れた」と数えます。

<figure class="diagram"><img src="../../media/shellvetica-font-shell-chart-limit.svg" alt="壊れるまでに動いたコマンド数。true 19、echo hello world 14、echo a | cat 9、10 コマンドの繰り返し 7、30 文字の echo 6"><figcaption>壊れるまでに動いたコマンド数。何もしない true でも 20 行目で止まり、長い引数やパイプがあるとずっと早く止まる</figcaption></figure>

| 繰り返し打ったもの | 最初に壊れた行 | 動いたコマンド数 |
|---|---|---|
| `true` | 20 | 19 |
| `echo hello world` | 15 | 14 |
| `echo a \| cat` | 10 | 9 |
| 記事向けの 10 コマンド | 8 | 7 |
| `echo` と 30 文字の `x` | 7 | 6 |

紹介ページの「20 行を超えると」は、いちばん軽い打ち方での上限と合っています。ただ、上限は行数で決まってはいません。打つ文字が長いほど、パイプが多いほど早く止まります。

### HarfBuzz の演算上限を 256 倍にしても、止まる行は同じ

<!-- fig:shellvetica-font-shell-fig-ops-budget.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-ops-budget.svg" alt="安全装置が原因？"><figcaption>上限の定数だけ変えた 2 通りのビルドでも、止まる行は同じ</figcaption></figure>
<!-- /fig -->

最初は、HarfBuzz の安全装置が原因だと考えました。HarfBuzz には、悪意のあるフォントで止まらなくならないよう、1 回の整形で行う演算の数に上限があります（`HB_BUFFER_MAX_OPS_FACTOR`、文字数 × 4096）。上限を超えると、残りの処理を打ち切ります。

これを確かめるため、uharfbuzz と同じ HarfBuzz 15.0.0 のソースから、小さな C のプログラムを 2 通りにビルドしました。違いは上限の定数 1 つだけです。

| 整形器 | 10 コマンド | `echo hello world` | `true` |
|---|---|---|---|
| uharfbuzz（PyPI の wheel） | 8 行目 | 15 行目 | 20 行目 |
| C・HarfBuzz の既定の上限 | 8 行目 | 15 行目 | 20 行目 |
| C・上限 256 倍 | 8 行目 | 15 行目 | 20 行目 |

3 つとも同じ行で止まりました。仮説は外れです。「Out of memory」は HarfBuzz の打ち切りではなく、フォントが自分で数えている上限で出ています。その上限が何を数えているのか（打った文字数、パイプの数、内部の状態の数など）までは、今回は調べていません。

### 時間は行数とともに増える。メモリはほぼ増えない

<!-- fig:shellvetica-font-shell-fig-time-memory.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-time-memory.svg" alt="時間は増えメモリは横ばい"><figcaption>整形時間は行数とともに増え、メモリは約 19 MB でほぼ横ばい</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/shellvetica-font-shell-chart-time.svg" alt="整形時間の折れ線。10 コマンドの繰り返しは 1 行 5.5 ms から 40 行 43.5 ms、true は 4.7 ms から 32.4 ms、FreeMono は 0.01 ms 前後"><figcaption>1 回の整形にかかる時間の中央値。白抜きの点はフォントが「Out of memory」を描いたセッション</figcaption></figure>

| 行数 | 10 コマンド | true | 対照 FreeMono（10 コマンド） |
|---|---|---|---|
| 1 | 5.5052 ms（4.9334〜5.5747） | 4.6802 ms（4.231〜4.9392） | 0.0061 ms |
| 5 | 14.5784 ms（13.2826〜15.6384） | 6.1833 ms（5.9289〜7.2106） | 0.002 ms |
| 10 | 32.3101 ms（30.2491〜33.4883）※ | 8.6624 ms（7.9373〜10.0197） | 0.0032 ms |
| 20 | 36.3359 ms（34.8821〜37.8801）※ | 15.9326 ms（15.3205〜18.8216）※ | 0.0053 ms |
| 40 | 43.5292 ms（42.0576〜46.6919）※ | 32.3771 ms（31.4651〜35.62）※ | 0.0099 ms |

括弧内は 20 回の最小〜最大、※ は出力が壊れたセッションです。対照の FreeMono（シェルの入っていない、ふつうの等幅フォント）で同じ文字列を整形すると、40 行でも 0.0099 ms でした。`true` を 10 行打ったセッションでは、Shellvetica は FreeMono の約 1 万倍の時間がかかっています（8.6624 ms と 0.0008 ms）。

多くのエディタは、1 文字打つたびにその行を整形し直します。40 ms は、1 秒に 60 回描き直すときの 1 回分（約 17 ms）を超えます。打つたびに引っかかる感じが出てもおかしくない長さです。

<figure class="diagram"><img src="../../media/shellvetica-font-shell-chart-memory.svg" alt="メモリの増え方。Shellvetica は 1 行で 19.25 MB、40 行で 19.47 MB。FreeMono は 1.82 MB から 1.88 MB"><figcaption>フォントを読み込んで 1 回整形したときに増えたメモリの中央値（5 回）</figcaption></figure>

メモリは、最初の整形で約 19 MB 増え（1 行 19.25 MB）、40 行でも 19.4688 MB でした。FreeMono は 1.8203 MB から 1.8828 MB です。Shellvetica には 11,369 個のルックアップがあり、HarfBuzz は最初の整形でそれを使う準備をします。その分が大きいだけで、セッションが長くなってもほとんど増えません。少なくとも HarfBuzz の中では、「長いセッションでメモリが足りなくなる」ことは起きませんでした。

## 計測の方法と、数字が示すこと・示さないこと

- **一致率**: 10 コマンドを、新しいセッションで 1 つずつ 3 回打ちました。整形は決まった規則の適用なので、3 回とも同じ答えでした（3 回は決定性の確認です）。フォントは出力を 2 行分の枠に描くので、枠の余りの空行は取り除いてから比べました。bash の出力の最後の改行も取り除いています。
- **壊れる行数**: n = 1, 2, … と 1 行ずつ足し、(1) 赤い「Out of memory」が描かれていない、(2) プロンプト行が n + 1 本ある、(3) 各コマンドの出力が 1 回だけ打ったときと同じ、の 3 つを満たせば正しいとしました。最初に満たさなくなった n を記録しています。
- **時間**: `hb.shape()` の呼び出しだけを測り、画面の読み取りは含めていません。1 回空打ちしてから、各点 20 回、全点を 1 周ずつ交互に回しました。
- **メモリ**: 点ごとに新しい Python を起動し、uharfbuzz を読み込んだ後の常駐メモリ（VmRSS）と、フォントを読んで 1 回整形した後の最大値（VmHWM）の差を取りました。Python 自体の約 50 MB は含みません。最初の実行では `getrusage` の最大常駐メモリを使いましたが、どの点も 56.7 MB で同じでした。Python の起動時の山に隠れて差が見えなかったので、この方法に変えて測り直しました。
- **実行ごとのばらつき**: `digest term` を 2 回通しました。一致率と壊れる行数は 2 回とも同じでした。時間の中央値は 1 回目のほうが 5〜8% 小さく、たとえば `true` 10 行は 8.05 ms と 8.6624 ms、10 コマンドの 40 行は 41.6613 ms と 43.5292 ms でした。表の値は 2 回目です。
- **示さないこと**: 調べたのは HarfBuzz での動きだけです。紹介動画の Pages や Safari が使う CoreText、Windows の DirectWrite では試していません。エディタそのもののメモリも測っていません。紹介ページの「エディタの制限でメモリが足りなくなる」は、今回見えたフォント自身の上限とは別の話かもしれません。コマンドは 10 個で、どれも出力が 2 行以内、ファイルはフォントに入っている小さなものだけです。`ed` での編集、ファイルへの書き込み、長い出力のページ送りは試していません。bash 側の 1 コマンドあたり 0.551 ms（プロセスの起動を含む）とフォントの整形時間は、測っているものが違うので、速さの比較には使いません。

## まとめ

<!-- fig:shellvetica-font-shell-fig-summary.svg -->
<figure class="diagram"><img src="../../media/shellvetica-font-shell-fig-summary.svg" alt="わかったことと限界"><figcaption>一致率は高いが、長いセッションはフォント自身の上限で止まる</figcaption></figure>
<!-- /fig -->

- Shellvetica は、HarfBuzz で整形するだけで、`cut`・`grep`・`sort`・パイプを含む 10 コマンド中 9 コマンドで bash と同じ答えを出しました（30 回中 27 回、90%）。違いは `wc -l` がファイル名を出さないことだけです。
- 長いセッションでは、フォント自身が「Out of memory」を描いて止まります。`true` だけなら 20 行目、記事向けの 10 コマンドなら 8 行目で、上限は行数ではなく打つ内容で決まります。
- HarfBuzz の演算上限を 256 倍にしても止まる行は同じでした。HarfBuzz の中ではメモリもほぼ増えず（約 19 MB で横ばい）、増えたのは整形時間でした（1 行 5.5 ms → 40 行 43.5 ms）。

## 再現方法

```sh
uv run digest term shellvetica-font-shell
# 取得（ネットワークあり）: experiments/shellvetica-font-shell/fetch.sh
#   フォントとライセンス文は https://eieio.games/shellvetica/ から、SHA-256 を照合
# 結果: sandbox/out/shellvetica-font-shell/results/{before,after}/
#   before/outputs.json  after/outputs.json  after/match.json  after/limit.json  after/bench.json
```

手順は `experiments/shellvetica-font-shell/steps.toml`、画面の読み取りは `lab/sv.py`、HarfBuzz の 2 通りのビルドは `lab/build-hb.sh` と `lab/hbshape.c` です。フォントは SIL Open Font License で配布されていて、グリフは Fragment Mono のものです。

VOICEVOX:ずんだもん
