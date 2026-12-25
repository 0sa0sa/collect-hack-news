+++
title = "Guile の SXML を HTML にする: 標準の sxml->xml と Haunt の sxml->html を 50 文書で比べた"
date = 2026-12-25
tags = ["guile", "scheme", "sxml", "html", "haunt", "hands-on"]
summary = "2015 年の記事「Rendering HTML with SXML and GNU Guile」の主張を、Debian の Guile 3.0.10 で確かめた。標準の sxml->xml で作った 50 文書を html5lib で読み直すと、18 本で DOM が崩れた。空の script が <script /> になり、後ろの文書を全部飲み込む。記事の sxml->html（Haunt の 2015 年のコミット）では崩れが 7 本に減ったが、残りは script と style の中身をエスケープしてしまうためで、直ったのは 2024 年。最新の Haunt v0.4.0 は 0 本だった。一方、記事の売りの「© を &copy; にする」は、Haunt では 2015 年 7 月に外されていて再現しない。時間は、3 回通した中央値の比で sxml->xml の 1.33〜1.43 倍、記事の 2015 年版は 12〜15 倍だった。"
video = "guile-sxml-to-html-explainer.mp4"
poster = "guile-sxml-to-html-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:guile-sxml-to-html-fig-prereq-sxml.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-prereq-sxml.svg" alt="SXML とは"><figcaption>SXML は HTML を括弧の木で書き、変換関数が文字列にする</figcaption></figure>
<!-- /fig -->

<!-- fig:guile-sxml-to-html-fig-prereq-html-xml.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-prereq-html-xml.svg" alt="HTML と XML の違い"><figcaption>自己終了形と script の中身は HTML と XML で扱いが違う</figcaption></figure>
<!-- /fig -->

この記事は、HTML を少し書いたことがある人なら読めるように書いています。Scheme や HTML の構文解析に詳しい人は「何を試したか」まで飛ばしてください。

**Scheme と GNU Guile。** Scheme は Lisp の仲間のプログラミング言語で、プログラムもデータも「S 式」（括弧で入れ子にしたリスト）で書きます。GNU Guile は GNU プロジェクトの Scheme 処理系です。Guile はソースファイル（`.scm`）をそのまま読んで動かすこともできますが、ふつうは前もってバイトコード（`.go` ファイル。Go 言語とは無関係）にコンパイルし、Guile の仮想マシンで動かします。今回は比べる 4 つの変換器をすべてコンパイルしてから動かしました。

**SXML。** XML や HTML の文書を S 式で書く書き方です。`(p (@ (class "note")) "Hello")` は `<p class="note">Hello</p>` を表します。`@` で始まるリストが属性、残りが子要素や文字です。Guile には `(sxml simple)` というモジュールが付いていて、その `sxml->xml` は SXML を XML の文字列にします。

**HTML と XML の違い。** 似ていますが、文法の規則が違います。今回効いてくるのは 3 つです。

- **void 要素**: `br`・`img`・`input` など、中身を持たない決まった 13 種類の要素です。終了タグを書きません。`<br />` の `/` は HTML では飾りで、あってもなくても同じです。
- **それ以外の要素の `/>`**: XML では `<script />` は「中身が空の script」ですが、HTML では `/` が無視され、ただの開始タグ `<script>` になります。終了タグが来るまで、後ろが全部その要素の中身として読まれます。
- **script と style の中身**: HTML では「生の文字」として扱われ、`&lt;` のような文字参照を解釈しません。`<script>a &lt; b</script>` は JavaScript から見ると `a &lt; b` という文字そのもので、構文エラーになります。

**文字参照。** `&lt;`（`<`）や `&copy;`（`©`）のように、文字を名前や番号で書く方法です。`<` `>` `&` `"` は、本文や属性値に書くとタグや区切りと見分けられないので、必ず文字参照にします。`©` や `α` は、文書の文字コード（今はほぼ UTF-8）が正しく伝われば、そのまま書いてかまいません。

**DOM と html5lib。** ブラウザは HTML の文字列を読んで、要素の木（DOM）を作ります。HTML5 の仕様は、この読み方（壊れた HTML の直し方まで含めて）を細かく決めています。html5lib はこの仕様どおりに実装された Python のパーサーで、仕様に反する箇所を「パースエラー」として報告します。今回は、出力を html5lib に読ませて、できた木が SXML で意図した木と同じかを見ました。

