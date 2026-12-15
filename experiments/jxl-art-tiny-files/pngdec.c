/* pngdec: decode a PNG with libpng to 8-bit RGB. With a second argument,
 * write the pixels as binary PPM (P6); without, decode only (for timing). */
#include <png.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
  if (argc < 2) { fprintf(stderr, "usage: pngdec in.png [out.ppm]\n"); return 2; }
  png_image img;
  memset(&img, 0, sizeof img);
  img.version = PNG_IMAGE_VERSION;
  if (!png_image_begin_read_from_file(&img, argv[1])) { fprintf(stderr, "pngdec: %s\n", img.message); return 1; }
  img.format = PNG_FORMAT_RGB;
  size_t n = PNG_IMAGE_SIZE(img);
  png_bytep buf = malloc(n);
  if (!buf || !png_image_finish_read(&img, NULL, buf, 0, NULL)) { fprintf(stderr, "pngdec: %s\n", img.message); return 1; }
  if (argc > 2) {
    FILE *f = fopen(argv[2], "wb");
    if (!f) { perror(argv[2]); return 1; }
    fprintf(f, "P6\n%u %u\n255\n", img.width, img.height);
    fwrite(buf, 1, n, f);
    fclose(f);
  }
  free(buf);
  return 0;
}
