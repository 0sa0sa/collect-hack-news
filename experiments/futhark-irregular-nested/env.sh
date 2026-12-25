#!/usr/bin/env bash
# What runs where: the compiler binary, the C compiler it calls, and the CPUs.
futhark=$1
"$futhark" --version | head -1
python3 -c 'import sys; m = open(sys.argv[1], "rb").read(20)[18]; print("compiler binary: ELF", {0x3e: "x86-64", 0xb7: "aarch64"}.get(m, hex(m)))' "$(dirname "$futhark")/bin/futhark"
echo "C compiler: $(gcc --version | head -1)"
echo "machine: $(uname -m)  nproc: $(nproc)  cgroup cpu.max: $(cat /sys/fs/cgroup/cpu.max)"
