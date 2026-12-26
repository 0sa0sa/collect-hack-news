+++
title = "Git リポジトリを静的ファイルで配る: dumb HTTP と smart HTTP の clone を測る"
date = 2026-12-27
tags = ["git", "http", "static-site", "self-hosting", "hands-on"]
summary = "Git のリポジトリをただの静的ファイルとして配る「dumb HTTP」を、普通の smart HTTP（git http-backend）と同じ 1000 コミットのリポジトリ・同じサーバーで比べた。1 つのパックにまとめてあれば、dumb の clone は 8 リクエスト・1,032,306 バイトで、smart（3 リクエスト・約 830 KB）と大差なかった（RTT 0 ms で 0.079 秒対 0.065 秒）。オブジェクトがばらばらのファイルのままだと 7170 リクエストになり、RTT 20 ms で 49.3 秒かかった（smart は 0.141 秒）。push のあと update-server-info を走らせないと dumb の fetch は古いままで、全部を 1 パックに作り直すと 5 コミットの更新に 1,036,198 バイトを取り直す。"
video = "static-git-dumb-http-explainer.mp4"
poster = "static-git-dumb-http-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:static-git-dumb-http-fig-prereq-objects.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-prereq-objects.svg" alt="オブジェクトとパック"><figcaption>オブジェクトの置き方は、1 個 1 ファイルのばらばらと、まとめたパックの 2 通り</figcaption></figure>
<!-- /fig -->

<!-- fig:static-git-dumb-http-fig-prereq-http.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-prereq-http.svg" alt="HTTP の 2 つの方式"><figcaption>smart はサーバーの Git がパックを作り、dumb はファイルを返すだけ</figcaption></figure>
<!-- /fig -->

この記事は、Git の中身や HTTP の細かい話に慣れていない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**Git とリポジトリ。** Git はファイルの変更履歴を記録する道具です。履歴の入った入れ物をリポジトリと呼びます。手元のフォルダにある `.git` ディレクトリがその本体です。サーバーに置く、作業用のファイルを持たない保管専用のリポジトリは bare リポジトリと呼ばれ、フォルダ名は `repo.git` のようになります。

**オブジェクト。** Git は履歴を「オブジェクト」の集まりとして保存します。ファイルの中身（blob）、フォルダの一覧（tree）、コミット（commit）がそれぞれ 1 つのオブジェクトで、中身から計算したハッシュ値（40 桁の 16 進数）が名前になります。今回のリポジトリは 1000 コミットで、オブジェクトは 7168 個です。

**loose オブジェクトとパック。** オブジェクトの置き方は 2 通りあります。1 つは、オブジェクト 1 個を 1 ファイルとして `objects/ab/cdef…` に置く「loose（ばらばら）」の形。もう 1 つは、たくさんのオブジェクトを 1 つの `.pack` ファイルにまとめ、似た中身どうしは差分（デルタ）だけを持たせる「パック」の形です。パックには、中のどこに何があるかを引くための索引 `.idx` が付きます。`git gc` や `git repack` がばらばらのオブジェクトをパックにまとめます。

**clone と fetch。** `git clone URL` はサーバーのリポジトリを丸ごと手元に写すこと、`git fetch` はすでに持っているリポジトリに、サーバー側で増えた分だけを取り込むことです。

**HTTP でのやりとりと 2 つの方式。** Git は HTTP でもリポジトリをやりとりできます。方式は 2 つあります。

- **smart HTTP**: サーバーで Git のプログラム（`git http-backend` など）が動きます。クライアントが「これは持っている、これが欲しい」と伝えると、サーバーはその場で必要な分だけのパックを作って送ります。GitHub や Gitea のようなサービスはこちらです。
- **dumb HTTP**: サーバーは `.git` の中のファイルを普通の Web サーバーとして配るだけです。どのファイルを取ればよいかはクライアントが自分で考え、ファイルを 1 つずつ GET します。サーバーに Git のプログラムは要りません。

