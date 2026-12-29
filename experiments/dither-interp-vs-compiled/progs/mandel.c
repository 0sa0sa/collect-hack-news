// Mandelbrot: same work as mandel.dh, hand-written C.
#include <stdio.h>
#define W 400
#define H 300
#define MAXIT 400

static int mbrot(double x0, double y0) {
  double x = 0, y = 0, x2 = 0, y2 = 0;
  int it = 0;
  while (it < MAXIT && x2 + y2 <= 4) {
    y = 2 * x * y + y0;
    x = x2 - y2 + x0;
    x2 = x * x;
    y2 = y * y;
    it++;
  }
  return it;
}

int main(int argc, char **argv) {
  static unsigned char img[H][W];
  int sum = 0, chk = 0;
  for (int i = 0; i < H; i++) {
    double y0 = (double)i * 2.0 / (double)H - 1.0;
    for (int j = 0; j < W; j++) {
      double x0 = (double)j * 3.0 / (double)W - 2.0;
      int q = mbrot(x0, y0);
      sum += q;
      chk = (chk * 31 + q) % 1000003;
      img[i][j] = q >= MAXIT ? 0 : (unsigned char)(255 - q * 255 / MAXIT);
    }
  }
  if (argc > 1) {  // optional: write the picture as PGM
    FILE *f = fopen(argv[1], "wb");
    fprintf(f, "P5\n%d %d\n255\n", W, H);
    fwrite(img, 1, sizeof img, f);
    fclose(f);
  }
  printf("mandel W=%d H=%d maxit=%d sum=%d chk=%d\n", W, H, MAXIT, sum, chk);
  return 0;
}
