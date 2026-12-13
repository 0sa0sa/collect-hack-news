#!/usr/bin/env bash
# Pack the standard's offline test vector (a/b = "x"*16385, a.txt = "hello",
# root "golden") with each tool and compare with the published infohashes.
want_btih=d43217e5af66216a8e48ce8c10d05fd9d2aa1909
want_btmh=d32a8c1e6387e894af6f1edea849b007500cd690e549a847f52abc1355b2df98
echo "spec  btih $want_btih"
echo "      btmh $want_btmh"
fail=0
for tool in "$@"; do
  out=$("$tool" --golden)
  btih=$(awk '$1 == "btih" {print $2}' <<<"$out")
  btmh=$(awk '$1 == "btmh" {print $2}' <<<"$out")
  if [ "$btih" = "$want_btih" ] && [ "$btmh" = "$want_btmh" ]; then
    printf '\e[32mPASS\e[0m  %-8s btih %s\n' "$(basename "$tool")" "$btih"
  else
    printf '\e[31mFAIL\e[0m  %-8s btih %s  btmh %.16s...\n' "$(basename "$tool")" "$btih" "$btmh"
    fail=1
  fi
done
exit $fail
