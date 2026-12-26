/* cbrtlab: one harness, two cube roots.
 *
 * Built twice from the same source:
 *   -DIMPL_GLIBC     f = glibc libm cbrt / cbrtf          (before)
 *   -DIMPL_COREMATH  f = CORE-MATH cr_cbrt / cr_cbrtf     (after)
 * The function is always called through a volatile pointer, so the compiler
 * cannot fold or inline either one.
 *
 *   cbrtlab sanity
 *   cbrtlab mono  <out.json> <runs> <len> core|wide   adjacent-double scan
 *   cbrtlab ulp   <out.json> <n_core> <n_wide>         error vs MPFR (200 bits)
 *   cbrtlab bench <out.json> <runs> <calls>            ns per call, warm-up first
 *   cbrtlab f32   <out.json>                           every non-negative finite float
 *   cbrtlab trace <out.json> <half>                    outputs around the article's pair
 */
#define _GNU_SOURCE
#include <gnu/libc-version.h>
#include <math.h>
#include <mpfr.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#if defined(IMPL_GLIBC)
#define IMPL "glibc"
static double (*volatile f)(double) = cbrt;
static float (*volatile ff)(float) = cbrtf;
#elif defined(IMPL_COREMATH)
#define IMPL "core-math"
double cr_cbrt(double);
float cr_cbrtf(float);
static double (*volatile f)(double) = cr_cbrt;
static float (*volatile ff)(float) = cr_cbrtf;
#else
#error "define IMPL_GLIBC or IMPL_COREMATH"
#endif

static double ident(double x) { return x; }
static double (*volatile fid)(double) = ident;

/* ---- helpers ---- */

static uint64_t rng = 0x9e3779b97f4a7c15ull;
static uint64_t next64(void) { /* splitmix64 */
  uint64_t z = (rng += 0x9e3779b97f4a7c15ull);
  z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull;
  z = (z ^ (z >> 27)) * 0x94d049bb133111ebull;
  return z ^ (z >> 31);
}
static double from_bits(uint64_t b) { double d; memcpy(&d, &b, 8); return d; }
static uint64_t bits(double d) { uint64_t b; memcpy(&b, &d, 8); return b; }
static float from_bits32(uint32_t b) { float d; memcpy(&d, &b, 4); return d; }
static uint32_t bits32(float d) { uint32_t b; memcpy(&b, &d, 4); return b; }

/* uniform over the bit patterns of [1, 8): three binades, one full period of
 * cbrt (cbrt(8x) = 2 cbrt(x)) */
static double rand_core(void) {
  uint64_t e = 1023 + next64() % 3, m = next64() >> 12;
  return from_bits(e << 52 | m);
}
/* uniform over exponents of every positive finite double, subnormals included */
static double rand_wide(void) {
  uint64_t e = next64() % 2047, m = next64() >> 12; /* e = 0: subnormal */
  if (e == 0 && m == 0) m = 1;
  return from_bits(e << 52 | m);
}

static double now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec * 1e-9;
}

static mpfr_t R, R53, D, U;
static void mp_init(void) {
  mpfr_init2(R, 200); mpfr_init2(R53, 53); mpfr_init2(D, 200); mpfr_init2(U, 200);
}
/* |y - cbrt(x)| in ulps of the correctly rounded result; *cr = y is correctly rounded */
static double ulp_err(double x, double y, int *cr) {
  mpfr_set_d(D, x, MPFR_RNDN);
  mpfr_cbrt(R, D, MPFR_RNDN);              /* 200-bit reference */
  mpfr_cbrt(R53, D, MPFR_RNDN);            /* correctly rounded double */
  *cr = mpfr_get_d(R53, MPFR_RNDN) == y;
  mpfr_set_d(D, y, MPFR_RNDN);
  mpfr_sub(D, D, R, MPFR_RNDN);
  mpfr_abs(D, D, MPFR_RNDN);
  mpfr_set_ui_2exp(U, 1, mpfr_get_exp(R53) - 53, MPFR_RNDN);
  mpfr_div(D, D, U, MPFR_RNDN);
  return mpfr_get_d(D, MPFR_RNDU);
}

static int cmp_d(const void *a, const void *b) {
  double x = *(const double *)a, y = *(const double *)b;
  return (x > y) - (x < y);
}

static FILE *open_out(const char *path) {
  FILE *o = fopen(path, "w");
  if (!o) { perror(path); exit(2); }
  return o;
}

/* ---- sanity: wrong function, wrong library or wrong reference fails here ---- */

