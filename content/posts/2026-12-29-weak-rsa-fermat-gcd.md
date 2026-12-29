+++
title = "近すぎる素数と、共有された素数: 弱い RSA 鍵を自作の 1,340 鍵で badkeys・フェルマー法・batch GCD にかけた"
date = 2026-12-29
tags = ["security", "cryptography", "rsa", "python", "hands-on"]
summary = "パスポート発行用証明書の RSA 鍵に「素数が近すぎる」「素数を他の鍵と共有している」ものがあったという記事を受けて、自分で作った 2048 ビットの鍵 1,340 個で確かめた。badkeys 0.0.24 は素数の差が 2^516 以下の鍵を全部（120/120）見つけ、2^517 以上は 1 つも見つけなかった（フェルマー法を 100 回で打ち切るため）。素数を共有する 100 鍵は 0/100 で、batch GCD で鍵の集合をまとめて調べると 0.17 秒で 100/100 見つかり、その素数を badkeys に教えると 100/100 になった。正常な 1,000 鍵の誤検出は 0。フェルマー法の手間は素数の差が 1 ビット増えるごとに約 4 倍、batch GCD は 10,000 鍵で 2.15 秒、総当たりの GCD は 3,000 鍵で 35 秒だった。"
video = "weak-rsa-fermat-gcd-explainer.mp4"
poster = "weak-rsa-fermat-gcd-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:weak-rsa-fermat-gcd-fig-premise-rsa.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-premise-rsa.svg" alt="RSA鍵のしくみ"><figcaption>RSAの公開鍵 n は2つの素数 p と q の積</figcaption></figure>
<!-- /fig -->

<!-- fig:weak-rsa-fermat-gcd-fig-premise-weak.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-premise-weak.svg" alt="2つの弱点"><figcaption>近すぎる素数はフェルマー法、共有素数はGCDで分かる</figcaption></figure>
<!-- /fig -->

この記事は、暗号に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**RSA と公開鍵・秘密鍵。** RSA は、HTTPS の証明書や電子署名で今も広く使われている公開鍵暗号です。大きな素数 `p` と `q` を 2 つ選び、その積 `n = p × q`（モジュラス）と小さな数 `e`（ふつうは 65537）を **公開鍵** として誰にでも見せます。`p` と `q` を知っていれば **秘密鍵** を計算できるので、`p` と `q` は秘密にします。2048 ビットの RSA 鍵なら `n` は 2048 ビット（10 進で約 617 桁）、`p` と `q` はそれぞれ約 1024 ビットです。

**安全性は「n を素因数分解できない」ことに頼っている。** `n` から `p` と `q` を求める（素因数分解する）と秘密鍵が分かってしまいます。でたらめに選んだ 1024 ビットの素数 2 つの積なら、今の計算機では現実的な時間で分解できません。ところが、**鍵の作り方に癖があると、この前提が崩れます**。今回の 2 つの弱点はどちらもそれです。

**弱点 1: 素数が近すぎる（フェルマー法）。** `p` と `q` がとても近いと、`n` の平方根のすぐ上に `(p + q) / 2` があります。フェルマー法は「`a` を √n から 1 ずつ増やし、`a² − n` が平方数 `b²` になったら `n = (a − b)(a + b)`」と探す方法で、`p` と `q` が近いほど少ない回数で見つかります。必要な回数はおよそ `(q − p)² ÷ (8√n)` で、**差が 1 ビット（2 倍）増えると回数は約 4 倍**になります。

**弱点 2: 別の鍵と素数を共有している（GCD）。** 2 つの鍵 `n1 = p × q1` と `n2 = p × q2` が同じ素数 `p` を使っていると、2 つの最大公約数（GCD）を計算するだけで `p` が出てきます。GCD はユークリッドの互除法で一瞬で計算できます。乱数がうまく初期化されていない機械（記事によると、古い Linux カーネルの起動直後の乱数不足がよくある原因）で鍵を作ると、こういう鍵ができることがあります。どの 2 つが素数を共有しているかは分からないので、**鍵の集合のすべての組を調べる**必要があります。

**batch GCD。** 鍵が N 個あると組は N(N−1)/2 個あり、1 万鍵なら約 5,000 万組です。batch GCD（D. J. Bernstein の方法）は、全部の `n` を掛け合わせた積 `P` を「積の木」で作り、「剰余の木」で各 `n_i` について `P mod n_i²` を求め、最後に `gcd(n_i, P / n_i)` を 1 回ずつ計算します。組を 1 つずつ試さずに、全部の鍵と一度に GCD を取れます。記事の筆者は、この方法の C 実装 fastgcd を使ったと書いています。

