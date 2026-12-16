+++
title = "OpenSSH の接続使い回しは何ミリ秒効くか: ControlMaster と、用途を絞った鍵を測った"
date = 2026-12-16
tags = ["ssh", "openssh", "security", "network", "benchmark", "hands-on"]
summary = "「OpenSSH でもう足りていた」という記事の 2 つの使い方を、コンテナ内に立てた sshd 10.6p2 で確かめた。ControlMaster と ControlPersist で接続を使い回すと、短いコマンド 1 回の中央値は RTT 0 ms で 66.9 ms → 2.3 ms、RTT 20 ms で 256.7 ms → 54.2 ms（210 回で TCP 接続 210 本 → 1 本）。4 KB のファイル 100 個を 1 個ずつ scp すると 7.54 秒 → 0.29 秒だが、RTT 20 ms では 46.62 秒 → 25.21 秒と 1.8 倍にとどまった。restrict,from=,command= を付けた鍵は 10 種の操作のうち決めたバックアップ以外の 9 種を拒否した。"
video = "openssh-multiplexing-explainer.mp4"
poster = "openssh-multiplexing-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:openssh-multiplexing-fig-one-ssh-steps.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-one-ssh-steps.svg" alt="1 回の ssh で起きること"><figcaption>1 回の ssh の手順。接続・鍵交換・認証を済ませてからコマンドを実行する</figcaption></figure>
<!-- /fig -->

<!-- fig:openssh-multiplexing-fig-reuse-idea.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-reuse-idea.svg" alt="接続を使い回す仕組み"><figcaption>接続の使い回し。2 回目以降はマスターの接続にチャネルを足すだけ</figcaption></figure>
<!-- /fig -->

この記事は、SSH を「サーバーにログインする道具」としてしか使ったことがない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**SSH と OpenSSH。** SSH は、ネットワーク越しに別のマシンを操作するための、暗号化された通信の決まり（プロトコル）です。OpenSSH はその代表的な実装で、手元で動かすクライアント（`ssh`、ファイルを送る `scp`・`sftp`）と、相手のマシンで接続を待つサーバー（`sshd`）からなります。OpenSSH は C 言語で書かれていて、使う前に `./configure` と `make` でソースコードを機械語のプログラムに変換（コンパイル）します。今回もソースからコンパイルしたものを使いました。

**1 回の `ssh` で起きること。** `ssh サーバー コマンド` と打つと、裏では次の順に、手元とサーバーの間で何往復もやりとりします。

1. TCP の接続を作る（ネットワークの通り道を開く）。
2. 互いの版を名乗り、使う暗号を決め、鍵交換（KEX）で通信を暗号化する鍵を作る。サーバーの身元も、事前に知っている「ホスト鍵」で確かめる。
3. 利用者を認証する（今回は公開鍵認証。手元の秘密鍵で署名し、サーバーが登録済みの公開鍵で確かめる）。
4. 「チャネル」（1 本の接続の中を流れる個別の通り道）を開き、コマンドを実行して結果を受け取る。

普通の `ssh` は、コマンドを 1 つ実行するたびにこれを最初からやり直します。

**往復時間（RTT）。** パケットが相手に届いて返事が戻るまでの時間を RTT（round-trip time）と呼びます。同じ部屋の機械なら 1 ミリ秒未満、国内のクラウドなら 10〜30 ミリ秒、海外なら 100 ミリ秒を超えることもあります。往復の回数が多い手順ほど、RTT が大きい回線で遅くなります。

**接続の使い回し（多重化）。** OpenSSH の `ControlMaster` を有効にすると、最初の `ssh` が「マスター」になり、Unix ドメインソケット（同じマシンの中のプログラムどうしがつながる窓口。`ControlPath` で置き場所を決める）を開いて待ちます。2 回目以降の `ssh` はこのソケットにつなぎ、マスターがすでに持っている暗号化済み・認証済みの接続の中に、新しいチャネルを開くだけで済みます。`ControlPersist 60s` は、最後の利用者が終わってからもマスターを 60 秒残しておく指定です。`ssh -O check` でマスターが生きているか、`ssh -O conninfo` でその接続の中身（暗号の種類や通信量）を、新しく接続せずに見られます。

