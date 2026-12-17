+++
title = "オープンソースの AI 文章検出器「Wizard Boxer」を別のデータで試す: 誤判定は 1% 未満、初期の ChatGPT の文は 6 割以上を見逃した"
date = 2026-12-17
tags = ["machine-learning", "ai-detection", "python", "evaluation", "hands-on"]
summary = "AI が書いた文章を見分けるオープンソースの検出器 Wizard Boxer v0.3.1 を、作者が選んでいない公開データ HC3 で測った。作者のデータでは公表値と同じ件数が再現した。学習データと重ならない人間の文 27,888 件では、軽量版が人間の文を AI と誤る割合は 0.04%。ただし HC3 の人間の文にだけある空白の崩れを直すと 0.97% に上がった。同じ 2,000 件で比べると、BERT 版の誤判定は 0.27%（1,500 件中 4 件）、軽量版は 0.60%。一方、初期の ChatGPT の文を見つけた割合は BERT 版 38.8%、軽量版 2.6% にとどまった。2026 年の AI に対する検出率は、この実験ではわからない。"
video = "ai-text-detector-fpr-explainer.mp4"
poster = "ai-text-detector-fpr-explainer.jpg"
+++

## はじめに読む前提

<!-- fig:ai-text-detector-fpr-fig-what-is-detector.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-what-is-detector.svg" alt="AI 文章検出器とは"><figcaption>検出器は文章に点数を付け、しきい値で人間と AI に分ける</figcaption></figure>
<!-- /fig -->

<!-- fig:ai-text-detector-fpr-fig-two-kinds-of-errors.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-two-kinds-of-errors.svg" alt="まちがえ方は 2 種類"><figcaption>誤判定と見逃しの関係。この記事は主に右上の誤判定を測る</figcaption></figure>
<!-- /fig -->

この記事は、機械学習に詳しくない人にも読めるように書いています。知っている人は「何を試したか」まで飛ばしてください。

**AI 文章検出器。** 文章を渡すと「AI が書いたらしさ」を 0〜1 の点数で返すプログラムです。中身は**二値分類器**（2 つのどちらかに分けるモデル）で、人間の文と AI の文をたくさん見せて、違いを覚えさせます。点数が**しきい値**以上なら「AI」、未満なら「人間」と判定します。

**偽陽性率（誤判定率）と検出率。** 間違え方は 2 種類あります。人間の文を「AI」と言ってしまう割合が**偽陽性率**（FPR）、AI の文を正しく「AI」と言えた割合が**検出率**（再現率）です。しきい値を上げると誤判定は減りますが、見逃しは増えます。検出器を人の評価に使うと、誤判定は「自分で書いたのに疑われる人」を生みます。だから、偽陽性率が何 % かは大事な数字です。

**軽量版（Bag of Words）。** 単語や文字の並びが何回出たかを数え、それぞれに重みを掛けて足し合わせる、昔からある方法です。文の意味は見ません。今回のモデルは約 246 万個の特徴を持ちます。

**BERT 版。** BERT は、文章を読み取るための比較的小さな言語モデルです。今回のものは ModernBERT という約 1.5 億パラメーターのモデルに、人間の文と AI の文の見分け方を追加で学習させています（ファインチューニング）。

**pickle と safetensors。** どちらも学習済みモデルの保存形式です。Python の pickle（joblib も中身は同じ）は、**読み込むだけで中に書かれた処理が動くことがある**ため、知らない人のファイルをそのまま開くのは危険です。safetensors は数値だけを入れる形式で、その心配がありません。

**95% 信頼区間。** 限られた件数で測った割合が、どのくらいぶれうるかの幅です。たとえば 1,500 件で誤判定が 0 件でも、本当の割合が 0% とは言えず、言えるのは「0.25% 以下らしい」までです。

## 何を試したか

<!-- fig:ai-text-detector-fpr-fig-two-models.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-two-models.svg" alt="軽量版と BERT 版"><figcaption>比べた 2 つの検出器。数えて足す軽量版と、言語モデルの BERT 版</figcaption></figure>
<!-- /fig -->

<!-- fig:ai-text-detector-fpr-fig-how-tested.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-how-tested.svg" alt="試した手順"><figcaption>軽量版は使える文をすべて、BERT 版は 2,000 件を判定した</figcaption></figure>
<!-- /fig -->

