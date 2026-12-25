+++
title = "SkyMall の IP アドレスは本当に 48 日で SpaceX へ渡ったのか: 5 つのレジストリの公開記録で記事の 15 の数字を検算した"
date = 2026-12-25
tags = ["ipv4", "internet", "sqlite", "python", "open-data", "hands-on"]
summary = "地域インターネットレジストリ 5 団体が公開している IP アドレスの移転記録（JSON 5 ファイル、13 万 7,249 件）を手元に落とし、記事「What the hell happened to SkyMall's IP addresses?」の数字を 15 項目に分けて検算した。SkyMall の /21 が 48 日で SpaceX へ、Enron の /24 が 51 日で転売、Oak Point Partners への移転 124 件、Amazon への計 393,216 個など、15 項目すべてが一致した。素朴に 1 枚の表へ入れる方法（読み込み 1.23 秒）でも ipstory（9.12 秒）でも答えは同じで、差が出たのは全体の合計だけ。レジストリ間の移転は両方の台帳に載るため、素朴に足すと IPv4 アドレスを 6.8% 多く数える。Oak Point が受け取ってから手放すまでの日数は中央値 84 日で、SkyMall と Enron は早いほうだった。"
video = "rir-ip-transfer-history-explainer.mp4"
poster = "rir-ip-transfer-history-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:rir-ip-transfer-history-fig-prereq-ip.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-prereq-ip.svg" alt="アドレスとまとまり"><figcaption>IPv4 アドレスの書き方と、/24・/21・/16 が表す個数</figcaption></figure>
<!-- /fig -->

<!-- fig:rir-ip-transfer-history-fig-prereq-rir.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-prereq-rir.svg" alt="5つのレジストリ"><figcaption>5 つのレジストリと、地域をまたぐ移転が両方の台帳に載る仕組み</figcaption></figure>
<!-- /fig -->

この記事は、インターネットの仕組みに興味はあるけれど、IP アドレスがどう配られ、どう売り買いされているかは知らない、という人に向けて書いています。

**IPv4 アドレス。** インターネットにつながる機器を指す番号です。`204.48.8.0` のように 0〜255 の数を 4 つ並べて書き、全部で約 43 億個しかありません。新しく配れる分はほぼ尽きているので、今では使っていない会社から必要な会社へ「移転」されます。お金が動く取引も多く、市場があります。

**/21 や /16 という書き方（CIDR）。** アドレスのまとまりの大きさを表します。`/` の後ろの数が小さいほど大きなまとまりで、/24 は 256 個、/21 は 2,048 個、/16 は 65,536 個です。`204.48.8.0/21` は `204.48.8.0` から `204.48.15.255` までの 2,048 個を指します。

**地域インターネットレジストリ（RIR）。** アドレスを地域ごとに管理する 5 つの団体です。北米の ARIN、欧州・中東の RIPE NCC、アジア太平洋の APNIC、中南米の LACNIC、アフリカの AFRINIC。移転が起きると、その記録を台帳に残します。

**移転記録の公開ファイル。** 5 団体とも、これまでの移転をすべて並べた `transfers_latest.json` という JSON ファイルを毎日公開しています。書式は 5 団体の連合体（NRO）が決めた共通のもので、1 件ごとに日付、移転したアドレスの範囲、送った組織と受け取った組織の名前、国、種類（通常の移転か、合併・買収か）が書いてあります。アカウントは要らず、誰でもダウンロードできます。

**AS 番号（ASN）。** ネットワークを運営する組織ごとに振られる番号です。アドレスと一緒に移転されることがあります。

**レジストリ間の移転と二重報告。** 北米の会社からアジアの会社へアドレスが移ると、送り出した ARIN と受け取った APNIC の両方の台帳に同じ移転が載ります。5 つのファイルを単純につなげると、この 1 件が 2 件に数えられます。

**SQLite。** 1 つのファイルに収まる小さなデータベースです。Python に最初から入っていて、`SELECT` などの SQL で問い合わせできます。

**ipstory。** 元の記事の筆者が作った、5 団体の移転記録を SQLite に集めて検索するコマンドラインツールです。Python だけで書かれていて、ほかのパッケージに依存しません。Python はインタプリタ言語なので、コンパイルせずにソースのまま動かせます。読み込んだ後に `rebuild` という処理で、二重に報告された移転を 1 件に突き合わせます。