static int fails = 0;
static void check(int ok, const char *what) {
  printf("  %-44s %s\n", what, ok ? "ok" : "FAIL");
  fails += !ok;
}

static int cmd_sanity(void) {
  mp_init();
  printf("impl=%s glibc=%s mpfr=%s\n", IMPL, gnu_get_libc_version(), mpfr_get_version());
  /* exact cubes: reported, not required (glibc does not promise them) */
  const double cubes[][2] = {{27.0, 3.0}, {-8.0, -2.0}, {1.0, 1.0}, {1000.0, 10.0}, {0x1p-1074, 0x1p-358}, {0.125, 0.5}};
  int exact = 0;
  for (int i = 0; i < 6; i++) {
    double y = f(cubes[i][0]);
    exact += y == cubes[i][1];
    printf("  cbrt(%-10g) = %-22.17g %s\n", cubes[i][0], y, y == cubes[i][1] ? "exact" : "NOT exact");
  }
  printf("  exact cubes returned exactly: %d of 6\n", exact);
  check(f(0.0) == 0.0 && !signbit(f(0.0)) && signbit(f(-0.0)), "cbrt(+-0) keeps the sign");
  check(isinf(f(INFINITY)) && isnan(f(NAN)), "cbrt(inf), cbrt(nan)");
  check(ff(27.0f) == 3.0f && ff(-0.125f) == -0.5f, "cbrtf(27) == 3, cbrtf(-0.125) == -0.5");
  int cr; double e = ulp_err(27.0, 3.0, &cr);
  check(cr && e == 0.0, "MPFR reference: cbrt(27) is exactly 3");
  double worst = 0;
  for (int i = 0; i < 100000; i++) {
    double x = i & 1 ? rand_core() : rand_wide();
    double ei = ulp_err(x, f(x), &cr);
    if (ei > worst) worst = ei;
  }
  for (int i = 0; i < 6; i++) {
    double ei = ulp_err(cubes[i][0], f(cubes[i][0]), &cr);
    if (ei > worst) worst = ei;
  }
  printf("  worst error on the cubes and 100000 random inputs: %.4f ulp\n", worst);
  check(worst <= 4.0, "every result within 4 ulp of MPFR (fail-loud threshold)");
  /* the pair from the article */
  double d1 = strtod("3812728.8723485488", 0), d2 = strtod("3812728.8723485493", 0);
  double c1 = f(d1), c2 = f(d2);
  printf("  d1 = %.17g (%a)\n  d2 = %.17g (%a)  next double: %s\n", d1, d1, d2, d2,
         bits(d2) == bits(d1) + 1 ? "yes" : "no");
  printf("  cbrt(d1) = %.17g (%a)\n  cbrt(d2) = %.17g (%a)\n", c1, c1, c2, c2);
  check(bits(d2) == bits(d1) + 1 && d1 > 3.8e6, "article's d1, d2 are adjacent doubles");
  printf("  d1 < d2: %d   cbrt(d1) <= cbrt(d2): %d   -> %s\n", d1 < d2, c1 <= c2,
         c1 <= c2 ? "monotonic here" : "NOT MONOTONIC");
  puts(fails ? "SANITY FAIL" : "SANITY OK");
  return fails ? 1 : 0;
}

/* ---- mono: count adjacent pairs x < nextup(x) with f(nextup(x)) < f(x) ---- */

