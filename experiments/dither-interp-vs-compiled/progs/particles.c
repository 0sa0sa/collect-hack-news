// Particles: same work as particles.dh, hand-written C.
#include <stdio.h>
#define N 160
#define STEPS 150

typedef struct { double x, y, vx, vy; } P;

int main(void) {
  static P ps[N];
  for (int i = 0; i < N; i++) {
    ps[i].x = (double)((i * 37) % 101) / 101.0;
    ps[i].y = (double)((i * 61) % 103) / 103.0;
    ps[i].vx = (double)(((i * 17) % 11) - 5) / 1024.0;
    ps[i].vy = (double)(((i * 23) % 13) - 6) / 1024.0;
  }
  const double G = 1.0 / 65536.0, EPS = 1.0 / 1024.0, DT = 1.0 / 4.0;
  for (int s = 0; s < STEPS; s++) {
    for (int i = 0; i < N; i++) {
      P *a = &ps[i];
      double ax = 0, ay = 0;
      for (int j = 0; j < N; j++) {
        if (j != i) {
          double dx = ps[j].x - a->x, dy = ps[j].y - a->y;
          double inv = G / (dx * dx + dy * dy + EPS);
          ax += dx * inv;
          ay += dy * inv;
        }
      }
      a->vx += ax * DT;
      a->vy += ay * DT;
    }
    for (int i = 0; i < N; i++) {
      P *a = &ps[i];
      a->x += a->vx * DT;
      a->y += a->vy * DT;
      if (a->x < 0) { a->x = -a->x; a->vx = -a->vx; }
      if (a->x > 1) { a->x = 2 - a->x; a->vx = -a->vx; }
      if (a->y < 0) { a->y = -a->y; a->vy = -a->vy; }
      if (a->y > 1) { a->y = 2 - a->y; a->vy = -a->vy; }
    }
  }
  int chk = 0;
  for (int i = 0; i < N; i++) {
    int qx = (int)(ps[i].x * 1000000.0), qy = (int)(ps[i].y * 1000000.0);
    chk = (chk * 31 + qx) % 1000003;
    chk = (chk * 31 + qy) % 1000003;
  }
  printf("particles N=%d steps=%d chk=%d\n", N, STEPS, chk);
  return 0;
}
