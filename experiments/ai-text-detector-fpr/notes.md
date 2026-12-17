# ai-text-detector-fpr: notes

Source item: "The Five Boxing Wizards Jump Quickly (open source AI writing detection)" (argmin.net, HN 50865383).
Wizard Boxer v0.3.1, commit 5558cb86128446937cf6598e227ea4d23d478eb6 (MIT; the BERT weights derive from ModernBERT-base, Apache-2.0).

## Security and data review

- Read `standalone/predict.py`, `01_build_pool.py`, `03`/`04`/`06` before running. predict.py only downloads from its own
  GitHub release with SHA-256 checks; here every file is placed in advance and all steps run `--network none`.
- The BoW model is a joblib pickle, which can run code when loaded. `scan_pickle.py` walks the opcodes without loading and
  fails on any import outside 10 scikit-learn/numpy/joblib names. 9 were found. It was then loaded only in the sandbox.
- The BERT weights are safetensors (numbers only).
- Wheels only, `--require-hashes`, no setup.py. Datasets pinned by revision and SHA-256. HC3's own loader script (HC3.py) is not used.
- HC3 licence: CC BY-SA 4.0 or the stricter licence of each source. Its copyright table lists finance and medicine as "Unknown" and
  open_qa as a custom licence, so only reddit_eli5 (listed as BSD; the ELI5 repository's licence speaks of software, not of the
  posts) and wiki_csai (CC BY-SA) are used. No text is printed, quoted or stored outside .cache.
- The authors' data (brecht18/wizard-boxer-data, per-source licences) is read only to find overlap and to run the control.

## Question

Do the published false-positive rates hold on human text the authors did not choose, and what does each detector do with AI
text from a model generation it was not trained on?

## Method

- HC3 human and ChatGPT answers, 50-380 words (the detector was trained on 50+ words; up to 380 words predict.py uses one window).
- Overlap: normalised exact match, and any shared 8-word run (candidate sampled every 8 words, pool at every offset), against the
  authors' train + mined negatives, dev, mining and golden files (732,215 documents). Anything that overlaps is excluded from
  the headline rates. "trained" = in the train or mined files; not all of those were necessarily used in the 69,265 pairs.
- HC3's Reddit human text has token spacing ("do n't", "word ."); the ChatGPT text does not. `detok` repairs it, applied to both classes.
- Control: the authors' own held-out data must give the authors' own counts.
- BoW: every usable text. BERT: 1,500 human + 500 AI, same mix of source and length (5 length bins), because it needs ~0.28 s per text.
- Intervals: Clopper-Pearson 95%, not the bootstrap the triage suggested: with 0 errors every bootstrap resample has 0 errors too.
- Thresholds: the three saved in the released metadata (0.5; "fpr_0.001"; "fpr_0.0001").

## Results (sandbox/out/ai-text-detector-fpr/results/summary.json)

| | 0.5 | 0.1% setting | 0.01% setting |
|---|---|---|---|
| BoW, human, HC3 as published (n=27,888) | 11 = 0.039% | 5 = 0.018% | 0 |
| BoW, human, spacing repaired (n=27,888) | 270 = 0.968% (0.857-1.090) | 129 = 0.463% | 19 = 0.068% (0.041-0.106) |
| BoW, early ChatGPT (n=16,886) | 502 = 2.973% | 259 = 1.534% | 33 = 0.195% |
| BoW, matched human (n=1,500) | 9 = 0.60% | 7 = 0.47% | 1 = 0.07% |
| BERT, matched human (n=1,500) | 4 = 0.27% (0.07-0.68) | 4 = 0.27% | 0 (0-0.25) |
| BoW, matched AI (n=500) | 13 = 2.6% | 6 = 1.2% | 1 = 0.2% |
| BERT, matched AI (n=500) | 194 = 38.8% (34.5-43.2) | 167 = 33.4% | 87 = 17.4% |

- Control: BoW on the authors' held-out AI text 940/919/837 of 977, identical to the published counts; on every 5th golden text
  62/23/1 of 21,065. All 105,322 golden texts (separate run, trial-full-golden.log): 341/142/17, identical to the published counts.
  BERT harness vs the original function: largest difference 0.0 on 16 texts; 98/98 of a held-out AI sample at 0.5.
- AUC on the matched set: BoW 0.734, BERT 0.983. With a threshold picked on the same 1,500 human texts for 1% false positives:
  BoW finds 25/500, BERT 306/500 (posthoc.json; optimistic, same texts).
- CLI, one text: 3.29 s / 617 MB (BoW), 7.26 s / 1,890 MB (BERT). Model in memory: 0.8 ms vs 291.4 ms per text.

## Caveats

- Says nothing about 2026 models. The AI text is ChatGPT as of HC3's release in January 2023.
- BERT on the un-repaired text was not run, so the spacing effect is shown for BoW only.
- The repair is a few regular expressions; some original spacing may still differ.
- BERT's 4 false positives are all in the Wikipedia part (4/300); none in Reddit (0/1,200). Cause not examined.
- An earlier complete run also used finance, medicine and open_qa. It was thrown away when their licences turned out to be unclear.
