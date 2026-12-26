+++
title = "AI と書いた Go 製 WiFi サプリカントの鍵導出を、外のテストベクタで確かめる"
date = 2026-12-27
tags = ["go", "wifi", "wpa3", "cryptography", "test-vectors", "hands-on"]
summary = "AI エージェントと書かれた Go 製の WiFi サプリカント vibe-supplicant（コミット 79af2dc）の鍵導出と SAE を、リポジトリの外から確かめた。IEEE 802.11 と RFC から書き写した公開テストベクタ 18 本と、Python と OpenSSL で作った別実装の答え 2,300 件（比べた値は 3,718 個）は、すべて一致した。わざと 1 ビット壊した 9 か所は 9 か所とも食い違いとして見つかった。リポジトリ自身のテストは -race 付き 3 回とも 1,082 件合格・失敗 0 で、カバレッジは 78.1%。SAE の PWE 探索は、何回目で当たっても時間がほぼ同じだった（遅い組÷早い組の比 0.992〜1.008）。わざと早く抜ける版では約 4.1 倍の差が見えた。"
video = "go-wifi-supplicant-vectors-explainer.mp4"
poster = "go-wifi-supplicant-vectors-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:go-wifi-supplicant-vectors-fig-what-is-supplicant.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-what-is-supplicant.svg" alt="サプリカントとは"><figcaption>サプリカントは端末側で鍵を作り、AP と交換してカーネルに渡す</figcaption></figure>
<!-- /fig -->

<!-- fig:go-wifi-supplicant-vectors-fig-how-keys.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-how-keys.svg" alt="鍵ができるまで"><figcaption>WPA2 はパスワードから PMK と PTK、SAE は曲線上の点 PWE を作る</figcaption></figure>
<!-- /fig -->

この記事は、無線 LAN の暗号や Go に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**サプリカント。** WiFi（無線 LAN）で鍵のかかったネットワークにつなぐとき、端末の側でパスワードから暗号鍵を作り、アクセスポイント（AP、無線ルーター）と鍵の交換をするプログラムです。Linux では C で書かれた wpa_supplicant が定番で、ほかに iwd があります。電波の送受信そのものはカーネルとドライバの仕事で、サプリカントは「どの鍵を使うか」を決めてカーネルに渡します。

**WPA2-PSK と 4-way handshake。** 家庭でよく使う方式です。パスワード（パスフレーズ）とネットワーク名（SSID）から、PBKDF2 という関数で 32 バイトの PMK（ペアワイズ・マスター鍵）を作ります。PBKDF2 は、HMAC-SHA1 というハッシュ計算を 4096 回くり返して、総当たりを遅くする関数です。接続のたびに AP と端末は乱数（nonce）を送り合い（4-way handshake）、PMK・両者の MAC アドレス・両者の乱数から PRF という関数で PTK（その接続だけの鍵の組）を作ります。PTK は KCK（メッセージの改ざん検知用）、KEK（グループ鍵を包む用）、TK（実際のデータを暗号化する用）に分かれます。

**WPA3-Personal と SAE。** WPA2 の弱点（handshake を盗聴されるとパスワードを手元で総当たりされる）を直した方式です。SAE（Simultaneous Authentication of Equals）では、パスワードを楕円曲線（ここでは NIST P-256）の上の点 PWE に変えてから、両者が乱数を混ぜた「コミット」を送り合い、共通の秘密から KCK と PMK を作ります。最後に「確認値」を交換して、同じパスワードを知っていることを確かめます。PWE の作り方は 2 つあります。古い **hunting and pecking** は、カウンタを 1, 2, 3, … と増やしながらハッシュを計算し、曲線上の点の x 座標になる値が出るまで試す方法です。新しい **hash to element（H2E）** は、決まった計算（SSWU という写像）で一発で点を作ります。