**中央値と四分位。** 値を小さい順に並べたときの真ん中が中央値、下から 1/4 と 3/4 の位置が四分位です。外れ値に引っ張られにくいので、時間や日数のばらつきを見るのに使います。

## 何を試したか

<!-- fig:rir-ip-transfer-history-fig-what-tried.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-what-tried.svg" alt="記事が挙げた数字"><figcaption>SkyMall の /21 が 48 日で SpaceX へ渡った流れと、ほかの主な数字</figcaption></figure>
<!-- /fig -->

2026-12-23 に Hacker News に投稿された [What the hell happened to SkyMall's IP addresses?](https://quin.fyi/posts/skymall.html)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=51026488)、取得時点で 179 ポイント・コメント 63 件。[Lobsters のスレッド](https://lobste.rs/s/92kjv2/what_hell_happened_skymall_s_ip_addresses) は 84 ポイント・コメント 4 件）は、筆者が ipstory で消えた会社の IP アドレスの行き先をたどった記事です。要点は次のとおりです。

- Enron Gas Services の /24（256 個）が 2018-10-09 に、倒産企業の残った資産を買い取る Oak Point Partners へ移り、51 日後に別の組織へ転売された。
- Oak Point への移転は 124 件あり、Borders や Montgomery Ward などに混じって SkyMall（機内誌のカタログ通販）がいた。
- SkyMall の `204.48.8.0/21`（2,048 個）は 2021-05-11 に Oak Point へ、48 日後の 2021-06-28 に SpaceX Services へ渡った。
- Toys "R" Us の /16 2 つは Wayne Services Legacy を経て 2019-07-10 に Amazon へ。Sears と Kmart の /16 5 つは Transform SR Holding Management へ移り、そのうち 4 つが 2021-03-23 に Amazon へ。合わせて 393,216 個。
- US Airways から American Airlines、Virgin America から Alaska Airlines への移転、Sears の `166.76.0.0/16` が今も残っていることなど。

そこで、記事の数字を **15 項目**（日付、範囲、個数、日数、件数）に分け、レジストリの公開ファイルだけから同じ答えが出るかを確かめました。比べ方は次のとおりです。

- データ: 5 団体の `transfers_latest.json`。2026-12-25 に 1 回だけ取得し、URL・取得時刻・SHA-256 を記録しました。
- Before: 5 つのファイルを Python で読み、「1 件の移転範囲 = 1 行」の SQLite の表に平らに入れて、SQL の `LIKE`（名前の部分一致）と範囲の比較で聞く。30 行ほどで書ける、いちばん素直な方法です。
- After: 記事の筆者の ipstory（コミットを固定）に同じファイルを渡し、`rebuild` で突き合わせてから、ipstory のコマンド（`transfers --from … --to … --json`）で聞く。
- 指標: (1) 記事の 15 項目のうち一致した数、(2) Oak Point が受け取ってから手放すまでの日数の分布、(3) 読み込みの時間（各 10 回の中央値）と問い合わせ 1 件の時間、(4) 表全体の件数とアドレスの合計。

## なぜ選んだか

記事は具体的な日付と数字がたくさん出てくる読み物で、元になったデータは誰でも取れる公開ファイルです。手元で同じ数字が出るかを確かめるのに、アカウントも計算資源もいりません。

triage が出した指標の案（一致した件数、Oak Point の日数の中央値、読み込みと問い合わせの時間）はそのまま使い、1 つ足しました。表全体の件数とアドレスの合計です。記事の数字はすべて北米の ARIN の中で完結しているので、ipstory の売りである「二重報告の突き合わせ」は記事の検算には効きません。それが効くのは全体を足し上げるときなので、素朴な方法でどれだけずれるかを数字で見ておきたかったからです。

## 環境（サンドボックス）

すべて `uv run digest term rir-ip-transfer-history` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）の Python 3.12.3 と、Python 組み込みの SQLite 3.45.1。CPU は arm64（Apple Silicon の Mac の上の Linux VM）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: 取得の段階（`[fetch]`）だけ開けました。取ったのは 5 団体の公開ファイル 5 つ（合計 71.9 MB）と、ipstory のソース（コミット `430ac0d0319e` を `git fetch --depth 1`）だけです。API の巡回、whois や RDAP の問い合わせ、スキャンはしていません。読み込み・検算・計測はすべて `--network none` で、保存したファイルだけを使いました。
- ipstory: ネットワークを使うのは `update`（ファイルの取得）、`import-history`（過去のファイル）、`--live` と `whois`（RDAP）だけで、どれも使っていません。代わりに、ipstory の取り込み関数 `ingest.import_snapshot` に、手元のファイルを 1 つずつ渡しました。依存パッケージがないので、インストール時に何かをダウンロードすることもありません。
- 個人情報: レジストリの記録にあるのは組織名と国だけで、連絡先の欄はありません。ただ、名前の欄にメールアドレスらしき文字列を含むものがあったので、読み込むときに取り除きました。また、組織名には個人事業主の個人名もあります。そこで画面には、記事が名前を挙げている会社と件数だけを出し、ipstory が名前の候補を一覧する出力は使わず JSON だけを読みました。
- 入力の確認: 各手順の最初に、5 つのファイルの SHA-256 と件数が取得時の記録と同じか、ipstory のコミットが固定したものかを確かめ、違えばその場で止まるようにしています。

| ファイル | 件数 | サイズ | SHA-256（先頭） | 取得（UTC） |
|---|---|---|---|---|
| ARIN | 47,205 | 31.8 MB | `1990cf899d1d` | 2026-12-25 02:18 |
| RIPE NCC | 79,623 | 34.9 MB | `51db5f9a7cda` | 2026-12-25 02:19 |
| APNIC | 8,291 | 3.3 MB | `b0d1383bb43a` | 2026-12-25 02:19 |
| LACNIC | 2,000 | 1.8 MB | `506d463f3fc6` | 2026-12-25 02:19 |
| AFRINIC | 130 | 0.1 MB | `7e2b02856bbf` | 2026-12-25 02:19 |

## コードの Before / After

<!-- fig:rir-ip-transfer-history-fig-method.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-method.svg" alt="2通りの読み込み方"><figcaption>同じ 5 ファイルを、平らな表と ipstory の 2 通りで読み込む</figcaption></figure>
<!-- /fig -->

Before は、5 つのファイルの記録を 1 件ずつ開き、移転した範囲ごとに 1 行を作って表に入れます。ARIN はアドレスを `148.162.000.000` のように 0 で埋めて書くので、Python の `ipaddress` では読めません。そこで各数を `int()` で読んでいます。After は、同じファイルを ipstory の取り込み関数に渡し、`rebuild` を呼ぶだけです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def build(path: str) -&gt; int:
    con = sqlite3.connect(path)
    con.executescript(&quot;DROP TABLE IF EXISTS t;&quot; + SCHEMA)
    rows = []
    for rir in RIRS:
        doc = json.loads((DATA / f&quot;{rir}.json&quot;).read_bytes().decode(&quot;utf-8-sig&quot;))
        for rec in doc[&quot;transfers&quot;]:
            src, dst = rec.get(&quot;source_organization&quot;) or {}, rec.get(&quot;recipient_organization&quot;) or {}
            base = (rir, rec[&quot;transfer_date&quot;][:10], str(rec[&quot;type&quot;]))
            tail = (clean_name(src.get(&quot;name&quot;)), clean_name(dst.get(&quot;name&quot;)), rec.get(&quot;source_rir&quot;),
                    rec.get(&quot;recipient_rir&quot;), src.get(&quot;country_code&quot;), dst.get(&quot;country_code&quot;),
                    (rec.get(&quot;source_registration_date&quot;) or &quot;&quot;)[:10] or None)
            for key, fam in FAM.items():
                for it in _items(rec.get(key) or []):
                    a, b = it.get(&quot;start_address&quot;, it.get(&quot;start&quot;)), it.get(&quot;end_address&quot;, it.get(&quot;end&quot;))
                    if a in (None, &quot;&quot;) or b in (None, &quot;&quot;):
                        continue
                    if fam == &quot;ipv4&quot;:
                        rows.append(base + (fam, v4int(a), v4int(b), None) + tail)
                    elif fam == &quot;asn&quot;:
                        rows.append(base + (fam, int(a), int(b), None) + tail)
                    else:
                        rows.append(base + (fam, None, None, f&quot;{ipaddress.ip_address(a)}-{ipaddress.ip_address(b)}&quot;) + tail)
    con.executemany(&quot;INSERT INTO t VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)&quot;, rows)
    con.execute(&quot;CREATE INDEX t_range ON t (family, start)&quot;)
    con.commit()
    con.close()
    return len(rows)