static int cmd_mono(const char *out, long runs, long len, const char *range) {
  mp_init();
  int wide = strcmp(range, "wide") == 0;
  rng = wide ? 0x5eed0002 : 0x5eed0001;
  long pairs = 0, viol = 0, ties = 0;
  enum { KEEP = 12 };
  double ex[KEEP][4], exerr[KEEP][2];
  int nex = 0;
  double t0 = now();
  for (long r = 0; r <= runs; r++) {
    /* run `runs` (the extra last one) is centred on the article's pair */
    uint64_t b = r < runs ? bits(wide ? rand_wide() : rand_core())
                          : bits(strtod("3812728.8723485488", 0)) - len / 2;
    double x = from_bits(b), y = f(x);
    for (long i = 0; i < len; i++) {
      double x2 = from_bits(++b), y2 = f(x2);
      if (!isfinite(x2)) break;
      pairs++;
      if (y2 < y) {
        if (nex < KEEP) {
          int cr;
          ex[nex][0] = x; ex[nex][1] = x2; ex[nex][2] = y; ex[nex][3] = y2;
          exerr[nex][0] = ulp_err(x, y, &cr); exerr[nex][1] = ulp_err(x2, y2, &cr);
          nex++;
        }
        viol++;
      } else if (y2 == y) ties++;
      x = x2; y = y2;
    }
  }
  double secs = now() - t0;
  long want = (runs + 1) * len;
  printf("impl=%s range=%s pairs=%ld (expected %ld) ties=%ld violations=%ld (%.3g per million pairs) %.1f s\n",
         IMPL, range, pairs, want, ties, viol, viol * 1e6 / pairs, secs);
  for (int i = 0; i < nex && i < 4; i++)
    printf("  x=%a -> %a   cbrt: %a > %a\n", ex[i][0], ex[i][1], ex[i][2], ex[i][3]);
  /* workload check: every pair scanned (wide runs may stop at infinity) and
   * cbrt squeezes several inputs onto one output, so many pairs are ties */
  int ok = wide ? pairs > want * 0.99 : (pairs == want && ties > pairs / 10);
  FILE *o = open_out(out);
  fprintf(o, "{\"impl\":\"%s\",\"range\":\"%s\",\"runs\":%ld,\"run_len\":%ld,\"pairs\":%ld,"
             "\"ties\":%ld,\"violations\":%ld,\"per_million\":%.6g,\"seconds\":%.3f,\"examples\":[",
          IMPL, range, runs + 1, len, pairs, ties, viol, viol * 1e6 / pairs, secs);
  for (int i = 0; i < nex; i++)
    fprintf(o, "%s{\"x1\":\"%a\",\"x2\":\"%a\",\"x1_dec\":\"%.17g\",\"x2_dec\":\"%.17g\",\"y1\":\"%a\",\"y2\":\"%a\","
               "\"y1_dec\":\"%.17g\",\"y2_dec\":\"%.17g\",\"err1_ulp\":%.4f,\"err2_ulp\":%.4f}",
            i ? "," : "", ex[i][0], ex[i][1], ex[i][0], ex[i][1], ex[i][2], ex[i][3], ex[i][2], ex[i][3],
            exerr[i][0], exerr[i][1]);
  fprintf(o, "]}\n");
  fclose(o);
  if (!ok) { puts("WORKLOAD CHECK FAILED"); return 1; }
  puts("workload check ok");
  return 0;
}

/* ---- ulp: error against MPFR ---- */

static int cmd_ulp(const char *out, long ncore, long nwide) {
  mp_init();
  rng = 0x5eed0003;
  /* bins: [0,.5] (.5,.6] (.6,.7] (.7,.8] (.8,.9] (.9,1] (1,inf) */
  const double edge[] = {0.5, 0.6, 0.7, 0.8, 0.9, 1.0};
  FILE *o = open_out(out);
  fprintf(o, "{\"impl\":\"%s\",\"sets\":[", IMPL);
  long total_bad = 0;
  for (int s = 0; s < 2; s++) {
    long n = s ? nwide : ncore, bad = 0, hist[7] = {0};
    double worst = 0, worst_x = 0, sum = 0;
    for (long i = 0; i < n; i++) {
      double x = s ? rand_wide() : rand_core();
      int cr;
      double e = ulp_err(x, f(x), &cr);
      bad += !cr; sum += e;
      if (e > worst) { worst = e; worst_x = x; }
      int k = 0;
      while (k < 6 && e > edge[k]) k++;
      hist[k]++;
    }
    total_bad += bad;
    printf("impl=%s set=%s n=%ld not_correctly_rounded=%ld (%.4f%%) max=%.4f ulp at x=%a mean=%.4f\n",
           IMPL, s ? "wide" : "core", n, bad, bad * 100.0 / n, worst, worst_x, sum / n);
    fprintf(o, "%s{\"set\":\"%s\",\"n\":%ld,\"not_cr\":%ld,\"not_cr_pct\":%.6f,\"max_ulp\":%.6f,\"max_x\":\"%a\","
               "\"mean_ulp\":%.6f,\"hist_edges\":[0.5,0.6,0.7,0.8,0.9,1.0],\"hist\":[%ld,%ld,%ld,%ld,%ld,%ld,%ld]}",
            s ? "," : "", s ? "wide" : "core", n, bad, bad * 100.0 / n, worst, worst_x, sum / n,
            hist[0], hist[1], hist[2], hist[3], hist[4], hist[5], hist[6]);
  }
  fprintf(o, "]}\n");
  fclose(o);
  return 0;
}

/* ---- bench: throughput, independent inputs ---- */