dumb HTTP で clone するには、ブランチの一覧 `info/refs` と、パックの一覧 `objects/info/packs` という 2 つの「案内用」ファイルが必要です。Web サーバーはフォルダの中身を一覧で返してくれないので、クライアントはこれを読んで何を取るか決めます。この 2 つは `git update-server-info` が作ります（`git repack` も最後に自動で実行します）。

**RTT（往復遅延）。** 要求を送ってから返事が届くまでの往復時間です。同じマシンの中（ループバック）ならほぼ 0 ミリ秒、国内のサーバーなら 10〜30 ミリ秒、海外なら 100 ミリ秒以上になります。リクエストの数が多いほど、RTT が効いてきます。

**静的サイト。** あらかじめ HTML などのファイルを作っておき、サーバーはそれを配るだけにする Web サイトです。サーバー側でプログラムが動かないので、攻撃される入口が少なく、たくさんのアクセスにも耐えやすいとされます。

## 何を試したか

<!-- fig:static-git-dumb-http-fig-setup.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-setup.svg" alt="実験の組み立て"><figcaption>3 つの置き方を、1 つのサーバーで dumb と smart の両方で配る</figcaption></figure>
<!-- /fig -->

[Publishing Git repos with a static site generator](https://alexwlchan.net/2026/static-git/)（[Lobsters のスレッド](https://lobste.rs/s/12fja2/publishing_git_repos_with_static_site)）で、筆者は個人のコードを GitHub から自分のサイトへ移した方法を書いています。公開するリポジトリは自作の静的サイトジェネレーター（着想元は Stagit）で README・履歴・ファイルツリーの HTML にし、`.git` ディレクトリと一緒に Web サーバーへ上げ、Caddy で配っています。Git の dumb protocol のおかげで、サーバーに Git 専用のソフトがなくても読者はそのまま clone できる、というのが要点の 1 つです。記事には clone の速さの数字や、dumb HTTP に何のファイルが要るかは書かれていません。

そこで、次の実験をしました。

- `git fast-import` で、毎回同じ中身になる合成リポジトリを作る（1000 コミット、12 フォルダに 240 ファイル、1 コミットで 1〜3 ファイルを編集）。
- これを 3 つの形で置く。1 パックにまとめたもの（`repo-packed`）、同じ 7168 個のオブジェクトを全部ばらばらのファイルにしたもの（`repo-loose`）、パックだが案内用の 2 ファイルを消したもの（`repo-noinfo`）。
- 1 つの Python の HTTP サーバーが、同じリポジトリを 2 通りで配る。`/repo-packed.git/…` は静的ファイル（dumb）、`/smart/repo-packed.git/…` は `git http-backend` に渡す（smart）。サーバーのコードを共通にして、違いが方式だけになるようにした。
- Before は smart HTTP、After は記事のやり方の dumb HTTP。RTT 0 ms（ループバックそのまま）と、遅延を足すプロキシを通した RTT 20 ms で clone して、時間・リクエスト数・受け取ったバイト数を測る。
- さらに、サーバーに 5 コミットを `git push` したあと、1000 コミットを持っているクライアントが `git fetch` するとどうなるかを、サーバー側の後処理 4 通り（何もしない／`update-server-info`／`repack -d`／`repack -a -d`）で比べる。
- おまけに、`git clone --depth 1`（最新の 1 コミットだけ取る浅い clone）が dumb で使えるかを確かめる。

## なぜ選んだか

<!-- fig:static-git-dumb-http-fig-why.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-why.svg" alt="なぜ試したか"><figcaption>元記事の公開方法と、記事に書かれていなかった点</figcaption></figure>
<!-- /fig -->

自分のコードを大きなサービスに預けず、静的ファイルだけで公開する話は、この日の Lobsters で関心を集めていました。dumb HTTP は「Web サーバーに置くだけで clone できる」という手軽さが魅力ですが、clone のたびに何が起きているかはあまり知られていません。リクエスト数とバイト数はサーバーのログからそのまま数えられ、ネットワークを切ったコンテナの中だけで試せるので選びました。

評価指標は triage の案から変えました。案では Caddy と Stagit を使い、HTML の生成時間も測る予定でした。今回は clone の方式に絞り、両方式を同じ Python のサーバーで配ることにしました。Caddy（ビルド済みのバイナリ）を持ち込まずに済み、サーバーの実装の違いが結果に混ざらないからです。HTML の生成は clone の経路に入らないので外しました。代わりに、パックにまとめるかどうか、push のあとの後処理、浅い clone の 3 つを足しました。静的ファイルで配るときに、運用で決めなければならないのはこの 3 つだからです。

## 環境（サンドボックス）

すべて `uv run digest term static-git-dumb-http` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04、arm64、Python 3.12.3）。Git はイメージに入っている Ubuntu のパッケージの 2.43.0 で、クライアントと、smart 側の `git http-backend` の両方に使いました。
- 何もダウンロードしていません。サーバー（静的ファイルの配信、`git http-backend` への CGI の受け渡し、リクエストごとの記録）と遅延プロキシは、Python の標準ライブラリだけで書いた約 150 行です（`experiments/static-git-dumb-http/lab/lab.py`）。
- サーバーは HTTP/1.1 の keep-alive（1 つの接続を使い回す）と `TCP_NODELAY` を有効にしました。Caddy の土台の Go の net/http も `TCP_NODELAY` を有効にします。
- 遅延プロキシは、データのかたまりを片道 10 ms ずつ止めて渡します（往復 20 ms）。帯域の制限やパケットの損失は入れていません。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。Apple Silicon の Mac の Docker Desktop の仮想マシンの中です。
- ネットワーク: すべての手順を `--network none`（コンテナの外とは一切通信できない）で動かし、通信は 127.0.0.1 の中だけです。取得の段階（`[fetch]`）はありません。
- 安全性の確認: 実行前に記事本文を読み、自分のリポジトリを公開する話で、他人のシステムに触れず、アカウントも要らないことを確かめました。合成リポジトリの作者名は `lab`、日付は固定で、個人の情報は入っていません。

## サーバー側の Before / After

<!-- fig:static-git-dumb-http-fig-info-files.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-info-files.svg" alt="案内用ファイルの役割"><figcaption>info/refs と objects/info/packs が無いと dumb の clone は止まる</figcaption></figure>
<!-- /fig -->

smart HTTP では、リクエストのたびにサーバーが `git http-backend` を起動し、そこで必要なパックを作ります。今回のサーバーでは、そのための CGI の受け渡しが下の左のコードです。dumb HTTP では、サーバーは `.git` の中のファイルを返すだけで、このコードを通りません。そのかわり、案内用の 2 ファイルが置いてあることが前提になります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">    def cgi(self):
        u = urlsplit(self.path)
        body = self.body()
        env = {**GIT_ENV, "GIT_PROJECT_ROOT": str(WWW), "GIT_HTTP_EXPORT_ALL": "1",
               "PATH_INFO": unquote(u.path[len("/smart"):]), "QUERY_STRING": u.query,
               "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type", ""),
               "CONTENT_LENGTH": str(len(body)), "REMOTE_ADDR": "127.0.0.1", "SERVER_PROTOCOL": "HTTP/1.1"}
        for k, v in self.headers.items():
            env["HTTP_" + k.upper().replace("-", "_")] = v
        p = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True)
        sep = b"\r\n\r\n" if b"\r\n\r\n" in p.stdout else b"\n\n"
        head, _, out = p.stdout.partition(sep)
        status, headers = 200, []
        for line in head.decode("latin-1").splitlines():
            k, _, v = line.partition(":")
            if k.lower() == "status":
                status = int(v.split()[0])
            elif k:
                headers.append((k, v.strip()))
        self.send_response(status)
        for k, v in headers:
            if k.lower() != "content-length":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