</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def build(path: str) -&gt; int:
    p = Path(path)
    for f in (p, Path(path + &quot;-wal&quot;), Path(path + &quot;-shm&quot;)):
        f.unlink(missing_ok=True)
    con = db.connect(p)
    for rir in RIRS:
        body = (DATA / f&quot;{rir}.json&quot;).read_bytes()
        produced, _ = sources.load_transfer_file(body)
        ingest.import_snapshot(con, rir, body, sources.TRANSFER_URLS[rir], produced.isoformat())
    con.close()
    with contextlib.redirect_stderr(io.StringIO()):
        if cli.main([&quot;rebuild&quot;, &quot;--db&quot;, path]) != 0:
            raise SystemExit(&quot;ipstory rebuild failed&quot;)
    con = db.connect(p)
    n = con.execute(&quot;SELECT count(*) FROM transfers&quot;).fetchone()[0]
    con.close()
    return n
</code></pre></div>
<figcaption>左: Before の読み込み（bench/naive.py）。記録を平らに 1 表へ入れる。右: After の読み込み（bench/ipst.py）。ipstory に同じファイルを渡し、rebuild で突き合わせる</figcaption>
</figure>

検算のコードは両方で共通です（`bench/common.py`）。それぞれの方式は「送った側の名前の一部・受け取った側の名前の一部を渡すと、該当する移転を返す」関数だけを用意し、15 項目の判定は同じコードで行います。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/rir-ip-transfer-history-term-before.mp4" poster="../../media/rir-ip-transfer-history-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/rir-ip-transfer-history-term-after.mp4" poster="../../media/rir-ip-transfer-history-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>左: 平らな表に読み込み、15 項目を検算し、日数・問い合わせ・合計を出す。右: 同じことを ipstory で行い、最後に Before と並べる（実際の実行を再生したもの）</figcaption>
</figure>

