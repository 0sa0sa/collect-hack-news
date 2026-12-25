# Paths shared by the steps. /work/cache holds what [fetch] downloaded; builds land there too.
C=/work/cache/m
ROM=/work/cache/rom/suite.gba
NM=$C/devkitpro/devkitARM/bin/arm-none-eabi-nm
export SUITE_TEXTGRID=0x$($NM /work/cache/rom/suite.elf 2>/dev/null | awk '$3=="textGrid"{print $1}')
