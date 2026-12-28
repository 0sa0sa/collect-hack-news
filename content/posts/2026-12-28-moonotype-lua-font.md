+++
title = "Lua を実行するフォントは本物の Lua と同じ答えを返すか: Moonotype を HarfBuzz と Chromium で動かして測った"
date = 2026-12-28
tags = ["font", "harfbuzz", "opentype", "lua", "chromium", "benchmark", "hands-on"]
summary = "Lua の一部を GSUB の置換規則だけで動かすフォント Moonotype に、README に載っている 1 行プログラム 7 本を打ち込んだ。HarfBuzz 15.0.0 で整形して描かれた出力を読み取ると、7 本とも本物の Lua 5.4.9 と同じ答えだった。一方、Playwright の Chromium 145 では 7 本中フィボナッチ数の 1 本が、行をどれだけ長くしても「out of fuel」のまま答えを出さなかった。燃料（行末の空白）は HarfBuzz の演算回数の上限そのもので、上限を 256 倍にしたビルドでは空白なしで足りた。1 から 1,000 まで足すループは HarfBuzz 15 で 141 文字、Chromium 145 で 70 文字の行が要る。さらに Chromium では、新しいページで最初に描いたときだけ答えが 14,362 少なく出た。README の制約 17 件のうち 16 件は書かれたとおりだった。"
video = "moonotype-lua-font-explainer.mp4"
poster = "moonotype-lua-font-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:moonotype-lua-font-fig-what-is-shaping.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-what-is-shaping.svg" alt="シェーピングとは"><figcaption>シェーピングは GSUB の規則で文字をグリフに置き換える</figcaption></figure>
<!-- /fig -->

<!-- fig:moonotype-lua-font-fig-what-is-fuel.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-what-is-fuel.svg" alt="燃料とは何か"><figcaption>行末の空白 1 文字ごとに演算回数の上限が 4,096 回上がる</figcaption></figure>
<!-- /fig -->

この記事は、プログラムを少し書いたことがある人なら読めるように書いています。フォントの仕組みを知っている人は「何を試したか」まで飛ばしてください。

**フォントファイル。** 文字の形（グリフ）を集めたファイルです。`.ttf` や `.woff2`（Web 向けに圧縮した形式）がよく使われます。中身は「表（テーブル）」の集まりで、形そのものを入れる表のほかに、並べ方の規則を入れる表もあります。

**シェーピング（整形）。** 打たれた文字の並びを、表示するグリフの並びと位置に変える処理です。「f」と「i」が続いたら 1 つの合字にする、といった仕事をします。規則はフォントの中の GSUB 表（どのグリフに置き換えるか）と GPOS 表（どこに置くか）に書かれています。GSUB の規則の 1 まとまりを「ルックアップ」と呼びます。ルックアップは前後のグリフを見て置き換え方を変えたり、別のルックアップを呼んだりできます。たくさん並べれば、小さな計算機のように振る舞わせることもできます。

**HarfBuzz。** シェーピングをするオープンソースのライブラリです。Chrome、Firefox、Android などが中に入れて使っています。今回は 3 通りの形で使いました。Python から呼べる uharfbuzz（HarfBuzz 15.0.0 入り）、同じ HarfBuzz 15.0.0 の C++ ソースからビルドした小さなプログラム、それに Playwright が配る Chromium 145 です。Chromium は HarfBuzz を自前で同梱しているので、その版が 15.0.0 と同じとは限りません。

**Lua。** 小さなスクリプト言語で、ゲームや設定ファイルに組み込まれてよく使われます。インタプリタ型の言語なので、事前に機械語へコンパイルせず、`lua` というプログラムがソースを読みながら実行します。今回の Before は、lua.org の公式ソースからビルドした Lua 5.4.9 です。

**燃料（fuel）。** HarfBuzz は、悪意のあるフォントで整形が終わらなくなるのを防ぐため、1 行の整形でできる「操作」の回数に上限を設けています。HarfBuzz 15.0.0 のソース（`hb-limits.hh`）では、上限は 1 文字につき 4,096 回で、最低でも 65,536 回です。行が長いほど上限が上がるので、Moonotype は「行末の空白が燃料」と説明しています。空白は見えませんが、1 文字ぶん上限を 4,096 回押し上げます。

**なぜ気にするのか。** フォントは Web ページや文書と一緒に配られ、開いただけで処理されるファイルです。その中でどこまで計算できるのか、同じフォントが整形エンジンの版によって違う結果を描くのかは、フォントを作る人にも使う人にも関係があります。