**authorized_keys と鍵の制限。** サーバーは、ログインを許す公開鍵を `authorized_keys` というファイルに 1 行ずつ並べます。行の先頭にオプションを書くと、その鍵でできることを絞れます。`restrict` はポート転送・エージェント転送・端末（pty）の割り当てなどをまとめて禁止し、`from="アドレス"` は接続元を限定し、`command="プログラム"` は、利用者が何を頼んでも決まったプログラムだけを実行させます（強制コマンド）。

**転送のいろいろ。** この記事で試す操作に出てくる言葉です。

- `-L`（ローカル転送）: 手元のポートへの接続を、SSH の接続を通してサーバー側の宛先へ届ける。`127.0.0.1` だけで待ち受けている管理画面を手元のブラウザで開くときに使う。
- `-R`（リモート転送）: 逆向き。サーバー側のポートへの接続を、手元の宛先へ届ける。
- `-D`（ダイナミック転送）: 手元に SOCKS プロキシを立て、宛先をその都度決めて SSH の接続経由で届ける。
- `-W`（標準入出力の転送）: ssh の入出力をそのまま宛先につなぐ。踏み台サーバーを経由する `ProxyJump`（`-J`）は、内部でこれを使う。
- `-A`（エージェント転送）: 手元の ssh-agent（秘密鍵を預かって署名だけするプログラム）を、サーバー側からも使えるようにする。便利だが、サーバーの管理者や侵入者にも使われうる。

**中央値と p95。** 同じ計測を何度も繰り返し、並べたときの真ん中の値が中央値、小さいほうから 95% の位置の値が p95（遅いほうの 5% を除いた上限の目安）です。

## 何を試したか

<!-- fig:openssh-multiplexing-fig-two-experiments.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-two-experiments.svg" alt="試した 2 つのこと"><figcaption>実験の全体像。接続の使い回しと、用途を絞った鍵を Before / After で比べる</figcaption></figure>
<!-- /fig -->