</code></pre></div>
<div class="compare-after"><pre><code class="language-bash">$ ls repo-noinfo.git/info repo-noinfo.git/objects/info
  exclude | commit-graph
$ ls repo-packed.git/info repo-packed.git/objects/info
  exclude refs | commit-graph packs
dumb clone without info/refs: exit 128: fatal: repository 'http://127.0.0.1:8080/repo-noinfo.git/' not found
  GET /repo-noinfo.git/info/refs?service=git-upload-pack -&gt; 404
clone failed as expected
$ head -3 repo-packed.git/info/refs; cat repo-packed.git/objects/info/packs
25b7cdd932650c94049ef610a43e7b2d14777055	refs/heads/main
P pack-1cc84d75d9fda99867807bf8035cc71fc42332a4.pack
</code></pre></div>
<figcaption>左: smart HTTP のためにサーバーが持つ CGI の受け渡し（lab.py の 245〜270 行目）。右: dumb HTTP は info/refs と objects/info/packs が無いと「not found」で止まる。ある方は、ブランチ名とハッシュ、パックの名前が 1 行ずつ書いてあるだけ</figcaption>
</figure>

案内用のファイルがないと、クライアントは最初の `info/refs` で 404 を受け取り、「repository not found」で止まります。中身は上のとおり短いテキストですが、push のたびに作り直さないと古いままになります（後の fetch の結果を見てください）。

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">smart packed RTT  0 ms: 10 clones (+1 warm-up)  median 0.065 s (min 0.061, max 0.071)
  requests 3 (min 3, max 3)  bytes to client 0.83 MB  connections 1  404s 0  server busy 0.01 s
  smart info/refs x1, upload-pack x2
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)