static double run_calls(double (*volatile g)(double), const double *a, long calls) {
  double s = 0, t0 = now();
  for (long c = 0; c < calls; c++) s += g(a[c & 4095]);
  double t = now() - t0;
  if (s == 12345.678) puts(""); /* keep s alive */
  return t * 1e9 / calls;
}

static void stats(FILE *o, const char *name, double *v, int n) {
  double s[64];
  memcpy(s, v, n * sizeof *v);
  qsort(s, n, sizeof *s, cmp_d);
  fprintf(o, "\"%s\":{\"median\":%.4f,\"min\":%.4f,\"max\":%.4f,\"runs\":[", name, s[n / 2], s[0], s[n - 1]);
  for (int i = 0; i < n; i++) fprintf(o, "%s%.4f", i ? "," : "", v[i]);
  fprintf(o, "]}");
  printf("  %-10s median %.3f ns/call  (min %.3f, max %.3f, %d runs)\n", name, s[n / 2], s[0], s[n - 1], n);
}

static int cmd_bench(const char *out, int runs, long calls) {
  static double a[4096];
  rng = 0x5eed0004;
  for (int i = 0; i < 4096; i++) a[i] = ldexp(rand_core(), (int)(next64() % 61) - 30);
  if (runs > 64) runs = 64;
  double vf[64], vi[64];
  run_calls(f, a, calls); run_calls(fid, a, calls); /* warm-up */
  for (int r = 0; r < runs; r++) { vf[r] = run_calls(f, a, calls); vi[r] = run_calls(fid, a, calls); }
  printf("impl=%s calls/run=%ld\n", IMPL, calls);
  FILE *o = open_out(out);
  fprintf(o, "{\"impl\":\"%s\",\"calls_per_run\":%ld,", IMPL, calls);
  stats(o, "cbrt", vf, runs);
  fprintf(o, ",");
  stats(o, "identity", vi, runs);
  fprintf(o, "}\n");
  fclose(o);
  return 0;
}

/* ---- f32: all 2^31 - 2^23 non-negative finite floats ---- */

/* compare A * 2^a with B * 2^b exactly (A, B > 0, both < 2^80) */
typedef unsigned __int128 u128;
static int cmp_scaled(u128 A, int a, u128 B, int b) {
  int la = 128 - (A >> 64 ? __builtin_clzll((uint64_t)(A >> 64)) : 64 + __builtin_clzll((uint64_t)A));
  int lb = 128 - (B >> 64 ? __builtin_clzll((uint64_t)(B >> 64)) : 64 + __builtin_clzll((uint64_t)B));
  if (la + a != lb + b) return la + a < lb + b ? -1 : 1; /* different magnitudes */
  if (a > b) A <<= (a - b); else B <<= (b - a);         /* shift < 80: lengths are equal after it */
  return (A > B) - (A < B);
}
/* is y the correctly rounded (to nearest) cube root of x?  x > 0 finite, y > 0 normal */
static int cr_ok_f(float x, float y) {
  uint32_t bx = bits32(x), by = bits32(y);
  int ex = bx >> 23, ey = by >> 23;
  u128 X = bx & 0x7fffff; int E;
  if (ex) { X |= 0x800000; E = ex - 150; } else E = -149;
  if (ey == 0 || ey == 255) return 0;
  u128 Y = (by & 0x7fffff) | 0x800000; int F = ey - 150;
  u128 L, H = 2 * Y + 1; int FL, FH = F - 1;
  if ((by & 0x7fffff) == 0) { L = 4 * Y - 1; FL = F - 2; } else { L = 2 * Y - 1; FL = F - 1; }
  /* lo^3 < x < hi^3, with lo, hi the midpoints to the neighbouring floats */
  return cmp_scaled(L * L * L, 3 * FL, X, E) < 0 && cmp_scaled(X, E, H * H * H, 3 * FH) < 0;
}