## 何を試したか

<!-- fig:moonotype-lua-font-fig-lua-vs-font.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-lua-vs-font.svg" alt="同じ1行を2通りで"><figcaption>Before は本物の Lua、After はフォントで同じ 1 行を動かす</figcaption></figure>
<!-- /fig -->

[Moonotype](https://moonotype.jross.dev/)（[リポジトリ](https://github.com/Cherry/moonotype)、[Lobsters のスレッド](https://lobste.rs/s/ggkpun/moonotype_font_runs_lua)、前日の [Hacker News のスレッド](https://news.ycombinator.com/item?id=51058779)）は、Lua を実行するフォントです。CSS でこのフォントを指定した `<pre>` に 1 行の Lua を書くと、実行結果がその下に描かれます。ページに JavaScript はなく、インタプリタは GSUB のルックアップでできています。README には、HarfBuzz 15.0 と Chromium の開発版（main）で各プログラムに要る燃料の表と、「数値は 10 桁まで」「配列は全部で 24 要素」「再帰は約 100 段」などの制約が並んでいます。

同じプログラムを本物の Lua とフォントの両方で動かして比べました。

- **Before**: Lua 5.4.9 で、README の燃料表にある 7 本（リポジトリの `scripts/fuel.ts` からそのまま写したもの）と、ループの回数 N を変えた 13 本を `lua -e` で実行する。
- **After**: 同じ 20 本をフォントに与え、HarfBuzz 15.0.0 と Chromium 145 で整形する。描かれた出力を読み取り、Lua の出力と比べる。

指標は 4 つです。

1. 一致: Lua と同じ答えが描かれたか（HarfBuzz は文字に読み戻して 1 行ずつ、Chromium はピクセルで照合）。
2. 必要な燃料: 正しい答えが出る最短の行の長さ（プログラム + 行末の空白）。二分探索で求めた。
3. 時間: 1 行の整形（HarfBuzz は `hb_shape()` だけ、10 回）とレイアウト（Chromium、5 回）の中央値。
4. 制約: README に書かれた制約どおりに動いた割合（17 件）と、再帰の深さの限界。

## なぜ選んだか

この日の収集データで、この記事の fit スコアは 0.5 でした。66 件中 19 位で、同じ点が 4 件あります。それでも選んだ理由は 2 つです。

- 配布物はフォントファイル 1 つで、HarfBuzz とブラウザにかければ答えを取り出せます。「本物の Lua と同じ答えか」をそのまま数字にできます。
- README の主張は具体的です（燃料の表、10 桁、24 要素、再帰の深さ、20,224 ステップ）。手元で一つずつ確かめられます。

最初の計画では「行末の空白と処理時間・グリフ数の関係」を見るつもりでした。実際に動かすと、README の 7 本はどれも空白なしで動きました。そこで、仕事量を自由に増やせる「1 から N まで足すループ」を加え、燃料と時間が N とともにどう伸びるかを測りました。燃料の正体を確かめるため、HarfBuzz の上限を 1 つずつ変えたビルドも作りました。

## 環境（サンドボックス）

- Docker コンテナの中で動かしました。Python 3.12.3、uharfbuzz 0.57.0（HarfBuzz 15.0.0）、fontTools 4.69.1、Lua 5.4.9、Chromium 145.0.7632.0（Playwright 1.58 のもの）です。CPU は 2 個、メモリは 2 GB、アーキテクチャは aarch64 です。
- 隔離は `--cap-drop=ALL` と `--security-opt no-new-privileges` です。ホームディレクトリや認証情報はマウントしていません。
- ネットワークを使ったのは取得の段階だけです。フォント（`moonotype.ttf` と `moonotype.woff2`）とライセンス文は、作者の GitHub リリース v1.7.0 から取りました。SHA-256 は GitHub が表示するアセットのダイジェストと同じです（ttf は `640049b2…8d09`）。Lua のソースは lua.org から取り、lua.org が公開している SHA-256 で検証しました。wheel 2 つと HarfBuzz のソース（uharfbuzz 0.57.0 のソース配布物）も、バージョンと SHA-256 を固定しました。
- 計測の手順はすべて `--network none` で動かしました。フォントは HarfBuzz と Chromium がデータとして読むだけで、OS がフォントの中身を実行することはありません。ブラウザに渡すページは、フォントも含めてすべて埋め込みました。外には何も取りに行きません。
- 安全面で気にしたのは、スレッドでも心配する声があった「整形エンジンにバグがあれば、フォントから攻撃されうる」という点です。今回のフォントは作者の公式リリースで、隔離したコンテナの中でしか開いていません。

## 仕組みの Before / After

<!-- fig:moonotype-lua-font-fig-how-to-read.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-how-to-read.svg" alt="答えの読み取り方"><figcaption>HarfBuzz は位置と色で、Chromium はピクセルで答えを読む</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">    # id, label, program, README &quot;Needs, HarfBuzz 15.0&quot;, README &quot;Needs, Chromium main&quot;
    (&quot;squares&quot;, &quot;1〜5 の 2 乗&quot;, &quot;for i=1,5 do print(i, i*i) end&quot;, &quot;30 or less&quot;, 3),
    (&quot;fizzbuzz&quot;, &quot;FizzBuzz（15 まで）&quot;, &#x27;for i=1,15 do if i%15==0 then print(&quot;FizzBuzz&quot;) elseif i%3==0 then print(&quot;Fizz&quot;) elseif i%5==0 then print(&quot;Buzz&quot;) else print(i) end end&#x27;, &quot;135 or less&quot;, 12),
    (&quot;fib&quot;, &quot;1,000 未満のフィボナッチ数&quot;, &quot;local a, b = 0, 1 while a &lt; 1000 do print(a) a, b = b, a+b end&quot;, &quot;62 or less&quot;, 6),
    (&quot;primes&quot;, &quot;20 以下の素数&quot;, &quot;for n=2,20 do local p=true for d=2,n-1 do if n%d==0 then p=false break end end if p then print(n) end end&quot;, &quot;105 or less&quot;, 13),
    (&quot;factorial&quot;, &quot;10 の階乗（再帰）&quot;, &quot;local function f(n) if n &lt; 2 then return 1 end return n * f(n-1) end print(f(10))&quot;, &quot;81 or less&quot;, 8),
    (&quot;bubblesort&quot;, &quot;5 個の数のバブルソート&quot;, &quot;local t = {5, 3, 9, 1, 7} for i=1,#t do for j=1,#t-i do if t[j] &gt; t[j+1] then t[j], t[j+1] = t[j+1], t[j] end end end for i=1,#t do print(t[i]) end&quot;, &quot;147 or less&quot;, 13),
    (&quot;collatz&quot;, &quot;27 からのコラッツ（111 手）&quot;, &quot;local n,s=27,0 while n~=1 do if n%2==0 then n=n//2 else n=3*n+1 end s=s+1 end print(s)&quot;, &quot;86 or less&quot;, 16),
]</code></pre></div>
<div class="compare-after"><pre><code class="language-python">    def read(self, glyphs) -&gt; tuple[str | None, str | None]:
        rows: dict[int, dict[int, tuple[str, int | None]]] = {}
        x = 0
        for gid, adv, xo, yo in glyphs:
            if yo &lt; 0 and adv &gt; 0:
                rows.setdefault(-yo // LINE, {})[(x + xo) // CELL] = self.cell.get(gid, (&quot; &quot;, None))
            x += adv
        out, err = [], []
        for row in sorted(rows):
            cols = rows[row]
            line = &quot;&quot;.join(cols.get(c, (&quot; &quot;, None))[0] for c in range(min(cols), max(cols) + 1))
            colours = {c for _, c in cols.values() if c is not None}
            (err if colours == {ERROR} else out).append(line.rstrip())
        error = &quot;\n&quot;.join(err) or None
        if error and error.startswith(&quot;error: &quot;):
            error = error[len(&quot;error: &quot;):]
        return (&quot;\n&quot;.join(out) if out else None), error</code></pre></div>
<figcaption>左: lab/programs.py。README の 7 本を、README の燃料表の値（HarfBuzz 15.0 と Chromium main）と一緒に写した。Lua にはこの文字列をそのまま渡す。右: lab/mt.py。HarfBuzz が返したグリフの位置から、描かれた出力を読み取る</figcaption>
</figure>

リリース版のフォントにはグリフ名が入っていません（post 表が形式 3）。そこで、出力は人が画面を見るのと同じやり方で読みました。出力のグリフは、プログラムの行より下（y 方向のずらしが -1,320 単位ごとに 1 行）に置かれます。どれも「カラーグリフ」で、層が 1 枚だけあり、その層が普通の文字のグリフです。層の色番号が 2 なら出力、3 ならエラーの文字です。横位置は 600 単位で 1 文字です。`read()` はこれだけを手がかりに文字を組み立て、Lua の意味は何も知りません。

HarfBuzz が途中で整形をあきらめたときは、グリフが返ってきません（uharfbuzz は MemoryError を出す）。HarfBuzz 15.0.0 のソースでは、演算回数の上限を超えるとバッファに「失敗」の印が付きます。この場合を「燃料切れ」として扱いました。

ブラウザは描いた文字を返してくれません。そこで、プログラムの行の下の帯をスクリーンショットし、`io.write("<Lua の出力>")` という「出力するだけのプログラム」が描いた帯と、ピクセル単位で比べました。この比較用のプログラムは、先に HarfBuzz 15 にかけ、Lua の出力どおりに読み戻せることを確かめてから使いました。

## ターミナルの Before / After

コンテナで実際に動かした手順の録画です。長い待ちは早送りしています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/moonotype-lua-font-term-before.mp4" poster="../../media/moonotype-lua-font-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/moonotype-lua-font-term-after.mp4" poster="../../media/moonotype-lua-font-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が本物の Lua（ビルドと実行の 2 手順）、右がフォント（6 手順）</figcaption>
</figure>

同じ録画を手順ごとに区切り、どの行を見ればよいかをずんだもんが解説する版です。

<video controls preload="metadata" src="../../media/moonotype-lua-font-demo.mp4" poster="../../media/moonotype-lua-font-demo.jpg" width="100%"></video>

Chromium の画面も録画しました。前半は FizzBuzz を 2 文字ずつ打ち込んでいくところで、打ち終わると下に答えが出ます。後半は 1 から 1,000 まで足すループです。空白なしでは赤い「error: out of fuel」が出て、行末に空白を 2 個ずつ足していくと 500500 に変わります。この録画だけ文字を 22 ピクセルで描いていて、出力の行が少しずつ右へずれて見えます（後述）。

<video controls muted playsinline preload="metadata" src="../../media/moonotype-lua-font-browser.mp4" poster="../../media/moonotype-lua-font-browser.jpg" width="100%"></video>

## 結果の Before / After

### HarfBuzz 15 では 7 本とも Lua と同じ答え

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/lua_run.py /tmp/lua-5.4.9/src/lua --reps 10 --out results/before/lua.json
Lua 5.4.9  Copyright (C) 1994-2026 Lua.org, PUC-Rio
program      lines ms (median of 10, process start included)
squares          5    4.973   1 1 2 4 3 9 4 16 5 25
fizzbuzz        15    4.183   1 2 Fizz 4 Buzz Fizz ...
fib             17    5.024   0 1 1 2 3 5 ...
primes           8    3.329   2 3 5 7 11 13 ...
factorial        1    4.941   3628800
bubblesort       5    3.890   1 3 5 7 9
collatz          1    4.985   111
limit cases in real Lua: digits-11=10000000000, array-fast-25=25, steps-loop-30000=450015000
7 programs as expected: 7/7, sweep sums wrong: 0 -&gt; results/before/lua.json
[exit 0 · 0.47 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/match.py /work/out/results/before/lua.json --out results/after/match.json
squares      30 chars -&gt;  39 glyphs  same as Lua (tab-&gt;space)  1 1 2 4 3 9 4 16 5 25
fizzbuzz    135 chars -&gt; 127 glyphs  same as Lua  1 2 Fizz 4 Buzz Fizz 7 ...
fib          62 chars -&gt;  80 glyphs  same as Lua  0 1 1 2 3 5 8 ...
primes      105 chars -&gt;  65 glyphs  same as Lua  2 3 5 7 11 13 17 ...
factorial    81 chars -&gt;  41 glyphs  same as Lua  3628800
bubblesort  147 chars -&gt;  98 glyphs  same as Lua  1 3 5 7 9
collatz      86 chars -&gt;  53 glyphs  same as Lua  111
7/7 programs print exactly what Lua prints -&gt; results/after/match.json
[exit 0 · 0.19 s]</code></pre></div>
<figcaption>左: Lua 5.4.9 の出力（7 本とも、あらかじめ書いておいた期待値と一致）。右: 同じ 7 本をフォントにかけ、HarfBuzz 15.0.0 で整形して読み取った出力</figcaption>
</figure>

7 本とも Lua と 1 文字も違いませんでした。違いは 1 つだけで、`print(i, i*i)` の区切りが Lua ではタブ、フォントでは空白です。README に「print は値の間にタブではなく空白を入れる」と書いてあるので、ここだけ空白にそろえて比べました。

7 本はどれも、プログラムだけの長さ（30〜147 文字）で答えが出ました。README の燃料表の「HarfBuzz 15.0 では行の長さ以下で足りる」と同じです。

### Chromium 145 では FizzBuzz は出るが、フィボナッチ数は出ない

<!-- fig:moonotype-lua-font-fig-match-result.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-match-result.svg" alt="7本の一致"><figcaption>README の 7 本の一致。Chromium 145 ではフィボナッチ数だけ出ない</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><img src="../../media/moonotype-lua-font-fizzbuzz.png" alt="Chromium 145 で FizzBuzz の 1 行の下に 1 から FizzBuzz までの 15 行が描かれている"></div>
<div class="compare-after"><img src="../../media/moonotype-lua-font-wrong-fib.png" alt="Chromium 145 でフィボナッチ数の 1 行の下に error: out of fuel と描かれている"></div>
<figcaption>どちらも Chromium 145 のスクリーンショット。左: FizzBuzz は Lua と同じ 15 行が描かれた。右: 1,000 未満のフィボナッチ数（62 文字）は、行を 1,000 文字にしても「error: out of fuel」</figcaption>
</figure>

Chromium 145 では 20 本中 19 本で、Lua と同じ答えが描かれました。描かれなかったのは README の 7 本の 1 つ、`local a, b = 0, 1 while a &lt; 1000 do print(a) a, b = b, a+b end` です。行の長さを 62 文字から 8,000 文字まで変えても、答えは一度も出ませんでした。HarfBuzz 15 では、空白なしの 62 文字で答えが出ます。

README の燃料表では、このプログラムは Chromium main で 6 文字分の燃料で足ります。README の Chromium main は 2026 年 12 月の開発版で、今回の Chromium 145（Playwright 1.58 に入っている版）はそれより前のメジャー版です。原因（Chromium 145 の HarfBuzz の版か、Chromium 側の処理か）は突き止めていません。

### 燃料の正体は HarfBuzz の演算回数の上限

<!-- fig:moonotype-lua-font-fig-fuel-identity.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-fuel-identity.svg" alt="燃料の正体"><figcaption>1〜1,000 の和に要る行の長さ。演算上限だけが効く</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/moonotype-lua-font-chart-fuel.svg" alt="ループの回数と、答えが出る最短の行の長さの関係。HarfBuzz 15 と Chromium 145 は回数に比例して伸び、演算上限を256倍にした HarfBuzz は平らなまま"><figcaption>1 から N まで足すループで、答えが出る最短の行の長さ。速い段（左）でも機械（右）でも N に比例して伸びる。演算の上限だけを 256 倍にした HarfBuzz は空白なしで足りる</figcaption></figure>

| プログラム | 文字数 | HarfBuzz 15（wheel） | 同（C、標準の上限） | 同（演算上限 256 倍） | 同（グリフ数上限 256 倍） | Chromium 145 |
|---|---|---|---|---|---|---|
| fast-1000 | 44 | 141 | 141 | 44 | 141 | 70 |
| fast-3000 | 44 | 479 | 479 | 44 | 479 | 238 |
| fast-5000 | 44 | 819 | 819 | 44 | 819 | 408 |
| fast-10000 | 45 | 1669 | 1669 | 45 | 1669 | 836 |
| machine-300 | 103 | 275 | 275 | 103 | 275 | 130 |
| machine-1000 | 104 | 1033 | 1033 | 104 | 1033 | 485 |
| machine-3000 | 104 | 3439 | 3439 | 104 | 3439 | 1608 |

数字は「答えが出る最短の行の長さ（文字）」です。`fast-` は名前 1 つのループで、README のいう速い段（fast tier）で動きます。`machine-` は名前を 8 つに増やして速い段の条件から外したもので、遅い「機械」で動きます。

- uharfbuzz と、同じソースを標準の上限でビルドした C 版は、20 本すべてで同じ値でした。
- 演算回数の上限（`HB_BUFFER_MAX_OPS_FACTOR`）だけを 256 倍にしたビルドは、20 本すべてが空白なしで答えを出しました。グリフ数の上限（`HB_BUFFER_MAX_LEN_FACTOR`）を 256 倍にしても、値は 1 つも変わりませんでした。燃料は README の説明どおり、HarfBuzz の演算回数の上限です。
- 1 から 10,000 まで足すには、HarfBuzz 15 で 1,669 文字の行（空白 1,624 個）が要りました。N を 1,000 → 10,000 と 10 倍にすると、行は 141 → 1,669 文字とほぼ 12 倍になりました。
- Chromium 145 は、HarfBuzz 15 の約半分の長さで足りました（N = 1,000 で 70 文字、機械の N = 3,000 で 1,608 文字）。README は「新しい HarfBuzz（Chromium main）は 15.0 より多く数える」と書いています。今回の Chromium 145 では逆で、少なく済みました。

速い段と機械の差も見えます。N = 1,000 で、速い段は 141 文字、機械は 1,033 文字です。README の「速い段に乗らないと 4〜12 倍の燃料が要る」と同じくらいの比（約 7 倍）でした。

### 時間も仕事量に比例する

<!-- fig:moonotype-lua-font-fig-time-grows.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-time-grows.svg" alt="時間も比例する"><figcaption>1 行の処理時間はループの回数にほぼ比例する</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/moonotype-lua-font-chart-time.svg" alt="ループの回数と1行の処理時間の関係。HarfBuzz と Chromium はどちらも回数にほぼ比例する"><figcaption>1 行の処理時間（中央値）。HarfBuzz は hb_shape() だけ、Chromium は 1 行のレイアウト全体</figcaption></figure>

| プログラム | HarfBuzz 15 の行（文字） | HarfBuzz 15（ms、中央値と範囲） | Chromium 145 の行（文字） | Chromium 145（ms） |
|---|---|---|---|---|
| squares | 30 | 0.07（0.0687〜0.0987） | 30 | 0.2（0.2〜0.3） |
| fizzbuzz | 135 | 0.2136（0.2116〜0.2579） | 135 | 0.3（0.3〜0.3） |
| collatz | 86 | 0.3745（0.3694〜0.4163） | 86 | 0.7（0.6〜1.2） |
| fast-1000 | 141 | 5.8361（5.5223〜6.2088） | 70 | 9.8（9.5〜11） |
| fast-10000 | 1669 | 60.5351（58.6749〜64.1471） | 836 | 102.5（99.5〜104.8） |
| machine-300 | 275 | 7.8328（7.2949〜8.3833） | 130 | 8（7.8〜9.5） |
| machine-3000 | 3439 | 87.8551（87.0138〜91.7226） | 1608 | 92.9（92.5〜97.2） |

README の 7 本は、HarfBuzz で 1 行 0.07〜0.37 ms でした。README の Ferristype との比較表（258〜1,312 µs）より速いですが、測った機械も版も違うので、そのまま比べられる数字ではありません。同じ行を普通の等幅フォント Liberation Mono で整形すると、HarfBuzz では最大 0.029 ms でした。1 から 10,000 まで足すと、HarfBuzz で 60.5 ms、Chromium で 102.5 ms かかりました。1 行のレイアウトに 0.1 秒かかるので、画面が目に見えて止まります。

答えが出ないフィボナッチ数の行（1,000 文字）は、Chromium で 378.4 ms かかりました。燃料が尽きるまで回り続けるので、行を長くするほど遅くなります。

グリフ数は、最後にはほぼ行の長さと同じになります。計算の途中で使った見えないグリフは、最後のルックアップがまとめて消すからです。たとえば FizzBuzz は 135 文字から 127 グリフ、N = 10,000 のループは 1,669 文字から 1,659 グリフでした。

### 新しいページで最初に描いたときだけ、答えが 14,362 少ない

<!-- fig:moonotype-lua-font-fig-first-render.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-first-render.svg" alt="最初の描画のずれ"><figcaption>Chromium 145 の新しいページでは最初の描画だけ 14,362 少ない</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="最初の描画,2 回目以降">
<div class="compare-before"><img src="../../media/moonotype-lua-font-first-fast-1000.png" alt="新しいページで最初に描いた1行。答えが486138と描かれている"></div>
<div class="compare-after"><img src="../../media/moonotype-lua-font-fast-1000-fuelled.png" alt="2回目以降に描いた同じ1行。答えが500500と描かれている"></div>
<figcaption>Chromium 145 で 1 から 1,000 まで足すループ。左: 新しいページで最初に描いた 1 行は 486138。右: 同じページで描き直すと 500500（Lua と同じ）</figcaption>
</figure>

各プログラムについて、新しいページを開いて最初に描いた 1 行と、描き直した 1 行を比べました。20 本中 4 本（速い段の N = 1,000、3,000、5,000、10,000）で、最初の描画だけが違う答えになりました。保存した画像から読むと、486138、4487138、12488138、49990638 で、正しい値（500500、4501500、12502500、50005000）よりどれも 14,362 少ない値です。2 回目以降は 4 本とも正しい答えでした。

この現象は、探索中に別々のブラウザで 3 回、本番前の試走で 1 回、記録した本番で 1 回、同じように出ました。HarfBuzz 15 は、新しいプロセスで最初の 1 回だけ整形しても、20 本すべて正しい答えでした。原因は突き止めていません。

### README の制約は 17 件中 16 件が書かれたとおり

<!-- fig:moonotype-lua-font-fig-limits-check.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-limits-check.svg" alt="制約の検証"><figcaption>README の制約 17 件の検証。違ったのは機械の末尾呼び出し</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/moonotype-lua-font-chart-depth.svg" alt="再帰の書き方ごとに、正しい答えが返った最大の深さ。速い段の 1+d(n-1) は 107、d(n-1)+1 は 215、機械は 15、速い段の末尾呼び出しは 4,678、機械の末尾呼び出しは 15"><figcaption>再帰はどこまで深く呼べたか。右は次の深さで出たエラーと README の記述</figcaption></figure>

すべて HarfBuzz 15 で、行を 40,000 文字にして燃料が足りない状態を避けて試しました。

| ケース | README のとおりなら | フォント | 一致 | 本物の Lua |
|---|---|---|---|---|
| `digits-10` | 9999999999 | 9999999999 | ○ | 9999999999 |
| `digits-11` | error: number too big | error: number too big | ○ | 10000000000 |
| `digits-add` | error: number too big | error: number too big | ○ | 10000000000 |
| `digits-mul-10` | 9999900000 | 9999900000 | ○ | 9999900000 |
| `digits-mul-11` | error: number too big | error: number too big | ○ | 99999000000 |
| `array-fast-24` | 24 | 24 | ○ | 24 |
| `array-fast-25` | error: no room left for arrays | error: no room left for arrays | ○ | 25 |
| `array-fast-2x24` | 48 | 48 | ○ | 48 |
| `array-machine-12+12` | 24 | 24 | ○ | 24 |
| `array-machine-12+13` | error: no room left for arrays | error: no room left for arrays | ○ | 25 |
| `depth-fast-100` | 100 | 100 | ○ | 100 |
| `depth-fast-150` | error: stack overflow | error: stack overflow | ○ | 150 |
| `depth-machine-15` | 15 | 15 | ○ | 15 |
| `depth-machine-17` | error: stack overflow | error: stack overflow | ○ | 17 |
| `tail-fast-4000` | 7 | 7 | ○ | 7 |
| `tail-machine-100` | 7 | error: stack overflow | × | 7 |
| `steps-loop-30000` | error: too many steps | error: too many steps | ○ | 450015000 |

- 数値は 10 桁（9999999999）まで出て、11 桁になると `number too big` でした。足し算やかけ算で 11 桁になっても同じです。本物の Lua は 64 ビット整数なので、そのまま 10000000000 を出します。
- 配列は、速い段では 1 本につき 24 要素で、2 本なら合わせて 48 要素まで入りました。機械では全部の配列で 24 要素を分け合い、12 + 13 個で `no room left for arrays` になりました。ページの「配列は全部で 24 要素」は機械の場合の話で、速い段では 1 本ずつ 24 要素です（README には両方書いてあります）。
- 再帰は、速い段の `return 1+d(n-1)` が 107 段まで（README は「約 100 段」）、`return d(n-1)+1` は 215 段まででした。機械では 15 段（`d(0)` を含めて 16 回の呼び出し）までで、README の「16 回以下」のとおりです。
- README と違ったのは、機械での末尾呼び出し（`return f(n-1)`）です。README は「関数が最後に自分を呼ぶなら深さに上限はない」と書いていますが、名前を増やして機械で動かすと 16 段目で `stack overflow` になりました。速い段では 4,678 段まで呼べました。4,679 段目は、1 引数だと `too many steps`、2 引数だと `stack overflow` で止まります。
- 「20,224 ステップで止まる」は、ステップとループの回数が 1 対 1 ではありません。速い段のループは 10,000 回まで、機械のループは 4,464 回まで回り、その次の回数で `too many steps` になりました。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:moonotype-lua-font-fig-what-not-shown.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-what-not-shown.svg" alt="示さないこと"><figcaption>今回の数字から言えることと言えないこと</figcaption></figure>
<!-- /fig -->

- **一致** は、HarfBuzz では描かれた文字を読み戻して Lua の出力と 1 行ずつ比べました。Chromium では、プログラムの行の下の帯をピクセル単位で比べました。比較用の帯（`io.write` で Lua の出力を描かせたもの）は、HarfBuzz 15 で Lua の出力どおりに読み戻せることを確かめてから使っています。比較用の帯が 2 回とも同じに描かれることと、燃料切れの帯と違うことも確かめました。
- **燃料** は二分探索で求め、見つけた長さの 1 文字先と 7 文字先（Chromium は 9 文字先）でも答えが出ることを確かめました。HarfBuzz は 40,000 文字まで、Chromium は 8,000 文字まで試しています。
- **時間** は、HarfBuzz は `hb_shape()` だけを、最初の 1 回を捨ててから 10 回測りました。Chromium は新しい `<pre>` を足して `getBoundingClientRect()` を呼ぶまでを、最初の 1 回を捨ててから 5 回測りました。Chromium が整形済みの行を使い回さないよう、回ごとに行末の空白を 1 個ずつ変えています。Chromium の時計は 0.1 ms 刻みなので、1 ms 未満の値は粗い数字です。表の数字は記録した本番の 1 回分です。本番前の試走（他の実験と CPU を分け合っていた可能性がある）では、中央値が HarfBuzz で最大 34%、Chromium で最大 33% 高く出ました。燃料・答え・制約の結果は、すべての回で同じでした。
- **対照** として、同じ行を Liberation Mono で整形しました。Moonotype の時間のほとんどは、フォントの中のインタプリタが使っています。
- Before の Lua は、`lua -e` 1 回が 3.3〜5.0 ms（中央値、プロセスの起動を含む）でした。フォントの整形時間とは測っているものが違うので、速さの比較には使っていません。
- **示さないこと**: 測ったのは 1 台の機械（Apple シリコン上の aarch64 コンテナ、CPU 2 個）だけです。HarfBuzz 15.0.0 と Chromium 145 だけで、README が測った Chromium main、Firefox、Safari（CoreText）は試していません。Chromium 145 の中の HarfBuzz の版も確かめていません。フィボナッチ数が出ない理由と、最初の描画で答えがずれる理由は突き止めていません。文字列の制約（30 個、つなげた文字列 50 個）と名前の数の制約は試していません。
- 文字の大きさによって、Chromium の出力の行が少しずつ右にずれて描かれました。16 ピクセルと 22 ピクセル（1 文字の幅がピクセルの整数にならない）では起き、20 ピクセル（1 文字がちょうど 12 ピクセル）では起きませんでした。ピクセル照合はすべて 20 ピクセルで行いました。

## まとめ

<!-- fig:moonotype-lua-font-fig-summary.svg -->
<figure class="diagram"><img src="../../media/moonotype-lua-font-fig-summary.svg" alt="まとめ"><figcaption>学びと限界のまとめ</figcaption></figure>
<!-- /fig -->

- HarfBuzz 15.0.0 では、README の 7 本がすべて本物の Lua 5.4.9 と同じ答えを描きました。
- 燃料は HarfBuzz の演算回数の上限そのものでした。上限を 256 倍にすると空白はいらず、グリフ数の上限は関係ありません。必要な燃料と時間は、ループの回数にほぼ比例して伸びます。
- Chromium 145 では、7 本中 1 本（フィボナッチ数）が答えを出しませんでした。また、新しいページで最初に描いたときだけ、答えが 14,362 少なく出るケースがありました。同じフォントでも、整形エンジンの版によって描かれる答えが変わります。
- README の制約は 17 件中 16 件が書かれたとおりでした。違ったのは、機械での末尾呼び出しが 16 段で止まることです。

## 再現方法

```sh
uv run digest term moonotype-lua-font            # 取得（ネットワークあり）→ 手順（--network none）→ 録画 → グラフ
uv run digest term moonotype-lua-font --no-run   # run.json を使い回して録画とグラフだけやり直す
```

実験は `experiments/moonotype-lua-font/` にあります（`steps.toml`、`fetch.sh`、`lab/`、`notes.md`）。結果の JSON とスクリーンショットは `sandbox/out/moonotype-lua-font/results/` に出ます。

VOICEVOX:ずんだもん
