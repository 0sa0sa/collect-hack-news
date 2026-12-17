#!/usr/bin/env bash
# The only phase with network. Every file is pinned by commit/revision and checked by SHA-256.
set -euo pipefail
C=/work/cache; mkdir -p $C/{wb,models/v0.3.1,tok/answerdotai/ModernBERT-base,hc3,pool}
get() { # url dest sha256
  if ! echo "$3  $2" | sha256sum -c --status 2>/dev/null; then curl -fsSL --retry 3 "$1" -o "$2"; fi
  echo "$3  $2" | sha256sum -c --quiet && echo "ok $(basename "$2")"
}
GH=https://github.com/benjamin-recht/wizard-boxer/releases/download/v0.3.1
get https://raw.githubusercontent.com/benjamin-recht/wizard-boxer/5558cb86128446937cf6598e227ea4d23d478eb6/standalone/predict.py $C/wb/predict.py 25fc97aee577cb24b631adf358c37ebe59886f105b719b110cecd1cca091dd2b
get $GH/v3_r1_bow.joblib       $C/models/v0.3.1/v3_r1_bow.joblib       85ad46cb66fbc3cfad0ab6621d52c327cf7075da9c0e3b154835efaa19306ee0
get $GH/v3_r1_bow_meta.json    $C/models/v0.3.1/v3_r1_bow_meta.json    0ab16ee4cc5dd9818e34b7ae68f4ea65591fe1687b0e89bd4ebcdb53c2505056
get $GH/v3_r1_ft.safetensors   $C/models/v0.3.1/v3_r1_ft.safetensors   d742099349c81376f05446a8c0166256f52ec8e96ebdc3188cb351959a38d17c
get $GH/v3_r1_ft_meta.json     $C/models/v0.3.1/v3_r1_ft_meta.json     c89bc2adbd2d1e010b379182e3d33b709882b49d337b109411e68d2a19b69e75
MB=https://huggingface.co/answerdotai/ModernBERT-base/resolve/8949b909ec900327062f0ebf497f51aef5e6f0c8
get $MB/config.json $C/tok/answerdotai/ModernBERT-base/config.json 1609d59e627c33eaed524b4f01e546d42e84190a079a5a5ded84b212c41c324f
get $MB/tokenizer.json $C/tok/answerdotai/ModernBERT-base/tokenizer.json 9fd55248d51d33976b324fc11592e28071da7d41e0e9401dfb7082e30574b7b1
get $MB/tokenizer_config.json $C/tok/answerdotai/ModernBERT-base/tokenizer_config.json 3cd2017ff46d0a527e5d39cae39272eccfa1f19bb9f89b05d166aab2e38354e2
get $MB/special_tokens_map.json $C/tok/answerdotai/ModernBERT-base/special_tokens_map.json ea97ecdbcc73713039d8d64dbb05e3689495c96657fbd9a18f5bed381be81049
# HC3 (CC BY-SA 4.0 or the stricter licence of each source): English file only, as data; its loader script is not used.
get https://huggingface.co/datasets/Hello-SimpleAI/HC3/resolve/4d0ff18143b5a7e1b1e79beb540c04549d1e59d3/all.jsonl $C/hc3/all.jsonl ee231f82283d754050a4dc58ecf9331afaf5daea7283c6da0b096ed0fb2774cf
# The detector's published human text (train / mined negatives / dev / mining / golden), used only to look for overlap with HC3.
WB=https://huggingface.co/datasets/brecht18/wizard-boxer-data/resolve/596ac5a976ba90e55f71e1e59148da84e8df738b
get $WB/splits_v2/train.parquet  $C/pool/train.parquet  80453edbe4d79ff670d5ba065fd5e235868032c8ade27c90865ccc5a925de637
get $WB/splits_v2/dev.parquet    $C/pool/dev.parquet    fe2dd676ee13d3b122d05885de440aa0348dee4d2eb81e63556c998c172f5b09
get $WB/splits_v2/golden.parquet $C/pool/golden.parquet 0754a48f961a55506a11331e3c26ce482366ea2b9c1eea88eb5f62430f402c98
get $WB/splits_v2/mining.parquet $C/pool/mining.parquet cc8a534015a44ea7f07a6af187920c0f098f82c6d07ed654f53a4ec0b7569d6c
get $WB/mirrors_v2/round1_mined_human.parquet $C/pool/mined1.parquet 24813eb61f83abf08d63d9df63cf3c2879a7f470b79062e166c531dcb18f9e6d
get $WB/mirrors_v2/round2_mined_human.parquet $C/pool/mined2.parquet 7b27a95f59b5cb85338001f34505a98f8843f33bb1fd28c37ede61113f01d095
get $WB/mirrors_v2/v3_r1_mined_human.parquet  $C/pool/mined3.parquet 30107725fe06ccf89305eaa28fe8014cab69844d7dae50bc1ceadb2ec3d6a9f2
# Their held-out AI text (open-weight models the detector never trained on): the positive control.
get $WB/mirrors_v2/heldout_fresh.parquet $C/pool/heldout_fresh.parquet 04b5669ee9f757175bc24025ccec1e0b3b83da6f140b5ab05d80f5d3c11a3d3a
get $WB/mirrors_v2/heldout_cont.parquet  $C/pool/heldout_cont.parquet  dc111fe81b94db8f213c6f68467ec07f15bf93b13eecff9669c837a6188a29b0
# Wheels only (no setup.py runs), hashes from requirements.txt.
if ! cmp -s requirements.txt $C/py/.requirements.txt; then
  rm -rf $C/py
  pip install -q --no-cache-dir --disable-pip-version-check --only-binary :all: --require-hashes --no-deps --target $C/py -r requirements.txt
  cp requirements.txt $C/py/.requirements.txt
fi
du -sh $C | cut -f1