次の動画は、同じ実行を手順ごとに区切り、ずんだもんの声で各行の読みどころ（入力の確認、読み込み 10 回の時間、15 項目の一致、日数の分布、合計のずれ）を説明したものです。

<video controls preload="metadata" src="../../media/rir-ip-transfer-history-demo.mp4" poster="../../media/rir-ip-transfer-history-demo.jpg" width="100%"></video>

## 結果の Before / After

### 記事の 15 項目は、両方の方式ですべて一致した

<!-- fig:rir-ip-transfer-history-fig-claims-result.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-claims-result.svg" alt="15項目すべて一致"><figcaption>対照は 0 件、15 項目は両方式とも一致し、答えも同じ</figcaption></figure>
<!-- /fig -->

最初に対照を置きました。`192.0.2.0/24` は文書の例に使うために予約された範囲（TEST-NET-1）で、誰にも配られたことがありません。ここに移転が見つかれば読み込みか検索がおかしい、ということになります。両方とも 0 件でした。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>control: transfers inside TEST-NET-1 192.0.2.0/24 = 0 (must be 0)
C01 OK   Enron Gas Services -&gt; Oak Point, 2018-10-09, 192.189.205.0/24 (256)
C02 OK   that block was first registered 1992-07-30
C03 OK   Oak Point resold it 51 days later (to an org named 22-3791112)
C04 OK   124 transfers to Oak Point Partners
C05 OK   SKYMALL, LLC -&gt; Oak Point, 2021-05-11, 204.48.8.0/21 (2,048)
C06 OK   Oak Point -&gt; SpaceX Services, 2021-06-28, 48 days later
C07 OK   US Airways -&gt; American Airlines, 2016-08-22: 162.92.0.0/16 and one AS number
C08 OK   American Airlines -&gt; Sabre, 2016-05-05: 151.193.0.0/16 (before C07)
C09 OK   Virgin America -&gt; Alaska Airlines: 512 addresses and one AS number
C10 OK   Toys &quot;R&quot; Us -&gt; Wayne Services Legacy, 2019-05-08: two /16s
C11 OK   Wayne -&gt; Amazon Technologies, 2019-07-10: 162.137.0.0/16 and 206.70.0.0/16
C12 OK   Sears/Kmart entities -&gt; Transform SR Holding, 2021-02-26: five /16s
C13 OK   Transform -&gt; Amazon Technologies, 2021-03-23: four /16s
C14 OK   Amazon got 393,216 addresses through these two chains
C15 OK   166.76.0.0/16 Sears, Roebuck &amp; Co -&gt; Transform 2021-02-26, registered 1993-11-03
15/15 claims match
wrote results/before/claims.json</code></pre></div>
<div class="compare-after"><pre><code>control: transfers inside TEST-NET-1 192.0.2.0/24 = 0 (must be 0)
C01 OK   Enron Gas Services -&gt; Oak Point, 2018-10-09, 192.189.205.0/24 (256)
C02 OK   that block was first registered 1992-07-30
C03 OK   Oak Point resold it 51 days later (to an org named 22-3791112)
C04 OK   124 transfers to Oak Point Partners
C05 OK   SKYMALL, LLC -&gt; Oak Point, 2021-05-11, 204.48.8.0/21 (2,048)
C06 OK   Oak Point -&gt; SpaceX Services, 2021-06-28, 48 days later
C07 OK   US Airways -&gt; American Airlines, 2016-08-22: 162.92.0.0/16 and one AS number
C08 OK   American Airlines -&gt; Sabre, 2016-05-05: 151.193.0.0/16 (before C07)
C09 OK   Virgin America -&gt; Alaska Airlines: 512 addresses and one AS number
C10 OK   Toys &quot;R&quot; Us -&gt; Wayne Services Legacy, 2019-05-08: two /16s
C11 OK   Wayne -&gt; Amazon Technologies, 2019-07-10: 162.137.0.0/16 and 206.70.0.0/16
C12 OK   Sears/Kmart entities -&gt; Transform SR Holding, 2021-02-26: five /16s
C13 OK   Transform -&gt; Amazon Technologies, 2021-03-23: four /16s
C14 OK   Amazon got 393,216 addresses through these two chains
C15 OK   166.76.0.0/16 Sears, Roebuck &amp; Co -&gt; Transform 2021-02-26, registered 1993-11-03
15/15 claims match
wrote results/after/claims.json</code></pre></div>
<figcaption>左: 平らな表での検算。右: ipstory での検算。どちらも対照は 0 件、15 項目すべて OK で、測った値も 1 つずつ同じだった</figcaption>
</figure>

