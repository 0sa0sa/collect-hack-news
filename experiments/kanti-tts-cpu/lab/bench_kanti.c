/* Kanti Tiny, in process: kt_init() once, then kt_say() per line with the seed kanti.c uses. */
#include "bench.h"
#include "kt.h"

#define SEED 0x5EED1234u  /* same as kanti.c in the Kanti repo */

static void sink(const int16_t *s, int n, void *user) { (void)user; keep(s, n); }
static int synth(const char *text) { return kt_say(text, SEED, sink, NULL) <= 0; }

int main(int argc, char **argv) {
    kt_init();
    return run_lines(argc, argv, 24000, synth);
}