**Haunt。** 記事の作者が作った、Guile で書かれた静的サイトジェネレーターです。記事の `sxml->html` は、Haunt の `(haunt html)` モジュールになって今も使われています。

**なぜ気にするのか。** テンプレート言語を使わず、データの木から HTML を組み立てる方法は、Lisp 系に限らず React の JSX などでも使われています。木から文字列にする最後の一段が HTML の規則を知らないと、見た目は正しそうな HTML が、ブラウザの中では別の木になります。

## 何を試したか

<!-- fig:guile-sxml-to-html-fig-prereq-dom.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-prereq-dom.svg" alt="DOM と読み直し"><figcaption>html5lib で読んだ木と、SXML で意図した木を比べる</figcaption></figure>
<!-- /fig -->

<!-- fig:guile-sxml-to-html-fig-what-we-tried.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-what-we-tried.svg" alt="4 通り × 50 文書"><figcaption>同じ 50 文書を 4 通りで HTML にし、4 つの指標で比べた</figcaption></figure>
<!-- /fig -->

2026-12-24 に Lobsters に投稿された [Rendering HTML with SXML and GNU Guile](https://dthompson.dev/posts/rendering-html-with-sxml-and-gnu-guile.html)（2015 年の記事、[Lobsters のスレッド](https://lobste.rs/s/re3mmm/rendering_html_with_sxml_gnu_guile_2015)）は、Guile 標準の `sxml->xml` を HTML に使うと次の問題が起きる、と書いています。

1. 中身のない `script` が `<script src="foo.js" />` になる。空文字列 `""` を子に入れれば直るが、毎回覚えておく必要がある。
2. `©` が `&copy;` にならない。
3. doctype を出せない。

そして、HTML の規則に合わせた `sxml->html`（void 要素の一覧と、約 250 個の名前付き文字参照の表を持つ）を紹介しています。

同じ 50 個の SXML 文書を 4 通りの方法で HTML にして比べました。

- **Before**: Guile 3.0.10 の `sxml->xml`。そのままのものと、記事の回避策（空の要素に `""` を入れる）を全文書に手で入れたもの。
- **After**: Haunt の `sxml->html`。記事が載せたモジュールと同じ 2015-04-10 のコミット（e3a548b）と、最新リリースの v0.4.0（2026-07-10）。

指標は 4 つです。

1. html5lib のパースエラーの数（50 文書の合計）。
2. DOM が崩れた文書の数。html5lib が作った木と、SXML で意図した木（タグ・属性・文字）が 1 か所でも違えば「崩れた」と数えます。
3. 名前付き文字参照になった記号の割合。`©` や `α` のように名前のある文字（67 文字）のうち、`&copy;` の形で出力された割合です。
4. 1 万文書を HTML 文字列にする時間（50 文書 × 200 回。1 回空打ちしたあとの 11 回の中央値）。

## なぜ選んだか

この日の収集データで、この記事の fit スコアは 0.993 でした。89 件中 27 位で、同じ点の記事はありません。選んだ理由は 2 つです。

- 主張がどれも具体的で、出力の文字列を見れば確かめられます。HTML5 のパーサーで読み直せば「どれだけ困るか」を数にできます。
- 記事は 11 年前のものです。Guile の `sxml->xml` は今も同じか、Haunt の `sxml->html` は今も記事どおりか、という「その後」まで確かめられます。

指標は、収集時の自動選別（triage）が出した案（エラー数・DOM の崩れ・名前付き参照の割合・速度）をそのまま使い、DOM の比較を「木全体が意図どおりか」に広げました。自己終了形だけでなく、script の中身が変わる崩れも拾うためです。

## 環境（サンドボックス）

- Docker コンテナ（Ubuntu 24.04 ベース、aarch64、CPU 2 個、メモリ 2 GB）。隔離は `--cap-drop=ALL` と `--security-opt no-new-privileges` で、ホームディレクトリや認証情報はマウントしていません。
- Guile は Debian 13（trixie）の公式パッケージ `guile-3.0` / `guile-3.0-libs` 3.0.10+really3.0.10-4 と、足りなかった `libgc1` 1:8.2.8-1 です。deb.debian.org から取り、Debian の Packages 索引にある SHA-256 と照合してから `dpkg-deb -x` で展開しました（root 権限もパッケージのスクリプトも使っていません）。ほかの依存ライブラリは、コンテナに入っていたものがパッケージの要求を満たしていました。
- Haunt はソースだけを `https://git.dthompson.dev/haunt.git` から取り、2 つのコミット ID（`100da093…`＝タグ v0.4.0、`e3a548b7…`＝2015-04-10）で固定しました。使ったのは `haunt/html.scm`（2015 年版は `haunt/build/html.scm`）の 1 ファイルずつで、Haunt のビルドは走らせていません。なお、Haunt は GPL-3.0-or-later です（記事に載ったモジュール単体は LGPL でした）。
- html5lib 1.1 と依存の six 1.17.0・webencodings 0.5.1 は、wheel の SHA-256 を固定して取りました。Python は 3.12.3 です。
- ネットワークを使ったのは取得の段階だけです（.deb と wheel で約 7 MB と、約 0.5 MB の git リポジトリ）。計測の手順はすべて `--network none` で動かしました。

## 仕組みの Before / After

文書は 6 種類に分けて 50 本書きました。空の要素（12）、void 要素（10）、名前のある記号を含む文字（10）、エスケープが要る属性値（6）、script と style の中身（6）、それらを混ぜた小さなページ（6）です。どの文書も同じ `<html><head><title>…</title></head><body>…</body></html>` で包み、先頭の `<!DOCTYPE html>` は 4 通りとも同じ文字列を付けました。doctype の扱いの違いを全文書に効かせると、ほかの違いが見えなくなるからです（doctype は確認の手順で別に見ています）。

左は、記事の回避策を全文書に入れるために書いた関数です。中身のない要素のうち void 要素でないものに `""` を足します。右は Haunt v0.4.0 の `sxml->html` の要素を書く部分で、void 要素の一覧に加えて、script と style の中身をエスケープせずに書く分岐があります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-scheme">;; The article&#x27;s workaround: (script (@ (src &quot;foo.js&quot;)) &quot;&quot;) instead of (script (@ (src &quot;foo.js&quot;))).
(define html-void
  &#x27;(area base br col embed hr img input link meta source track wbr))

(define (hack tree)
  (match tree
    (((? symbol? tag) (&#x27;@ attrs ...))
     (if (memq tag html-void) tree (list tag (cons &#x27;@ attrs) &quot;&quot;)))
    (((? symbol? tag) (&#x27;@ attrs ...) body ...) (cons* tag (cons &#x27;@ attrs) (map hack body)))
    (((? symbol? tag)) (if (memq tag html-void) tree (list tag &quot;&quot;)))
    (((? symbol? tag) body ...) (cons tag (map hack body)))
    ((nodes ...) (map hack nodes))
    (x x)))</code></pre></div>
<div class="compare-after"><pre><code class="language-scheme">  (define (write-element tag attrs body)
    (let ((tag-str (symbol-&gt;string tag)))
      (put-char port #\&lt;)
      (put-string port tag-str)
      (let lp ((attrs attrs))
        (match attrs
          (() (values))
          ((((? symbol? attr) value) . rest)
           (put-char port #\space)
           (write-attribute attr value)
           (lp rest))))
      (cond
       ((null? body)
        (case tag
          ;; Tags that self-close like &lt;br /&gt;
          ((area base br col command embed hr img input
                 keygen link meta param source track wbr)
           (put-string port &quot; /&gt;&quot;))
          (else
           (put-string port &quot;&gt;&lt;/&quot;)
           (put-string port tag-str)
           (put-char port #\&gt;))))
       (else
        (put-char port #\&gt;)
        (case tag
          ;; The body of &lt;script&gt; and &lt;style&gt; tags are plain text and
          ;; *not* escaped.
          ((script style)
           (for-each write-raw body))
          (else
           (for-each write-tree body)))
        (put-string port &quot;&lt;/&quot;)
        (put-string port tag-str)
        (put-char port #\&gt;)))))</code></pre></div>
<figcaption>左: lab/main.scm の回避策（xml-hack で使用）。右: Haunt v0.4.0 の haunt/html.scm から write-element の部分</figcaption>
</figure>

測る前に、記事の例そのもの（空の script と、`©` と `<>` を含む 1 行）と `(doctype "html")` を各変換器に通し、ソースから予想した文字列と 1 文字でも違えば止まるようにしました。読み込むモジュールを取り違えていれば、ここで分かります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ ./run sanity xml &amp;&amp; ./run sanity xml-hack
corpus: 50 documents, 6 categories
xml: sxml-&gt;xml from Debian&#x27;s ccache/sxml/simple.go
article example -&gt; &lt;script src=&quot;foo.js&quot; /&gt;Copyright © 2015  Example Author &amp;lt;example.org&amp;gt;
(doctype &quot;html&quot;) -&gt; &lt;doctype&gt;html&lt;/doctype&gt;
sanity ok: xml prints what its source says it should
corpus: 50 documents, 6 categories
xml-hack: sxml-&gt;xml from Debian&#x27;s ccache/sxml/simple.go
article example -&gt; &lt;script src=&quot;foo.js&quot;&gt;&lt;/script&gt;Copyright © 2015  Example Author &amp;lt;example.org&amp;gt;
(doctype &quot;html&quot;) -&gt; &lt;doctype&gt;html&lt;/doctype&gt;
sanity ok: xml-hack prints what its source says it should
[exit 0 · 0.025 s]</code></pre></div>
<div class="compare-after"><pre><code>$ ./run sanity haunt-2015 &amp;&amp; ./run sanity haunt-0.4.0
corpus: 50 documents, 6 categories
haunt-2015: sxml-&gt;html from build/go/haunt/build/html.go
article example -&gt; &lt;script src=&quot;foo.js&quot;&gt;&lt;/script&gt;Copyright &amp;copy; 2015  Example Author &amp;lt;example.org&amp;gt;
(doctype &quot;html&quot;) -&gt; &lt;!DOCTYPE html&gt;
sanity ok: haunt-2015 prints what its source says it should
corpus: 50 documents, 6 categories
haunt-0.4.0: sxml-&gt;html from build/go/haunt/html.go
article example -&gt; &lt;script src=&quot;foo.js&quot;&gt;&lt;/script&gt;Copyright © 2015  Example Author &amp;lt;example.org&amp;gt;
(doctype &quot;html&quot;) -&gt; &lt;!DOCTYPE html&gt;
sanity ok: haunt-0.4.0 prints what its source says it should
[exit 0 · 0.022 s]</code></pre></div>
<figcaption>確認の手順。左: sxml->xml は記事のとおり &lt;script /&gt; と &lt;doctype&gt;html&lt;/doctype&gt; を出す。右: Haunt は 2 版とも &lt;!DOCTYPE html&gt; を出し、&amp;copy; にするのは 2015 年版だけ</figcaption>
</figure>

## ターミナルの Before / After

コンテナで実際に動かした手順の録画です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/guile-sxml-to-html-term-before.mp4" poster="../../media/guile-sxml-to-html-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/guile-sxml-to-html-term-after.mp4" poster="../../media/guile-sxml-to-html-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が sxml->xml（6 手順）、右が Haunt の 2 版（7 手順）</figcaption>
</figure>

同じ録画を手順ごとに区切り、どの行を見ればよいかをずんだもんが解説する版です。

<video controls preload="metadata" src="../../media/guile-sxml-to-html-demo.mp4" poster="../../media/guile-sxml-to-html-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:guile-sxml-to-html-fig-haunt-history.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-haunt-history.svg" alt="Haunt のその後"><figcaption>記事の後、名前付き参照の表は外され、script は 2024 年に直った</figcaption></figure>
<!-- /fig -->

出力の例は、どれも 1 行の HTML の `<body>` の中だけを、要素ごとに改行して見せています（改行は表示のために足したもので、ファイルにはありません）。

### 空の script が、後ろの文書を全部飲み込む

<!-- fig:guile-sxml-to-html-fig-empty-script-swallows.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-empty-script-swallows.svg" alt="後ろを全部飲み込む"><figcaption>閉じない script が、後ろの文書を中身の文字にしてしまう</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/guile-sxml-to-html-chart-dom.svg" alt="DOM が崩れた文書の数。sxml->xml は 18/50（空の要素 9、script/style 6、混在ページ 3）、回避策つきと Haunt 2015 年版は 7/50（script/style 6、混在ページ 1）、Haunt v0.4.0 は 0/50"><figcaption>DOM が崩れた文書の数をカテゴリ別に。void 要素・記号・属性値はどの方法でも崩れなかった</figcaption></figure>

`sxml->xml` で作った 50 本のうち、**18 本**で DOM が崩れ、パースエラーは **29 件**出ました。いちばん多いエラーは `non-void-element-with-trailing-solidus`（void 要素でないのに `/>` で閉じている）の 17 件です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>…&lt;body&gt;
&lt;script src=&quot;app.js&quot; /&gt;
&lt;p&gt;after the script&lt;/p&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<div class="compare-after"><pre><code>…&lt;body&gt;
&lt;script src=&quot;app.js&quot;&gt;&lt;/script&gt;
&lt;p&gt;after the script&lt;/p&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<figcaption>同じ文書 01-script-src。左: sxml->xml。html5lib はこの script を閉じないまま読み、「&lt;p&gt;after the script&lt;/p&gt;&lt;/body&gt;&lt;/html&gt;」を script の中身の文字にしてしまう。右: Haunt v0.4.0</figcaption>
</figure>

崩れ方は要素によって違いました。`script`・`textarea`・`iframe` は、後ろの文書を全部「中身の文字」として飲み込みます。`div`・`a`・`span`・`canvas` などは、後ろの兄弟要素や文字を子にしてしまいます。`p`・`td`・`li` の 3 本は、次の `<p>` などでパーサーが自動的に閉じるので、エラーは出ても木は意図どおりでした。空の要素 12 本のうち崩れたのは 9 本です。

void 要素（`br`・`img` など）の 10 本は、`sxml->xml` でも崩れませんでした。`<br />` は HTML でも正しい書き方だからです。

<pre><code>$ python3 -I check.py results/before/xml results/before/check-xml.json &amp;&amp; python3 -I check.py results/before/xml-hack results/before/check-xml-hack.json
xml: 50 documents read back with html5lib 1.1
  category docs errors DOM broken  bytes, no charset
  empty      12     21          9                  9
  void       10      0          0                  0
  text       10      0          0                  9
  attr        6      0          0                  1
  raw         6      0          6                  6
  page        6      8          3                  6
  total      50     29         18                 31
  DOM right from the string but wrong from undeclared UTF-8 bytes: 13
  named references: 0/67 characters (0.0 %)
  error non-void-element-with-trailing-solidus: 17
  error expected-named-closing-tag-but-got-eof: 4
  error expected-one-end-tag-but-got-another: 4
  error expected-closing-tag-but-got-eof: 2
  error unexpected-end-tag: 1
  error end-tag-too-early: 1
  e.g. script-src: html&gt;body[1]&gt;script[0]: extra children [&quot;&lt;p&gt;after the script&lt;/p&gt;&lt;/body&gt;&lt;/html&gt;&quot;]
  e.g. script-empty: html&gt;body[1]&gt;script[0]: extra children [&quot;&lt;p&gt;after an empty script&lt;/p&gt;&lt;/body&gt;&lt;/html&gt;&quot;]
  e.g. div-empty: html&gt;body[1]&gt;div[0]: extra children [[&quot;p&quot;, {}, &quot;sibling of the empty div&quot;]]
wrote results/before/check-xml.json
xml-hack: 50 documents read back with html5lib 1.1
  category docs errors DOM broken  bytes, no charset
  empty      12      0          0                  0
  void       10      0          0                  0
  text       10      0          0                  9
  attr        6      0          0                  1
  raw         6      0          6                  6
  page        6      0          1                  6
  total      50      0          7                 22
  DOM right from the string but wrong from undeclared UTF-8 bytes: 15
  named references: 0/67 characters (0.0 %)
  e.g. script-lt-and: html&gt;body[1]&gt;script[0]&gt;text[0]: want &quot;if (a &lt; b &amp;&amp; c &gt; 0) { run(); }&quot;, got &quot;if (a &amp;lt; b &amp;amp;&amp;amp; c &amp;gt; 0) { run(); }&quot;
  e.g. script-json: html&gt;body[1]&gt;script[0]&gt;text[0]: want &quot;{\&quot;name\&quot;: \&quot;Ann &amp; Bob\&quot;, \&quot;n\&quot;: 1}&quot;, got &quot;{&amp;quot;name&amp;quot;: &amp;quot;Ann &amp;amp; Bob&amp;quot;, &amp;quot;n&amp;quot;: 1}&quot;
  e.g. script-string: html&gt;body[1]&gt;script[0]&gt;text[0]: want &quot;document.title = &#x27;Tom &amp; Jerry&#x27;;&quot;, got &quot;document.title = &#x27;Tom &amp;amp; Jerry&#x27;;&quot;
wrote results/before/check-xml-hack.json
[exit 0 · 0.086 s]</code></pre>

### 空文字列の回避策は効く。ただし script の中身が壊れる

<!-- fig:guile-sxml-to-html-fig-workaround-escapes-script.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-workaround-escapes-script.svg" alt="回避策の落とし穴"><figcaption>回避策と 2015 年版は script の中身までエスケープする</figcaption></figure>
<!-- /fig -->

記事の回避策を全文書に入れると、パースエラーは 0 件、空の要素の崩れも 0 本になりました。それでも 7 本が崩れます。script と style の中身の 6 本と、インラインの JavaScript を含むページ 1 本です。`sxml->xml` は script の中の `<` や `&&` も `&lt;` `&amp;&amp;` にしてしまい、HTML ではそれが文字のまま残るので、JavaScript として壊れます。

記事の `sxml->html`（Haunt の 2015 年版）も、ここは同じでした。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>…&lt;body&gt;
&lt;script&gt;if (a &amp;lt; b &amp;amp;&amp;amp; c &amp;gt; 0) { run(); }&lt;/script&gt;
&lt;p&gt;after&lt;/p&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<div class="compare-after"><pre><code>…&lt;body&gt;
&lt;script&gt;if (a &lt; b &amp;&amp; c &gt; 0) { run(); }&lt;/script&gt;
&lt;p&gt;after&lt;/p&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<figcaption>同じ文書 39-script-lt-and。左: Haunt 2015 年版（記事のモジュール）。ブラウザはこの script を「if (a &amp;lt; b …」という文字のまま JavaScript に渡す。右: Haunt v0.4.0 は中身をそのまま書く</figcaption>
</figure>

Haunt がこれを直したのは 2024-02-19 のコミット 9fb242a（「Fix emission of 'script' and 'style' elements」）です。v0.4.0 は 50 本すべてで、パースエラー 0 件、崩れ 0 本でした。

### 「© を &amp;copy; に」は、今の Haunt では再現しない

<figure class="diagram"><img src="../../media/guile-sxml-to-html-chart-chars.svg" alt="名前付き文字参照の割合は Haunt 2015 年版だけ 100%（67/67）で、ほかは 0%。文字コード宣言なしのバイト列から読んで崩れた文書は sxml->xml 31、回避策つき 22、Haunt 2015 年版 8、Haunt v0.4.0 16"><figcaption>左: 名前付き文字参照になった記号の割合。右: 文字コードを宣言せずにバイト列から読んだときに崩れた文書の数</figcaption></figure>

記事のモジュールと同じ 2015 年版は、名前のある記号 67 文字を **100%**（67/67）`&copy;` などの形で書きました。ところが最新の v0.4.0 は **0%** で、`sxml->xml` と同じく `©` をそのまま書きます。Haunt の履歴を見ると、記事の 3 か月半後の 2015-07-26 に「Remove gratuitous escape codes」（不要なエスケープ表を外す）というコミット（d919b52）で、約 250 行の表が消えていました。記事の `raw`（エスケープしない HTML の埋め込み）も、2015-10-02 に外されています。記事が見せる `sxml->html` の機能のうち、今の Haunt に残っているのは void 要素の扱いと doctype です。

<figure class="compare" data-labels="Haunt 2015 年版,Haunt v0.4.0">
<div class="compare-before"><pre><code>…&lt;body&gt;
&lt;footer&gt;Copyright &amp;copy; 2015 Example Author &amp;lt;example.org&amp;gt;&lt;/footer&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<div class="compare-after"><pre><code>…&lt;body&gt;
&lt;footer&gt;Copyright © 2015 Example Author &amp;lt;example.org&amp;gt;&lt;/footer&gt;
&lt;/body&gt;&lt;/html&gt;</code></pre></div>
<figcaption>同じ文書 23-copyright。左は &amp;copy;、右は © をそのまま書く。html5lib で文字列から読むと、どちらも同じ木になる</figcaption>
</figure>

文字列として html5lib に読ませると、`&copy;` でも `©` でも木は同じで、この違いで崩れた文書は 4 通りとも 0 本でした。差が出たのは、UTF-8 のバイト列を文字コードの宣言なしで読ませたときです。html5lib は手がかりがないと windows-1252 と推測し、`©` のような文字は化けます。v0.4.0 は 16 本が文字化けで崩れ、2015 年版は 8 本でした（2015 年版の 8 本のうち 7 本は script と style の崩れで、文字化けだけのものは、名前のない日本語と絵文字を含む 1 本）。名前付き文字参照は、文字コードが伝わらない場面への保険としては効いています。ただ、今回の文書には `<meta charset="utf-8">` を入れていません。宣言を入れた場合は試していません。

### 速さ: v0.4.0 は sxml->xml の 1.4 倍前後、2015 年版は 12〜15 倍

<!-- fig:guile-sxml-to-html-fig-speed.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-speed.svg" alt="変換の速さ"><figcaption>1 万文書の変換時間。2015 年版だけが桁違いに遅い</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/guile-sxml-to-html-chart-speed.svg" alt="1 万文書の変換時間の中央値。sxml->xml 40.1 ms、回避策つき 41.0 ms、Haunt 2015 年版 495.0 ms、Haunt v0.4.0 57.4 ms"><figcaption>1 万文書を HTML 文字列にする時間。対数目盛なので、2015 年版の差は見た目より大きい</figcaption></figure>

| 変換器 | パースエラー | DOM が崩れた文書 | 名前付き参照 | 宣言なしのバイト列で崩れた文書 | 1 万文書の時間（中央値、最小〜最大） | sxml->xml との比 |
|---|---|---|---|---|---|---|
| sxml->xml（Before） | 29 | 18/50 | 0% | 31/50 | 40.119 ms（37.997〜41.633） | 1.00 |
| sxml->xml + 空文字列 | 0 | 7/50 | 0% | 22/50 | 40.97 ms（39.309〜42.103） | 1.021 |
| Haunt 2015 年版（記事） | 0 | 7/50 | 100% | 8/50 | 494.958 ms（488.598〜599.245） | 12.337 |
| Haunt v0.4.0（After） | 0 | 0/50 | 0% | 16/50 | 57.367 ms（53.907〜59.605） | 1.43 |

表は 3 回目の実行の値です（ばらつきは「計測の方法」に書きました）。v0.4.0 は `sxml->xml` より 4 割ほど遅いものの、1 文書あたり約 6 マイクロ秒です。2015 年版は 1 万文書に約 0.5 秒かかりました。2015 年版は 1 文字ごとにハッシュ表を引き、エスケープする文字は `format` で書きます。v0.4.0 は `case` で 4 文字だけを見て `put-char` で書きます。遅さの原因はこの違いだと考えていますが、プロファイラーで確かめてはいません。

<pre><code>$ python3 -I ../compare.py /work/out/lab/results/before results/after
variant      errors DOM broken named refs no-charset bytes   10k docs, median (min-max)
xml              29      18/50      0.0 %            31/50    40.1 ms (38.0-41.6) x1.00
xml-hack          0       7/50      0.0 %            22/50    41.0 ms (39.3-42.1) x1.02
haunt-2015        0       7/50    100.0 %             8/50 495.0 ms (488.6-599.2) x12.34
haunt-0.4.0       0       0/50      0.0 %            16/50    57.4 ms (53.9-59.6) x1.43
wrote results/after/compare.json
[exit 0 · 0.011 s]</code></pre>

## 計測の方法と、数字が示すこと・示さないこと

- **文書**: 50 本は手で書いたもので、実在のサイトから集めたものではありません。カテゴリごとの本数も筆者が決めたので、合計の数字は「どの問題を何本書いたか」で重みが付いています。比べるべきはカテゴリごとの崩れ方です。
- **DOM の比較**: html5lib 1.1 の etree で読み、`<html>` の木を、SXML から書き出した期待どおりの木と比べました。隣り合う文字はつなげ、空文字列 `""` は木に現れないので除いています。html5lib は HTML5 の構文解析の仕様に沿った実装ですが、ブラウザそのものではありません。ブラウザでは試していません。
- **名前付き参照の割合**: Python の `html.entities.codepoint2name`（HTML 4 の 252 個）にある ASCII 以外の文字を、本文と属性値から数えました（script と style の中身は除く）。出力に `&名前;` が何回出たかと、入力にその文字が何回あったかの小さいほうを足しています。
- **宣言なしのバイト列**: 同じ出力を UTF-8 のバイト列にして html5lib に渡しました。どの文書も推測は windows-1252 でした。最悪の場合を見る指標で、`<meta charset="utf-8">` や HTTP ヘッダーで文字コードを伝えた場合は測っていません。
- **時間**: 1 つの変換器ごとに新しい Guile を起動し、50 本の木を作ってから、文字列にする部分だけを測りました。各回の前に GC を走らせ、1 回空打ちしてから 11 回です。11 回とも出力の文字数が同じことを確かめています。回避策つきは `""` を入れた木を前もって作っておき、入れる処理の時間は含めていません。
- **実行ごとのばらつき**: `digest term` を 3 回通しました（2 回目と 3 回目の間で、回避策の関数の書き方だけを変えました。作る木は同じです）。エラー数・崩れた文書・割合は 3 回とも同じでした。時間の中央値は次のとおりで、本文の表は 3 回目です。回ごとに最大 4 割ほど動き、とくに 2015 年版が大きく揺れました。原因は調べていません。sxml->xml との比は、v0.4.0 が 1.33〜1.43 倍、2015 年版が 12〜15 倍の範囲でした。

| 1 万文書の時間（中央値） | 1 回目 | 2 回目 | 3 回目 |
|---|---|---|---|
| sxml->xml | 42.557 ms | 44.506 ms | 40.119 ms |
| sxml->xml + 空文字列 | 44.242 ms | 47.975 ms | 40.97 ms |
| Haunt 2015 年版 | 615.056 ms | 686.436 ms | 494.958 ms |
| Haunt v0.4.0 | 57.117 ms | 59.112 ms | 57.367 ms |
| v0.4.0 ÷ sxml->xml | 1.342 | 1.328 | 1.43 |
| 2015 年版 ÷ sxml->xml | 14.453 | 15.423 | 12.337 |

- **示さないこと**: Haunt の最新の開発版（v0.4.0 の後のコミット e00ac0d）は void 要素を `<br />` ではなく `<br>` と書きますが、試していません（どちらも正しい HTML です）。`sxml->xml` の別の回避策（`*PI*` などで doctype を書く、出力を後処理する）も試していません。速さは 1 台の aarch64 のコンテナで、CPU 2 個に制限した値です。

## まとめ

<!-- fig:guile-sxml-to-html-fig-summary.svg -->
<figure class="diagram"><img src="../../media/guile-sxml-to-html-fig-summary.svg" alt="まとめ"><figcaption>学び 3 つと、この実験で確かめていないこと</figcaption></figure>
<!-- /fig -->

- 記事の主張のうち、`sxml->xml` が空の要素を `/>` で閉じて HTML を壊す点は、11 年後の Guile 3.0.10 でもそのまま再現しました。50 本中 18 本で DOM が崩れ、空の script・textarea・iframe は後ろの文書を全部飲み込みます。doctype も `<doctype>html</doctype>` になります。
- 空文字列の回避策と記事の `sxml->html` はどちらも、空の要素の問題を 0 本にしました。ただし両方とも script と style の中身をエスケープするので、7 本は崩れたままでした。最新の Haunt v0.4.0 は 0 本で、時間は `sxml->xml` の 1.33〜1.43 倍でした（3 回の実行）。
- 「© を `&copy;` に」は、記事の 2015 年版のモジュールでは 100% でしたが、Haunt からは 2015 年 7 月に外されていて、今の Haunt では再現しません。DOM は変わらず、効くのは文字コードが伝わらないときだけです。2015 年版は 12〜15 倍遅いという代償もありました。

## 再現方法

```sh
uv run digest term guile-sxml-to-html
# 取得（ネットワークあり）: experiments/guile-sxml-to-html/fetch.sh
#   Debian の .deb 3 つと wheel 3 つは SHA-256、Haunt は 2 つのコミット ID で固定
# 結果: sandbox/out/guile-sxml-to-html/lab/results/{before,after}/
#   check-<変換器>.json  bench-<変換器>.json  after/compare.json  <変換器>/NN-名前.html
```

手順は `experiments/guile-sxml-to-html/steps.toml`、文書 50 本は `lab/corpus.scm`、変換と計測は `lab/main.scm`、html5lib での読み直しは `lab/check.py` です。

VOICEVOX:ずんだもん