| 項目 | 記事 | 測った値 |
|---|---|---|
| SkyMall → Oak Point | 2021-05-11、`204.48.8.0/21`（2,048 個） | 同じ |
| Oak Point → SpaceX Services | 48 日後 | 2021-06-28、48 日 |
| Enron Gas Services → Oak Point | 2018-10-09、`192.189.205.0/24`（256 個）、登録は 1992-07-30 | 同じ |
| Oak Point → 次の組織 | 51 日後 | 51 日 |
| Oak Point への移転 | 124 件 | 124 件（IPv4 が 117 件、AS 番号が 7 件） |
| Amazon へ渡った分 | 393,216 個 | 393,216 個（/16 が 2 + 4 個） |

ほかの 9 項目（US Airways と American Airlines、American Airlines と Sabre、Virgin America と Alaska Airlines、Toys "R" Us と Wayne、Sears・Kmart と Transform、`166.76.0.0/16` の登録日 1993-11-03 など）も一致しました。記事の数字で再現しなかったものはありません。

ひとつ補足です。記事は「Pan American が /16 と AS 番号を University of Texas Rio Grande Valley へ移した」と書いたうえで、名前の単語だけで拾ったので別物かもしれない、と自分で断っています。公開ファイルでは、送った側の名前は「The University of Texas - Pan American」で、航空会社の Pan Am ではありませんでした。数字の検算ではないので 15 項目には入れていません。

### Oak Point は受け取ってから中央値 84 日で手放していた

