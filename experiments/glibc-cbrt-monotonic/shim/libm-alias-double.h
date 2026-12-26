#pragma once
/* rename glibc symbols to cr_* so they do not clash with libm */
#define libm_alias_double(a, b)
