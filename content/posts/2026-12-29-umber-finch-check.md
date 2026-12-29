+++
title = "Umber Finch の痕跡チェッカーを偽のフォルダで試す: 判定は 20/20 一致、古いログが消えると「たぶん動いていない」と出る"
date = 2026-12-29
tags = ["python", "security", "forensics", "strace", "hands-on"]
summary = "Claude Desktop の「Umber Finch」というモジュールが自分の端末で動いたかを調べる Python スクリプトを、合成した偽のデータフォルダで動かした。README の表に合わせて作った 4 段階 × 5 通りのフォルダでは、判定は 20/20 で想定どおりだった。28 日分の偽のログを古い方から削ると、記録ファイルがない場合、63 回中 27 回が「痕跡なし。たぶんその期間は動いていない」になった。ログの時刻にミリ秒が付くなど行の書き方が変わると、同じ行を見逃した。strace で数えると、通信・書き込み・プロセスの起動は 3 回とも 0 回で、実行時間は小さなフォルダで中央値 12.5 ms だった。"
video = "umber-finch-check-explainer.mp4"
poster = "umber-finch-check-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:umber-finch-check-fig-premise-records.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-premise-records.svg" alt="記録ファイルと4段階"><figcaption>チェックが進むごとに増える記録ファイルと 4 段階</figcaption></figure>
<!-- /fig -->

<!-- fig:umber-finch-check-fig-premise-logs.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-premise-logs.svg" alt="ログと正規表現"><figcaption>ログのローテーションと、正規表現で行を拾うしくみ</figcaption></figure>
<!-- /fig -->

この記事は、セキュリティ調査や Python に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Claude Desktop と、今回の騒ぎ。** Claude Desktop は、Anthropic の AI「Claude」を使うためのデスクトップアプリです。ここから先の経緯は、今回試したリポジトリの README に書かれている内容で、私たちは確かめていません。README によると、2026 年 12 月に、Claude Desktop の中に暗号化されたモジュール「Umber Finch」が見つかりました。サインインのあと Anthropic のサーバーが鍵を送ると暗号が解け、パソコンの情報を集められる作りだった、とされています。README が引用する Anthropic のエンジニアの説明では、アカウントの大量作成や転売を見つけるために一部のアカウントで試したもので、チャットは読んでおらず、すでに止めた、とのことです。バージョン 20.3155.2 で取り除かれた、と README は書いています。

**検出スクリプト。** 今回試したのは、そのチェックが自分の端末でどこまで進んだかを調べる、1 ファイルの Python スクリプト `umber_finch_check.py`（220 行）です。アプリが残すファイルとログを読み、「痕跡なし」「開始」「起動」「サーバーが報告を受理」の 4 段階で答えます。

**データフォルダと記録ファイル。** デスクトップアプリは、設定や状態を自分用のフォルダに保存します。Linux なら `~/.config/Claude` です。README によると、チェックが進むごとに `umber-finch.json`、`umber-finch-2.json`、`umber-finch-3.json` という小さな記録ファイルがここにできます。JSON は `{"名前": 値}` の形で書く、データ保存用の文字の書式です。

**ログとローテーション。** ログは、アプリが「いつ何をしたか」を 1 行ずつ書き足していくテキストファイルです。放っておくと大きくなり続けるので、多くのアプリは古い分を別名で残したり（gzip で圧縮した `.gz` など）、消したりします。これをローテーションと呼びます。古い行が消えると、その時期に何があったかは分からなくなります。

**正規表現。** 「先頭が `2026-12-21 09:01:10` のような日時で、次に `[info]`、次に `[umber-finch]`」のような文字の並びの決まりを書く記法です。スクリプトはこれでログの行を拾います。決まりから外れた行は拾えません。

**終了コード。** プログラムが終わるときに返す数字です。このスクリプトは、痕跡があれば 0、見つからなければ 1、「調べられない・はっきりしない」なら 2 を返します。

