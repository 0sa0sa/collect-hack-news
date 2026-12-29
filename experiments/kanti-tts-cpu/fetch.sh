#!/usr/bin/env bash
# Network phase (the only one). Everything is pinned by commit, revision or sha256; nothing fetched
# here is run during the fetch except `dpkg-deb -x` and `tar -x` (unpacking).
#   1. Kanti Tiny (Apache-2.0), the official repo linked from kantiai.com, at one commit; its own
#      SHA256SUMS file is checked too.
#   2. espeak-ng 1.51 from Ubuntu 24.04 (the image's own distribution), arm64 .debs by sha256,
#      unpacked without root.
#   3. Python wheels (piper-tts 1.9.3, faster-whisper 1.2.1 and their dependencies) by sha256.
#   4. Piper's en_US lessac "low" voice and Whisper tiny.en / base.en (CTranslate2 format) from
#      Hugging Face at fixed revisions, by sha256.
#   5. openai-whisper's source archive (MIT), only to read its English text normalizer (used for
#      the word error rate); its setup.py is never run.
set -euo pipefail
C=/work/cache
ARCH=$(dpkg --print-architecture)
[ "$ARCH" = arm64 ] || { echo "only arm64 checksums are pinned (got $ARCH)"; exit 1; }
get() { # url dest sha256
  mkdir -p "$(dirname "$2")"
  if ! echo "$3  $2" | sha256sum -c --status 2>/dev/null; then curl -fsSL --retry 3 "$1" -o "$2.part" && mv "$2.part" "$2"; fi
  echo "$3  $2" | sha256sum -c --quiet && echo "ok $(basename "$2")"
}

# 1. Kanti Tiny
KANTI=e451882c6bf0efe8b6c698e9820cdea91f7a0465   # main, 2026-12-29 "read version numbers such as 1.2.3 in full"
if [ ! -d $C/kanti-git ]; then
  git clone -q --no-checkout https://github.com/kantiai/kanti-tts $C/kanti-git.tmp
  mv $C/kanti-git.tmp $C/kanti-git
fi
test "$(git -C $C/kanti-git rev-parse "$KANTI^{commit}")" = $KANTI
rm -rf $C/kanti && mkdir -p $C/kanti
git -C $C/kanti-git archive $KANTI | tar -x -C $C/kanti
(cd $C/kanti && sha256sum -c --quiet SHA256SUMS) && echo "kanti $KANTI: SHA256SUMS ok"

# 2. espeak-ng 1.51+dfsg-12build1 (Ubuntu noble, arm64). libpcaudio0 needs libasound2 and libpulse0,
#    both already in the image.
U=http://ports.ubuntu.com/ubuntu-ports/pool
debs=(
  "universe/e/espeak-ng/espeak-ng_1.51+dfsg-12build1_arm64.deb cc35c142bb68fd3f0027c729ec645e4b8ef3470edae42140acb1f1dbdee8a818"
  "main/e/espeak-ng/libespeak-ng1_1.51+dfsg-12build1_arm64.deb 1f9e54477fa0388f9dd6613862242ac653acc86476c5d9c1d0624bb1bc53c7dd"
  "main/e/espeak-ng/espeak-ng-data_1.51+dfsg-12build1_arm64.deb bad0a11bafb8fe969b14e39fe360fafcbee051587a8139cc0a00f2dc5cc9eb1b"
  "main/e/espeak-ng/libespeak-ng-dev_1.51+dfsg-12build1_arm64.deb 6c51fa19289d2dfff586d18e37e4dddb34c5a469f32e5ae953fcbd43ff4329ab"
  "main/p/pcaudiolib/libpcaudio0_1.2-2build3_arm64.deb ba286cfae87d888f71988edd8e2a2f14c2582d92af67113edf966e19eb8bea6d"
  "main/s/sonic/libsonic0_0.2.0-13build1_arm64.deb 10b4c5c97005c0dea0932b3382435f9aea3859d7e77f1b727906389db21c61c3"
)
if [ ! -x $C/espeak/usr/bin/espeak-ng ]; then
  rm -rf $C/espeak.tmp && mkdir -p $C/espeak.tmp $C/debs
  for e in "${debs[@]}"; do
    set -- $e; f=$C/debs/$(basename "$1")
    get "$U/$1" "$f" "$2"
    dpkg-deb -f "$f" Package Version | paste -sd' '
    dpkg-deb -x "$f" $C/espeak.tmp
  done
  mv $C/espeak.tmp $C/espeak
fi

# 3. Python wheels
if ! cmp -s requirements.txt $C/py/.requirements.txt; then
  rm -rf $C/py
  pip install -q --no-cache-dir --disable-pip-version-check --only-binary :all: --require-hashes --no-deps --target $C/py -r requirements.txt
  cp requirements.txt $C/py/.requirements.txt
fi
ls $C/py | grep -E '^(piper_tts|faster_whisper|onnxruntime|ctranslate2)-.*dist-info'

# 4. Models
PV=https://huggingface.co/rhasspy/piper-voices/resolve/b35e8d70c72a6e090b48d2886a80bce91d8a9593/en/en_US/lessac/low
get $PV/en_US-lessac-low.onnx      $C/models/piper/en_US-lessac-low.onnx      f7d01dde371555732c4c314111ac79672b1a5ce2fc19266ab42178fd8df7f375
get $PV/en_US-lessac-low.onnx.json $C/models/piper/en_US-lessac-low.onnx.json 45754dfdebb3b8661c3fc564713772deec6e064feeb5b4e9594857dc7305193a
get $PV/MODEL_CARD                 $C/models/piper/MODEL_CARD                 f4f5b5ab354ab71dd2c71b571bcd0879b259ddfabaa5169b968a60427d0b73f3
for m in "tiny.en 0d3d19a32d3338f10357c0889762bd8d64bbdeba 1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a" \
         "base.en 3d3d5dee26484f91867d81cb899cfcf72b96be6c 2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"; do
  set -- $m
  W=https://huggingface.co/Systran/faster-whisper-$1/resolve/$2
  get $W/model.bin $C/models/whisper-$1/model.bin $3
done
get https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/0d3d19a32d3338f10357c0889762bd8d64bbdeba/config.json    $C/models/whisper-tiny.en/config.json    14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5
get https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/0d3d19a32d3338f10357c0889762bd8d64bbdeba/tokenizer.json $C/models/whisper-tiny.en/tokenizer.json 929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df
get https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/0d3d19a32d3338f10357c0889762bd8d64bbdeba/vocabulary.txt $C/models/whisper-tiny.en/vocabulary.txt ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf
get https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/config.json    $C/models/whisper-base.en/config.json    f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb
get https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/tokenizer.json $C/models/whisper-base.en/tokenizer.json 929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df
get https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/vocabulary.txt $C/models/whisper-base.en/vocabulary.txt ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf

# 5. openai-whisper source (MIT): only whisper/normalizers/ and LICENSE are kept
get https://files.pythonhosted.org/packages/source/o/openai-whisper/openai_whisper-20250625.tar.gz $C/debs/openai_whisper-20250625.tar.gz 37a91a3921809d9f44748ffc73c0a55c9f366c85a3ef5c2ae0cc09540432eb96
rm -rf $C/norm && mkdir -p $C/norm
tar -xzf $C/debs/openai_whisper-20250625.tar.gz -C $C/norm --strip-components=2 openai_whisper-20250625/whisper/normalizers
tar -xzf $C/debs/openai_whisper-20250625.tar.gz -C $C/norm --strip-components=1 openai_whisper-20250625/LICENSE
ls $C/norm
du -sh $C | cut -f1