smart packed RTT 20 ms: 10 clones (+1 warm-up)  median 0.141 s (min 0.136, max 0.144)
  requests 3 (min 3, max 3)  bytes to client 0.83 MB  connections 1  404s 0  server busy 0.01 s
  smart info/refs x1, upload-pack x2
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)
</code></pre></div>
<div class="compare-after"><pre><code class="language-text">dumb  packed RTT  0 ms: 10 clones (+1 warm-up)  median 0.079 s (min 0.068, max 0.165)
  requests 8 (min 8, max 8)  bytes to client 1.03 MB  connections 4  404s 3  server busy 0.00 s
  HEAD x1, alternates x2, info/refs x1, loose object x1, objects/info/packs x1, pack .idx x1, pack .pack x1
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)

dumb  packed RTT 20 ms: 10 clones (+1 warm-up)  median 0.283 s (min 0.267, max 0.302)
  requests 8 (min 8, max 8)  bytes to client 1.03 MB  connections 4  404s 3  server busy 0.00 s
  HEAD x1, alternates x2, info/refs x1, loose object x1, objects/info/packs x1, pack .idx x1, pack .pack x1
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)
</code></pre></div>
<figcaption>1 パックにまとめたリポジトリの clone。smart は 3 リクエスト、dumb は 8 リクエスト（うち 3 つは 404）。dumb のほうが多い 約 200 KB はパックの索引 .idx</figcaption>
</figure>

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">smart loose  RTT  0 ms: 10 clones (+1 warm-up)  median 0.414 s (min 0.404, max 0.455)
  requests 3 (min 3, max 3)  bytes to client 0.83 MB  connections 1  404s 0  server busy 0.34 s
  smart info/refs x1, upload-pack x2
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)
</code></pre></div>
<div class="compare-after"><pre><code class="language-text">dumb  loose  RTT  0 ms: 10 clones (+1 warm-up)  median 1.386 s (min 1.095, max 1.747)
  requests 7170 (min 7170, max 7170)  bytes to client 5.80 MB  connections 272  404s 0  server busy 1.56 s
  HEAD x1, info/refs x1, loose object x7168
all 11 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)

dumb  loose  RTT 20 ms: 3 clones (+0 warm-up)  median 49.348 s (min 48.142, max 50.418)
  requests 7170 (min 7170, max 7170)  bytes to client 5.80 MB  connections 67  404s 0  server busy 7.92 s
  HEAD x1, info/refs x1, loose object x7168
