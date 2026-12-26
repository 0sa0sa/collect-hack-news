/* Minimal stand-ins for the glibc-internal helpers used by glibc's
 * CORE-MATH-derived s_cbrt.c / s_cbrtf.c, so they build as plain C.
 * Only used when the sources come from glibc's git (fallback path). */
#pragma once
#include <stdint.h>
#include <string.h>
#ifndef __glibc_unlikely
#define __glibc_unlikely(c) __builtin_expect(!!(c), 0)
#define __glibc_likely(c) __builtin_expect(!!(c), 1)
#endif
#define BIT_WIDTH 64
#define MANTISSA_WIDTH 52
#define EXPONENT_WIDTH 11
#define EXPONENT_BIAS 1023
#define MANTISSA_MASK ((UINT64_C(1) << MANTISSA_WIDTH) - 1)
#define SIGN_MASK (UINT64_C(1) << 63)
#define EXP_MANT_MASK (~SIGN_MASK)
static inline uint64_t asuint64(double d) { uint64_t u; memcpy(&u, &d, 8); return u; }
static inline double asdouble(uint64_t u) { double d; memcpy(&d, &u, 8); return d; }
static inline uint32_t asuint(float f) { uint32_t u; memcpy(&u, &f, 4); return u; }
static inline uint64_t get_mantissa(uint64_t x) { return x & MANTISSA_MASK; }
#define stdc_leading_zeros(x) __builtin_clzll(x)
