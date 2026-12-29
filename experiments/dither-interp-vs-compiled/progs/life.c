// Game of Life: same work as life.dh, hand-written C.
#include <stdio.h>
#define W 128
#define H 128
#define GENS 100

static int a[W * H], b[W * H];

int main(void) {
  int *cur = a, *nxt = b;
  int seed = 12345;
  for (int k = 0; k < W * H; k++) {
    seed = (seed * 1103 + 12345) % 65536;
    cur[k] = (seed >> 7) % 3 == 0 ? 1 : 0;
  }
  for (int g = 0; g < GENS; g++) {
    for (int i = 0; i < H; i++) {
      int up = ((i + H - 1) % H) * W, me = i * W, dn = ((i + 1) % H) * W;
      for (int j = 0; j < W; j++) {
        int l = (j + W - 1) % W, r = (j + 1) % W;
        int s = cur[up + l] + cur[up + j] + cur[up + r] + cur[me + l] + cur[me + r] + cur[dn + l] + cur[dn + j] + cur[dn + r];
        int c = cur[me + j];
        nxt[me + j] = (s == 3 || (c == 1 && s == 2)) ? 1 : 0;
      }
    }
    int *t = cur; cur = nxt; nxt = t;
  }
  int pop = 0, chk = 0;
  for (int k = 0; k < W * H; k++) {
    pop += cur[k];
    chk = (chk * 31 + cur[k] * (k % 97 + 1)) % 1000003;
  }
  printf("life W=%d H=%d gens=%d pop=%d chk=%d\n", W, H, GENS, pop, chk);
  return 0;
}