**badkeys。** 記事の筆者が作っている、公開鍵が既知の弱点を持っていないか調べるツールです（Python 製、PyPI で配布）。公開鍵や証明書を渡すと、フェルマー法、ROCA、小さな素因数、既知の素数との共有など、いくつもの検査をかけます。今回使ったのは 0.0.24（2026-12-20 公開）です。

**Python と gmpy2。** Python はインタプリタ言語で、コンパイルせずにそのまま実行します。何千ビットもの整数の計算は遅くなりがちなので、C で書かれた多倍長整数ライブラリ GMP を Python から呼ぶ gmpy2 を使いました（badkeys も gmpy2 を使っています）。素数を作る `next_prime`、平方数か調べる `is_square`、`gcd` などはすべて gmpy2 の関数です。

## 何を試したか

<!-- fig:weak-rsa-fermat-gcd-fig-why-tried.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-why-tried.svg" alt="元の記事の主張"><figcaption>元の記事の報告と、今回確かめた主張</figcaption></figure>
<!-- /fig -->

<!-- fig:weak-rsa-fermat-gcd-fig-key-groups.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-key-groups.svg" alt="3つの鍵の群"><figcaption>素数が近い群・共有する群・正常な群の鍵の数</figcaption></figure>
<!-- /fig -->

