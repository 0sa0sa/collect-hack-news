/* Deterministic synthetic 1080p test video, written as Y4M to stdout.
 *   synth <frames> <bitdepth 8|10>
 * Content: a drifting diagonal gradient, six moving discs with their own colours,
 * a scrolling sine-texture band, a static fine texture that moves with the
 * background, and a little per-frame noise (so the encoder has residuals to code).
 * No randomness from the environment: the same arguments give the same bytes. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define W 1920
#define H 1080

static uint32_t hash3(uint32_t x, uint32_t y, uint32_t t) {
    uint32_t h = x * 0x8da6b343u ^ y * 0xd8163841u ^ t * 0xcb1ab31fu;
    h ^= h >> 13; h *= 0x85ebca6bu; h ^= h >> 16;
    return h;
}

static double clampd(double v, double hi) { return v < 0 ? 0 : v > hi ? hi : v; }

int main(int argc, char **argv) {
    if (argc != 3) { fprintf(stderr, "usage: synth <frames> <8|10>\n"); return 2; }
    int frames = atoi(argv[1]), bd = atoi(argv[2]);
    if (frames <= 0 || (bd != 8 && bd != 10)) { fprintf(stderr, "bad args\n"); return 2; }
    double maxv = bd == 8 ? 255.0 : 1023.0, s = maxv / 255.0;
    int bps = bd == 8 ? 1 : 2;
    size_t ysz = (size_t)W * H, csz = (size_t)(W / 2) * (H / 2);
    unsigned char *buf = malloc((ysz + 2 * csz) * bps);
    double *Y = malloc(ysz * sizeof *Y), *U = malloc(csz * sizeof *U), *V = malloc(csz * sizeof *V);
    printf("YUV4MPEG2 W%d H%d F30:1 Ip A1:1 %s\n", W, H, bd == 8 ? "C420jpeg" : "C420p10 XYSCSS=420P10");
    static const double disc[6][6] = {  /* cx, cy, r, speed, u, v */
        {400, 300, 150, 1.0, 90, 200}, {1400, 700, 180, 0.7, 200, 80}, {960, 540, 90, 1.6, 60, 60},
        {300, 850, 120, 1.2, 180, 170}, {1600, 250, 110, 0.9, 120, 40}, {1100, 900, 70, 2.1, 30, 150}};
    for (int t = 0; t < frames; t++) {
        for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++) {
                double v = 40 + 160 * fmod((x + y + 3.0 * t) / (W + H), 1.0);
                int bx = (x + t) & 1023, by = (y + t / 2) & 1023;               /* moves with the background */
                v += (double)(hash3(bx, by, 0) & 15) - 7.5;                     /* static fine texture */
                if (y >= 700 && y < 880)
                    v = 128 + 70 * sin(x * 0.045 + t * 0.35) * cos(y * 0.09 - t * 0.05);
                for (int d = 0; d < 6; d++) {
                    double cx = disc[d][0] + 300 * sin(t * 0.02 * disc[d][3] + d);
                    double cy = disc[d][1] + 160 * cos(t * 0.03 * disc[d][3] + 2 * d);
                    double dx = x - cx, dy = y - cy;
                    if (dx * dx + dy * dy < disc[d][2] * disc[d][2]) v = 60 + 30 * d + 20 * sin((dx + dy) * 0.05);
                }
                v += (double)(hash3(x, y, t + 1) % 5) - 2.0;                    /* per-frame noise */
                Y[(size_t)y * W + x] = clampd(v * s + (bd == 10 ? (double)(hash3(x, y, t + 7) & 3) - 1.5 : 0), maxv);
            }
        for (int y = 0; y < H / 2; y++)
            for (int x = 0; x < W / 2; x++) {
                double u = 128 + 40 * sin((x + t) * 0.01), w = 128 + 40 * cos((y - t) * 0.012);
                for (int d = 0; d < 6; d++) {
                    double cx = (disc[d][0] + 300 * sin(t * 0.02 * disc[d][3] + d)) / 2;
                    double cy = (disc[d][1] + 160 * cos(t * 0.03 * disc[d][3] + 2 * d)) / 2;
                    double dx = x - cx, dy = y - cy, r = disc[d][2] / 2;
                    if (dx * dx + dy * dy < r * r) { u = disc[d][4]; w = disc[d][5]; }
                }
                U[(size_t)y * (W / 2) + x] = clampd(u * s, maxv);
                V[(size_t)y * (W / 2) + x] = clampd(w * s, maxv);
            }
        size_t n = 0;
        double *planes[3] = {Y, U, V};
        size_t sizes[3] = {ysz, csz, csz};
        for (int p = 0; p < 3; p++)
            for (size_t i = 0; i < sizes[p]; i++) {
                unsigned v = (unsigned)lround(planes[p][i]);
                if (bps == 1) buf[n++] = (unsigned char)v;
                else { buf[n++] = v & 255; buf[n++] = v >> 8; }
            }
        fputs("FRAME\n", stdout);
        if (fwrite(buf, 1, n, stdout) != n) return 1;
    }
    return 0;
}
