/* Shared by bench_kanti.c and bench_espeak.c: read lines, time one synthesis per line into memory,
 * then (outside the timed part) write a 16-bit mono WAV per line and print one result line:
 *   <line> <samples> <nanoseconds>
 * The last line is "maxrss_kb <n>" (getrusage of this process). */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/resource.h>

#define MAXS (60 * 48000)
static int16_t pcm[MAXS];
static int npcm, overflow;

static void keep(const int16_t *s, int n) {
    if (npcm + n > MAXS) { overflow = 1; n = MAXS - npcm; }
    memcpy(pcm + npcm, s, (size_t)n * 2);
    npcm += n;
}

static uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

static void le(FILE *f, uint32_t v, int b) { for (int i = 0; i < b; i++) { fputc(v & 255u, f); v >>= 8; } }

static int write_wav(const char *path, int rate) {
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); return 1; }
    uint32_t bytes = (uint32_t)npcm * 2;
    fwrite("RIFF", 1, 4, f); le(f, 36 + bytes, 4); fwrite("WAVEfmt ", 1, 8, f);
    le(f, 16, 4); le(f, 1, 2); le(f, 1, 2); le(f, (uint32_t)rate, 4); le(f, (uint32_t)rate * 2, 4); le(f, 2, 2); le(f, 16, 2);
    fwrite("data", 1, 4, f); le(f, bytes, 4);
    for (int i = 0; i < npcm; i++) le(f, (uint16_t)pcm[i], 2);
    return fclose(f);
}

/* synth(text) must call keep() for every sample and return 0 on success. */
static int run_lines(int argc, char **argv, int rate, int (*synth)(const char *)) {
    if (argc != 4) { fprintf(stderr, "usage: %s SENTENCES OUTDIR WARMUP_LINES\n", argv[0]); return 2; }
    FILE *in = fopen(argv[1], "r");
    if (!in) { perror(argv[1]); return 1; }
    char lines[200][512];
    int n = 0;
    while (n < 200 && fgets(lines[n], sizeof lines[n], in)) { lines[n][strcspn(lines[n], "\r\n")] = 0; n++; }
    fclose(in);
    int warm = atoi(argv[3]);
    for (int i = 0; i < warm && i < n; i++) { npcm = 0; if (synth(lines[i])) return 1; }   /* not timed, not written */
    for (int i = 0; i < n; i++) {
        npcm = 0; overflow = 0;
        uint64_t t0 = now_ns();
        int bad = synth(lines[i]);
        uint64_t dt = now_ns() - t0;
        if (bad || overflow || npcm <= 0) { fprintf(stderr, "line %d failed\n", i + 1); return 1; }
        char path[1024];
        snprintf(path, sizeof path, "%s/%03d.wav", argv[2], i + 1);
        if (write_wav(path, rate)) return 1;
        printf("%d %d %llu\n", i + 1, npcm, (unsigned long long)dt);
    }
    struct rusage ru;
    getrusage(RUSAGE_SELF, &ru);
    printf("maxrss_kb %ld\n", ru.ru_maxrss);
    return 0;
}