all 3 clones verified (HEAD 25b7cdd93265, 1000 commits, fsck ok)
</code></pre></div>
<figcaption>オブジェクトがばらばらのリポジトリ。smart はサーバーがその場でパックを作るので 3 リクエスト・0.83 MB のまま（そのぶんサーバーが 0.34 秒働く）。dumb はオブジェクト 1 個につき 1 リクエストで 7170 回、RTT 20 ms では 49 秒</figcaption>
</figure>

下はターミナルの録画です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/static-git-dumb-http-term-before.mp4" poster="../../media/static-git-dumb-http-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/static-git-dumb-http-term-after.mp4" poster="../../media/static-git-dumb-http-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（smart、約 53 秒）、右が After（dumb、約 1 分 57 秒）。長い待ち時間は早送りしている。Split のつまみで境目を動かせ、▶ で両方を同時に再生する</figcaption>
</figure>

## 結果の Before / After

<!-- fig:static-git-dumb-http-fig-clone-results.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-clone-results.svg" alt="clone の結果"><figcaption>clone 時間の中央値。ばらばらの dumb は RTT 20 ms で 49.3 秒</figcaption></figure>
<!-- /fig -->

<!-- fig:static-git-dumb-http-fig-fetch-after-push.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-fetch-after-push.svg" alt="push のあとの fetch"><figcaption>5 コミット push 後の fetch。後処理で受け取る量が大きく変わる</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/static-git-dumb-http-chart-clone.svg" alt="clone 時間の比較。RTT 0 ms: smart 0.065 秒（3 リクエスト、0.83 MB）、dumb 1 パック 0.079 秒（8 リクエスト、1.03 MB）、dumb ばらばら 1.386 秒（7170 リクエスト、5.80 MB）。RTT 20 ms: smart 0.141 秒、dumb 1 パック 0.283 秒、dumb ばらばら 49.3 秒"><figcaption>1000 コミットのリポジトリの clone 時間（対数目盛）。点が 1 回ずつ、縦線が中央値</figcaption></figure>

clone の結果です（ばらばらの RTT 20 ms だけ 3 回、ほかは空回し 1 回のあと 10 回。時間は中央値と最小〜最大）。

| 条件 | 時間（秒） | リクエスト | 受け取ったバイト数 |
|---|---|---|---|
| smart・RTT 0 ms | 0.065（0.061〜0.071） | 3 | 830,356 |
| smart・RTT 20 ms | 0.141（0.136〜0.144） | 3 | 830,322 |
| 対照: smart・ばらばらのリポジトリ | 0.414（0.404〜0.455） | 3 | 829,042 |
| dumb・1 パック・RTT 0 ms | 0.079（0.068〜0.165） | 8 | 1,032,306 |
| dumb・1 パック・RTT 20 ms | 0.283（0.267〜0.302） | 8 | 1,032,306 |
| dumb・ばらばら・RTT 0 ms | 1.386（1.095〜1.747） | 7170 | 5,800,323 |
| dumb・ばらばら・RTT 20 ms | 49.348（48.142〜50.418） | 7170 | 5,800,323 |

- **1 パックにまとめてあれば、dumb は smart とあまり変わりません。** RTT 0 ms で 0.079 秒対 0.065 秒。dumb のリクエストは 8 回で、`info/refs`・`HEAD`・`objects/info/packs`・`.idx`・`.pack` のほか、404 が 3 回（最新コミットを loose オブジェクトとして探しにいく 1 回と、別の場所のリポジトリを参照する `objects/info/alternates` と `http-alternates` を探す 2 回）。バイト数の差 約 200 KB は、smart では送らない索引 `.idx`（201,980 バイト）です。
- **RTT 20 ms では差が開きます。** smart 0.141 秒、dumb 0.283 秒。dumb はまず `info/refs` を読み、次にパックの一覧、次に索引、と順番に取りにいくので、往復の回数が多いからです。
- **ばらばらのままだと桁が変わります。** 7168 個のオブジェクトを 1 個ずつ取るので 7170 リクエスト。dumb のクライアントは、コミットを読んで初めてその親と tree の名前がわかり、tree を読んで初めて中のファイルの名前がわかる、という順にたどります。同時に頼めるのは既定で 5 本（`http.maxRequests`）までで、7170 回の往復をほとんど縮められません。RTT 20 ms で中央値 49.348 秒、smart の約 350 倍でした。バイト数も、デルタで縮められないので 5,800,323 バイトと、1 パックの dumb clone の約 5.6 倍です。
- **対照（smart・ばらばら）**: サーバーで Git が動く smart では、置き方がばらばらでも送るのは 3 リクエスト・829,042 バイトで、1 パックのとき（830,356 バイト）とほぼ同じでした。差が出たのは時間（0.414 秒）で、サーバーがその場でデルタを計算する分（サーバーの処理時間 0.34 秒）です。つまり上の dumb の差は、方式ではなく「置き方をクライアントがそのまま背負う」ことから来ています。