<!-- fig:rir-ip-transfer-history-fig-holds.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-holds.svg" alt="手放すまでの日数"><figcaption>Oak Point の保有日数の分布。SkyMall と Enron は早めの側</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>Oak Point received 117 IPv4 blocks; passed on 117, kept 0
days held: median 84, quartiles 43.0-132.5, min 15, max 315; within 60 days: 45
wrote results/before/holds.json</code></pre></div>
<div class="compare-after"><pre><code>Oak Point received 117 IPv4 blocks; passed on 117, kept 0
days held: median 84, quartiles 43.0-132.5, min 15, max 315; within 60 days: 45
wrote results/after/holds.json</code></pre></div>
<figcaption>左右とも同じ結果。117 ブロックすべてが、その後に少なくとも一部は移転していた</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rir-ip-transfer-history-chart-holds.svg" alt="Oak Point が受け取ってから次に移転するまでの日数のヒストグラム。30〜59 日が 34 件で最多、中央値 84 日、SkyMall 48 日と Enron 51 日は中央値より左"><figcaption>Oak Point が IPv4 ブロックを受け取ってから、次に（一部でも）移転するまでの日数。SkyMall の 48 日、Enron の 51 日は、全体の中では早いほう</figcaption></figure>

Oak Point が受け取った IPv4 のブロックは 117 件で、すべてがその後に少なくとも一部は別の組織へ移っていました。手放すまでの日数は中央値 84 日、四分位 43〜132.5 日、最短 15 日、最長 315 日です。60 日以内は 45 件でした。記事が驚いている SkyMall（48 日）と Enron（51 日）は、Oak Point にとっては特別に速いわけではなく、いつもの速さのうち早めの側でした。

### 違いが出たのは、表全体を足したとき

<!-- fig:rir-ip-transfer-history-fig-totals.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-totals.svg" alt="全体の合計のずれ"><figcaption>素朴に足すとレジストリ間の移転を二重に数え、6.8% 多くなる</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>rows 145,085  ipv4_rows 114,043  ipv4_addresses 1,659,532,640  inter_rir_rows 13,612
wrote results/before/totals.json</code></pre></div>
<div class="compare-after"><pre><code>rows 138,439  ipv4_rows 107,610  ipv4_addresses 1,553,912,160  inter_rir_rows 7,044  reported_by_both 6,645  registry_claims 145,016
wrote results/after/totals.json
claims: before 15/15, after 15/15, identical answers: True
load: before 1.23 s, after 9.12 s (7.4x)
rows: before 145,085, after 138,439 (+6,646; ipstory joined 6,645 transfers reported by both registries)
IPv4 addresses summed: before 1,659,532,640, after 1,553,912,160 (+105,620,480, 6.8% too many)
wrote results/after/compare.json</code></pre></div>
<figcaption>左: 平らな表の合計。右: ipstory の合計と、Before との比較。行数は 6,646 件、IPv4 アドレスの合計は 6.8% 違う</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rir-ip-transfer-history-chart-totals.svg" alt="表全体の件数。Before 145,085 行、After 138,439 件。差 6,646 件、IPv4 アドレスの合計は 105,620,480 個多い"><figcaption>同じ 5 ファイルを素朴に足すと、レジストリ間の移転を二重に数える</figcaption></figure>

平らな表は 145,085 行、ipstory の突き合わせ後は 138,439 件で、6,646 件の差がありました。ipstory は、送った側と受け取った側の両方のレジストリが報告していた 6,645 件を 1 件にまとめています。レジストリ間の行は 13,612 行から 7,044 件へ、ほぼ半分になりました。IPv4 アドレスを全部足すと、平らな表は 1,659,532,640 個、ipstory は 1,553,912,160 個で、素朴な方法は 105,620,480 個（6.8%）多く数えます。「この 10 年で何億個のアドレスが移転したか」のような集計をするなら、この突き合わせが要ります。

### 読み込みは ipstory が 7.4 倍遅く、問い合わせはほぼ同じ