2026-12-16 のダイジェストで紹介した [The Five Boxing Wizards Jump Quickly](https://www.argmin.net/p/the-five-boxing-wizards-jump-quickly)（[Hacker News のスレッド](https://news.ycombinator.com/item?id=50865383)）は、有料の AI 文章検出サービスと同じ作り方を、API 費用 36.71 ドルで再現したという記事です。成果物の [Wizard Boxer](https://github.com/benjamin-recht/wizard-boxer) は、コードも学習データも公開されています。作者の主張は次のとおりです。

| 作者の公表値（v0.3.1） | 人間の文の誤判定 | 2026 年の非公開モデルの文の検出 |
|---|---|---|
| BERT 版、しきい値 0.5 | 0.110% | 96〜99% |
| BERT 版、0.01% 設定 | 0.0095% | 92〜96% |
| 軽量版、しきい値 0.5 | 0.324% | 89〜96% |
| 軽量版、0.01% 設定 | 0.016% | 67〜75% |

誤判定の率は、作者が学習用と一緒に集め、学習には使わずに取り分けておいた 105,322 件で測ったものです。そこで、**作者が選んでいない文章でも同じように低いか**を確かめました。

使ったのは [HC3](https://huggingface.co/datasets/Hello-SimpleAI/HC3) という公開データです。同じ質問に人間と ChatGPT が答えた文が組になっていて、2023 年 1 月に公開されました。

- **Before**: 軽量版（39 MB）。1 件が 1 ミリ秒ほどなので、使える文を全部（人間 29,665 件、AI 16,886 件）判定しました。
- **After**: BERT 版（298 MB）。1 件に 0.3 秒近くかかるので、人間 1,500 件と AI 500 件に絞りました。分野と長さの割合は、人間と AI でそろえています。軽量版とは同じ 2,000 件で比べます。
- しきい値は、公開されたモデルに付いている 3 つをそのまま使いました。ちょうど真ん中の 0.5 と、作者が「誤判定 0.1%」「誤判定 0.01%」を狙って決めた 2 つです。この記事では後の 2 つを「0.1% 設定」「0.01% 設定」と呼びます。CLI で何も指定しないと 0.1% 設定になります。

**AI の文は初期の ChatGPT のものだけです。** この実験から、2026 年の AI の文をどれだけ見つけられるかは言えません。見ているのは「学習に使っていない世代の AI の文ではどうなるか」です。

## なぜ選んだか

<!-- fig:ai-text-detector-fpr-fig-why-test.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-why-test.svg" alt="なぜ試したのか"><figcaption>公表値は作者が集めた文での値。別の文でも低いかを確かめる</figcaption></figure>
<!-- /fig -->

偽陽性率は、検出器を信じてよいかを決める数字なのに、たいていは作った側の発表しかありません。この検出器は学習データまで公開されているので、「テストに使う文が学習データに入っていないか」を外から調べられます。しかも CPU だけで動き、文章をどこにも送りません。

指標は、偽陽性率、検出率、1 件あたりの時間、最大メモリの 4 つです。事前の計画では、信頼区間をブートストラップ（取り直しを繰り返す方法）で出すつもりでした。しかし誤判定が 0 件だと、何度取り直しても 0 件になり、幅まで 0 になってしまいます。そこで、0 件でも幅が出る Clopper-Pearson 法に替えました。

## 環境（サンドボックス）

- Docker コンテナ（Linux arm64、CPU 2 個、メモリ 2 GB、権限なし）。ネットワークは取得のときだけつなぎ、判定と計測はすべて `--network none` で動かしました。
- Python 3.12.3、PyTorch 2.16.0（CPU 版）、Transformers 5.27.1、scikit-learn 1.9.1（軽量版のモデルを保存したのと同じ版）。パッケージはハッシュで固定し、ビルド済みの wheel だけを入れました。
- Wizard Boxer はコミット `5558cb8` のコードと v0.3.1 のモデル。モデルもデータも、版と SHA-256 で固定しています。
- **モデルの安全確認**: 軽量版は joblib（pickle）形式です。そこで、読み込まずに中の命令だけをたどる `scan_pickle.py` を書き、呼ばれる名前を調べました。出てきたのは scikit-learn、NumPy、joblib の 9 個だけです。そのうえで、ネットワークを切ったコンテナの中でだけ読み込みました。BERT 版は safetensors です。
- **データのライセンス**: HC3 は CC BY-SA 4.0 ですが、元データの条件がもっと厳しければそちらに従う決まりです。HC3 の表で、金融と医療は元データのライセンスが「Unknown」、open_qa は独自のライセンスとされているので、使いませんでした。残る 2 分野、Reddit の質問回答（表では BSD。ただし元のリポジトリの BSD ライセンスはソフトウェア向けの文面です）と、Wikipedia の用語説明（CC BY-SA）だけを使っています。
- 文章そのものは、この記事にも録画にも出しません。載せるのは件数と割合だけです。

## コードの Before / After

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code class="language-python">ALLOW = {
    &quot;sklearn.pipeline.Pipeline&quot;, &quot;sklearn.pipeline.FeatureUnion&quot;,
    &quot;sklearn.feature_extraction.text.TfidfVectorizer&quot;, &quot;sklearn.feature_extraction.text.TfidfTransformer&quot;,
    &quot;sklearn.linear_model._logistic.LogisticRegression&quot;,
    &quot;joblib.numpy_pickle.NumpyArrayWrapper&quot;,
    &quot;numpy.ndarray&quot;, &quot;numpy.dtype&quot;, &quot;numpy.float64&quot;, &quot;numpy.float32&quot;,
}</code></pre></div>
<div class="compare-after"><pre><code class="language-python">def load_neural():
    &quot;&quot;&quot;The authors&#x27; BinaryTextDetector: ModernBERT, mean pooling, one linear output.&quot;&quot;&quot;
    import torch
    from safetensors import safe_open
    from transformers import AutoConfig, AutoModel, AutoTokenizer
    torch.set_num_threads(2)
    net = torch.nn.ModuleDict({&quot;encoder&quot;: AutoModel.from_config(AutoConfig.from_pretrained(TOK)),
                               &quot;head&quot;: torch.nn.Linear(768, 1)}).eval()
    own = net.state_dict()
    with safe_open(MODELS / &quot;v0.3.1/v3_r1_ft.safetensors&quot;, &quot;pt&quot;) as f, torch.no_grad():
        if set(f.keys()) != set(own):
            sys.exit(&quot;SCORE FAILED: checkpoint keys do not match the architecture&quot;)
        for k in f.keys():
            own[k].copy_(f.get_tensor(k))
    tok = AutoTokenizer.from_pretrained(TOK)</code></pre></div>
<figcaption>モデルの読み込み方。左は、軽量版の pickle を読み込む前に「この名前以外が出てきたら止める」ための一覧（自作の <code>scan_pickle.py</code>）。右は、BERT 版の safetensors を、自分で組み立てた同じ形のモデルに数値だけ写すところ（<code>score.py</code>）</figcaption>
</figure>

## 実行の様子

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><video muted playsinline controls src="../../media/ai-text-detector-fpr-term-before.mp4"></video></div>
<div class="compare-after"><video muted playsinline controls src="../../media/ai-text-detector-fpr-term-after.mp4"></video></div>
<figcaption>左は軽量版、右は BERT 版の実行の録画。待ち時間は縮めてあり、実際の時間は各手順の終わりに出る</figcaption>
</figure>

<video controls preload="metadata" src="../../media/ai-text-detector-fpr-demo.mp4" poster="../../media/ai-text-detector-fpr-demo.jpg" width="100%"></video>

上の動画は、同じ録画に「どの行を見ればよいか」の解説を付けたものです。

## 結果

### まず、作者の数字は再現したか

自分の測り方が間違っていれば、どんな結果も意味がありません。そこで最初に、作者のデータを判定して公表値と比べました。

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 score.py control bow
heldout  n=    977  flagged [940, 919, 837]  published [940, 919, 837] of 977
golden   n= 21,065  flagged [62, 23, 1]  published [341, 142, 17] of 105,322
CONTROL OK
[exit 0 · 37.04 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 score.py control neural
original code vs this harness, 16 texts: largest difference 0.0e+00
heldout AI sample n=98  flagged [98, 98, 97]  (published rates 98.6% / 98.4% / 97.1%)
CONTROL OK
[exit 0 · 71.25 s]</code></pre></div>
<figcaption>対照の出力。flagged の 3 つの数は、左からしきい値 0.5、0.1% 設定、0.01% 設定で「AI」と判定した件数</figcaption>
</figure>

- 軽量版は、学習に使っていない AI の文 977 件のうち 940・919・837 件を見つけました。**3 つのしきい値すべてで、公表値と 1 件も違いません。**
- 人間の文は、録画の回では 5 件に 1 件を抜き出して判定しました。別の回で 105,322 件全部も判定していて、誤判定は 341・142・17 件。これも公表値と完全に同じです。
- BERT 版は、作者の関数と自分のプログラムに同じ 16 件を渡し、点数の差が 0 でした。作者の AI 文から抜き出した 98 件は、しきい値 0.5 で全部見つけています。

### 学習データとの重なり

この検出器は、Reddit の質問回答と Wikipedia の文でも学習しています。HC3 にも同じ出どころの文があるので、作者が公開している 732,215 件と照らし合わせました。

<pre><code>  scanned train   146,735 documents  (19 s)
  scanned dev      19,477 documents  (22 s)
  scanned mining  460,681 documents  (79 s)
  scanned golden  105,322 documents  (93 s)
HC3 human answers, 50-380 words: 29,665
source        trained  other split  partial    none
reddit_eli5       232          792      684  27,302
wiki_csai           0            0       69     586
human texts with a space before punctuation: reddit_eli5 100%, wiki_csai 0%
ai    texts with a space before punctuation: reddit_eli5 0%, wiki_csai 0%
matched set: 1,500 human + 500 AI, same mix of source and length, digest 03f4bba7c7fabcc0
PREPARE OK</code></pre>

- `trained` の 232 件は、学習用か、あとから学習に足した分のファイルに同じ文がありました（全部が実際に学習に使われたとは限りません）。`other split` の 792 件は、調整用や評価用のファイルにあった文です。
- `partial` の 753 件は、8 単語以上の同じ並びが見つかった文です。
- どれか 1 つでも当てはまる 1,777 件（6.0%）は、以下の誤判定率から外しました。

### 空白の崩れが、誤判定を隠していた

<!-- fig:ai-text-detector-fpr-fig-spacing-trap.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-spacing-trap.svg" alt="空白の崩れという落とし穴"><figcaption>Reddit の人間の文だけに余計な空白があり、見分ける手がかりになる</figcaption></figure>
<!-- /fig -->

<!-- fig:ai-text-detector-fpr-fig-short-texts.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-short-texts.svg" alt="誤判定は短い文に多い"><figcaption>文の長さ別の誤判定率。50〜99 語の短い文に偏っている</figcaption></figure>
<!-- /fig -->

HC3 の Reddit の人間の文は、ほぼすべてが `do n't` や `word .` のように、単語と記号の間に余計な空白が入った形で保存されています。ChatGPT の文にはありません。つまり**このデータでは、空白を見るだけで人間だとわかってしまいます**。普通の文章にはない手がかりなので、次の処理で直してから測り直しました。公平になるよう、AI の文にも同じ処理をかけています。

<pre><code class="language-python">def detok(t):
    &quot;&quot;&quot;Undo HC3&#x27;s token spacing (&quot;do n&#x27;t&quot;, &quot;word .&quot;), which is on human answers only. Applied to both classes.&quot;&quot;&quot;
    t = re.sub(r&quot;\s+(n&#x27;t|&#x27;s|&#x27;ve|&#x27;ll|&#x27;re|&#x27;m|&#x27;d)\b&quot;, r&quot;\1&quot;, t, flags=re.I)
    return re.sub(r&quot;\(\s+&quot;, &quot;(&quot;, re.sub(r&quot;\s+([.,!?;:)])&quot;, r&quot;\1&quot;, t))</code></pre>

<figure class="diagram"><img src="../../media/ai-text-detector-fpr-chart-spacing.svg" alt="軽量版の誤判定率。HC3 のままでは全体 0.04%、空白を直すと 0.97%。Reddit は 0.03% から 0.98% に増え、もともと崩れのない Wikipedia は 0.51% のまま"><figcaption>空白を直す前と後の、軽量版の誤判定率。もともと崩れのない Wikipedia の文は変わらない</figcaption></figure>

<pre><code>FALSE POSITIVES, HC3 human texts as published
  0.5                11 / 27,888  =  0.039%   95% CI 0.020-0.071%
  0.1% setting        5 / 27,888  =  0.018%   95% CI 0.006-0.042%
  0.01% setting       0 / 27,888  =  0.000%   95% CI 0.000-0.013%
FALSE POSITIVES, the same texts with token spacing repaired
  0.5               270 / 27,888  =  0.968%   95% CI 0.857-1.090%
  0.1% setting      129 / 27,888  =  0.463%   95% CI 0.386-0.549%
  0.01% setting      19 / 27,888  =  0.068%   95% CI 0.041-0.106%
DETECTED, early ChatGPT answers, spacing repaired the same way
  0.5               502 / 16,886  =  2.973%   95% CI 2.722-3.240%
  0.1% setting      259 / 16,886  =  1.534%   95% CI 1.354-1.731%
  0.01% setting      33 / 16,886  =  0.195%   95% CI 0.135-0.274%
false positives at 0.5, as published: reddit_eli5 8/27,302, wiki_csai 3/586
false positives at 0.5, repaired: reddit_eli5 267/27,302, wiki_csai 3/586
repaired, by words: 50-99 221/11,955, 100-149 32/6,628, 150-199 11/3,758, 200-249 4/2,398, 250-380 2/3,149
at 0.5 by overlap, repaired: trained 2/232, pool 2/792, partial 2/753, none 270/27,888
REPORT OK</code></pre>

- しきい値 0.5 の誤判定は、**11 件（0.04%）から 270 件（0.97%）へ、約 25 倍に増えました**。データをそのまま使っていたら、「公表値の 0.324% よりずっと良い」という逆の結論を書いていたところです。
- 直したあとの 0.97%（95% 信頼区間 0.86〜1.09%）は、公表値の約 3 倍です。0.01% 設定でも 0.068%（0.041〜0.106%）で、公表値の 0.016% を上回りました。
- ただし、作者の評価でも分野による差は大きく、同じ Reddit の質問回答だけなら公表値は 0.6% です。HC3 はほとんどが Reddit なので、公表値の全体平均より高めに出るのは不自然ではありません。
- 誤判定は短い文に偏っていました。50〜99 語では 11,955 件中 221 件（1.85%）、100 語以上では 15,933 件中 49 件（0.31%）です。

### 同じ 2,000 件で、軽量版と BERT 版を比べる

<figure class="diagram"><img src="../../media/ai-text-detector-fpr-chart-matched.svg" alt="同じ 2,000 件での比較。しきい値 0.5 の誤判定は軽量版 0.60%、BERT 版 0.27%。初期の ChatGPT の文の検出は軽量版 2.6%、BERT 版 38.8%"><figcaption>左が誤判定率、右が検出率。左右で目盛りの幅が違う。どちらも空白を直した文</figcaption></figure>

<pre><code>FALSE POSITIVES  same 1,500 human texts
  0.5            BoW:  0.60% (0.27-1.14)   BERT:  0.27% (0.07-0.68)  
  0.1% setting   BoW:  0.47% (0.19-0.96)   BERT:  0.27% (0.07-0.68)  
  0.01% setting  BoW:  0.07% (0.00-0.37)   BERT:  0.00% (0.00-0.25)  
DETECTED  same 500 early ChatGPT texts
  0.5            BoW:  2.60% (1.39-4.41)   BERT: 38.80% (34.51-43.23)  
  0.1% setting   BoW:  1.20% (0.44-2.59)   BERT: 33.40% (29.27-37.72)  
  0.01% setting  BoW:  0.20% (0.01-1.11)   BERT: 17.40% (14.18-21.01)  
AUC  BoW 0.7338   BERT 0.9829
COMPARE OK</code></pre>

| しきい値 | 誤判定: 軽量版 | 誤判定: BERT 版 | 検出: 軽量版 | 検出: BERT 版 |
|---|---|---|---|---|
| 0.5 | 9 件（0.60%） | 4 件（0.27%） | 13 件（2.6%） | 194 件（38.8%） |
| 0.1% 設定 | 7 件（0.47%） | 4 件（0.27%） | 6 件（1.2%） | 167 件（33.4%） |
| 0.01% 設定 | 1 件（0.07%） | 0 件（0.00%） | 1 件（0.2%） | 87 件（17.4%） |

- **誤判定は、どちらも 1% を下回りました。** BERT 版の 0.27% は、信頼区間が 0.07〜0.68% と広く、公表値の 0.110% と食い違うとは言えません。0.01% 設定は 0 件でしたが、1,500 件では「0.25% 以下らしい」までしか言えず、0.0095% という公表値は確かめられません。
- 軽量版と BERT 版の誤判定の差（9 件と 4 件）も、信頼区間が重なっていて、この件数では差があるとは言えません。
- BERT 版の誤判定 4 件は、すべて Wikipedia の用語説明でした（300 件中 4 件）。Reddit の 1,200 件では 0 件です。理由は調べていません。

### 初期の ChatGPT の文は、ほとんど見つからない

<!-- fig:ai-text-detector-fpr-fig-below-threshold.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-below-threshold.svg" alt="しきい値に届かない点"><figcaption>BERT 版の点数の分布。見逃した AI の文の多くは 0.1 未満</figcaption></figure>
<!-- /fig -->

<figure class="diagram"><img src="../../media/ai-text-detector-fpr-chart-generations.svg" alt="しきい値 0.5 の検出率。作者の AI 文では軽量版 96.2%、BERT 版 98.6%。初期の ChatGPT の文では軽量版 2.6%、BERT 版 38.8%"><figcaption>同じ検出器、同じしきい値でも、どの AI の文かで検出率が変わる</figcaption></figure>

いちばん意外だったのはここです。作者の AI の文なら 96% 以上を見つける検出器が、初期の ChatGPT の文では**軽量版で 2.6%、BERT 版でも 38.8%** しか見つけられませんでした。軽量版で 16,886 件全部を判定しても 2.97% で、件数が少ないせいではありません。

作者の学習データの AI 文は、最近のオープンウェイトモデル 7 系統で作られていて、初期の ChatGPT は入っていません。検出器が覚えたのは「AI の文」一般ではなく「学習に使った世代の AI の文」の癖だ、と考えると筋は通ります。ただし、HC3 は質問への短い回答ばかりで、題材や指示文も作者のデータと違います。世代の違いだけが原因かどうかは、分けて調べていません。

もう 1 つ、しきい値に頼らない見方もしました。人間の文と AI の文を 1 件ずつ取り出したとき、AI の文のほうに高い点が付く確率（AUC。0.5 なら当てずっぽう、1.0 なら完璧）です。

- 軽量版は 0.734、**BERT 版は 0.983** でした。BERT 版は、初期の ChatGPT の文にも人間の文より高い点を付けられています。ただ、点の真ん中（中央値）は人間の文が 0.00002、AI の文が 0.033 で、AI の文 500 件のうち 274 件は 0.1 にも届きません。しきい値の 0.5 は、この AI の文には高すぎたわけです。
- 試しに、この 1,500 件の人間の文で誤判定が 1%（15 件）になるところまでしきい値を下げると、BERT 版は 500 件中 306 件（61.2%）、軽量版は 25 件（5.0%）を見つけました。同じデータでしきい値を決めて測っているので、甘めの数字です。

### 時間とメモリ

<figure class="compare" data-labels="Before,After">
<div class="compare-before"><pre><code>$ python3 bench.py bow
Model: v3 (v0.3.1) | Words: 121
  [bow     ] P(AI) = 0.8282  -&gt; AI     (thr=0.6576)
CLI, 1 text     median   3.29 s   (min 3.27, max 3.34, n=5)
CLI peak memory median    617 MB  (min 617, max 617)
1 text, loaded  median    0.8 ms  (per-pass medians 0.8-0.8, n=100)
[exit 0 · 23.26 s]</code></pre></div>
<div class="compare-after"><pre><code>$ python3 bench.py neural
Model: v3 (v0.3.1) | Words: 121
  [neural  ] P(AI) = 0.8823  -&gt; AI     (thr=0.8739)
CLI, 1 text     median   7.26 s   (min 7.14, max 7.37, n=5)
CLI peak memory median   1890 MB  (min 1889, max 1891)
1 text, loaded  median  291.4 ms  (per-pass medians 287.5-294.7, n=100)
[exit 0 · 82.74 s]</code></pre></div>
<figcaption>1 件あたりの時間とメモリ。CLI は作者の predict.py を毎回起動し直した値、loaded はモデルをメモリに載せたままの値</figcaption>
</figure>

| 中央値 | 軽量版 | BERT 版 |
|---|---|---|
| CLI で 1 件（起動と読み込みを含む、5 回） | 3.29 秒 | 7.26 秒 |
| 最大メモリ（5 回） | 617 MB | 1,890 MB |
| 読み込み済みで 1 件（20 件 × 5 回） | 0.8 ミリ秒 | 291.4 ミリ秒 |

- 読み込み済みなら、軽量版は BERT 版の 300 倍以上速く判定できます。CLI で 1 件ずつ起動すると、かかる時間の大半は読み込みです。
- README は軽量版を「CPU で 0.5 秒未満」としていますが、この環境の CLI では 3.29 秒でした。CPU もファイルの置き場所も違うので、条件をそろえた比較ではありません。
- BERT 版は最大 1,890 MB を使い、2 GB の制限ぎりぎりでした。
- 計測に使った英文は、Claude が書いた 121 語の説明文です。どちらの検出器も既定の 0.1% 設定で「AI」と判定しましたが、1 件だけなので、2026 年の AI を見つけられる証拠にはなりません。

## 計測の方法と、数字が示すこと・示さないこと

<!-- fig:ai-text-detector-fpr-fig-what-numbers-mean.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-what-numbers-mean.svg" alt="数字が示すこと"><figcaption>この実験の数字が示すことと、示さないこと</figcaption></figure>
<!-- /fig -->

- **方法**: HC3 の 50〜380 語の回答を対象にしました。検出器は 50 語以上の文で学習していて、380 語までなら文を分割せずに判定するからです。文字の整え方としきい値は、作者のコードとモデルの付属データをそのまま使いました。
- **重なりの調べ方**: 記号と空白を無視した完全一致と、8 単語の並びの一致で調べました。言い換えや、同じ質問への別の回答までは見つけられません。
- **やり直し**: 最初の通し実行では、金融、医療、open_qa の文も使っていました。あとでライセンスがはっきりしないとわかったので結果を捨て、2 分野だけで最初からやり直しています。載せた数字は、断りのない限り、やり直した回のものです。
- **示すこと**: 作者の公表値は、作者のデータで正確に再現する。別に集められた人間の文でも、誤判定は 1% を下回る。ただし軽量版は、公表値の全体平均より誤判定が多かった。学習に使っていない世代の AI の文では、検出率が大きく下がることがある。
- **示さないこと**: 2026 年の AI の文をどれだけ見つけられるかはわかりません。英語以外の文、50 語未満の文、人間が書いて AI が直した文、母語でない英語で書かれた文も試していません。空白を直さないままの文を BERT 版に渡した場合も測っていません。空白を直す処理は簡単な正規表現なので、元の投稿と完全に同じ形に戻ったとも言えません。
- **使い方について**: 誤判定が 1% なら、人間が書いた 1,000 件のうち 10 件ほどが「AI」と言われます。点数だけで誰かの文章を AI だと決めつける根拠にはなりません。作者も README で、点数を「誰が書いたかの唯一の証拠」にしないよう書いています。

## まとめ

<!-- fig:ai-text-detector-fpr-fig-wrap-up.svg -->
<figure class="diagram"><img src="../../media/ai-text-detector-fpr-fig-wrap-up.svg" alt="まとめ"><figcaption>検出器の数字を読むときに確かめたい 3 つのこと</figcaption></figure>
<!-- /fig -->

- Wizard Boxer v0.3.1 の軽量版の公表値は、作者のデータで 1 件の違いもなく再現しました。
- 作者が選んでいない人間の文での誤判定は、しきい値 0.5 で、軽量版が 27,888 件中 270 件（0.97%）、BERT 版が 1,500 件中 4 件（0.27%）でした。
- 評価データの空白の崩れを直す前は、軽量版の誤判定が 0.04% に見えていました。検出器を評価するときは、データの作られ方の癖が答えを教えていないかを先に確かめる必要があります。
- 初期の ChatGPT の文は、軽量版が 2.6%、BERT 版が 38.8% しか見つけられませんでした。「検出率 96%」は、どの AI の文で測ったかとセットで読む数字です。
- 軽量版は速くて小さいかわりに、学習していない世代の AI の文には、ほぼ役に立ちませんでした。

## 再現方法

```sh
uv run digest term ai-text-detector-fpr   # 取得（ネットワークあり、2 GB 未満）→ 判定（ネットワークなし、約 16 分）→ 録画 → グラフ
python3 experiments/ai-text-detector-fpr/posthoc.py .cache/term/ai-text-detector-fpr sandbox/out/ai-text-detector-fpr/results   # 誤判定 1% に合わせたときの検出数、点数の分布
cat sandbox/out/ai-text-detector-fpr/results/summary.json   # すべての件数、割合、信頼区間
```

取得するファイルの版とハッシュは `experiments/ai-text-detector-fpr/fetch.sh`、評価用の文の選び方は `prepare.py`、判定は `score.py`、集計は `report.py` にあります。

解説動画の音声は VOICEVOX:ずんだもん を使っています。