**定数時間と Dragonblood。** hunting and pecking で「何回目で当たったか」によって計算時間が変わると、時間を測るだけでパスワードの手がかりが漏れます。2019 年に見つかった Dragonblood という一連の攻撃がこれでした。対策は、当たった後も決まった回数（ここでは 40 回）まで同じ計算を続けることです。これを「定数時間（constant time）」の実装と呼びます。

**AES-CMAC と AES Key Wrap。** AES という暗号を使った、メッセージ認証コード（改ざん検知用の短い値、RFC 4493）と、鍵を別の鍵で包んで送る方式（RFC 3394）です。AP からグループ鍵を受け取るときに使います。

**テストベクタ。** 「この入力ならこの出力になるはず」という答え付きの例です。規格書（IEEE 802.11 の附属書 J）や RFC に載っています。Google の Project Wycheproof は、壊れた入力を含む大量のテストベクタ集です。テストベクタに一致すれば、少なくともその入力では規格どおりの計算をしていると言えます。

**Go とテスト。** Go はコンパイル言語なので、実行する前に `go build` で機械語のバイナリを作ります。`go test` はテスト用のコードを一緒にコンパイルして実行するコマンドで、`-race` を付けると、複数のゴルーチン（Go の軽いスレッド）が同じメモリを同時に書き換える「データ競合」を実行中に見張ります。同じパッケージに置いたテストファイル（`_test.go`）からは、外に公開していない小文字の関数も呼べます。今回はこの仕組みを使いました。カバレッジは、テストが実行したコードの文の割合です。

## 何を試したか

<!-- fig:go-wifi-supplicant-vectors-fig-article-claims.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-article-claims.svg" alt="記事の主張"><figcaption>記事の 3 つの主張と、それぞれを確かめた方法</figcaption></figure>
<!-- /fig -->

<!-- fig:go-wifi-supplicant-vectors-fig-before-after.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-before-after.svg" alt="比べ方"><figcaption>Before はリポジトリのテスト、After は外の答えとの照合</figcaption></figure>
<!-- /fig -->