<!-- fig:rir-ip-transfer-history-fig-load-query.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-load-query.svg" alt="読み込みと問い合わせ"><figcaption>読み込みは ipstory が 7.4 倍遅く、名前の問い合わせはほぼ同じ</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>warm-up:   1.17 s  145,085 rows
run  1:   1.33 s  145,085 rows
run  2:   1.31 s  145,085 rows
run  3:   1.26 s  145,085 rows
run  4:   1.21 s  145,085 rows
run  5:   1.20 s  145,085 rows
run  6:   1.22 s  145,085 rows
run  7:   1.22 s  145,085 rows
run  8:   1.22 s  145,085 rows
run  9:   1.25 s  145,085 rows
run 10:   1.24 s  145,085 rows
median 1.23 s (min 1.21, max 1.33), db 22 MB
wrote results/before/load.json</code></pre></div>
<div class="compare-after"><pre><code>warm-up:   9.23 s  138,439 rows
run  1:   9.83 s  138,439 rows
run  2:   8.86 s  138,439 rows
run  3:   9.04 s  138,439 rows
run  4:   9.19 s  138,439 rows
run  5:   9.19 s  138,439 rows
run  6:   9.31 s  138,439 rows
run  7:   9.11 s  138,439 rows
run  8:   9.12 s  138,439 rows
run  9:   8.92 s  138,439 rows
run 10:   8.89 s  138,439 rows
median 9.12 s (min 8.86, max 9.83), db 191 MB
wrote results/after/load.json</code></pre></div>
<figcaption>左: 平らな表への読み込み 1+10 回。中央値 1.23 秒。右: ipstory の取り込みと rebuild 1+10 回。中央値 9.12 秒</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rir-ip-transfer-history-chart-load.svg" alt="読み込みの時間。Before 1.23 秒（1.21〜1.33）、After 9.12 秒（8.86〜9.83）"><figcaption>読み込みの時間（10 回の中央値と最小〜最大）。データベースは 22 MB と 191 MB</figcaption></figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>skymall_block_history     2 rows  median    41.34 ms (min 38.02, max 46.11)
to_oak_point            124 rows  median    11.45 ms (min 11.11, max 12.14)
wayne_to_amazon           2 rows  median     9.23 ms (min 8.84, max 9.73)
enron_to_oak_point        1 rows  median    11.75 ms (min 11.34, max 12.35)
wrote results/before/queries.json</code></pre></div>
<div class="compare-after"><pre><code>skymall_block_history     2 rows  median     2.31 ms (min 2.03, max 4.81)
to_oak_point            124 rows  median    11.85 ms (min 11.16, max 13.06)
wayne_to_amazon           2 rows  median    13.52 ms (min 12.91, max 14.76)
enron_to_oak_point        1 rows  median    12.64 ms (min 12.52, max 14.65)
wrote results/after/queries.json</code></pre></div>
<figcaption>左: 平らな表への SQL。右: ipstory の CLI（名前の照合と JSON の出力を含む）。範囲で引く SkyMall の履歴だけ、ipstory が速い</figcaption>
</figure>

<figure class="diagram"><img src="../../media/rir-ip-transfer-history-chart-queries.svg" alt="問い合わせ 4 種の時間。SkyMall の履歴は Before 41.34 ms、After 2.31 ms。ほかの 3 つは 9〜14 ms で近い"><figcaption>問い合わせ 1 件の時間（対数目盛、10 回の中央値と最小〜最大）</figcaption></figure>

| | Before（平らな表） | After（ipstory） |
|---|---|---|
| 読み込み（10 回の中央値、最小〜最大） | 1.23 秒（1.21〜1.33） | 9.12 秒（8.86〜9.83） |
| データベースのサイズ | 22 MB | 191 MB |
| SkyMall の /21 の履歴 | 41.34 ms | 2.31 ms |
| Oak Point が受け取った全件 | 11.45 ms | 11.85 ms |
| Wayne → Amazon | 9.23 ms | 13.52 ms |
| Enron → Oak Point | 11.75 ms | 12.64 ms |

ipstory は、元の記録を 1 件ずつそのまま保存し（あとで記録が書き換えられたかを追えるように）、そのうえで突き合わせた表を作るので、読み込みに時間がかかり、データベースも大きくなります。それでも 10 秒ほどで、毎日 1 回更新する使い方なら気になりません。名前で引く問い合わせはどちらも 10 ms 前後でした。範囲で引く問い合わせだけ差が大きいのは、Before の索引が範囲の始まりしか持たず、表の多くの行をなめるためです。索引を工夫すれば Before も速くなるはずで、これは ipstory の仕組みの差というより、作り込みの差です。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:rir-ip-transfer-history-fig-limits.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-limits.svg" alt="示さないこと"><figcaption>一致は確かめたが、記録の正しさや差の内訳までは示さない</figcaption></figure>
<!-- /fig -->

**示すこと。** 5 つのレジストリが 2026-12-24〜25 に出した公開ファイルだけで、記事が挙げた日付・範囲・個数・日数・件数の 15 項目はすべて再現できました。素朴に 1 枚の表に入れる方法でも ipstory でも、答えは 1 つずつ同じです。一方、表全体を足し上げると、素朴な方法はレジストリ間の移転を二重に数え、IPv4 アドレスで 6.8% 多くなります。