<figure class="diagram"><img src="../../media/static-git-dumb-http-chart-fetch.svg" alt="5 コミット push された後の fetch で受け取るバイト数。smart 20.2 kB（3 リクエスト）、dumb push のみ 0.5 kB（古いまま）、dumb update-server-info 31.5 kB（39 リクエスト）、dumb repack -d 23.2 kB（8 リクエスト）、dumb repack -a -d 1,036.2 kB（8 リクエスト）"><figcaption>5 コミット push された後の fetch で受け取るバイト数（対数目盛）と、リクエスト数・時間</figcaption></figure>

次は、サーバーに 5 コミット（37 オブジェクト）を `git push` したあとの fetch です。push で届いた 100 個未満のオブジェクトは、Git の既定ではばらばらのまま置かれます。After 側のサーバーの後処理は次の 4 通りです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">smart after push of 5 commits, server runs [push]: 10 fetches  median 0.019 s  requests 3  bytes to client 20.2 kB
  smart info/refs x1, upload-pack x2
all 11 fetches verified: client at NEW head, 1005 commits
smart after push of 5 commits, server runs [push]: 10 fetches  median 0.091 s  requests 3  bytes to client 20.2 kB
  smart info/refs x1, upload-pack x2
all 11 fetches verified: client at NEW head, 1005 commits
</code></pre></div>
<div class="compare-after"><pre><code class="language-python">POLICIES = {
    "push": [],                                   # objects arrive (loose), nothing else runs
    "update-server-info": [["update-server-info"]],  # what hooks/post-update.sample does
    "repack-incr": [["repack", "-q", "-d"]],      # pack only the new loose objects (also updates server info)
    "repack-all": [["repack", "-q", "-a", "-d"]],  # rewrite everything into one pack (also updates server info)
}
</code></pre></div>
<figcaption>左: smart は push のあと何もしなくても、新しい 5 コミット分だけを 3 リクエストで受け取る（RTT 0 ms と 20 ms）。右: dumb で試したサーバー側の後処理 4 通り（lab.py の 504〜509 行目）</figcaption>
</figure>

| 条件 | 時間 RTT 0 ms（秒） | 時間 RTT 20 ms（秒） | リクエスト | 受け取ったバイト数 |
|---|---|---|---|---|
| smart（push のみ） | 0.019 | 0.091 | 3 | 20,234 |
| dumb・push のみ | 0.004 | － | 2 | 478（古いまま） |
| dumb・update-server-info | 0.011 | 0.389 | 39 | 31,519 |
| dumb・repack -d | 0.012 | 0.239 | 8 | 23,189 |
| dumb・repack -a -d | 0.064 | 0.296 | 8 | 1,036,198 |

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">dumb  after push of 5 commits, server runs [push]: 10 fetches  median 0.004 s  requests 2  bytes to client 0.5 kB
  HEAD x1, info/refs x1
all 11 fetches verified: client at OLD head (server info not updated: fetch sees nothing new), 1000 commits
</code></pre></div>
<div class="compare-after"><pre><code class="language-text">dumb  after push of 5 commits, server runs [repack-incr]: 10 fetches  median 0.012 s  requests 8  bytes to client 23.2 kB
  HEAD x1, alternates x2, info/refs x1, loose object x1, objects/info/packs x1, pack .idx x1, pack .pack x1