2026-12-15 に Lobsters に投稿された [I Already Had OpenSSH](https://it-notes.dragas.net/2026/12/14/i-already-had-openssh/)（[Lobsters のスレッド](https://lobste.rs/s/ag8brs/i_already_had_openssh)）は、別の道具を探す前に、すでに入っている OpenSSH で足りないか確かめよう、という記事です。管理画面を公開せずにポート転送で開く、踏み台（ProxyJump）、接続の使い回し、バックアップ専用に絞った鍵、SFTP だけの利用者、期限付きの証明書などを、設定例つきで紹介しています。記事に性能の数字はありません。

その中から、数字で確かめられる 2 つを選んで測りました。

- **接続の使い回し（ControlMaster / ControlPersist）**: Before は毎回つなぎ直す普通の `ssh`、After は 1 本の接続を使い回す設定。同じコマンドを流して、1 回あたりの時間と、サーバーが受け付けた TCP 接続の本数を数えます。
- **用途を絞った鍵（`restrict,from=,command=`）**: Before は制限なしの鍵、After は記事と同じ形で絞った鍵。同じ 10 種の操作を試し、実際にできたかどうかを相手側で確かめます。

指標は 3 つです。

1. `ssh サーバー "echo ok-番号"` 1 回の時間（ミリ秒）。各方式 200 回（前に慣らし 10 回）の中央値と p95。
2. 4 KB のファイル 100 個を 1 個ずつ `scp` で送る合計時間（秒）。RTT 0 ms は各方式 10 回、RTT 20 ms は各方式 3 回。
3. 10 種の操作のうち拒否された数。鍵ごとに各操作 3 回。

ループバック（同じマシンの中の通信）は往復時間がほぼ 0 なので、そのままでは実際の回線での差が分かりません。そこで、データを片道 10 ミリ秒ずつ遅らせて渡す小さな中継プログラム（遅延プロキシ）を挟み、**RTT 20 ms** の条件も作りました。

## なぜ選んだか

この日の収集データでの fit スコアは 0.448 で、106 件中 74 位でした。スコアの上では目立ちませんが、手を動かす記事の候補を選ぶ段階で残しました。理由は 3 つです。

- サーバーもクライアントも 1 つのコンテナの中で動かせて、第三者のサーバーには一切触れない。鍵もその場で作って捨てられる。
- 「接続を使い回すと速い」は SSH を使う人の間でよく言われる話ですが、何ミリ秒・何倍なのか、回線の遅さでどう変わるのかは、自分で測るまで分かりません。
- 「鍵の権限を絞れる」は、設定を書いただけでは本当に効いているか見えにくい。できる操作を 1 つずつ試せば、成否という数字にできます。

指標の 1 と 2 は、使い回しの効き目を「1 回の短いコマンド」と「小さなファイルの大量コピー」という 2 つのよくある使い方で見るためです。3 は、記事の「バックアップ用の鍵には一般のシェルを与えない」を、シェル以外の抜け道（転送やファイル転送）まで含めて確かめるためです。

## 環境（サンドボックス）

<!-- fig:openssh-multiplexing-fig-lab-setup.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-lab-setup.svg" alt="実験の環境"><figcaption>実験環境。直結（RTT 0 ms）と遅延プロキシ経由（RTT 20 ms）の 2 条件</figcaption></figure>
<!-- /fig -->

すべて `uv run digest term openssh-multiplexing` が起動する Docker コンテナの中で動かしました。

- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、**CPU 2 個**、プロセス数 512。ホームディレクトリや認証情報はマウントしません。sshd も管理者権限なしの一般ユーザーとして動かし、待ち受けは `127.0.0.1` だけです。パスワード認証は切り、ログインできるのはコンテナ内のその利用者だけにしました。
- OpenSSH: **10.6p2**（portable 版）を、公式配布元（cdn.openbsd.org）のソースからコンパイルしました。取得したファイルは SHA-256 を固定して照合し、さらに OpenSSH のリリース鍵（指紋 7168B983815A5EEF59A4ADFD2A3F414E736060BA）による署名を `gpgv` で確かめています。イメージに OpenSSL と zlib の開発用ファイルがなく、コンテナの利用者はパッケージを追加できないため、`--without-openssl --without-zlib` で作りました。このため鍵は Ed25519 だけですが、鍵交換は既定の `mlkem768x25519-sha256`（耐量子暗号との組み合わせ）、暗号は `chacha20-poly1305` で、普段の接続と同じものが選ばれています（後で出す `-O conninfo` の出力）。
- 鍵: サーバーのホスト鍵とクライアントの鍵 3 本は、実行のたびにコンテナ内の `/tmp/lab` で `ssh-keygen` が作り、最後の手順で消します。結果のファイルには鍵も指紋も入れていません。
- 計測は Python の小さな道具（`lab/lab.py`）で、1 回ずつ `time.perf_counter()` で時間を取り、出力が正しいかもその場で確かめます。triage の段階では hyperfine を使う案でしたが、出力の検査と接続数の確認を同じ場所でやりたかったので使いませんでした。
- ネットワーク: ソースの取得・照合・コンパイルの段階だけ開け、計測の手順はすべて `--network none` で動かしました。ダウンロードは合わせて約 2.4 MB です。
- 安全面の確認: 記事は自分のサーバーの守りを固める設定の話で、攻撃手法は含みません。試したのはすべて、自分で立てた sshd に自分で作った鍵で接続することだけです。
- 計測中は、同じマシンで動く他の計測とは排他ロックで重ならないようにしています。ただし、ホストではほかの作業（動画の書き出しなど）が動いていることがあり、完全に静かな機械ではありません。

## 設定の Before / After

<!-- fig:openssh-multiplexing-fig-config-change.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-config-change.svg" alt="変えた設定は 3 行"><figcaption>使い回しのために変えたクライアント設定 3 行とその役割</figcaption></figure>
<!-- /fig -->

違いは `ssh_config`（クライアントの設定ファイル）の 3 行だけです。共通部分（接続先の定義、ホスト鍵を記録したファイルなど）は、実行時に作る `common.conf` を両方から読み込んでいます。`%C` は接続先ごとに変わるハッシュで、接続先ごとに別のマスターができます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code># Before: every ssh / scp opens its own TCP connection, key exchange and login.
Include /tmp/lab/common.conf

Host *
    ControlMaster no
    ControlPath none
    IdentityFile /tmp/lab/id_plain
    IdentitiesOnly yes</code></pre></div>
<div class="compare-after"><pre><code># After: the first ssh becomes the master; later ones reuse its connection.
Include /tmp/lab/common.conf

Host *
    ControlMaster auto
    ControlPath /tmp/lab/cm-%C
    ControlPersist 60s
    IdentityFile /tmp/lab/id_plain
    IdentitiesOnly yes</code></pre></div>
<figcaption>Before は使い回しを切った設定、After は ControlMaster auto + ControlPersist 60s（before/ssh_config / after/ssh_config）</figcaption>
</figure>

鍵の制限は、サーバー側の `authorized_keys` の行頭に書きます。今回の 3 本の鍵は次のとおりです（鍵の本体は省略）。`receive-docs` は、標準入力で受け取った内容をファイルに保存するだけの小さなシェルスクリプトで、「バックアップを受け取る」という 1 つの仕事の代わりです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>ssh-ed25519 AAAA…（制限なしの鍵）</code></pre></div>
<div class="compare-after"><pre><code>restrict,from="127.0.0.1",command="/tmp/lab/receive-docs" ssh-ed25519 AAAA…
restrict,from="192.0.2.10",command="/tmp/lab/receive-docs" ssh-ed25519 AAAA…（検算用）</code></pre></div>
<figcaption>authorized_keys の行。After の 2 行目は、接続元が合わないので全部拒否されるはずの検算用の鍵</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（入力は 1 文字ずつ、0.7 秒を超える待ちは早送りして画面下に実時間を出しています）。Before は 7 手順（sshd を立てる → 短いコマンド 200 回を RTT 0 ms と 20 ms で → scp 100 個を RTT 0 ms と 20 ms で → 制限なしの鍵で 10 種の操作 → 片付け）、After は同じ測り方に、マスター接続の確認、対照、2 本の絞った鍵、まとめを足した 11 手順です。いちばん長い手順は Before の「RTT 20 ms で scp 100 個 × 3 回」で、実時間 139.5 秒でした。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/openssh-multiplexing-term-before.mp4" poster="../../media/openssh-multiplexing-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/openssh-multiplexing-term-after.mp4" poster="../../media/openssh-multiplexing-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（毎回接続・制限なしの鍵）、右が After（使い回し・絞った鍵）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です。同じ録画を手順ごとに区切って、どの行の数字を見ればよいか、TCP 接続の本数、`-O conninfo` の中身、鍵ごとの拒否のされ方を順に説明しています。

<video controls preload="metadata" src="../../media/openssh-multiplexing-demo.mp4" poster="../../media/openssh-multiplexing-demo.jpg" width="100%"></video>

## 結果の Before / After

### 短いコマンド 1 回の時間

<!-- fig:openssh-multiplexing-fig-latency-result.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-latency-result.svg" alt="短いコマンドの結果"><figcaption>短いコマンド 1 回の中央値。RTT 0 ms で 28.8 倍、20 ms で 4.7 倍速い</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/lab.py latency --conf before --host lab0 -n 200 --out results/before/latency-rtt0.json
before RTT  0 ms: 200 x 'ssh lab0 echo'  median 66.9 ms  p95 73.8 ms  (min 60.8, max 111.3)  TCP connections: 210
[exit 0 · 14.36 s]
$ python3 lab/lab.py latency --conf before --host lab20 -n 200 --out results/before/latency-rtt20.json
before RTT 20 ms: 200 x 'ssh lab20 echo'  median 256.7 ms  p95 269.6 ms  (min 238.9, max 282.1)  TCP connections: 210
[exit 0 · 54.00 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/lab.py latency --conf after --host lab0 -n 200 --out results/after/latency-rtt0.json
after  RTT  0 ms: 200 x 'ssh lab0 echo'  median 2.3 ms  p95 6.2 ms  (min 0.9, max 8.2)  TCP connections: 1
[exit 0 · 0.72 s]
$ python3 lab/lab.py latency --conf after --host lab20 -n 200 --out results/after/latency-rtt20.json
after  RTT 20 ms: 200 x 'ssh lab20 echo'  median 54.2 ms  p95 58.8 ms  (min 46.1, max 61.6)  TCP connections: 1
[exit 0 · 11.62 s]</code></pre></div>
<figcaption>ssh で echo を 200 回（慣らし 10 回は除く）。最後の「TCP connections」は、その間にサーバーが受け付けた TCP 接続の数</figcaption>
</figure>

<figure class="diagram"><img src="../../media/openssh-multiplexing-chart-latency.svg" alt="ssh で短いコマンド 1 回にかかる時間の分布。RTT 0 ms と 20 ms で、Before・After・対照を 200 回ずつ"><figcaption>1 回ごとの時間（対数目盛）。After は RTT 0 ms で 2.3 ms、RTT 20 ms で 54.2 ms（中央値）</figcaption></figure>

- **RTT 0 ms**: 中央値 66.9 ms → 2.3 ms（28.8 倍）、p95 は 73.8 ms → 6.2 ms。回線の遅れがなくても、毎回の鍵交換と認証（暗号の計算）に約 65 ms かかっていて、使い回すとそれが消えます。
- **RTT 20 ms**: 中央値 256.7 ms → 54.2 ms（4.7 倍）、p95 は 269.6 ms → 58.8 ms。1 回あたり 202.5 ms 短くなりました。RTT 0 ms との差を 20 ms で割ると、Before は 1 回のコマンドに約 9.5 往復、After は約 2.6 往復ぶんの待ちが乗っている計算です。After でも 0 往復にはならず、チャネルを開いてコマンドを頼み、結果と終了を受け取るぶんの往復が残ります。
- **TCP 接続の本数**: 210 回（慣らし込み）のコマンドで、Before は 210 本、After は 1 本でした。After は最初の 1 回がマスターを作り、残りはすべてその中を通っています。計測の道具はこの本数をサーバーのログから数え、Before で 210 本、After で 1 本でなければ失敗として止まるようにしてあります。

使い回している接続は、新しく接続せずに `-O check` と `-O conninfo` で見られます（記事が紹介している使い方です）。ホスト鍵の指紋の行は出力から除いています。

<pre><code>$ ssh -F after/ssh_config -O check lab0
Master running (pid=12790)
$ ssh -F after/ssh_config -O conninfo lab0
Connection information for sandbox pid 12790
  versions OpenSSH_10.6p2 -&gt; OpenSSH_10.6
  tcp 127.0.0.1:54024 -&gt; 127.0.0.1:2222
  duration 00:00:12
  kexalgorithm mlkem768x25519-sha256
  hostkeyalgorithm ssh-ed25519
  cipher chacha20-poly1305@openssh.com
  mac &lt;implicit&gt;
  compression none
  rekey limit none interval none
  traffic 1689 pkts 4714 blks 45.5KB in, 635 pkts 2366 blks 23.1KB out</code></pre>

`duration 00:00:12` は、マスターができてから 12 秒たっていること、`traffic` は、その間に 210 回のコマンドが 1 本の接続を通った量です（RTT 20 ms 側は接続先が違うので、別のマスターを使っています）。

### 小さなファイル 100 個を 1 個ずつ scp

<!-- fig:openssh-multiplexing-fig-scp-result.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-scp-result.svg" alt="ファイルコピーの結果"><figcaption>scp 100 個の合計時間。遅い回線では SFTP の往復が残り 1.8 倍にとどまる</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/lab.py scp --conf before --host lab0 --reps 10 --out results/before/scp-rtt0.json
before RTT  0 ms: 100 files x 1 scp each, 10 reps  median 7.54 s  (min 6.66, max 7.80)  all 100 sha256 match  TCP connections: 1100
[exit 0 · 80.41 s]
$ python3 lab/lab.py scp --conf before --host lab20 --reps 3 --warmup 0 --out results/before/scp-rtt20.json
before RTT 20 ms: 100 files x 1 scp each, 3 reps  median 46.62 s  (min 46.15, max 46.67)  all 100 sha256 match  TCP connections: 300
[exit 0 · 139.52 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab/lab.py scp --conf after --host lab0 --reps 10 --out results/after/scp-rtt0.json
after  RTT  0 ms: 100 files x 1 scp each, 10 reps  median 0.29 s  (min 0.26, max 0.32)  all 100 sha256 match  TCP connections: 0
[exit 0 · 3.25 s]
$ python3 lab/lab.py scp --conf after --host lab20 --reps 3 --warmup 0 --out results/after/scp-rtt20.json
after  RTT 20 ms: 100 files x 1 scp each, 3 reps  median 25.21 s  (min 25.07, max 25.23)  all 100 sha256 match  TCP connections: 0
[exit 0 · 75.56 s]</code></pre></div>
<figcaption>4,096 バイトの乱数ファイル 100 個を、1 個ごとに別の scp で送る。毎回、届いた 100 個すべての SHA-256 を元と照合</figcaption>
</figure>

<figure class="diagram"><img src="../../media/openssh-multiplexing-chart-scp.svg" alt="100 個の scp の合計時間。RTT 0 ms では 7.54 秒と 0.29 秒、RTT 20 ms では 46.62 秒と 25.21 秒"><figcaption>100 個の scp の合計時間。RTT 0 ms では 25.5 倍、RTT 20 ms では 1.8 倍</figcaption></figure>

- **RTT 0 ms**: 中央値 7.54 秒（6.66〜7.80）→ 0.29 秒（0.26〜0.32）、25.5 倍。1 個あたり 75.3 ms → 3.0 ms です。
- **RTT 20 ms**: 中央値 46.62 秒（46.15〜46.67）→ 25.21 秒（25.07〜25.23）、**1.8 倍にとどまりました**。1 個あたり 466.2 ms → 252.2 ms です。
- After の「TCP connections: 0」は、短いコマンドの手順で作ったマスターがまだ残っていて（ControlPersist 60s）、scp 1,100 回と 300 回がすべてその中を通ったという意味です。Before は scp 1 回ごとに 1 本、合わせて 1,100 本と 300 本でした。
- 使い回しで消えるのは接続と認証のぶんだけです。scp（OpenSSH 9.0 からは中身が SFTP）は、1 個ごとにチャネルを開き、SFTP を始め、ファイルを開いて書いて閉じる、というやりとりを繰り返します。After の 252.2 ms は約 12 往復ぶんで、これは使い回しでは減りません。小さなファイルを大量に送るなら、1 回の `scp` や `sftp` にまとめて渡す、`tar` で固めて 1 本で流す、といった別の工夫のほうが効くはずです（今回は測っていません）。

### 鍵ごとに、できた操作

<!-- fig:openssh-multiplexing-fig-restricted-key.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-restricted-key.svg" alt="鍵を絞る 3 つの指定"><figcaption>鍵を絞る 3 つの指定と、鍵ごとに拒否された操作の数</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab/lab.py restrict --key plain --reps 3 --out results/before/restrict-plain.json
  ALLOWED  決めたバックアップ受け取り                 receive-docs: stored 1024 bytes
  ALLOWED  任意のコマンド (id -un)              pwuser
  ALLOWED  対話シェル（端末つき）                   tty; exit pwus
  ALLOWED  ポート転送 -L                      pong
  ALLOWED  逆向き転送 -R                      pong
  ALLOWED  SOCKS 転送 -D                   pong
  ALLOWED  踏み台中継 -W（ProxyJump）           pong
  ALLOWED  エージェント転送 -A                   agent-forwarded
  ALLOWED  scp でアップロード                   
  ALLOWED  sftp でダウンロード                  sftp&gt; get /tmp/lab/srv/hello.txt /tmp/lab/got-plain.
key plain: 0 of 10 denied (3 tries each, same answer every time)
[exit 0 · 8.91 s]</code></pre></div>
<div class="compare-after"><pre><code>$ grep -o '^restrict[^ ]*' /tmp/lab/authorized_keys; python3 lab/lab.py restrict --key restricted --reps 3 --out results/after/restrict-restricted.json
restrict,from="127.0.0.1",command="/tmp/lab/receive-docs"
restrict,from="192.0.2.10",command="/tmp/lab/receive-docs"
  ALLOWED  決めたバックアップ受け取り                 receive-docs: stored 1024 bytes
  denied   任意のコマンド (id -un)              receive-docs: nothing received
  denied   対話シェル（端末つき）                   PTY allocation request failed on channel 0
  denied   ポート転送 -L                      no pong
  denied   逆向き転送 -R                      Error: remote port forwarding failed for listen port
  denied   SOCKS 転送 -D                   no pong
  denied   踏み台中継 -W（ProxyJump）           stdio forwarding failed
  denied   エージェント転送 -A                   receive-docs: stored 6 bytes
  denied   scp でアップロード                   no answer within 8 s
  denied   sftp でダウンロード                  no answer within 8 s
key restricted: 9 of 10 denied (3 tries each, same answer every time)
[exit 0 · 56.64 s]
$ python3 lab/lab.py restrict --key wrongfrom --reps 3 --out results/after/restrict-wrongfrom.json
  denied   決めたバックアップ受け取り                 pwuser@127.0.0.1: Permission denied (publickey).
  denied   任意のコマンド (id -un)              pwuser@127.0.0.1: Permission denied (publickey).
  denied   対話シェル（端末つき）                   pwuser@127.0.0.1: Permission denied (publickey).
  denied   ポート転送 -L                      pwuser@127.0.0.1: Permission denied (publickey).
  denied   逆向き転送 -R                      pwuser@127.0.0.1: Permission denied (publickey).
  denied   SOCKS 転送 -D                   pwuser@127.0.0.1: Permission denied (publickey).
  denied   踏み台中継 -W（ProxyJump）           pwuser@127.0.0.1: Permission denied (publickey).
  denied   エージェント転送 -A                   pwuser@127.0.0.1: Permission denied (publickey).
  denied   scp でアップロード                   pwuser@127.0.0.1: Permission denied (publickey). /wo
  denied   sftp でダウンロード                  pwuser@127.0.0.1: Permission denied (publickey). Con
key wrongfrom: 10 of 10 denied (3 tries each, same answer every time)
[exit 0 · 8.71 s]</code></pre></div>
<figcaption>10 種の操作を 3 回ずつ。右端は相手側で確かめた証拠（届いたファイル、エコーサーバーの pong、tty の出力など）の先頭</figcaption>
</figure>

<figure class="diagram"><img src="../../media/openssh-multiplexing-chart-restrict.svg" alt="10 種の操作と 3 本の鍵の表。制限なしは全部でき、絞った鍵はバックアップだけ、from が合わない鍵は全部拒否"><figcaption>10 種の操作 × 3 本の鍵。絞った鍵で通ったのはバックアップだけ</figcaption></figure>

- **制限なしの鍵**: 10 種すべてできました（拒否 0）。任意のコマンド、端末つきのシェル、3 種類のポート転送、踏み台としての中継、エージェント転送、ファイルの読み書きまで、鍵 1 本で何でもできます。
- **`restrict,from="127.0.0.1",command=…` の鍵**: 拒否は **9 種**で、できたのは決めたバックアップの受け取りだけでした。拒否のされ方は操作ごとに違います。任意のコマンドを頼んでも代わりに `receive-docs` が動き（入力がないので何も保存しない）、端末は「PTY allocation request failed」、`-R` は「remote port forwarding failed」、`-W` は「stdio forwarding failed」と断られました。`-L` と `-D` は手元の待ち受けまではできますが、サーバーが中継を断るので相手に届きません。`-A` では、強制コマンドの側にエージェントのソケットが届いていませんでした。scp と sftp は、強制コマンドが SFTP の会話をせずに入力を飲み込むだけなので、8 秒待っても返事がなく失敗します。
- **`from="192.0.2.10"` の鍵（検算）**: 接続元が合わないので、10 種すべて「Permission denied (publickey)」で拒否されました。
- 3 回の試行は、どの鍵・どの操作でも 3 回とも同じ結果でした。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:openssh-multiplexing-fig-limits.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-limits.svg" alt="数字の揺れと限界"><figcaption>対照の計測で見えた揺れと、今回の実験に含まれない条件</figcaption></figure>
<!-- /fig -->

- 方法: 短いコマンドは各方式・各 RTT で 200 回（その前に慣らし 10 回）、1 回ずつ時間を取り、出力が `ok-番号` と一致するかを毎回確かめました。scp は RTT 0 ms で 10 回（前に慣らし 1 回）、RTT 20 ms では時間の都合で 3 回（慣らしなし）だけです。サーバーには `LogLevel VERBOSE` を付け、受け付けた TCP 接続の数をログから数えています。
- 対照: After の最後で Before の設定をもう一度 200 回計りました（RTT 0 ms）。中央値は 77.6 ms で、Before の 66.9 ms より **15.9% 遅く**出ました。実験全体をもう 1 回通した 1 回目の実行でも、81.5 ms と 67.2 ms（+21.3%）で、2 回とも後で計ったほうが遅くなっています。原因は調べていません（同じホストで別の作業が動いていたこと、コンテナ内に残ったプロセスなどが考えられますが、確かめていません）。使い回しによる 20〜30 倍の差に比べれば小さく、結論は変わりませんが、Before の数字には 2 割ほどの揺れがあると考えてください。
- 実行ごとの揺れ: 1 回目の実行では、短いコマンドの中央値が RTT 0 ms で 67.2 ms → 2.9 ms（22.8 倍）、RTT 20 ms で 256.5 ms → 53.3 ms（4.8 倍）、scp は RTT 0 ms で 6.87 秒 → 0.28 秒（24.4 倍）、RTT 20 ms で 46.68 秒 → 25.20 秒（1.9 倍）でした。記事の数字は 2 回目の実行のものです。1 回目は、`-O conninfo` の手順だけが出力の取り込みの都合で失敗扱いになったため、計測ごとやり直しました。
- 実験を組む途中の失敗: 最初の試作では、検算用の鍵が全部の操作に通ってしまいました。`-i` で指定した鍵が拒否されると、ssh は設定ファイルにある別の鍵（制限なしの鍵）を続けて試すためです。鍵の試験だけは、既定の鍵を持たない専用の設定で動かすように直しました。また、認証の失敗が続くと OpenSSH 9.8 からの `PerSourcePenalties` が接続元をしばらく締め出し、「Connection reset」で拒否されるようになったので、拒否の理由が `from=` だけになるよう、この実験では切っています。
- 示すこと: 毎回つなぎ直す ssh では、回線の遅れがなくても 1 回 60 ms 台の固定費がかかり、ControlMaster で使い回すとそれがほぼ消える。RTT 20 ms では 1 回あたり約 200 ms 短くなる。一方、1 個ずつの scp では、往復の多い SFTP のやりとりが残るので、遅い回線ほど効き目が小さい。`restrict,command=` を付けた鍵は、シェルだけでなく転送やファイル転送の抜け道も含めて、決めた仕事以外を断る。
- 示さないこと: RTT は遅延プロキシでの模擬で、揺らぎ・帯域の制限・パケットの損失はなく、TCP の接続確立そのものも遅らせていません。実際の回線では Before の固定費がもう少し増えるはずです。クライアントとサーバーが同じ CPU 2 個を取り合っているので、暗号の計算時間も実機とは違います。OpenSSL なしで作ったので、RSA や ECDSA の鍵、OpenSSL の暗号実装は試していません。記事の他の話題（証明書、SFTP だけの利用者、`ssh -G`・`sshd -T`、`ssh -w` の VPN、ML-DSA を組み合わせた鍵）も試していません。
- 使い回しの注意点（測っていない）: すべてのセッションが 1 本の TCP 接続を共有するので、大きな転送が 1 つあるとほかのセッションも待たされることがあります。マスターが落ちると、その上のセッションもまとめて切れます。

## まとめ

<!-- fig:openssh-multiplexing-fig-summary.svg -->
<figure class="diagram"><img src="../../media/openssh-multiplexing-fig-summary.svg" alt="まとめ"><figcaption>3 つの実験の結果のまとめ</figcaption></figure>
<!-- /fig -->

- ControlMaster と ControlPersist の 3 行で、短いコマンド 1 回の中央値は RTT 0 ms で 66.9 ms → 2.3 ms、RTT 20 ms で 256.7 ms → 54.2 ms になった。210 回のコマンドで、サーバーが受け付けた TCP 接続は 210 本から 1 本に減った。
- 4 KB のファイル 100 個を 1 個ずつ scp する場合は、RTT 0 ms では 25.5 倍速くなったが、RTT 20 ms では 1.8 倍（46.62 秒 → 25.21 秒）だった。使い回しで消えるのは接続と認証のぶんだけで、SFTP 自体の往復は残る。
- `restrict,from=,command=` で絞った鍵は、10 種の操作のうちバックアップの受け取り以外の 9 種を拒否し、接続元が合わない鍵は 10 種すべて拒否された。記事の「すでにある OpenSSH で足りる」は、少なくともこの 2 つについては、数字の上でも裏付けられた。

## 再現方法

```sh
uv run digest term openssh-multiplexing   # 取得・照合・コンパイル（ネットワークあり）→ 計測（ネットワークなし）→ 録画 → グラフ
cat sandbox/out/openssh-multiplexing/run.json                      # 手順ごとの出力・終了コード・時間
cat sandbox/out/openssh-multiplexing/results/after/summary.json    # Before / After の比・対照・拒否の数
ls sandbox/out/openssh-multiplexing/results/{before,after}/        # 1 回ごとの時間（samples_ms, reps_s）
```

実験のコードは `experiments/openssh-multiplexing/`（`fetch.sh` が取得と照合とコンパイル、`lab/lab.py` が sshd の起動と 3 つの計測、`steps.toml` が手順）にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