2026-12-25 の記事 [My vibe-coded Go WiFi supplicant gets me online（Michael Stapelberg）](https://michael.stapelberg.ch/posts/2026-12-25-gokrazy-wifi-vibe-supplicant/)（[Lobsters のスレッド](https://lobste.rs/s/bbzmrx/my_vibe_coded_go_wifi_supplicant_gets_me)）は、Raspberry Pi などで Go のプログラムだけを動かす gokrazy のために、WPA2/WPA3 のサプリカント [vibe-supplicant](https://github.com/gokrazy/vibe-supplicant) を AI エージェントと書いた話です。記事は、WPA2-PSK・WPA3-Personal（SAE）・企業向けの EAP などに対応し、「約 1.3 万行のコードと 1.4 万行のテスト」があり、「RFC と Project Wycheproof のいろいろなテストベクタにすべて合格する」、「SAE のコードは定数時間で動く」と書いています。Lobsters では「レビューしたことと理解したことは別」という記事の指摘に共感が集まる一方、「Go でもマルチスレッドではデータ競合で安全性が崩れうる」という反論もありました。

そこで、リポジトリをコミット 79af2dc に固定し、次の 2 つを並べました。

- **Before（記事が根拠にするもの）**: リポジトリ自身のテスト。行数を数え、`go vet`、`go test -race` を 3 回、カバレッジを取り、リポジトリが持っているテストベクタを数える。
- **After（外から確かめる）**: (1) IEEE 802.11-2020 と RFC 6070・4493・3394 から自分で書き写した公開テストベクタ 18 本、(2) Python の hashlib/hmac（中身は OpenSSL）・openssl コマンド・整数演算で書いた別実装（参照実装）が答えを出した、ランダムな入力 2,300 件。これをサプリカントの関数そのものに入れて、出力をバイト単位で比べる。さらに、PMK を 1 回作る時間を OpenSSL と比べ、SAE の hunting and pecking が「何回目で当たったか」で時間を変えないかを測る。

電波は使いません。カーネルモジュール（記事が開発に使った mac80211_hwsim）も、特権コンテナも使いません。呼ぶのは鍵を計算する関数と、リポジトリ自身の単体テストだけです。

## なぜ選んだか

AI が書いた暗号まわりのコードを「どこまで信じてよいか」は、いま多くの人が気にしている問いです。記事の筆者自身も「レビューしたことと理解したことは別」と書いています。鍵導出はテストベクタという外部の答えがある、数少ない部分です。答えが合うかどうかは白黒がはっきりし、ネットワークを切ったサンドボックスで確かめられます。

評価指標は、手順書（triage）の案から変えました。案にあった「wpa_passphrase と比べる」は、サンドボックスのイメージにパッケージを入れるのに root 権限が要るので、すでにイメージにある OpenSSL を参照実装にしました。テストベクタをリポジトリのテストから借りると「同じ答えを自分で確かめる」だけになるので、規格書と RFC から自分で書き写し、まず参照実装がそれを再現できることを確かめてから使いました。さらに、記事の「定数時間」という主張は、リポジトリのテスト自身が「どの回も同じ仕事をしていることは、どのテストも示していない」と書いている部分なので、時間を測る項目を足しました。

## 環境（サンドボックス）

- Docker のサンドボックス（`digest-sandbox` イメージ、arm64、2 CPU・メモリ 2 GB、`--cap-drop=ALL`、`no-new-privileges`）。ホストでは何もビルド・実行していません。
- Go 1.27.5、Python 3.12.3、OpenSSL 3.0.13。
- 対象: github.com/gokrazy/vibe-supplicant、コミット 79af2dcb4c50d0990f1bd3a991ea85271bbbf0bd（2026-12-21）。
- ネットワークを使ったのは取得の段階だけです（`git clone` とコミットの固定、`go mod download && go mod verify` で go.sum どおりの依存 64 MB）。計測の手順はすべて `--network none`、`GOPROXY=off` で動かしました。
- 安全面の確認: 公開ソースだけを扱い、ダウンロード時に何かを実行する仕組みはありません。無線・netlink・D-Bus には触れず、第三者のネットワークも使いません。アカウント、API キー、GPU も使っていません。

## コードの Before / After

<!-- fig:go-wifi-supplicant-vectors-fig-constant-time.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-constant-time.svg" alt="定数時間とは"><figcaption>当たりで抜けると時間が漏れる。40 回まで続けるのが対策</figcaption></figure>
<!-- /fig -->

リポジトリのテストは、hunting and pecking について「40 回まわったか」だけを確かめています。コメントには「どの回も同じ仕事をしていることは、どのテストも示していない」とあります。After の参照実装は、規格の文章どおりにカウンタを回し、最初に当たったカウンタも返します。どのパスワードが何回目で当たるかは、これでわかります。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-go">335-
336-// TestHuntRounds checks that hunting and pecking goes on
337-// after the first counter that hits (here, the second one).
338-// That every round does the same work, no test shows.
339:func TestHuntRounds(t *testing.T) {
340-	_, _, rounds, err := hunt(j10Password, j10Addr1, j10Addr2)
341-	if err != nil {
342-		t.Fatal(err)
343-	}
344-	if rounds != minRounds {
345-		t.Errorf(&quot;hunt() tried %d counters, want %d&quot;, rounds, minRounds)
346-	}
347-}</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def hunt_and_peck(password: bytes, a: bytes, b: bytes, k: int = 40):
    &quot;&quot;&quot;Returns PWE and the counter of the first hit.&quot;&quot;&quot;
    found = None
    for counter in range(1, k + 1):
        seed = h(max_min(a, b), password, bytes([counter]))
        value = kdf_sha256(seed, b&quot;SAE Hunting and Pecking&quot;, b32(P), 32)
        x = int.from_bytes(value, &quot;big&quot;)
        if found is None and x &lt; P and is_qr(y2(x)):
            found = (x, seed[-1] &amp; 1, counter)
    assert found, &quot;no hit in 40 counters&quot;
    x, odd, first = found
    return with_parity(x, odd), first</code></pre></div>
<figcaption>Before: リポジトリの TestHuntRounds（回数だけを見る）。After: 自分で書いた参照実装の hunting and pecking（Python、整数演算）</figcaption>
</figure>

時間の比べ方が本当に漏れを見つけられるかを確かめるため、わざと漏れる版も用意しました。中身はリポジトリの hunt() と同じ計算ですが、最初に当たった回で抜けます。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">Wycheproof aes_cmac_test.json     102 cases (21 valid, 81 invalid/acceptable)
Wycheproof aes_wrap_test.json      42 cases (11 valid, 31 invalid/acceptable)
test functions whose comment cites an RFC / IEEE 802.11 / Wycheproof: 11
  eap_test.go        TestTLS13Only
  mschapv2_test.go   TestMSCHAPv2
  exchange_test.go   TestExternalForged
  sae_test.go        TestSSWU
  cmac_test.go       TestAESCMAC
  crypto_test.go     TestPMKFromPassphrase
  crypto_test.go     TestPRF
  crypto_test.go     TestDerivePTK
  crypto_test.go     TestKDFSHA256
  keywrap_test.go    TestKeyWrap
  keywrap_test.go    TestKeyUnwrapWycheproof</code></pre></div>
<div class="compare-after"><pre><code class="language-go">// earlyExitHunt is a deliberately leaky copy of hunt (positive control):
// the same work per counter, but it stops at the first hit.
func earlyExitHunt(password []byte, a, b net.HardwareAddr) (rounds int) {
	for rounds = 1; rounds &lt;= 0xff; rounds++ {
		seed := h(maxMin(a, b), password, []byte{byte(rounds)})
		value := kdf(seed, &quot;SAE Hunting and Pecking&quot;, modP.Nat().Bytes(modP), feLen)
		cand := reduce(value, modP)
		if subtle.ConstantTimeCompare(cand.Bytes(modP), value)&amp;isSquare(curveY2(cand)) == 1 {
			return rounds
		}
	}
	return rounds
}</code></pre></div>
<figcaption>Before: リポジトリが持っているテストベクタ（Wycheproof 144 件と、規格を引用するテスト関数 11 個）。After: 対照として足した「早く抜ける」版（パッケージ内テストに置く）</figcaption>
</figure>

## ターミナルの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video controls muted playsinline preload="metadata" src="../../media/go-wifi-supplicant-vectors-term-before.mp4" poster="../../media/go-wifi-supplicant-vectors-term-before.jpg" width="1280" height="800"></video></div>
<div class="compare-after"><video controls muted playsinline preload="metadata" src="../../media/go-wifi-supplicant-vectors-term-after.mp4" poster="../../media/go-wifi-supplicant-vectors-term-after.jpg" width="1280" height="800"></video></div>
<figcaption>Before: リポジトリ自身のテストを 3 回。After: 公開ベクタ、参照実装との照合、対照、時間の計測</figcaption>
</figure>

下の動画は、Before と After の手順を 1 つずつ流しながら、何を確かめているかを説明します。

<video controls preload="metadata" src="../../media/go-wifi-supplicant-vectors-demo.mp4" poster="../../media/go-wifi-supplicant-vectors-demo.jpg" width="100%"></video>

## 結果の Before / After

<!-- fig:go-wifi-supplicant-vectors-fig-match-result.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-match-result.svg" alt="照合の結果"><figcaption>3,718 個がすべて一致し、壊した 9 か所は 9 件とも検出</figcaption></figure>
<!-- /fig -->

<!-- fig:go-wifi-supplicant-vectors-fig-timing-result.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-timing-result.svg" alt="時間の比"><figcaption>hunt() の時間比は約 1.0、早く抜ける対照は約 4.1</figcaption></figure>
<!-- /fig -->

Before のテストは、3 回とも同じ結果でした。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">run 1: exit=0  tests+subtests pass=1082 fail=0 skip=0  (top-level 281/281)  packages ok=7
run 2: exit=0  tests+subtests pass=1082 fail=0 skip=0  (top-level 281/281)  packages ok=7
run 3: exit=0  tests+subtests pass=1082 fail=0 skip=0  (top-level 281/281)  packages ok=7
statement coverage, all packages: 78.1%
  internal/supplicant/crypto.go          100.0%
  internal/supplicant/cmac.go             96.3%
  internal/supplicant/keywrap.go          95.0%
  internal/sae/pwe.go                     89.4%
  internal/sae/sae.go                     94.3%
  internal/sae/p256.go                    86.1%
  internal/supplicant/handshake.go       100.0%
  internal/supplicant/nl80211.go          52.8%</code></pre></div>
<div class="compare-after"><pre><code class="language-text">    zz_ext_vectors_test.go:166: cmac                        200 /  200 match
    zz_ext_vectors_test.go:166: kdf                         500 /  500 match
    zz_ext_vectors_test.go:166: pmk                         200 /  200 match
    zz_ext_vectors_test.go:166: prf                         500 /  500 match
    zz_ext_vectors_test.go:166: ptk                         500 /  500 match
    zz_ext_vectors_test.go:166: published                    18 /   18 match
    zz_ext_vectors_test.go:166: unwrap                      200 /  200 match
    zz_ext_vectors_test.go:166: unwrap_tampered_rejected    200 /  200 match
    zz_ext_vectors_test.go:171: supplicant: 2318 / 2318 match
--- PASS: TestVecCheckVectors (0.16s)
ok  	github.com/gokrazy/vibe-supplicant/internal/supplicant	0.157s
    zz_ext_sae_test.go:150: commit                      200 /  200 match
    zz_ext_sae_test.go:150: confirm                     200 /  200 match
    zz_ext_sae_test.go:150: hash_to_element_pt          100 /  100 match
    zz_ext_sae_test.go:150: hash_to_element_pwe         100 /  100 match
    zz_ext_sae_test.go:150: hunting_and_pecking_pwe     100 /  100 match
    zz_ext_sae_test.go:150: kck                         200 /  200 match
    zz_ext_sae_test.go:150: peer_confirm_verifies       100 /  100 match
    zz_ext_sae_test.go:150: pmk                         200 /  200 match
    zz_ext_sae_test.go:150: pmkid                       200 /  200 match
    zz_ext_sae_test.go:155: sae: 1400 / 1400 match
--- PASS: TestVecCheckSAE (0.12s)
ok  	github.com/gokrazy/vibe-supplicant/internal/sae	0.124s</code></pre></div>
<figcaption>Before: go test -race を 3 回（失敗 0、データ競合の報告 0）とカバレッジ。After: 参照実装との照合（WPA2 側 2,318 個、SAE 側 1,400 個）</figcaption>
</figure>

- Before: テスト関数とサブテストを合わせて 1,082 件が、3 回とも合格しました（失敗 0、スキップ 0、トップレベルのテスト関数は 281 個）。`-race` はデータ競合を 1 件も報告しませんでした。全パッケージの文カバレッジは 78.1% です。鍵を扱うファイルは高く、crypto.go が 100.0%、cmac.go が 96.3%、keywrap.go が 95.0%、SAE の pwe.go が 89.4%、sae.go が 94.3% でした。行数はコード 12,341 行、テスト 13,583 行（.go ファイル 89 個）で、記事の「約 1.3 万行 + 1.4 万行」とほぼ合います。
- After: 書き写した公開テストベクタは、参照実装で 18 本とも再現でき、サプリカントでも 18 本とも一致しました。ランダムな入力を含めた 3,718 個の値（PMK、PRF、KDF、PTK、AES-CMAC、鍵の unwrap、改ざんした鍵の拒否、SAE の PWE・PT・コミット・KCK・PMK・PMKID・確認値）は、すべて一致しました。

<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-chart-matches.svg" alt="照合した 17 種類の値ごとの件数の横棒グラフ。公開テストベクタ 18、PMK 200、PRF 500、KDF 500、PTK 500、AES-CMAC 200、AES Key Unwrap 200、改ざんした鍵の拒否 200、SAE の PWE・PT が各 100、コミット・KCK・PMK・PMKID・確認値が各 200、相手の確認値の検証 100。すべて一致し、食い違いは 0"><figcaption>種類ごとの照合件数。合計 3,718 個がすべて一致した</figcaption></figure>

「すべて一致」は、照合の仕組みが壊れていても出てしまう結果です。そこで、答えのうち 9 か所を 1 ビットだけ壊した版でも同じ照合を回しました。食い違いは 9 か所とも報告されました（`mismatches reported: 9 (want 9)`）。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">PASS  pmk     IEEE 802.11-2020 J.4.2 #1
PASS  pmk     IEEE 802.11-2020 J.4.2 #2
PASS  pmk     IEEE 802.11-2020 J.4.2 #3
PASS  pmk     RFC 6070 #3 (c=4096, first 20 bytes)
PASS  pmk     RFC 6070 #5 (c=4096, first 25 bytes)
PASS  prf     IEEE 802.11-2020 J.3.2 #1
PASS  prf     IEEE 802.11-2020 J.3.2 #2
PASS  prf     IEEE 802.11-2020 J.3.2 #3
PASS  cmac    RFC 4493 4. example 1 (len 0)
PASS  cmac    RFC 4493 4. example 2 (len 16)
PASS  cmac    RFC 4493 4. example 3 (len 40)
PASS  cmac    RFC 4493 4. example 4 (len 64)
PASS  unwrap  RFC 3394 4.1
PASS  unwrap  RFC 3394 4.2
PASS  unwrap  RFC 3394 4.3
PASS  unwrap  RFC 3394 4.4
PASS  unwrap  RFC 3394 4.5
PASS  unwrap  RFC 3394 4.6
reference (Python hashlib + OpenSSL 3.0.13): 18/18 published vectors</code></pre></div>
<div class="compare-after"><pre><code class="language-text">flipped one bit in 9 expected values: published[0], pmk, prf, kdf, ptk, cmac, unwrap, sae pmk, sae pt
mismatches reported: 9 (want 9)</code></pre></div>
<figcaption>Before: 書き写したベクタを、まず参照実装で再現する（健全性チェック）。After: わざと壊した答えでは、9 か所とも食い違いになる（対照）</figcaption>
</figure>

PMK を 1 回作る時間は、vibe-supplicant（Go 標準の crypto/pbkdf2）が 3 巡の中央値で 0.720 ms、OpenSSL が 0.986 ms でした。どちらも 1 ms 前後で、接続のたびに 1 回だけの計算なので、体感の差にはなりません。

<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-chart-pmk.svg" alt="PMK を 1 回導出する時間。vibe-supplicant は 3 巡の中央値 0.720 ms（最小 0.688、最大 0.763）、OpenSSL は 0.986 ms（最小 0.955、最大 1.477）"><figcaption>PMK を 1 回導出する時間（20 回 × 3 巡）</figcaption></figure>

SAE の hunting and pecking は、1 回目で当たるパスワード 30 個と、4〜10 回目で当たるパスワード 30 個で時間を比べました。vibe-supplicant の hunt() は、どの組も 1 回あたり約 780 µs で、遅い組÷早い組の比は 3 巡で 0.992、1.008、0.996 でした。同じ計算で早く抜ける対照の版では、早い組が約 19 µs、遅い組が約 79〜81 µs で、比は 4.08、4.10、4.16 でした。この測り方は漏れがあれば見つけられ、hunt() には当たった回による時間差が見えなかった、ということです。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-text">    zz_ext_vectors_test.go:197: vibe-supplicant PMK: median 0.720 ms  min 0.709  max 0.763  (n=20)
OpenSSL PBKDF2 (hashlib) PMK: median 1.024 ms  min 0.970  max 1.227  (n=20)
    zz_ext_vectors_test.go:197: vibe-supplicant PMK: median 0.715 ms  min 0.688  max 0.735  (n=20)
OpenSSL PBKDF2 (hashlib) PMK: median 0.966 ms  min 0.955  max 1.477  (n=20)
    zz_ext_vectors_test.go:197: vibe-supplicant PMK: median 0.736 ms  min 0.727  max 0.763  (n=20)
OpenSSL PBKDF2 (hashlib) PMK: median 0.986 ms  min 0.978  max 1.105  (n=20)</code></pre></div>
<div class="compare-after"><pre><code class="language-text">    zz_ext_sae_test.go:243: hunt_early                   median     790.9 µs  min     768.0  max     810.1  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: hunt_late                    median     784.3 µs  min     775.2  max     806.1  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_early     median      19.4 µs  min      19.2  max      19.9  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_late      median      79.1 µs  min      77.2  max     203.5  (30 passwords x 21 reps)
    zz_ext_sae_test.go:253: late/early ratio: hunt 0.992   early-exit control 4.076
--- PASS: TestVecCheckHuntTiming (1.13s)
    zz_ext_sae_test.go:243: hunt_early                   median     776.3 µs  min     769.2  max     805.3  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: hunt_late                    median     782.3 µs  min     767.0  max     803.8  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_early     median      19.3 µs  min      19.0  max      19.8  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_late      median      79.1 µs  min      77.0  max     199.2  (30 passwords x 21 reps)
    zz_ext_sae_test.go:253: late/early ratio: hunt 1.008   early-exit control 4.096
--- PASS: TestVecCheckHuntTiming (1.11s)
    zz_ext_sae_test.go:243: hunt_early                   median     785.0 µs  min     770.9  max     796.8  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: hunt_late                    median     781.8 µs  min     771.3  max     793.4  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_early     median      19.4 µs  min      19.2  max      19.8  (30 passwords x 21 reps)
    zz_ext_sae_test.go:243: early_exit_control_late      median      80.9 µs  min      77.2  max     195.2  (30 passwords x 21 reps)
    zz_ext_sae_test.go:253: late/early ratio: hunt 0.996   early-exit control 4.164
--- PASS: TestVecCheckHuntTiming (1.11s)</code></pre></div>
<figcaption>Before: PMK の時間（vibe-supplicant と OpenSSL を交互に 3 巡）。After: hunt() と早く抜ける対照の時間（60 パスワード × 21 回 × 3 巡）</figcaption>
</figure>

<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-chart-hunt.svg" alt="横軸が最初に当たったカウンタ、縦軸が時間（対数）の散布図。vibe-supplicant の hunt() はカウンタによらず約 780 µs で横一列。早く抜ける対照は 1 回目で約 19 µs、10 回目で約 200 µs と右上がり"><figcaption>何回目で当たったかと、PWE 探索の時間。hunt() は横一列、対照は右上がり</figcaption></figure>

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:go-wifi-supplicant-vectors-fig-limits.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-limits.svg" alt="示さないこと"><figcaption>一致は試した入力について。状態遷移やカーネル連携は対象外</figcaption></figure>
<!-- /fig -->

- **照合の方法。** 参照実装 `ref/ref.py` はサプリカントのコードを読み込まず、規格の文章から書きました。乱数の種（20261227）を固定して 2,300 件の入力と答えを作り、サプリカントのパッケージ内に置いたテスト（`zz_ext_*_test.go`）が、公開されていない関数（`pmkFromPassphrase`・`prf`・`kdfSHA256`・`derivePTK`・`aesCMAC`・`aesKeyUnwrap`・`huntAndPeck`・`passwordPoint`・`pweFromPT` など）に同じ入力を入れて、バイト単位で比べました。SAE はコミット用の乱数を固定して、両側の交換を最後まで計算しています。
- **健全性チェックと対照。** 書き写したベクタは、まず参照実装で 18 本とも再現できることを確かめました。照合する件数が想定と違えばテストが止まります。答えを 1 ビット壊した 9 か所は、9 か所とも食い違いとして報告されました。時間の計測では、早く抜ける版で約 4.1 倍の差が出ることを確かめています（出なければ止まる作りです）。
- **示すこと。** 試した入力では、PMK・PTK・AES-CMAC・鍵の unwrap・SAE の鍵とコミット・確認値は、規格のベクタとも別実装とも 1 バイトも違いませんでした。記事の「テストベクタに合格する」は、リポジトリの外から書き写したベクタでも成り立ちました。PWE 探索の時間は、µs 単位の中央値で見るかぎり、当たった回によりません。
- **示さないこと。** 食い違いが 0 なので、言えるのは「一致した」ことだけです。ほかの部分にバグがないことは示していません。状態遷移、EAPOL フレームの解析、nl80211 でカーネルに鍵を渡す部分、ローミング、EAP（企業向け認証）は、リポジトリのテスト以外では確かめていません。SAE の附属書 J.10 と RFC 9380 のベクタは長く、確実に書き写せないので使っていません（リポジトリのテストは J.10 を使っています）。参照実装も同じ規格の文章から書いたので、規格の読み違いを両方が同じようにしていれば見つかりません。時間の計測は 2 CPU のコンテナでの壁時計の中央値で、1% 程度の差までしか見えません。キャッシュや分岐予測を通じた細かい漏れは、この方法では測れません。OpenSSL の時間には Python から呼ぶ手間も入っているので、速さの比較というより目安です。行数は記事の言う「最初の版」より後のコミットで数えています。
- **揺れ。** リポジトリのテストは 3 回とも同じ件数でした。PMK の時間は、1 巡ごとの中央値が Go で 0.715〜0.736 ms、OpenSSL で 0.966〜1.024 ms の範囲に収まりました。hunt() の比は 3 巡で 0.992〜1.008 でした。なお、カバレッジの集計スクリプトに重複を数える誤りがあり、直してから測り直しました。ここに載せた数字はすべて、直した後の最後の実行のものです。

## まとめ

<!-- fig:go-wifi-supplicant-vectors-fig-summary.svg -->
<figure class="diagram"><img src="../../media/go-wifi-supplicant-vectors-fig-summary.svg" alt="まとめ"><figcaption>外に答えがある鍵導出は確かめられた。ほかの部分は別の方法が要る</figcaption></figure>
<!-- /fig -->

vibe-supplicant の鍵導出と SAE は、書き写した公開ベクタ 18 本でも、別実装で答えを出したランダムな入力でも、3,718 個の値がすべて一致しました。照合の仕組みは、わざと壊した答えをきちんと見つけました。リポジトリ自身のテストは `-race` 付きで 3 回とも 1,082 件合格し、鍵を扱うファイルのカバレッジは 86〜100% でした。記事の「定数時間」という主張は、リポジトリのテストでは確かめられていませんでした。今回の時間の計測では、当たった回による差は見えませんでした（比 0.992〜1.008、漏れる対照では約 4.1 倍）。AI と書いたコードでも、答えが外にある部分は外の答えで確かめられます。逆に、答えが外にない状態遷移やカーネルとのやりとりは、この方法では確かめられません。

## 再現方法

```sh
# リポジトリのルートで（Docker が必要。取得の段階以外はネットワークなし）
uv run digest term go-wifi-supplicant-vectors      # sandbox/out/go-wifi-supplicant-vectors/run.json と results/
uv run digest term go-wifi-supplicant-vectors --no-run   # 録画とグラフだけ作り直す

# 中身: experiments/go-wifi-supplicant-vectors/
#   steps.toml            手順（[fetch] で github.com/gokrazy/vibe-supplicant を 79af2dc に固定）
#   ref/ref.py            参照実装（hashlib/hmac + openssl + P-256 の整数演算）
#   ref/vectors.json      IEEE 802.11 / RFC から書き写した 18 本
#   gotest/*/zz_ext_*.go  リポジトリの写しに置く照合・計測用テスト
#   tools/                行数・テスト集計・対照・まとめのスクリプト
```

VOICEVOX:ずんだもん