all 11 fetches verified: client at NEW head, 1005 commits
dumb  after push of 5 commits, server runs [repack-all]: 10 fetches  median 0.064 s  requests 8  bytes to client 1036.2 kB
  HEAD x1, alternates x2, info/refs x1, loose object x1, objects/info/packs x1, pack .idx x1, pack .pack x1
all 11 fetches verified: client at NEW head, 1005 commits
</code></pre></div>
<figcaption>左: push しただけでは info/refs が古いので、fetch はエラーも出さずに何も取ってこない。右: repack -d なら新しい分の小さなパック 23.2 kB、repack -a -d だと作り直した 1 パックを丸ごと 1036.2 kB 取り直す</figcaption>
</figure>

- **push のあと何もしないと、dumb の fetch は黙って古いままです。** `info/refs` に古いハッシュが書いてあるので、クライアントは「新しいものはない」と判断します。エラーは出ません。Git に付いてくるフックの見本 `hooks/post-update.sample` の中身が `exec git update-server-info` 1 行なのはこのためです。
- **`update-server-info` だけなら、新しい 37 オブジェクトを 1 個ずつ取ります**（39 リクエスト、31,519 バイト）。RTT 20 ms で 0.389 秒。
- **`repack -d`（新しい分だけを小さなパックにする）がいちばん軽く**、8 リクエスト・23,189 バイトで、smart の 20,234 バイトに近い値でした。ただしパックは push のたびに 1 つずつ増えます。
- **`repack -a -d`（全部を 1 パックに作り直す）は、5 コミットの更新に 1,036,198 バイト**。パックの名前が変わるので、クライアントは手元にない新しいパックとその索引を丸ごと取り直します。clone 1 回分とほぼ同じです。

最後に、浅い clone です。

- `git clone --depth 1` は、dumb では「fatal: dumb http transport does not support shallow capabilities」で止まりました（終了コード 128）。smart は最新の 1 コミット分の 284,914 バイトだけを送りました。全履歴の clone（830,356 バイト）の約 3 分の 1 です。
- 静的サーバーに上げるファイルは、1 パックなら 26 ファイル・1,189,069 バイト、ばらばらなら 7190 ファイル・4,445,726 バイトでした。

ずんだもんの解説付きで通して見る版です（約 4 分 8 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（リクエスト数、受け取ったバイト数、「OLD head」など）を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/static-git-dumb-http-demo.mp4" poster="../../media/static-git-dumb-http-demo.jpg" width="100%"></video>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:static-git-dumb-http-fig-measure-limits.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-measure-limits.svg" alt="数字が示すこと"><figcaption>この計測から言えることと、言えないこと</figcaption></figure>
<!-- /fig -->

