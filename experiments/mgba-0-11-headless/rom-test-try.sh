#!/usr/bin/env bash
# 0.10.5's headless tool, mgba-rom-test: what can it do with an interactive ROM?
source "$(dirname "$0")/env.sh"
T=$C/build/0.10.5/obj/test/mgba-rom-test
echo "--- mgba-rom-test (0.10.5) options:"
$T --help 2>&1 | sed -n '/Additional options/,$p'
n=$($T --help 2>&1 | grep -c -- '--script' || true)
echo "--- '--script' in help: $n"
echo "--- run the suite for 5 s:"
timeout 5 $T "$ROM" >/tmp/romtest.out 2>&1; code=$?
echo "exit $code (124 = killed by timeout), $(grep -c 'BEGIN:' /tmp/romtest.out) suites started"
[ "$code" = 124 ] && [ "$n" = 0 ] && echo "=> no button input: the suite waits at its menu forever"