**システムコールと strace。** プログラムがファイルを開く、通信する、別のプログラムを起動するといったことは、すべて OS への依頼（システムコール）を通ります。strace は、あるプログラムが出したシステムコールを 1 つずつ書き出す Linux の道具です。コードを読むのとは別の方向から「本当に読むだけか」を確かめられます。

**Python はインタープリター型。** Python のスクリプトはコンパイルせず、`python3` がソースをその場で読んで実行します。なので「実行する前にソースを全部読む」ことが、そのまま「何をするかを確かめる」ことになります。今回の実行時間には Python 自体の起動時間（約 4.5 ms）が含まれます。

**サンドボックスと `--network none`。** 実験は Docker のコンテナ（ほかから切り離した小さな Linux 環境）の中だけで動かしました。`--network none` を付けると、コンテナは外と一切通信できません。

## 何を試したか

[LayoutXML/Umber-Finch-check](https://github.com/LayoutXML/Umber-Finch-check)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51093851)）の検出スクリプトを、コミット `392bc776` に固定して試しました。

README は、どの痕跡がどの段階を意味するかを表にしています。

- `umber-finch.json` がある → 開始（その端末でチェックが有効になった）
- ログに `[umber-finch] worker forked` の行がある、または `umber-finch-2.json` がある → 起動（サーバーが鍵を送った）
- `umber-finch-3.json` がある → サーバーが報告を受理した

README は、この表は公式の macOS 版 20.3155.1 のコードを読んで作ったもので、作者はアプリを動かしていない、とも書いています。作者が試したのは自分の Mac だけで、結果は「痕跡なし」でした。

本物の記録は手元にありません（あっても使いません）。そこで、スクリプトのソースと README の表から、各段階に当たる偽のフォルダを作って読ませました。

- **Before（痕跡がそろっているとき）**: 4 段階それぞれに 5 通りの偽フォルダ（記録だけ、ログの行だけ、gzip 済みの古いログ、サブフォルダのログ、など）と、「はっきりしない」「調べられない」の対照 2 件を作り、終了コードと RESULT の文が表どおりかを比べる。同じ「worker forked」の行を 7 通りの書き方にして、どれを拾うかも見る。
- **After（痕跡が欠けるとき、そして本当に読むだけか）**: 28 日分の偽のログを古い方から 0〜100% 削り、判定がどう変わるかを見る（README の「何も見つからなくても、動かなかった証明にはならない」という注意を確かめる）。strace でシステムコールを数え、通信・書き込み・プロセスの起動がないかを確かめる。実行時間も測る。

## なぜ選んだか

<!-- fig:umber-finch-check-fig-why-chosen.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-why-chosen.svg" alt="なぜ試したか"><figcaption>実行前に読む・偽データで試す・数える、の 3 手順</figcaption></figure>
<!-- /fig -->

この日の Hacker News では、このモジュールの是非について意見が割れていました。その中で「Anthropic を信用しないのに、知らない人のスクリプトをそのまま実行するのは皮肉だ」という指摘が何度も出ています。ならば、実行する前にソースを読み、偽のデータで判定を確かめ、strace で何をしたかを数える、という手順そのものを見せるのが役に立つと考えました。スクリプトは読むだけの作りで、本物のアプリもモジュールも要らないので、ネットワークを切った箱の中で安全に試せます。

指標は triage の案（4 段階 × 5 通りの一致率、5 段階の削り方 × 3 回、strace の回数、実行時間）を元に、2 つ足しました。削る割合は 5% 刻みの 21 段階にし、起動の行が「どの版の時期にあるか」を変えた 3 通りにしました。また、ログの行の書き方を変えた 7 通りを足しました。ログを拾う部分が正規表現なので、書き方への敏感さが判定を左右するからです。

## 環境（サンドボックス）

- すべて `uv run digest term umber-finch-check` が起動する Docker コンテナの中で動かしました。イメージは既存のサンドボックス（Ubuntu 24.04、arm64、Python 3.12.3）です。Apple Silicon の Mac の Docker Desktop の仮想マシンの中です。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしていません。
- ネットワークを使ったのは取得の段階（`[fetch]`）だけです。取ったのは 2 つです。1 つは GitHub のリポジトリで、コミットを固定し、2 つの `.py` ファイルの SHA-256 を照合します（`lab/get.py`。違えば終了コード 3 で止まります）。もう 1 つは Ubuntu の公式アーカイブの strace 6.8-0ubuntu2（arm64）で、SHA-256 を固定し、`dpkg-deb -x` で展開しただけです（インストール用のスクリプトは動きません）。計測の手順はすべて `--network none` です。
- **取得も実行もしていないもの**: Claude Desktop、`app.asar`、問題のモジュール、実際の端末の記録ファイル。
- **実行前の確認**: 取得する前に、スクリプトとテストの全文を GitHub の API で読みました。import は `argparse datetime glob gzip json mmap os re sys zlib` だけで、ファイルを開く 5 か所はすべて読み取り（`r`、`rb`、`rt`、読み取り専用の `mmap`）でした。通信、別プログラムの起動、`exec`/`eval`、書き込み、削除はありません。同じ確認をコンテナの中でも構文木で自動で行い（`lab/audit.py`）、書き込みモードや通信系の名前が 1 つでもあれば止まるようにしました。
- **偽のデータ**: 記録の値は `FAKE-0000-not-a-real-value` という文字列と固定の時刻だけ、`app.asar` は数十バイトの文字列です。実在の人のデータは入っていません。ログの行は、スクリプトのソースのコメントにある `2026-12-25 10:00:00 [info] [umber-finch] worker forked` という形に合わせました。本物のアプリが書くログの形は、このコメント以上には分かりません。
- スクリプトは毎回、別のプロセスとして `python3 -I`（ユーザーの設定を読まないモード）、`TZ=UTC`、空のホームディレクトリで起動し、`--data-dir`・`--log-dir`・`--app` で偽フォルダを明示的に指定しました。

## 判定のしくみ: README の表とコード

<!-- fig:umber-finch-check-fig-verdict-order.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-verdict-order.svg" alt="判定のしくみ"><figcaption>判定は強い痕跡から順に調べ、最初に当たった答えを返す</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="README の表,コード">
<div class="compare-before"><pre><code class="language-text">痕跡 → 判定（いつ書かれるか）

umber-finch.json → 開始
  サーバーへの最初の要求の直前
  （その端末でチェックが有効なとき）

ログの [umber-finch] worker forked → 起動
  モジュールの起動時（サーバーの鍵が必要）

umber-finch-2.json → 起動
  Apple の証明の段階、鍵が届いたあと（macOS）

umber-finch-3.json → 受理まで
  サーバーが報告を受け付けたあと

（README の表を日本語にしたもの。
  内容は README の主張）
</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def verdict(found, lines, broken, readable, covered):
    if &quot;umber-finch-3&quot; in found:
        return 0, &quot;IT RAN, and the server accepted a report from this computer.&quot;
    if &quot;umber-finch-2&quot; in found or any(&quot;worker forked&quot; in text for _, text in lines):
        return 0, (&quot;IT WAS ACTIVATED. The server sent the key that unlocks the module.\n&quot;
                   &quot;   This doesn&#x27;t show whether a finished report was accepted.&quot;)
    if &quot;umber-finch&quot; in found or lines:
        return 0, (&quot;IT STARTED. The check was switched on for your account, but there is\n&quot;
                   &quot;   no sign that the server unlocked the module.&quot;)
    if broken:
        return 2, &quot;UNCLEAR. A record exists but could not be read.&quot;
    if not readable:
        return 2, &quot;COULD NOT CHECK. Claude&#x27;s data folder could not be read.&quot;
    if covered:
        return 1, (&quot;NO TRACE FOUND. Your logs cover an affected version and do show other\n&quot;
                   &quot;   helpers starting, so it probably did not run in that period.&quot;)
    return 1, &quot;NO TRACE FOUND, but your logs don&#x27;t cover enough to say more than that.&quot;</code></pre></div>
<figcaption>左が README の表、右がスクリプトの判定関数 verdict()（umber_finch_check.py 121〜137 行目）。強い痕跡から順に調べ、最初に当たったものを答える。記録は「中身が空でない」ときだけ数える</figcaption>
</figure>

痕跡がない場合の答えは 2 つに分かれます。ログに影響のある版（19.39161.x か 20.3155.1）が出てきて、その期間にほかのヘルパー（別の補助プロセス）が同じ「worker forked」を書いていれば、「ログの仕組みは動いていたのに、この行はない」ので「その期間はたぶん動いていない」と答えます。そうでなければ「ログが足りないので、これ以上は言えない」です。この区別のコードと、ログの行を拾う正規表現は次のとおりです。

<figure class="compare" data-labels="ログの行を拾う正規表現,「たぶん動いていない」の条件">
<div class="compare-before"><pre><code class="language-python"># e.g. 2026-12-25 10:00:00 [info] [umber-finch] worker forked
PREFIX = r&quot;^(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d) \[\w+\]\s+&quot;
UMBER_LINE = re.compile(PREFIX + r&quot;\[umber-finch\] (.{1,60})&quot;)
OTHER_FORK = re.compile(PREFIX + r&quot;\[(?!umber-finch\])[\w-]+\] worker forked&quot;)</code></pre></div>
<div class="compare-after"><pre><code class="language-python">        for v in sorted(versions, key=lambda v: [int(n) for n in v.split(&quot;.&quot;)]):
            days = versions[v]
            seen = f&quot;{min(days)} to {max(days)}&quot; if days else &quot;no date&quot;
            print(f&quot;   {v}: {seen}{&#x27;  (affected)&#x27; if v in AFFECTED else &#x27;&#x27;}&quot;)
            # Other helpers log the same line, so if they show up the logging works.
            if v in AFFECTED and days and any(min(days) &lt;= d &lt;= max(days) for d in forks):
                covered = True</code></pre></div>
<figcaption>左: 行頭が「日付 時刻 [レベル]」の形でないと拾わない。右: 影響のある版が出てきた最初の日から最後の日までに、ほかのヘルパーの「worker forked」があれば covered（たぶん動いていない、と言える）になる</figcaption>
</figure>

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">  fake file: Claude/umber-finch-2.json (92 bytes)
  fake file: app.asar (28 bytes)
$ python3 umber_finch_check.py --data-dir Claude --log-dir logs --app app.asar
INSTALLED APP
   clean: app.asar

SAVED RECORDS
   umber-finch-2.json: has data, last changed 2026-12-28 22:50
      recorded time: 2026-12-25 12:00
   remote switch 4002574122: unknown (no saved settings)

LOGS
   umber-finch lines: 0, other helper starts: 0

RESULT
   IT WAS ACTIVATED. The server sent the key that unlocks the module.
   This doesn&#x27;t show whether a finished report was accepted.
(exit 0)</code></pre></div>
<div class="compare-after"><pre><code class="language-text">expected stage   match  exit  RESULT (first words)
none             5/5    1     NO TRACE FOUND, but | NO TRACE FOUND. Your
started          5/5    0     IT STARTED. The check
activated        5/5    0     IT WAS ACTIVATED. The
ran              5/5    0     IT RAN, and the
unclear          1/1    2     UNCLEAR. A record exists
could-not-check  1/1    2     COULD NOT CHECK. Claude&#x27;s
4 stages: 20/20 match (100%), controls: 2/2; fake record values printed: 0
same &#x27;worker forked&#x27; event, other line shapes:
  detected  ソースのコメントどおり
  detected  レベルの後に空白 2 つ
  detected  改行が CRLF
  MISSED    ミリ秒つき
  MISSED    時刻を [] で囲む
  MISSED    T 区切り（ISO 8601）
  detected  レベルが大文字 [INFO]</code></pre></div>
<figcaption>左: 記録 2 だけを置いた偽フォルダでの出力そのまま（「起動」、終了コード 0）。偽の記録の値は表示されず、時刻だけが出る。右: 22 件の偽フォルダと 7 通りの行の書き方をまとめて流した結果</figcaption>
</figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">seed 1: event on 12-05 (14.7% into the log)
  trim %         0  10  20  30  40  50  60  70  80  90 100
  logs-only      A   A   c   c   c   c   c   c   c   -   -
  records-kept   A   A   A   A   A   A   A   A   A   A   A
seed 2: event on 12-13 (43.3% into the log)
  trim %         0  10  20  30  40  50  60  70  80  90 100
  logs-only      A   A   A   A   A   c   c   c   c   -   -
  records-kept   A   A   A   A   A   A   A   A   A   A   A
seed 3: event on 12-21 (71.8% into the log)
  trim %         0  10  20  30  40  50  60  70  80  90 100
  logs-only      A   A   A   A   A   A   A   A   c   -   -
  records-kept   A   A   A   A   A   A   A   A   A   A   A
A = IT WAS ACTIVATED, c = NO TRACE ... probably did not run, - = NO TRACE, logs don&#x27;t cover
logs-only: 27/63 runs say &#x27;probably did not run&#x27; although the line was there before trimming
  of those, event day inside the period the kept logs cover: 2</code></pre></div>
<div class="compare-after"><pre><code class="language-text">                                   calls  net w-open fs-chg exec  writes to
ran: records 1+2+3, app with modu    911    0      0      0    1  stdout/stderr pipe x1
activated: line in a gzipped log     900    0      0      0    1  stdout/stderr pipe x1
28-day log, trimmed 0%               892    0      0      0    1  stdout/stderr pipe x1
baseline: python3 -I -c pass         303    0      0      0    1  -
control: canary.py                   762    2      1      1    7  /tmp/canary-written.txt x1
  read in fixture: &lt;fixture&gt;/Claude, &lt;fixture&gt;/Claude/umber-finch-2.json, &lt;fixture&gt;/Claude/umber-finch-
  read in fixture: &lt;fixture&gt;/Claude, &lt;fixture&gt;/app.asar, &lt;fixture&gt;/logs, &lt;fixture&gt;/logs/, &lt;fixture&gt;/log
  read in fixture: &lt;fixture&gt;/Claude, &lt;fixture&gt;/app.asar, &lt;fixture&gt;/logs, &lt;fixture&gt;/logs/, &lt;fixture&gt;/log
detector: no network, no file writes, no new processes</code></pre></div>
<figcaption>左: ログを古い方から削ったときの判定（A = 起動、c = 痕跡なし・たぶん動いていない、- = 痕跡なし・ログが足りない）。右: strace で数えたシステムコール。検出の 3 回は通信・書き込み・削除などが 0、新しいプロセスは python 自身の 1 回だけ。わざと通信・書き込みをする対照ではちゃんと数えられている</figcaption>
</figure>

下はターミナルの録画です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/umber-finch-check-term-before.mp4" poster="../../media/umber-finch-check-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/umber-finch-check-term-after.mp4" poster="../../media/umber-finch-check-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（取得したファイルの照合、ソースの静的な確認、作者のテスト 15 件、出力例、22 件の判定）、右が After（ログの削り、strace、実行時間）。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

## 結果の Before / After

### 痕跡がそろっているとき: 20/20 で README の表どおり

<figure class="diagram"><img src="../../media/umber-finch-check-chart-matrix.svg" alt="4 段階 × 5 通りの偽フォルダで、判定は 20 件すべて想定どおり。対照の「壊れた記録」は UNCLEAR、「データフォルダなし」は COULD NOT CHECK で、どちらも終了コード 2"><figcaption>4 段階 × 5 通りの偽フォルダと対照 2 件。すべて想定どおりの終了コードと RESULT の文だった</figcaption></figure>

- 4 段階 × 5 通りの 20 件は、すべて想定どおりの終了コードと RESULT の文でした（`results/before/matrix.json`）。対照の 2 件（壊れた `umber-finch-2.json` → UNCLEAR、データフォルダなし → COULD NOT CHECK、どちらも終了コード 2）も想定どおりです。作者のテスト 15 件も通りました。
- 「中身が空の記録 `{}`」は痕跡として数えず、「行の途中に `[umber-finch] worker forked` がある」行も拾いませんでした。リモートスイッチ（`fcache` に保存される設定）が on でも、記録がなければ「痕跡なし」です。README のとおり、スイッチは参考表示だけで判定に使われません。
- 偽の記録に入れた値（`FAKE-…`）が出力に出たことは、22 件で一度もありませんでした。README は「記録には鍵やアカウント ID のハッシュが入ることがあるので、記録ファイル自体は公開しないで」と書いていて、出力にはそれを出さない作りになっています。

### 行の書き方が変わると、同じ行を見逃す

<!-- fig:umber-finch-check-fig-matrix-result.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-matrix-result.svg" alt="判定は20件一致"><figcaption>4 段階の一致は 20/20、時刻の形が違う 3 通りは見逃し</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/umber-finch-check-chart-formats.svg" alt="同じ worker forked の行を 7 通りの書き方で読ませた結果。ソースのコメントどおり、空白 2 つ、CRLF、大文字の INFO は検出。ミリ秒つき、時刻を角かっこで囲む、T 区切りは見逃し"><figcaption>同じ「worker forked」の行を 7 通りに書いた。時刻の形が変わる 3 通りは見逃した</figcaption></figure>

時刻にミリ秒が付く、時刻を `[]` で囲む、日付と時刻を `T` でつなぐ、の 3 通りでは、同じ行があっても拾いませんでした。このとき判定は「痕跡なし。たぶんその期間は動いていない」（終了コード 1）になります。ただし、これはスクリプトの正規表現が前提にしている形を確かめただけです。本物の Claude Desktop がどの形で書くかを私たちは確かめていません。README によると、作者は自分の Mac のログに、ほかのヘルパーの起動の行が実際に書かれていることを確かめています。

### 痕跡が欠けるとき: 記録がないと「たぶん動いていない」と出る

<!-- fig:umber-finch-check-fig-trim-result.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-trim-result.svg" alt="古いログを削る"><figcaption>記録がないと、古いログが消えた時点で答えが変わる</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/umber-finch-check-chart-trim.svg" alt="28 日分の偽のログを古い方から 5% 刻みで削った結果。記録ファイルがない場面では、起動の行が消えたところで「痕跡なし・たぶん動いていない」に変わり、90% 以上削ると「ログが足りない」になる。記録ファイルを残した場面では、どれだけ削っても起動のまま"><figcaption>28 日分の偽のログを古い方から削った。▼ が起動の行の位置。記録がない上 3 段では、▼ を越えると「たぶん動いていない」に変わる</figcaption></figure>

偽のログは 12 月 1〜28 日の 28 日分で（645 行、33,188 バイト）、版は README の影響範囲に合わせて 19.39161.4（1〜9 日）、19.39161.7（10〜14 日）、20.3155.1（15〜26 日）、20.3155.2（27〜28 日）にしました。毎日ほかの 2 つのヘルパーが「worker forked」を書き、起動の行は 3 通りの日（5 日、13 日、21 日）のどれか 1 回だけです。

- **記録ファイルを消した場面**: 起動の行が削られた瞬間から「痕跡なし。たぶんその期間は動いていない」に変わりました。21 段階 × 3 通りの 63 回のうち 27 回がこの答えです。90% 以上削ると影響のある版の行もなくなり、「ログが足りない」に変わりました。
- **記録ファイルを残した場面**: 63 回すべて「起動」のままでした。記録はログより優先されます。
- 「たぶんその期間は動いていない」の「その期間」は、残ったログに出てくる期間のことで、出力の LOGS の欄に日付で表示されます。27 回のうち 25 回は、起動の日がその期間より前でした。つまり文としては正しいのですが、RESULT の 1 行だけを読むと安心してしまいやすい答えです。残りの 2 回は、削った境目が起動の日の途中（行のすぐあと）に来たため、表示される期間に起動の日そのものが入っていました。

README の「ログはローテートされ、記録は消されることがある。何も見つからなくても、何も起きなかった証明にはならない」という注意は、この形でそのまま再現しました。

### 本当に読むだけか: strace で 0 回

<!-- fig:umber-finch-check-fig-strace-result.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-strace-result.svg" alt="本当に読むだけか"><figcaption>検出の 3 回は通信・書き込み・削除・新プロセスが 0</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/umber-finch-check-chart-syscalls.svg" alt="strace で数えたシステムコール。検出の 3 回は、通信系 0、書き込みで open 0、削除・改名など 0、新しいプロセス 0、総数 911・900・892。基準の python3 -c pass は総数 303 ですべて 0。わざと通信と書き込みをする対照は通信系 2、書き込みで open 1、削除 1、新しいプロセス 6"><figcaption>strace で数えたシステムコール。検出の 3 回はすべて 0。対照（わざと通信・書き込み・起動をする）で数え方が働いていることも確かめた</figcaption></figure>

3 種類の偽フォルダで検出を走らせ、strace で全部のシステムコールを書き出しました（`results/after/trace.json`）。通信系（socket、connect など）、書き込み用の open、削除や改名、新しいプロセスの起動は 3 回とも 0 回でした。書き込みは結果を表示する標準出力への 1 回だけで、開いたファイルは偽フォルダの記録・ログ・`app.asar` とフォルダの一覧だけです。数え方が壊れていないことは、わざと通信・ファイルの書き込みと削除・プロセスの起動をする対照（`lab/canary.py`）で、それぞれ 2・1・1・6 回と数えられたことで確かめました。

### 実行時間

<figure class="diagram"><img src="../../media/umber-finch-check-chart-timing.svg" alt="1 回の実行時間の中央値。小さい偽フォルダ 12.5 ms、28 日分のログ 13.1 ms、20 MB のログ 337.5 ms、Python の起動だけ 4.5 ms"><figcaption>1 回の実行時間（プロセスの起動から終了まで、10 回）。20 MB のログでも 1 秒かからない</figcaption></figure>

| フォルダ | 大きさ | 中央値 | 最小〜最大（10 回） |
|---|---|---|---|
| 小さい偽フォルダ（記録 1+2+3） | 238 バイト | 12.5 ms | 11.6〜13.3 ms |
| 28 日分のログ | 33,188 バイト | 13.1 ms | 12.1〜15.3 ms |
| 20 MB のログ | 20,033,132 バイト | 337.5 ms | 332.3〜379.7 ms |
| 対照: Python の起動だけ | − | 4.5 ms | 4.3〜5.1 ms |

ずんだもんの解説付きで通して見る版です。同じ録画に、いまどの手順を実行していて、出力のどの行を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/umber-finch-check-demo.mp4" poster="../../media/umber-finch-check-demo.jpg" width="100%"></video>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:umber-finch-check-fig-what-it-shows.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-what-it-shows.svg" alt="示すこと・示さないこと"><figcaption>今回の数字が示すことと、示さないこと</figcaption></figure>
<!-- /fig -->

- **方法**: 偽フォルダは 1 件ごとに新しい一時フォルダに作り、スクリプトを別プロセスとして 1 回走らせて、終了コードと RESULT の文を想定と比べました（判定は毎回同じになるので 1 回です。`digest term` の通し実行 4 回で、判定はすべて同じでした）。ログの削りは、時刻順に並んだ行の先頭から指定の割合を落として 1 つのファイルにしました。strace は `-f`（子プロセスも追う）で全部のシステムコールを書き出し、名前と引数で分類しました。実行時間は、空回し 1 回のあと 10 回の、プロセスの起動から終了までの実時間です。
- **途中で止まる確認**: 取得したファイルの SHA-256 が違う、ソースに書き込みや通信の名前がある、対照（空フォルダが「痕跡なし」、記録 3 が「受理まで」、コメントどおりの行が「起動」）が想定どおりでない、削らないログで「起動」が出ない、全部削っても「起動」が出る、strace が対照の通信や書き込みを数えない、時間を測るフォルダで痕跡が出ない、のどれかで終了コード 3 で止まります。
- **示すこと**: このスクリプトは、README の表に合わせて作ったフォルダに対して、表どおりの 4 段階を返す。記録ファイルが残っていれば、ログが消えても答えは変わらない。記録がなくログだけのときは、古い行が消えると「たぶんその期間は動いていない」に変わる（期間の表示は正しい）。ログの行は、ソースのコメントの形から外れると拾わない。今回の 3 回の実行では、通信・書き込み・プロセスの起動をしなかった。
- **示さないこと**: 偽フォルダは README とスクリプトのソースから作ったので、20/20 の一致は「スクリプトが自分の説明と食い違っていない」ことしか示しません。本物の Claude Desktop が本当にこれらのファイルや行を書くか、モジュールが何をしたかは確かめていません（確かめる手段もありません）。README の「サーバーは 2 番目と 3 番目の記録の値を毎回求めるわけではないので、ファイルがなくても報告がなかったとは言えない」という注意も、アプリなしでは試せません。strace の結果は、今回通った道筋（Linux、偽フォルダ、明示したパス）についてだけです。macOS と Windows の既定のパスを探す部分は動かしていません。時間の値は Apple Silicon の Mac の Docker の中のもので、通し実行 5 回（試走 1 回を含む）の間では 20 MB のログの中央値が 320.9〜344.9 ms、小さいフォルダが 12.4〜14.4 ms の幅で揺れました。

## まとめ

<!-- fig:umber-finch-check-fig-summary.svg -->
<figure class="diagram"><img src="../../media/umber-finch-check-fig-summary.svg" alt="まとめ"><figcaption>読む・試す・数えるの 3 手順と、痕跡なしの限界</figcaption></figure>
<!-- /fig -->

- 検出スクリプトは 220 行で、ファイルを読むだけの作りでした。ソースを読んだ結果と strace の結果（通信・書き込み・プロセスの起動が 0 回）が一致しました。
- README の表に合わせた偽フォルダでは、4 段階の判定は 20/20 で表どおり、偽の記録の値も表示しませんでした。
- 記録ファイルがなくログだけが頼りのとき、古いログが消えると「たぶんその期間は動いていない」と出ます。「その期間」は出力の LOGS の欄に出る日付なので、RESULT の 1 行だけで安心せず、そこを見るのが大事です。
- ログの行の時刻の形が、ソースのコメントの形（`2026-12-25 10:00:00 [info]`）から外れると、同じ行を見逃します。本物のログの形は今回確かめていません。
- 「知らない人のスクリプトを実行する前に読む」は、220 行なら数分でできました。読んだうえで、ネットワークを切った箱の中で偽のデータに対して走らせ、strace で数えれば、さらに裏付けが取れます。

## 再現方法

```sh
uv run digest term umber-finch-check                              # 取得（コミット固定）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/umber-finch-check/run.json                        # 手順ごとの出力・終了コード・時間
cat sandbox/out/umber-finch-check/results/before/matrix.json      # 22 件の偽フォルダと 7 通りの行の判定
cat sandbox/out/umber-finch-check/results/after/trim.json         # ログを削った 126 回の判定
cat sandbox/out/umber-finch-check/results/after/trace.json        # strace の分類結果
cat sandbox/out/umber-finch-check/results/after/timing.json       # 実行時間（1 回ごと）
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
