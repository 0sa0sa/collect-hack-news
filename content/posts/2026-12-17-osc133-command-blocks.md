+++
title = "ターミナルはコマンドの区切りをどう知るか: プロンプトの推測と OSC 133 の目印を比べた"
date = 2026-12-17
tags = ["terminal", "bash", "shell", "osc133", "benchmark", "hands-on"]
summary = "コマンドと出力を 1 つのブロックにまとめるターミナルは、区切りをどう見つけるのか。正解の分かる 200 件を bash に打ち込み、切り出しが完全に合った割合を比べた。プロンプトの見た目を探す正規表現は 65%、ユーザー名とホスト名を教えても 85%。OSC 133 の目印をそのまま読むと 90% で、構文エラーと、目印そのものを含む出力で失敗した。規則を 2 つ足すと 100% になった。割合は選んだ配合での値。目印の手間は 1 コマンドあたり約 13 マイクロ秒だった。"
video = "osc133-command-blocks-explainer.mp4"
poster = "osc133-command-blocks-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:osc133-command-blocks-fig-terminal-and-shell.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-terminal-and-shell.svg" alt="ターミナルとシェル"><figcaption>ターミナルは描く係、シェルは実行する係</figcaption></figure>
<!-- /fig -->

<!-- fig:osc133-command-blocks-fig-one-mixed-stream.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-one-mixed-stream.svg" alt="全部が混ざって届く"><figcaption>プロンプト・コマンド・出力は 1 本の列に混ざる</figcaption></figure>
<!-- /fig -->

この記事は、ターミナルを「コマンドを打つ黒い画面」として使っている人なら読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**ターミナルとシェル。** この 2 つは別のプログラムです。シェル（今回は bash）は、打たれたコマンドを解釈して実行します。ターミナルは、キー入力をシェルに渡し、返ってきた文字を画面に描きます。両者をつなぐのが疑似端末（pty）で、ターミナルに届くのは 1 本のバイトの列だけです。

**プロンプト。** `user@host:~$ ` のように、シェルが「次をどうぞ」と出す文字列です。bash では変数 `PS1` で見た目を決めます。`for` などを複数行に分けて打つと、2 行目からは `PS2`（既定は `> `）が出ます。

**区切りが分からない問題。** プロンプトも、打った文字も、コマンドの出力も、同じ 1 本の列に混ざって届きます。どこまでがコマンドで、どこからが出力かという印は、もともと入っていません。「直前の出力だけコピーする」「失敗したコマンドに赤い線を付ける」といった機能を作るには、区切りを見つける必要があります。

**エスケープシーケンス。** 文字の色を変えるときなどに使う、画面には出ない制御用の文字列です。ESC という文字で始まります。そのうち `ESC ]` で始まるものを OSC と呼びます。

**OSC 133。** シェルが区切りを知らせるための OSC です。目印は 4 つあります。

| 目印 | 意味 |
|---|---|
| `A` | プロンプトの始まり |
| `B` | プロンプトの終わり（ここから打ったコマンド） |
| `C` | 出力の始まり |
| `D;番号` | コマンドの終わりと終了コード |

**終了コード。** コマンドが終わるときに返す数字です。0 が成功、それ以外は失敗を表します。ふつうは画面に出ません。

**正規表現。** 「英数字が続き、次に @ が来る」のような、文字の並びの型を書く記法です。

## 何を試したか

<!-- fig:osc133-command-blocks-fig-two-approaches.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-two-approaches.svg" alt="推測と目印を比べる"><figcaption>推測 2 種類と目印 2 種類、計 4 方式を比較</figcaption></figure>
<!-- /fig -->