static int cmd_f32(const char *out) {
  long n = 0, viol = 0, bad = 0, ties = 0;
  uint32_t vx[8], bx[8]; int nv = 0, nb = 0;
  double t0 = now();
  float prev = ff(0.0f);
  for (uint32_t b = 1; b < 0x7f800000u; b++) {
    float x = from_bits32(b), y = ff(x);
    n++;
    if (y < prev) { if (nv < 8) vx[nv++] = b; viol++; }
    else if (y == prev) ties++;
    if (!cr_ok_f(x, y)) { if (nb < 8) bx[nb++] = b; bad++; }
    prev = y;
  }
  double secs = now() - t0;
  printf("impl=%s floats=%ld (expected %ld) ties=%ld violations=%ld not_correctly_rounded=%ld (%.4f%%) %.1f s\n",
         IMPL, n, 0x7f800000L - 1, ties, viol, bad, bad * 100.0 / n, secs);
  for (int i = 0; i < nv && i < 3; i++) {
    float x = from_bits32(vx[i]), xp = from_bits32(vx[i] - 1);
    printf("  x=%a -> %a   cbrtf: %a > %a\n", xp, x, ff(xp), ff(x));
  }
  /* checker self-test: exact cubes are accepted, their neighbours rejected */
  int self = cr_ok_f(27.0f, 3.0f) && !cr_ok_f(27.0f, nextafterf(3.0f, 4.0f)) &&
             !cr_ok_f(27.0f, nextafterf(3.0f, 2.0f)) && cr_ok_f(0x1p-149f, 0x1.428a30p-50f) && !cr_ok_f(0x1p-149f, 0x1.428a2ep-50f) &&
             cr_ok_f(8.0f, 2.0f) && !cr_ok_f(8.0f, nextafterf(2.0f, 1.0f));
  FILE *o = open_out(out);
  fprintf(o, "{\"impl\":\"%s\",\"floats\":%ld,\"ties\":%ld,\"violations\":%ld,\"not_cr\":%ld,\"not_cr_pct\":%.6f,"
             "\"seconds\":%.3f,\"violation_x\":[",
          IMPL, n, ties, viol, bad, bad * 100.0 / n, secs);
  for (int i = 0; i < nv; i++) fprintf(o, "%s\"%a\"", i ? "," : "", from_bits32(vx[i]));
  fprintf(o, "],\"not_cr_x\":[");
  for (int i = 0; i < nb; i++) fprintf(o, "%s\"%a\"", i ? "," : "", from_bits32(bx[i]));
  fprintf(o, "]}\n");
  fclose(o);
  if (!self || n != 0x7f800000L - 1 || ties < n / 10) { puts("WORKLOAD CHECK FAILED"); return 1; }
  puts("workload check ok");
  return 0;
}

/* ---- trace: f and the exact cube root on the 2*half+1 doubles around d1 ---- */

static int cmd_trace(const char *out, long half) {
  mp_init();
  double d1 = strtod("3812728.8723485488", 0);
  uint64_t b0 = bits(d1);
  double y0 = f(d1), u = ldexp(1.0, ilogb(y0) - 52);
  FILE *o = open_out(out);
  fprintf(o, "{\"impl\":\"%s\",\"x0\":\"%a\",\"y0\":\"%a\",\"ulp\":\"%a\",\"points\":[", IMPL, d1, y0, u);
  int down = 0;
  double prev = 0;
  for (long i = -half; i <= half; i++) {
    double x = from_bits(b0 + i), y = f(x);
    mpfr_set_d(D, x, MPFR_RNDN);
    mpfr_cbrt(R, D, MPFR_RNDN);
    mpfr_sub_d(R, R, y0, MPFR_RNDN);
    double exact = mpfr_get_d(R, MPFR_RNDN) / u;
    if (i > -half && y < prev) down++;
    prev = y;
    fprintf(o, "%s{\"i\":%ld,\"y_ulp\":%.0f,\"exact_ulp\":%.4f}", i == -half ? "" : ",", i, (y - y0) / u, exact);
  }
  fprintf(o, "],\"decreases\":%d}\n", down);
  fclose(o);
  printf("impl=%s %ld doubles around d1: output went down %d times\n", IMPL, 2 * half + 1, down);
  return 0;
}

int main(int argc, char **argv) {
  if (argc >= 2 && !strcmp(argv[1], "sanity")) return cmd_sanity();
  if (argc == 6 && !strcmp(argv[1], "mono")) return cmd_mono(argv[2], atol(argv[3]), atol(argv[4]), argv[5]);
  if (argc == 5 && !strcmp(argv[1], "ulp")) return cmd_ulp(argv[2], atol(argv[3]), atol(argv[4]));
  if (argc == 5 && !strcmp(argv[1], "bench")) return cmd_bench(argv[2], atoi(argv[3]), atol(argv[4]));
  if (argc == 4 && !strcmp(argv[1], "trace")) return cmd_trace(argv[2], atol(argv[3]));
  if (argc == 3 && !strcmp(argv[1], "f32")) return cmd_f32(argv[2]);
  fprintf(stderr, "usage: see the comment at the top of cbrtlab.c\n");
  return 2;
}