2026-12-28 に Hacker News に載った [Insecure RSA Keys in China's Passport-issuing certificates](https://blog.hboeck.de/archives/911-Insecure-RSA-Keys-in-Chinas-Passport-issuing-certificates.html)（[HN のスレッド](https://news.ycombinator.com/item?id=51085553)）は、ICAO（国際民間航空機関）が公開しているパスポート用証明書の一覧を調べた記事です。記事が書いていることは次のとおりです。

- 中国のパスポート発行用証明書のうち 20 件の RSA 鍵がフェルマー法で分解でき、38 件が素数を共有していた（後者は fastgcd で発見）。記事は「どちらの弱点でも、秘密鍵を簡単に復元できる」と書いている
- 北朝鮮の国の署名用認証局（CSCA）の 4096 ビット RSA 鍵は ROCA の影響を受けていた（記事の筆者が最初の発見者ではないらしい、とも書いている）。ROCA の鍵は十分大きければ簡単には破れない
- badkeys は記事に出てくる弱点をすべて見つけられる。ただし **ROCA とフェルマー法の鍵は常に見つかるが、素数の共有は badkeys がその素数を知っている場合にしか見つからない**。中国の証明書の素数は最新版で badkeys に加えた
- 2026-10-24 と 10-26 に ICAO と CNCERT に報告し、12-18 に ICAO から、該当する証明書を失効リスト（CRL）に加えたという返事があった

この記事では、記事の 2 つの弱点（近すぎる素数・共有された素数）を、**自分で作った鍵だけで** 再現して数えました。

| | Before: 1 鍵ずつ調べる | After: 鍵の集合をまとめて調べる |
|---|---|---|
| 道具 | badkeys 0.0.24（blocklist 以外の標準チェック）と、自作のフェルマー法 | 自作の batch GCD（gmpy2）。見つけた素数を badkeys に教えて再検査 |
| 鍵 | 固定した種から作った 2048 ビットの鍵 1,340 個（両側で同じ） | 同じ。時間の計測だけ、正常な鍵を足して 10,000 個 |

鍵は 3 群です。

- **素数が近い群**（240 鍵）: `q = next_prime(p + 2^k)`。`k` を 500・508・512・514・515・516・517・518・520・522・524・526 の 12 段階にし、各 20 鍵
- **素数を共有する群**（100 鍵）: 同じ `p` を使う鍵の組を 50 組
- **正常な群**（1,000 鍵、対照）: `p` と `q` を別々に選んだふつうの鍵

指標は 4 つです。(1) badkeys が各群で何鍵を弱いと判定したか（正常な群では誤検出の数）、(2) フェルマー法が分解までに回した回数と時間（素数の差 12 段階 × 5 鍵）、(3) batch GCD が素数を共有する鍵を何鍵見つけたか、見つけた素数を badkeys に教えると判定がどう変わるか、(4) batch GCD と、全部の組の GCD を 1 つずつ取る総当たりの時間（鍵の数 100〜10,000）。

## なぜ選んだか

この日の収集データでは fit スコア 1.414 で、トピックは「セキュリティ・ネットワーク」です。選んだのは、記事の主張のうち「badkeys はフェルマー法の鍵を常に見つけるが、共有された素数は知っている場合しか見つけない」という部分が、**手元で作った鍵だけで数として確かめられる** からです。実在の証明書を触らなくても、弱い鍵の作り方は記事と教科書から分かっていて、badkeys は PyPI で公開されています。

指標は triage の案を少し変えました。素数の差は「2^k 刻みで 8 段階」ではなく、badkeys の判定が切り替わるあたり（2^514〜2^518）を 1 ビット刻みにして 12 段階にしています。最初に走らせてみて、badkeys がフェルマー法を 100 回で打ち切ることがソースから分かったので、その境目がどこにあるかを見るためです。また、batch GCD で見つけた素数を badkeys に教えて再検査する手順を足しました。記事の「素数を知っていれば見つかる」をそのまま試せるからです。

## 環境（サンドボックス）

<!-- fig:weak-rsa-fermat-gcd-fig-sandbox.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-sandbox.svg" alt="隔離した環境"><figcaption>自作の鍵だけを、ネットなしのコンテナで扱った</figcaption></figure>
<!-- /fig -->

すべて `uv run digest term weak-rsa-fermat-gcd` が起動する Docker コンテナの中で動かしました。

- イメージ: 既存のサンドボックス（Ubuntu 24.04）、Python 3.12.3、`aarch64`（Apple Silicon の Mac 上の Docker Desktop の仮想マシン）。
- 隔離: `--cap-drop=ALL`、`--security-opt no-new-privileges`、メモリ 2 GB、CPU 2 個分、プロセス数 512。ホームディレクトリや認証情報はマウントしません。
- ネットワーク: badkeys 0.0.24 と依存（gmpy2 2.3.2、cryptography 51.0.1、pyopenssl 26.5.1、cffi 2.1.1、pycparser 3.12、typing-extensions 4.16.0）の wheel を PyPI から取ってくる `[fetch]` の段階だけ開けました。版と sha256 を `requirements.txt` で固定し（`--require-hashes`）、ハッシュは PyPI の JSON API の値と突き合わせています。ソースからビルドする段階はなく（`--only-binary=:all:`）、インストール時にネットから何かを取ってくる処理もありません。手順はすべて `--network none` です。
- badkeys の `blocklist` チェックは外しました。別のデータを `--update-bl` でダウンロードする必要があるためです。残りの標準チェック（`fermat`、`roca`、`rsainvalid`、`rsapoly`、`sharedprimes`、`rsasmalld`、`smallfactors`、`dsasparse`）はネットなしで動きます。`sharedprimes` は wheel に同梱された既知の素数の表を使います。
- **どこで線を引いたか**: 使ったのは、コンテナの中で固定した種から作った鍵だけです。実在の証明書、ICAO の一覧、記事で公開された鍵は、取ってきてもいないし、分解も解析もしていません。鍵の素数（`p`・`q`）はディスクにも画面にも出さず、手順の間で受け渡すのは公開鍵の `n` だけです（それもコンテナの一時領域に置き、外には出していません）。結果ファイルに入っているのは件数と時間だけです。リポジトリに入れるのは鍵を作るコードと種で、鍵そのものは入れません。

## コードの Before / After

<!-- fig:weak-rsa-fermat-gcd-fig-premise-batch.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-premise-batch.svg" alt="まとめて調べる方法"><figcaption>積の木と剰余の木で全部の鍵とGCDを取る</figcaption></figure>
<!-- /fig -->

鍵を作る部分は両側で共通です（`experiments/weak-rsa-fermat-gcd/lab/keys.py`）。素数は「種の文字列から作った 1024 ビットの乱数の次の素数」で、同じ種からは同じ鍵ができます。近すぎる素数の鍵は、`p` に `2^k` を足した数の次の素数を `q` にして作りました。

```python
def close_q(p: gmpy2.mpz, k: int) -> gmpy2.mpz:
    q = gmpy2.next_prime(p + (gmpy2.mpz(1) << k))
    while gmpy2.gcd(E, q - 1) != 1:
        q = gmpy2.next_prime(q)
    return q


def close_key(k: int, i: int):
    p = prime(f"close:{k}:{i}")
    return p, close_q(p, k)
```

（`lab/keys.py` 35〜44 行。`gcd(e, q − 1) = 1` は、e = 65537 で正しい RSA 鍵になるための条件）

Before は 1 鍵ずつの検査です。badkeys には、`n` と `e` から作った公開鍵の PEM を `checkpubkey` で渡しました。After は鍵の集合をまとめて調べる batch GCD です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">def fermat(n, cap=None):
    &quot;&quot;&quot;Fermat factoring exactly as badkeys counts it: a starts at isqrt(n), one round = a += 1.
    Returns (rounds, p, q) or (rounds, None, None) when cap rounds pass without a square.&quot;&quot;&quot;
    a = gmpy2.isqrt(n)
    b2 = a * a - n
    c = 0
    while b2 &lt; 0 or not gmpy2.is_square(b2):
        b2 += 2 * a + 1
        a += 1
        c += 1
        if cap is not None and c &gt; cap:
            return c, None, None
    b = gmpy2.isqrt(b2)
    return c, a + b, a - b</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def batch_gcd(ns):
    &quot;&quot;&quot;Bernstein&#x27;s batch GCD: product tree, then remainder tree of P mod n_i^2.
    Returns gcd(n_i, P / n_i) for each i (1 = shares no prime with any other key).&quot;&quot;&quot;
    tree = [list(ns)]
    while len(tree[-1]) &gt; 1:
        lv = tree[-1]
        tree.append([lv[i] * lv[i + 1] if i + 1 &lt; len(lv) else lv[i] for i in range(0, len(lv), 2)])
    rems = tree[-1]
    for lv in reversed(tree[:-1]):
        rems = [rems[i // 2] % (lv[i] * lv[i]) for i in range(len(lv))]
    return [gmpy2.gcd(n, r // n) for n, r in zip(ns, rems)]</code></pre></div>
<figcaption>Before: フェルマー法（1 つの n だけを見る）。After: batch GCD（lab/lab.py 74〜84 行）。積の木を上へ作り、剰余の木を下へたどって各 n_i について P mod n_i² を求め、最後に gcd(n_i, P / n_i) を取る。1 以外が出た鍵は、ほかのどれかの鍵と素数を共有している</figcaption>
</figure>

## ターミナルの Before / After

下は、コンテナの中で実際に打ったコマンドとその出力を、元のタイミングで再生して録画したものです（長い待ち時間は早送り）。Before は 5 手順（版の確認 → 健全性チェック → 鍵を作る → badkeys → フェルマー法の計測）、After も 5 手順（版の確認 → 同じ鍵を作る → batch GCD と badkeys の再検査 → 10,000 鍵の集合を作る → 時間の計測）です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/weak-rsa-fermat-gcd-term-before.mp4" poster="../../media/weak-rsa-fermat-gcd-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/weak-rsa-fermat-gcd-term-after.mp4" poster="../../media/weak-rsa-fermat-gcd-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>ターミナルの録画。左が Before（約 48 秒）、右が After（約 50 秒）。実際にかかった時間は Before が約 2 分、After が約 3 分（ほとんどが鍵の生成とフェルマー法・GCD の計測）</figcaption>
</figure>

ずんだもんの解説付きで通して見る版です（約 2 分 40 秒）。同じ録画に、いまどの手順を実行していて、出力のどの行（badkeys の「素数の差 2^k ごと」の行、フェルマー法の rounds 列、batch GCD の「0 -> 100」の行など）を見ればよいかを重ねています。

<video controls preload="metadata" src="../../media/weak-rsa-fermat-gcd-demo.mp4" poster="../../media/weak-rsa-fermat-gcd-demo.jpg" width="100%"></video>

## 結果の Before / After

### 健全性チェック

計測の前に、道具が正しく動いているかを確かめる手順を入れました。1 つでも外れたら `SANITY FAIL` を出して終了コード 1 で止まります。生成器が同じ種から同じ鍵を作るか、`q − p` が本当に 2^k 付近か、フェルマー法が正しい `p` と `q` を返すか、回数が見積もりの式と 1 以内で合うか、batch GCD と総当たりが小さな集合で同じ答え（仕込んだ素数そのもの）を返すか、badkeys が 2^500 の差の鍵と小さな素因数を持つ数を検出し、正常な鍵を通すか、です。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ pip install -q --user --no-warn-script-location --no-deps --no-index --find-links /work/cache/wheels --require-hashes -r ../requirements.txt 2&gt;&amp;1 | grep -v notice; python3 -c &#x27;import badkeys, gmpy2, cryptography; print(&quot;badkeys&quot;, badkeys.__version__, &quot;gmpy2&quot;, gmpy2.version(), &quot;cryptography&quot;, cryptography.__version__)&#x27;
badkeys 0.0.24 gmpy2 2.3.2 cryptography 51.0.1
[exit 0 · 0.39 s]

$ python3 lab.py sanity
generator: deterministic, 2048-bit n, q - p ~ 2^k, Fermat recovers p and q: ok
batch GCD = pairwise GCD = planted shared primes (6 of 26 keys): ok
badkeys 0.0.24: checks [&#x27;fermat&#x27;, &#x27;roca&#x27;, &#x27;rsainvalid&#x27;, &#x27;rsapoly&#x27;, &#x27;sharedprimes&#x27;, &#x27;rsasmalld&#x27;, &#x27;smallfactors&#x27;, &#x27;dsasparse&#x27;]; flags a 2^500 gap and a small factor, passes a normal key: ok
SANITY OK
[exit 0 · 5.15 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py gen work/keys.json results/after/keygen.json
1340 keys (2048-bit, e = 65537) in 16.9 s: {&#x27;close&#x27;: 240, &#x27;shared&#x27;: 100, &#x27;normal&#x27;: 1000}
log2(q - p) for the close group, per k: 500: 500.000-500.000, 508: 508.000-508.000, 512: 512.000-512.000, 514: 514.000-514.000, 515: 515.000-515.000, 516: 516.000-516.000, 517: 517.000-517.000, 518: 518.000-518.000, 520: 520.000-520.000, 522: 522.000-522.000, 524: 524.000-524.000, 526: 526.000-526.000
wrote results/after/keygen.json
[exit 0 · 16.96 s]</code></pre></div>
<figcaption>Before: 固定した版の確認と健全性チェック。After: 同じ種から同じ 1,340 鍵を作った出力（素数の差は各段階で 2^k ちょうど）</figcaption>
</figure>

### badkeys は何を見つけたか

<!-- fig:weak-rsa-fermat-gcd-fig-detect-rate.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-detect-rate.svg" alt="検出率の前と後"><figcaption>共有素数は、素数を教えるまで1つも見つからない</figcaption></figure>
<!-- /fig -->

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py badkeys work/keys.json results/before/badkeys.json
群              鍵の数      検出      検出率   検出したチェック
素数が近い          240     120    50.0%   {&#x27;fermat&#x27;: 120}
素数を共有          100       0     0.0%   -
正常（対照）        1000       0     0.0%   -
素数の差 2^k ごと（素数が近い群、各 20 鍵）:
   500  508  512  514  515  516  517  518  520  522  524  526
    20   20   20   20   20   20    0    0    0    0    0    0
1340 keys in 0.4 s (0.27 ms/key); own Fermat (&lt;=100 rounds) disagrees with badkeys on 0 close keys
wrote results/before/badkeys.json
[exit 0 · 0.42 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py batch work/keys.json results/after/batch.json
batch GCD over 1340 keys: 0.17 s
  素数が近い         0 / 240   鍵で共有素数を発見（うち分解できた 0）
  素数を共有       100 / 100   鍵で共有素数を発見（うち分解できた 100）
  正常（対照）        0 / 1000  鍵で共有素数を発見（うち分解できた 0）
badkeys with its bundled prime table vs. the table plus the 50 primes batch GCD found:
  素数が近い       120 -&gt;  120 / 240   {&#x27;fermat&#x27;: 120}
  素数を共有         0 -&gt;  100 / 100   {&#x27;sharedprimes&#x27;: 100}
  正常（対照）        0 -&gt;    0 / 1000   {}
wrote results/after/batch.json
[exit 0 · 1.16 s]</code></pre></div>
<figcaption>Before: badkeys で 1,340 鍵を 1 つずつ検査した結果（0.4 秒）。After: batch GCD で 1,340 鍵をまとめて調べた結果（0.17 秒）と、見つけた 50 個の素数を badkeys の既知素数の表に足して再検査した結果</figcaption>
</figure>

<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-chart-detect.svg" alt="badkeys が弱い鍵と判定した割合。素数が近い群は Before・After とも 50%（120/240）。素数を共有する群は Before 0%（0/100）、After 100%（100/100）。正常な群は両方 0%（0/1000）"><figcaption>badkeys の判定。素数を共有する鍵は、badkeys がその素数を知るまで 1 つも見つからない</figcaption></figure>

- **素数が近い群は 240 鍵中 120 鍵（50.0%）**。段階で見ると、差が 2^500〜2^516 の 6 段階は 20/20、2^517〜2^526 の 6 段階は 0/20 で、途中の段階はありませんでした。判定はすべて `fermat` チェックです。
- **素数を共有する群は 100 鍵中 0 鍵**。badkeys の `sharedprimes` は同梱の既知素数の表との GCD を取るだけなので、自分で作った素数は知りません。記事の「素数の共有は、badkeys がその素数を知っている場合にしか見つからない」のとおりです。
- **正常な群は 1,000 鍵中 0 鍵**（誤検出 0）。
- batch GCD は、素数を共有する 100 鍵を **100 鍵とも** 見つけて分解し、ほかの 1,240 鍵では何も見つけませんでした（0.166 秒）。見つけた 50 個の素数を badkeys の表に足すと、素数を共有する群は **0/100 → 100/100** になり、ほかの群の判定は変わりませんでした。

最後の手順は、badkeys が新しい版で素数を表に加えるのと同じことを、内部の変数（`sharedprimes` モジュールが読み込んだ素数の積）に掛け算して真似たものです。公開された使い方ではありません。

### badkeys の「100 回」とフェルマー法の手間

<!-- fig:weak-rsa-fermat-gcd-fig-round-cap.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-round-cap.svg" alt="100回の打ち切り"><figcaption>差2^516は36回で検出、2^517は141回で打ち切り</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-chart-fermat-rounds.svg" alt="素数の差 2^k ごとのフェルマー法の回数。2^500〜2^512 は 1 回、2^514 は 3 回、2^515 は約 10 回、2^516 は約 36 回、2^517 は約 141 回、2^518 は約 586 回、2^520 は約 9,182 回、2^522 は約 159,398 回、2^524 は約 237 万回、2^526 は約 3,814 万回。badkeys の打ち切り 100 回の線は 2^516 と 2^517 の間を通り、badkeys の検出は 2^516 以下が 20/20、2^517 以上が 0/20"><figcaption>フェルマー法の回数（各段階 5 鍵）と、badkeys の検出数（各段階 20 鍵）</figcaption></figure>

badkeys の `fermat` チェックは、√n から 100 回までしか探しません。自作のフェルマー法は同じ数え方をしていて、240 鍵すべてで「100 回以内に見つかったか」と badkeys の判定が一致しました（不一致 0、一致しなければ止まる作りです）。2048 ビットの鍵では、素数の差が 2^516 なら中央値 36 回、2^517 なら 141 回で、**badkeys の境目はこの 1 ビットの間** にあります。

ただし、100 回を超えた鍵が安全なわけではありません。打ち切らずに回すと、2^517 の鍵は 15 µs、2^520 は 1 ms、2^524 でも 0.26 秒で分解できました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 lab.py fermat work/keys.json results/before/fermat.json
   k                    rounds (5 keys)    predicted  median time
 500                    [1, 1, 1, 1, 1]          0.0      0.001ms
 508                    [1, 1, 1, 1, 1]          0.0      0.001ms
 512                    [1, 1, 1, 1, 1]          0.1      0.001ms
 514                    [3, 3, 3, 3, 3]          2.1      0.001ms
 515                [11, 10, 9, 10, 11]          9.7      0.002ms
 516               [40, 36, 36, 34, 40]         35.7      0.005ms
 517          [135, 148, 149, 137, 141]        140.3      0.015ms
 518          [518, 648, 586, 634, 558]        585.6      0.061ms
 520    [8915, 9182, 8543, 9675, 10027]       9181.1      0.976ms
 522 [147474, 140739, 159398, 172804, 162541]     159397.0     16.793ms
 524 [2396599, 2152929, 2678043, 2169465, 2370275]    2370274.5    259.795ms
 526 [38138579, 36052635, 40180949, 41376524, 33899046]   38138578.3   4218.665ms
normal keys (control): not found in 1,000,000 rounds; 0.12 s each; estimated rounds needed ~2^1011 or more
wrote results/before/fermat.json
[exit 0 · 102.92 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 lab.py scale work/bulk.json results/after/scale.json
batch        100 keys: median 0.005 s (min 0.005, max 0.005, 10 runs)  found 2 / expected 2
batch       1000 keys: median 0.123 s (min 0.117, max 0.127, 10 runs)  found 10 / expected 10
batch      10000 keys: median 2.154 s (min 2.142, max 2.286, 5 runs)  found 100 / expected 100
pairwise     100 keys: median 0.038 s (min 0.037, max 0.039, 10 runs)  found 2 / expected 2
pairwise    1000 keys: median 3.922 s (min 3.893, max 3.968, 3 runs)  found 10 / expected 10
pairwise    3000 keys: median 35.442 s (min 35.442, max 35.442, 1 runs)  found 30 / expected 30
wrote results/after/scale.json
[exit 0 · 59.87 s]</code></pre></div>
<figcaption>Before: フェルマー法の計測（各段階 5 鍵、空回し 1 回のあと 10 回、2^526 だけ 3 回。「median time」は 5 鍵の中央値）。After: batch GCD と総当たり GCD の計測</figcaption>
</figure>

<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-chart-fermat-time.svg" alt="フェルマー法 1 回の時間。2^500〜2^512 は約 0.9 マイクロ秒、2^516 は 4.7 マイクロ秒、2^520 は約 1.0 ミリ秒、2^524 は約 260 ミリ秒、2^526 は約 4.2 秒"><figcaption>フェルマー法 1 回（分解し終わるまで）の時間。点は鍵ごとの中央値</figcaption></figure>

回数は見積もりの式 `(q − p)² ÷ (8√n)` とよく合い（出力の predicted 列）、差が 2 ビット増えるごとに回数も時間も約 16 倍（2^520→2^522 で 17.4 倍と 17.2 倍、2^524→2^526 で 16.1 倍と 16.2 倍）になりました。この調子で伸ばすと、ふつうの鍵には遠く届きません。対照の正常な鍵 5 個（素数の差は 2^1019.1〜2^1021.6）は 100 万回回しても見つからず（1 鍵 0.12 秒）、式で見積もると 2^1011 回以上かかります。

### batch GCD と総当たりの GCD

<!-- fig:weak-rsa-fermat-gcd-fig-scale-time.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-scale-time.svg" alt="鍵が増えたときの時間"><figcaption>鍵の数ごとの、バッチGCDと総当たりの時間</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-chart-scale.svg" alt="共有素数を探す時間。batch GCD は 100 鍵 5.3 ミリ秒、1,000 鍵 122.9 ミリ秒、10,000 鍵 2.15 秒。総当たりは 100 鍵 37.9 ミリ秒、1,000 鍵 3.92 秒、3,000 鍵 35.44 秒"><figcaption>鍵の数と時間（両対数）。どの大きさにも素数を共有する鍵の組を約 1% 混ぜ、毎回それを全部、それだけ見つけたことを確かめている</figcaption></figure>

| 鍵の数 | batch GCD（中央値、最小〜最大） | 総当たり GCD（中央値、最小〜最大） |
|---|---|---|
| 100 | 5.3 ms（5.2〜5.4、10 回） | 37.9 ms（36.8〜39.5、10 回） |
| 1,000 | 122.9 ms（116.6〜126.6、10 回） | 3.922 秒（3.893〜3.968、3 回） |
| 3,000 | 未計測 | 35.44 秒（1 回） |
| 10,000 | 2.154 秒（2.142〜2.286、5 回） | 未計測 |

総当たりは鍵の数が 10 倍で約 100 倍（組の数に比例）、3 倍で約 9 倍になりました。batch GCD は 10 倍で 23 倍、18 倍で、1,000 鍵では総当たりの約 32 分の 1 です。10,000 鍵の総当たりは測っていませんが、組の数（約 5,000 万）から 1 組あたり約 8 µs で単純に掛けると 6〜7 分ほどになるはずで、batch GCD は 2.15 秒でした（この掛け算は見積もりで、計測ではありません）。

どちらの方法も、どの大きさでも「仕込んだ鍵を全部見つけ、それ以外は見つけない」ことを毎回確かめています（外れたら止まる作り）。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:weak-rsa-fermat-gcd-fig-limits.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-limits.svg" alt="数字の読み方"><figcaption>今回の数字から言えることと、言えないこと</figcaption></figure>
<!-- /fig -->

- **方法（件数）**: 鍵は種の文字列から決まるので、Before と After は同じ 1,340 鍵を調べています。件数はどの回も同じでした。
- **方法（時間）**: Python の `time.perf_counter` で 1 回ずつ測り、各条件の前に空回しを 1 回入れました。回数はフェルマー法が各鍵 10 回（2^526 だけ 3 回）、batch GCD が 100・1,000 鍵で 10 回、10,000 鍵で 5 回、総当たりが 100 鍵で 10 回、1,000 鍵で 3 回、3,000 鍵で 1 回です（時間がかかるものは回数を減らしました）。CPU 2 個分、周波数は固定していません。測定中はほかの実験と重ならないよう、マシン全体のロックを取っています。
- **回ごとのばらつき**: `digest term` を丸ごと 2 回走らせました（1 回目は `sandbox/out/weak-rsa-fermat-gcd/repeats/run1/`）。フェルマー法の 2^524 は 266.9 ms と 259.8 ms、2^526 は 4.35 秒と 4.22 秒、batch GCD の 10,000 鍵は 2.196 秒と 2.154 秒、総当たりの 1,000 鍵は 3.896 秒と 3.922 秒、3,000 鍵は 35.62 秒と 35.44 秒で、差は 3% 程度でした。記事の数字は 2 回目のものです（1 回目は 100 鍵の集合に素数を共有する組が入っていない不具合があり、直してから 2 回目を走らせました）。
- **示すこと**: badkeys 0.0.24 は、2048 ビットの鍵で素数の差が 2^516 以下ならフェルマー法で必ず見つけ、2^517 以上は見つけない（100 回の打ち切りによる）。素数の共有は、badkeys が知らない素数なら 1 つも見つけず、知れば全部見つける。正常な鍵 1,000 個では誤検出しない。batch GCD は、1 万鍵の集合でも数秒で共有された素数を全部見つける。
- **示さないこと**: 実在の証明書の鍵がどの段階にあたるかは調べていません（意図して調べていません）。素数の差を各段階ちょうど 2^k にしたので、段階の中では判定が全部同じになりました。実際の壊れた生成器では差がばらつくはずです。時間は Python + gmpy2、CPU 2 個分の数字で、記事で使われた C の fastgcd とは比べていません。badkeys の blocklist チェック、ROCA、2048 ビット以外の鍵の大きさは試していません。badkeys に素数を教える手順は内部の変数を書き換える真似で、badkeys の新しい版を入れたときと同じ動きをするかは確かめていません。

## まとめ

<!-- fig:weak-rsa-fermat-gcd-fig-summary.svg -->
<figure class="diagram"><img src="../../media/weak-rsa-fermat-gcd-fig-summary.svg" alt="まとめ"><figcaption>今回の実験で分かった4つのこと</figcaption></figure>
<!-- /fig -->

- 自分で作った 2048 ビットの鍵 1,340 個で、badkeys 0.0.24 は素数が近い鍵の半分（120/240）を見つけた。境目は素数の差 2^516 と 2^517 の間で、badkeys がフェルマー法を 100 回で打ち切るため。正常な 1,000 鍵の誤検出は 0。
- 100 回を超える鍵も、打ち切らずに回せば分解できる（2^524 の差で 0.26 秒）。手間は差が 1 ビット増えるごとに約 4 倍で、ふつうに作った鍵には届かない。
- 素数を共有する 100 鍵は、badkeys だけでは 0/100。batch GCD で集合をまとめて調べると 0.17 秒で 100/100 見つかり、その素数を badkeys に教えると 100/100 になった。記事の「素数の共有は知っている素数しか見つからない」は、手元の鍵でもそのとおりだった。
- 共有された素数を探すには鍵を集めてまとめて調べる必要があり、batch GCD なら 1 万鍵で約 2 秒。全部の組を 1 つずつ試す総当たりは 3,000 鍵で 35 秒かかった。

## 再現方法

```sh
uv run digest term weak-rsa-fermat-gcd                                   # wheel を取得 → ネットワークなしで実行 → 録画 → グラフ
cat sandbox/out/weak-rsa-fermat-gcd/run.json                             # 手順ごとの出力・終了コード・時間
cat sandbox/out/weak-rsa-fermat-gcd/lab/results/before/badkeys.json      # 群ごと・段階ごとの badkeys の判定
cat sandbox/out/weak-rsa-fermat-gcd/lab/results/before/fermat.json       # フェルマー法の回数と時間
cat sandbox/out/weak-rsa-fermat-gcd/lab/results/after/batch.json         # batch GCD と badkeys の再検査
cat sandbox/out/weak-rsa-fermat-gcd/lab/results/after/scale.json         # batch GCD と総当たりの時間
```

解説動画の音声は VOICEVOX:ずんだもん を使っています。