- **方法**: `lab.py` が合成リポジトリを作り、サーバーと遅延プロキシを立て、`git clone -q` と `git fetch -q` の実時間を Python の `time.perf_counter()` で測ります。リクエスト数・バイト数（HTTP のヘッダーを含む）・接続数は、サーバーがリクエストごとに書く記録から数えました。各条件で空回し 1 回のあと 10 回です。ばらばらの RTT 20 ms だけは 1 回 約 49 秒かかるので、全体を 15 分以内に収めるため空回しなしの 3 回にしました。fetch は毎回、サーバーのリポジトリとクライアントを最初の状態に戻してから push → 後処理 → fetch をしています。
- **途中で止まる確認**: clone や fetch のたびに、HEAD のハッシュとコミット数が想定どおりかを確かめ、最初と最後の回は `git fsck` もかけています。サーバーの記録で、dumb の回に `git-upload-pack` が呼ばれていないこと、smart の回にそれ以外のファイルを取っていないことも確かめます。push で loose オブジェクトができていない、案内用ファイルなしの clone が成功してしまう、dumb の `--depth 1` が成功する、dumb のバイト数が回ごとに変わる（smart は 1% 以内まで許す）、のどれかで止まります。
- **途中で直したこと**: 最初の試走では、ばらばらの dumb clone に RTT 0 ms で 62 秒かかりました。サーバーの処理時間は 1.3 秒だけで、Python のサーバーがヘッダーと本文を別々に書くところで Nagle のアルゴリズム（小さな送信をまとめるために待つ TCP の仕組み）に引っかかっていました。Go（Caddy）と同じく `TCP_NODELAY` を付けて測り直しています。また、`fast-import` が作るパックはデルタが粗く（3.28 MB）、対照の smart・ばらばらのほうが 3.5 分の 1 のバイト数で送れたことで気づきました。`git repack -a -d -f` でデルタを作り直したものを「1 パック」としています。
- **示すこと**: このリポジトリでは、1 パックにまとめて案内用ファイルを置いておけば、dumb HTTP の clone は smart HTTP とバイト数で約 1.24 倍、RTT 0 ms の時間で大差なく、RTT 20 ms では約 2 倍（0.283 秒対 0.141 秒）だった。ばらばらのオブジェクトを配ると、リクエスト数がオブジェクト数に比例し、RTT が乗って何十秒にもなる。push のあとに何を走らせるかで、dumb の fetch は「古いまま」「1 個ずつ」「小さなパック」「全部取り直し」に分かれる。
- **示さないこと**: Caddy や nginx ではなく Python のサーバーで測ったので、絶対的な時間はそれらの値ではありません（ばらばらの RTT 0 ms では、サーバーの処理時間が 1 回あたり 1.08〜1.56 秒あり、その一部は Python のサーバーの遅さです）。リポジトリは小さなテキストファイルばかりの 1 種類だけで、大きなリポジトリ、バイナリファイル、帯域の狭い回線やパケットの損失は試していません。本物の bare リポジトリは、push で loose オブジェクトが約 6,700 個を超えると `git gc --auto` で自動的にまとめられるので、全部ばらばらというのは最悪の場合です。smart のバイト数は、サーバーがリクエストのたびにパックを作り直すため、回ごとに数百バイト揺れます（例: RTT 0 ms で 830,189〜830,424 バイト）。記事の筆者の生成器は公開されていないので、筆者の実際の構成そのものは測っていません。

## まとめ

<!-- fig:static-git-dumb-http-fig-summary.svg -->
<figure class="diagram"><img src="../../media/static-git-dumb-http-fig-summary.svg" alt="まとめ"><figcaption>push のあとは repack -d してから上げる。浅い clone は不可</figcaption></figure>
<!-- /fig -->

- dumb HTTP は本当に「静的ファイルを置くだけ」で clone できた。ただし `info/refs` と `objects/info/packs` が要る。無いと「repository not found」で止まる。
- 1 パックにまとめてあれば、clone は smart とほぼ同じ量（約 1.24 倍、増えた分はパックの索引）で、時間も RTT 0 ms では大差ない。RTT 20 ms では約 2 倍。
- ばらばらのままだと、オブジェクト 1 個に 1 リクエストで、7168 オブジェクトのリポジトリを RTT 20 ms で clone するのに 49 秒かかった。
- 更新のたびに、push のあと `git update-server-info` を走らせないと、fetch は黙って古いまま。`git repack -d` なら更新分だけの小さなパックで smart に近い量になり、`git repack -a -d` だと毎回 clone 1 回分を取り直させる。
- 浅い clone（`--depth 1`）は dumb では使えない。
- 静的サイトに `.git` を上げるなら、post-receive などのフックで「`git repack -d`（またはときどき `git gc`）→ アップロード」の順にしておくのが、今回の数字からいえる手順になる。

## 再現方法

```sh
uv run digest term static-git-dumb-http                               # 実行（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/static-git-dumb-http/run.json                         # 手順ごとの出力・終了コード・時間
cat sandbox/out/static-git-dumb-http/results/summary.json             # clone と fetch の全条件の中央値・最小・最大
cat sandbox/out/static-git-dumb-http/results/after/clone-loose-rtt20.json  # 1 回ごとの時間・リクエスト数・バイト数
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