2026-12-16 に公開された [Termina: a lightweight Warp-style terminal, written in Lyra](https://lyra-website.avrame.workers.dev/blog/termina/)（[Lobsters のスレッド](https://lobste.rs/s/nn74rz/termina_lightweight_warp_style_terminal)）は、自作ターミナルの紹介記事です。コマンドと出力を 1 枚のカード（ブロック）にまとめる機能について、「プロンプトの推測ではなく、標準のシェル統合の目印から作る」と説明しています。どのくらい違うのかという数字はありません。

そこで、この技法だけを取り出して比べました。**Termina 本体は取得も実行もしていません。** 以下の結果は、自作の小さな読み取りプログラムのもので、Termina の性能や不具合を示すものではありません。

- **Before**: ふつうの bash の出力から、プロンプトの見た目に合う場所を正規表現で探す。
- **After**: bash に OSC 133 の目印を出させ、それを読む。

指標は 4 つです。

1. 区切りの正解率（%）: コマンドの文字列と出力がどちらも完全に合い、余分なブロックもない割合。
2. 出力の完全一致率（%）: 切り出した出力だけを見て、正解と 1 文字も違わない割合。
3. 終了コードの取得率（%）。
4. 目印を出す手間: `true`（何もしないコマンド）1 回あたりの時間。

## なぜ選んだか

この日の収集データでの fit スコアは 0.688 で、116 件中 46 位でした。選んだ理由は 2 つです。

- 「推測ではなく目印で」という主張は、正解を用意すれば正解率という数字にできます。
- bash と疑似端末だけで試せるので、GUI も外部のバイナリも要りません。

指標は、ブロック表示で実際に困る場面から決めました。区切りがずれるとコピーする範囲が狂い、終了コードがないと失敗の印を付けられません。目印のせいでプロンプトが遅くなるなら、その損も知る必要があります。

## 環境（サンドボックス）

- Docker コンテナの中で、bash 5.2.21 と Python 3.12.3 を使いました。CPU は 2 個、メモリは 2 GB です。
- 隔離は `--cap-drop=ALL` と `--security-opt no-new-privileges`。ホームディレクトリや認証情報はマウントしていません。
- ネットワークは全手順で切りました（`--network none`）。イメージにあるものだけで足りたので、追加のダウンロードもありません。
- 打ち込むのは `echo`、`seq`、`printf`、`cat` などの無害なコマンドだけです。

## 仕組みの Before / After

違いは bash の設定ファイルだけで、プロンプトの見た目は同じです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-bash"># Before: Debian&#x27;s default prompt, nothing else.
PS1=&#x27;\u@\h:\w\$ &#x27;
PS2=&#x27;&gt; &#x27;</code></pre></div>
<div class="compare-after"><pre><code class="language-bash"># After: the same prompt, plus OSC 133 marks (invisible to the user).
#   A prompt start   B command start   C output start   D;&lt;status&gt; command end
# aid=&lt;random&gt; tags this session&#x27;s marks; a parser may use it to spot foreign ones.
__aid=$(od -An -N8 -tx8 /dev/urandom); __aid=${__aid// /}
__osc_done() { local s=$?; printf &#x27;\e]133;D;%s;aid=%s\a&#x27; &quot;$s&quot; &quot;$__aid&quot;; return &quot;$s&quot;; }
PROMPT_COMMAND=__osc_done
PS0=&#x27;\e]133;C;aid=$__aid\a&#x27;
PS1=&#x27;\[\e]133;A;aid=$__aid\a\]\u@\h:\w\$ \[\e]133;B;aid=$__aid\a\]&#x27;
PS2=&#x27;\[\e]133;A;k=s;aid=$__aid\a\]&gt; \[\e]133;B;aid=$__aid\a\]&#x27;</code></pre></div>
<figcaption>before/bashrc と after/bashrc。PS0 はコマンドの実行直前、PROMPT_COMMAND はプロンプトを出す直前に働く</figcaption>
</figure>

After には、記事にある 4 つの目印のほかに 2 つ足しました。`k=s` は 2 行目以降のプロンプト（PS2）を区別する印で、kitty のシェル統合も同じ書き方をしています。`aid=` は起動ごとに変わる乱数で、使い道は後で説明します。

`echo hi` と `false` を打ったとき、ターミナルに届くバイト列はこうなります。制御文字は読めるように置き換えました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/blocks.py raw --shell before
ESC[?2004hpwuser@sandbox:/tmp$ echo hiCRLF
ESC[?2004lCRhiCRLF
ESC[?2004hpwuser@sandbox:/tmp$ falseCRLF
ESC[?2004lCRESC[?2004hpwuser@sandbox:/tmp$ 
[exit 0 · 0.08 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/blocks.py raw --shell after
  ESC]133;D;0;aid=906575e4f6daa195BEL
  ESC[?2004h
  ESC]133;A;aid=906575e4f6daa195BEL
  pwuser@sandbox:/tmp$ 
  ESC]133;B;aid=906575e4f6daa195BEL
  echo hiCRLF
ESC[?2004lCR
  ESC]133;C;aid=906575e4f6daa195BEL
  hiCRLF

  ESC]133;D;0;aid=906575e4f6daa195BEL
  ESC[?2004h
  ESC]133;A;aid=906575e4f6daa195BEL
  pwuser@sandbox:/tmp$ 
  ESC]133;B;aid=906575e4f6daa195BEL
  falseCRLF
ESC[?2004lCR
  ESC]133;C;aid=906575e4f6daa195BEL
  ESC]133;D;1;aid=906575e4f6daa195BEL
  ESC[?2004h
  ESC]133;A;aid=906575e4f6daa195BEL
  pwuser@sandbox:/tmp$ 
  ESC]133;B;aid=906575e4f6daa195BEL
  
[exit 0 · 0.07 s]</code></pre></div>
<figcaption>同じ 2 つのコマンドで届くバイト列。After では false の終了コード 1 が D;1 として届く</figcaption>
</figure>

読み取る側の中心部分です。Before の正規表現は 2 種類用意しました。**一般**は、行頭にある `誰か@どこか:場所$ ` を探します。**調整済み**は、自分のユーザー名とホスト名を知っていて、行の途中でも見つけます。どちらも、`> ` で始まる続きの行をコマンドにつなぎます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python"># user@host:path$ at the start of a line: the shape of Debian&#x27;s default prompt, any user, any host.
GENERIC = r&quot;^[\w.-]+@[\w.-]+:[^\s$#]*[$#] &quot;


def tuned(user: str, host: str) -&gt; str:
    &quot;&quot;&quot;Knows this machine&#x27;s user and host, so it need not start a line.&quot;&quot;&quot;
    return rf&quot;{re.escape(user)}@{re.escape(host)}:[^\s$#]*[$#] &quot;


def by_regex(stream: bytes, prompt: str) -&gt; list[Block]:
    text, where = [], []
    for kind, off, s in tokens(stream):
        if kind == &quot;text&quot;:
            text.append(s)
            where.extend(range(off, off + len(s)))
    text = &quot;&quot;.join(text)
    where.append(len(stream))
    hits = list(re.finditer(prompt, text, re.M))
    blocks = []
    for i, m in enumerate(hits):
        body = text[m.end():hits[i + 1].start() if i + 1 &lt; len(hits) else len(text)]
        command, _, rest = body.partition(&quot;\n&quot;)
        while rest.startswith(&quot;&gt; &quot;):  # PS2: the command goes on
            line, _, rest = rest[2:].partition(&quot;\n&quot;)
            command += &quot;\n&quot; + line
        if command:  # the last prompt has nothing typed after it
            blocks.append(Block(where[m.end()], utf8(command), utf8(rest), None))
    return blocks</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def by_marks(stream: bytes, strict: bool = False) -&gt; list[Block]:
    &quot;&quot;&quot;Plain: A/B/C/D taken at face value. strict adds two rules:
    1. ignore marks whose aid= is not the one on the session&#x27;s first mark;
    2. D without C (bash never started the command): the output began after the typed line.&quot;&quot;&quot;
    blocks: list[Block] = []
    state, aid, typed = None, None, 0
    cur: Block | None = None
    for kind, off, s in tokens(stream):
        if kind == &quot;text&quot;:
            if state == &quot;command&quot;:
                if cur is None:
                    cur = Block(off, &quot;&quot;, &quot;&quot;, None)
                cur.command += s
            elif state == &quot;output&quot; and cur:
                cur.output += s
            continue
        if not s.startswith(&quot;133;&quot;):
            continue
        mark, *opts = s[4:].split(&quot;;&quot;)
        if strict:
            tag = next((o for o in opts if o.startswith(&quot;aid=&quot;)), None)
            aid = aid or tag
            if tag is None or tag != aid:
                continue
        if mark == &quot;A&quot;:
            state = &quot;prompt&quot;
            if &quot;k=s&quot; not in opts:
                cur = None
        elif mark == &quot;B&quot;:
            state = &quot;command&quot;
            typed = len(cur.command) if cur else 0
        elif mark == &quot;C&quot;:
            state = &quot;output&quot;
        elif mark == &quot;D&quot;:
            if cur:
                if strict and state == &quot;command&quot;:
                    line, _, rest = cur.command[typed:].partition(&quot;\n&quot;)
                    cur.command, cur.output = cur.command[:typed] + line, rest
                cur.status = int(opts[0]) if opts and opts[0].isdigit() else None
                blocks.append(cur)
            state, cur = None, None
    for b in blocks:
        b.command, b.output = utf8(b.command).removesuffix(&quot;\n&quot;), utf8(b.output)
    return blocks</code></pre></div>
<figcaption>lab/parsers.py から。左が正規表現、右が目印の読み取り</figcaption>
</figure>

After も 2 種類です。**そのまま**は目印をすべて信じます。**規則 2 つ追加**（コードの `strict`）は、次の 2 つを足しました。

1. `aid=` の値がこのセッションのものと違う目印は無視する。
2. `C` がないまま `D` が来たら、打った行の次からを出力とみなす。

## ターミナルの Before / After

コンテナで実際に動かした手順の録画です。長い待ちは早送りしています。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/osc133-command-blocks-term-before.mp4" poster="../../media/osc133-command-blocks-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/osc133-command-blocks-term-after.mp4" poster="../../media/osc133-command-blocks-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が正規表現（5 手順）、右が目印（9 手順）</figcaption>
</figure>

同じ録画を手順ごとに区切り、どの行を見ればよいかをずんだもんが解説する版です。

<video controls preload="metadata" src="../../media/osc133-command-blocks-demo.mp4" poster="../../media/osc133-command-blocks-demo.jpg" width="100%"></video>

## 結果の Before / After

### まず 6 件で見る

<!-- fig:osc133-command-blocks-fig-why-regex-fails.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-why-regex-fails.svg" alt="推測が外れた理由"><figcaption>改行なしの出力と、記録の中のプロンプトで失敗</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/blocks.py demo --shell before --parser regex
6 commands typed, regex found 8 blocks
[1] status=?  command=&#x27;echo build-0 ok&#x27;
      output=&#x27;build-0 ok\n&#x27;
[2] status=?  command=&quot;sh -c &#x27;echo error: task-0 &gt;&amp;2; exit 1&#x27;&quot;
      output=&#x27;error: task-0\n&#x27;
[3] status=?  command=&#x27;printf done-0&#x27;
      output=&#x27;&#x27;
[4] status=?  command=&#x27;true 0&#x27;
      output=&#x27;&#x27;
[5] status=?  command=&#x27;cat session-0.log&#x27;
      output=&#x27;&#x27;
[6] status=?  command=&#x27;make test-0&#x27;
      output=&#x27;ok 0\n&#x27;
[7] status=?  command=&#x27;exit&#x27;
      output=&#x27;&#x27;
[8] status=?  command=&#x27;for f in a0 b0; do\n  echo &quot;file $f&quot;\ndone&#x27;
      output=&#x27;file a0\nfile b0\n&#x27;
[exit 0 · 0.17 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/blocks.py demo --shell after --parser marks
6 commands typed, marks found 6 blocks
[1] status=0  command=&#x27;echo build-0 ok&#x27;
      output=&#x27;build-0 ok\n&#x27;
[2] status=1  command=&quot;sh -c &#x27;echo error: task-0 &gt;&amp;2; exit 1&#x27;&quot;
      output=&#x27;error: task-0\n&#x27;
[3] status=0  command=&#x27;printf done-0&#x27;
      output=&#x27;done-0&#x27;
[4] status=0  command=&#x27;true 0&#x27;
      output=&#x27;&#x27;
[5] status=0  command=&#x27;cat session-0.log&#x27;
      output=&#x27;pwuser@sandbox:/tmp/w$ make test-0\nok 0\npwuser@sandbox:/tmp/w$ exit\n&#x27;
[6] status=0  command=&#x27;for f in a0 b0; do\n  echo &quot;file $f&quot;\ndone&#x27;
      output=&#x27;file a0\nfile b0\n&#x27;
[exit 0 · 0.16 s]</code></pre></div>
<figcaption>同じ 6 件を打った結果。正しいブロックは 6 個</figcaption>
</figure>

Before は 8 個のブロックを見つけました。ずれたのは 2 か所です。

- `printf done-0` は末尾に改行を出しません。次のプロンプトが `done-0` のすぐ後ろに続いて `done-0pwuser@…` という並びになり、ユーザー名の一部に見えてしまいます。出力は空と判定されました。
- `cat session-0.log` は、以前の作業記録を表示するだけのコマンドです。記録の中のプロンプトを本物と取り違え、実行していない `make test-0` と `exit` がブロックになりました。

After は 6 個とも正しく、終了コードも取れました。

### 200 件での正解率

<!-- fig:osc133-command-blocks-fig-accuracy-bars.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-accuracy-bars.svg" alt="200 件での正解率"><figcaption>4 方式の正解率。割合は選んだ配合での値</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/osc133-command-blocks-chart-accuracy.svg" alt="10 種類のコマンドごとの正解率の表。全体は正規表現の一般 65%、調整済み 85%、目印そのまま 90%、規則 2 つ追加 100%"><figcaption>種類ごとの正解率。どの種類も 0% か 100% に分かれた</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/blocks.py score --shell before --parser regex --out results/before/regex.json
shell=before parser=regex: 200 commands x 10 orders, median % (min-max if it moved)
  kind        boundary            output              status              
  plain       100.0               100.0                 0.0               
  fail        100.0               100.0                 0.0               
  empty       100.0               100.0                 0.0               
  nonl          0.0                 0.0                 0.0               
  multi       100.0               100.0                 0.0               
  look_other    0.0                 0.0                 0.0               
  look_same     0.0                 0.0                 0.0               
  quote         0.0                 0.0                 0.0               
  syntax      100.0               100.0                 0.0               
  rawmarks    100.0               100.0                 0.0               
  ALL          65.0                65.0                 0.0               
  blocks found per session: 260.0 (truth: 200)
[exit 0 · 36.64 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/blocks.py score --shell after --parser marks --out results/after/marks.json
shell=after parser=marks: 200 commands x 10 orders, median % (min-max if it moved)
  kind        boundary            output              status              
  plain       100.0               100.0               100.0               
  fail        100.0               100.0               100.0               
  empty       100.0               100.0               100.0               
  nonl        100.0               100.0               100.0               
  multi       100.0               100.0               100.0               
  look_other  100.0               100.0               100.0               
  look_same   100.0               100.0               100.0               
  quote       100.0               100.0               100.0               
  syntax        0.0                 0.0               100.0               
  rawmarks      0.0                 0.0                 0.0               
  ALL          90.0                90.0                95.0               
  blocks found per session: 210.0 (truth: 200)
[exit 0 · 38.12 s]</code></pre></div>
<figcaption>200 件 × 10 通りの順序。左が一般の正規表現、右が目印をそのまま読む方式</figcaption>
</figure>

- **一般の正規表現は 65%** でした。改行なしの出力、プロンプトに似た行、`> ` で始まる行で失敗し、200 件に対して 260 個のブロックを作りました。
- **調整済みの正規表現は 85%** でした。改行なしと、別ホストのプロンプトは解決します。自分と同じプロンプトを含む出力と、`> ` で始まる行は区別できません。
- **目印をそのまま読むと 90%** でした。プロンプトに似た出力はすべて正しく切れます。その代わり、正規表現なら正解する 2 種類で失敗しました。
- **規則を 2 つ足すと 100%** になりました。

出力の完全一致率は、4 方式とも区切りの正解率と同じ値でした。

### 目印が失敗した 2 種類

<!-- fig:osc133-command-blocks-fig-why-marks-fail.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-why-marks-fail.svg" alt="目印も失敗した"><figcaption>C が来ない場合と、古い目印が紛れる場合</figcaption></figure>
<!-- /fig -->

**構文エラー。** `echo 0 )` のように文法が間違っていると、bash はコマンドを実行しません。`C` を出す `PS0` も働かず、`B` の次に `D;2` が来ます。4 つの目印が必ずそろうと思って読むと、エラー文までコマンドの一部になります。

**目印そのものを含む出力。** 目印つきのセッションを記録したファイルを `cat` すると、中の古い目印がそのまま届きます。すると `cat` のブロックが消え、打っていない `make old-0`（終了コード 7）と `exit` の 2 つに化けました。目印も、同じ列に混ざって届く点ではプロンプトと変わりません。乱数の `aid=` を照合すると、古い目印を無視できました。

### 終了コード

| 方式 | 取れた割合 |
|---|---|
| 正規表現（一般・調整済み） | 0% |
| 目印（そのまま） | 95% |
| 目印（規則 2 つ追加） | 100% |

正規表現の 0% は、精度の問題ではありません。既定のプロンプトには終了コードが書かれていないので、読みようがないのです。プロンプトに終了コードを表示する設定なら拾えるはずですが、試していません。

### 目印を出す手間

<!-- fig:osc133-command-blocks-fig-mark-overhead.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-mark-overhead.svg" alt="目印の手間はわずか"><figcaption>目印で増えた時間は 1 回 12.7 マイクロ秒</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/osc133-command-blocks-chart-overhead.svg" alt="true 1 回あたりの時間。目印なし 14.5、目印あり 27.2、対照 14.7 マイクロ秒"><figcaption>true 1 回あたりの時間。目印ありは 12.7 マイクロ秒長い</figcaption></figure>

<pre><code>$ python3 lab/bench.py --reps 30 --out results/after/bench.json
`true` x 1000, 30 sessions each: ms per command
  plain        median 0.0145  IQR 0.0141-0.0148  min-max 0.0127-0.0158  46 bytes/command
  marks        median 0.0272  IQR 0.0261-0.0277  min-max 0.0221-0.0284  165 bytes/command
  plain-again  median 0.0147  IQR 0.0144-0.0151  min-max 0.0133-0.0157  46 bytes/command
  marks - plain: +12.7 microseconds per command
  plain-again - plain: +0.2 microseconds per command
[exit 0 · 3.30 s]</code></pre>

中央値は 14.5 → 27.2 マイクロ秒でした。比では 1.9 倍ですが、差は 12.7 マイクロ秒、つまり約 0.013 ミリ秒です。届くデータは 1 コマンドあたり 46 → 165 バイトに増えました。このうち `aid=` は自分で足したものなので、付けなければ減ります。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:osc133-command-blocks-fig-how-measured.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-how-measured.svg" alt="正解つきの 200 件"><figcaption>正解つき 200 件を 10 通りの順序で打って照合</figcaption></figure>
<!-- /fig -->

<!-- fig:osc133-command-blocks-fig-what-numbers-mean.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-what-numbers-mean.svg" alt="数字の読み方"><figcaption>割合はふだんの作業での失敗率ではない</figcaption></figure>
<!-- /fig -->

- **正解の作り方**: 出力と終了コードが作った時点で分かるコマンドを 200 件用意しました。さらに 1 件ずつ `bash -c` で実行し（疑似端末もプロンプトもなし）、200 件とも正解と合うことを確かめています。構文エラーだけは `bash -c` で文言の前置きが変わるため、メッセージの本体と終了コードを照合しました。
- **位置の決め方**: 各コマンドの開始位置は、打ち込む側のプログラムが送信時に記録しました。どちらの読み取り方式の判断も使っていません。
- **繰り返し**: 順序を変えた 10 セッションで、すべての値が同じでした。この繰り返しから分かるのは、結果が順序に左右されないことだけです。
- **対照 1**: 目印つきの記録を一般の正規表現で読むと、目印なしと同じ 65% でした。目印は見た目の文字を変えていません。
- **対照 2**: 目印を出さない bash を `strict` で読むと、ブロックは 0 個でした。推測をしないので、目印がなければ何も分かりません。元記事も、目印のないシェルや ssh 先ではふつうのターミナルとして動くと書いています。
- **対照 3**: 目印なしの時間をもう一度測ると 14.7 マイクロ秒で、差は 0.2 マイクロ秒でした。

読むときの注意点もあります。

- **65% や 90% は、選んだ配合で決まる値です。** 失敗しやすい出力をわざと多く入れました。ふだんの作業での失敗率ではありません。種類ごとの 0% と 100% のほうを見てください。
- **100% は、失敗を見てから規則を足した結果です。** 初めて見る入力でも 100% になるとは言えません。
- **時間は bash と読み取り側の往復だけです。** 画面に描く時間は含みません。
- **試していないこと**: zsh、画面幅での折り返し、複数行の貼り付け、vim のような全画面プログラム、裏で動くコマンドの出力、ssh 先、凝ったプロンプト。

## まとめ

<!-- fig:osc133-command-blocks-fig-wrap-up.svg -->
<figure class="diagram"><img src="../../media/osc133-command-blocks-fig-wrap-up.svg" alt="まとめ"><figcaption>推測の弱点、目印の利点、読み取り側の注意</figcaption></figure>
<!-- /fig -->

- プロンプトの見た目からの推測は、素直な出力なら当たります。プロンプトに似た行が出力に混ざると、自分の環境に合わせた正規表現でも見分けられませんでした。
- OSC 133 の目印は、その弱点をなくし、終了コードも運びます。手間は 1 コマンドあたり約 13 マイクロ秒でした。
- 目印を読むだけでは足りない場面もありました。自分で読み取りを書くなら、`C` が来ない場合と、出力に紛れた他人の目印の 2 つを先に考えておくとよさそうです。

## 再現方法

```sh
uv run digest term osc133-command-blocks   # 計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/osc133-command-blocks/results/after/summary.json   # 種類ごとの正解率と対照
cat sandbox/out/osc133-command-blocks/results/after/bench.json     # 時間の全サンプル
```

コードは `experiments/osc133-command-blocks/` にあります。`lab/workload.py` が正解、`lab/session.py` が打ち込み、`lab/parsers.py` が 2 つの読み取り方式です。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