**測り方。** 読み込みは毎回新しいプロセスで新しいデータベースを作り、1 回の空打ちのあと 10 回測りました。問い合わせは同じプロセスの中で、1 回の空打ちのあと 10 回です。読み込みの 10 回のばらつきは、Before が 1.21〜1.33 秒、After が 8.86〜9.83 秒でした。

**作業量の確認。** 各側の最初に、ファイルの SHA-256 と件数が取得時の記録と同じかを確かめています。検算の手順では、TEST-NET の対照が 0 件でないときと、SkyMall の範囲の記録がまったく見つからないときに止まります。最後の比較では、2 つの方式の答えが 1 つでも違えば止まるようにしてあります。

**示さないこと。**

- **記事の数字の「正しさ」そのものではない。** 確かめたのは、記事の数字がレジストリの公開記録と一致することです。記録そのものが現実の取引を正しく表しているか（たとえば、SkyMall は 2015 年に破産し、Oak Point は 2018 年に資産を買ったのに、移転の記録は 2021 年）までは分かりません。お金が動いたかも、記録からは分かりません。
- **差 6,646 件の内訳は全部は分けていない。** 差の 6,646 件と「両方が報告した 6,645 件」はほぼ同じ数ですが、ipstory はまったく同じ内容の記録の重複（69 件）も 1 つにし、rebuild の中で記録の分け方も整えています。差のすべてを 1 件ずつ追ってはいません。
- **「手放すまでの日数」は最初の移転まで。** 受け取ったブロックの一部でも次の組織へ移れば、そこで数えています。全部を手放した日ではありません。
- **問い合わせの時間は、仕組みの速さの比較ではない。** ipstory の時間には、名前の照合と JSON の組み立てが含まれます。Before の範囲検索が遅いのは索引の作り方のせいです。
- **1 時点のファイルだけ。** レジストリは古い記録を書き換えることがあります。ipstory には過去のファイルを取り込んで変化を追う機能がありますが、取得を増やさないために使っていません。
- **1 台の機械。** arm64 の VM の上で、ほかの計測とは排他ロックで重ならないようにしていますが、ホストではほかの作業が動いていることがあります。

## まとめ

<!-- fig:rir-ip-transfer-history-fig-summary.svg -->
<figure class="diagram"><img src="../../media/rir-ip-transfer-history-fig-summary.svg" alt="まとめ"><figcaption>15 項目は再現、保有は中央値 84 日、素朴な合計は 6.8% 過大</figcaption></figure>
<!-- /fig -->

- 5 つのレジストリの公開ファイル（合計 13 万 7,249 件、71.9 MB）だけで、記事の 15 項目はすべて再現しました。SkyMall の `204.48.8.0/21` は 2021-05-11 に Oak Point へ、48 日後に SpaceX Services へ。Enron の /24 は 51 日で転売。Amazon へは 393,216 個。
- Oak Point が受け取ってから手放すまでは中央値 84 日（117 ブロック）。SkyMall と Enron は早めの側でした。
- 記事の検算だけなら、30 行ほどの素朴な読み込み（1.23 秒）で足ります。全体を足し上げる集計では、レジストリ間の移転が二重に載っているので、ipstory のような突き合わせ（9.12 秒）がないと IPv4 アドレスを 6.8% 多く数えます。

## 再現方法

```sh
uv run digest term rir-ip-transfer-history   # 取得（ネットワークあり）→ 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/rir-ip-transfer-history/run.json                              # 手順ごとの出力・終了コード
cat sandbox/out/rir-ip-transfer-history/bench/results/after/compare.json      # 15 項目・読み込み時間・合計のずれ
```

計測のコードは `experiments/rir-ip-transfer-history/bench/`、取得するファイルは `fetch.py`、取得時の SHA-256 は `data-manifest.json`、ipstory のコミットは `IPSTORY_COMMIT` にあります。レジストリのファイルは毎日更新されるので、取り直すと件数と SHA-256 が変わり、入力の確認の手順で止まります。そのときは `data-manifest.json` を新しい取得の記録に置き換えてください（記事の 15 項目は、記録が書き換えられない限り同じ答えになるはずです）。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
