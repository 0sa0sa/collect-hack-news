/* Shape one line with HarfBuzz's C API and print the glyph stream, even when HarfBuzz gave up.

   hbshape <font> <text file> <reps>
   stdout: "#ok <0|1>" (hb_buffer_allocation_successful after the last rep: 0 = HarfBuzz stopped part way),
           "#ms <t1> <t2> ..." (one hb_shape() time per rep, milliseconds),
           then one line per glyph of the last rep: "<gid> <x_advance> <x_offset> <y_offset>".

   Built three times from the same HarfBuzz 15.0.0 sources (lab/build-hb.sh), differing only in one limit. */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <hb.h>

static double now_ms(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

int main(int argc, char **argv) {
  if (argc != 4) { fprintf(stderr, "usage: hbshape <font> <text file> <reps>\n"); return 2; }
  FILE *f = fopen(argv[2], "rb");
  if (!f) { perror(argv[2]); return 2; }
  static char text[1 << 20];
  size_t n = fread(text, 1, sizeof text - 1, f);
  fclose(f);
  int reps = atoi(argv[3]);
  hb_blob_t *blob = hb_blob_create_from_file_or_fail(argv[1]);
  if (!blob) { fprintf(stderr, "cannot read %s\n", argv[1]); return 2; }
  hb_face_t *face = hb_face_create(blob, 0);
  hb_font_t *font = hb_font_create(face);
  hb_buffer_t *buf = NULL;
  static double ms[1000];
  for (int r = 0; r < reps && r < 1000; r++) {
    if (buf) hb_buffer_destroy(buf);
    buf = hb_buffer_create();
    hb_buffer_add_utf8(buf, text, (int) n, 0, (int) n);
    hb_buffer_guess_segment_properties(buf);
    double t = now_ms();
    hb_shape(font, buf, NULL, 0);
    ms[r] = now_ms() - t;
  }
  printf("#ok %d\n#ms", hb_buffer_allocation_successful(buf) ? 1 : 0);
  for (int r = 0; r < reps && r < 1000; r++) printf(" %.4f", ms[r]);
  printf("\n");
  unsigned len;
  hb_glyph_info_t *info = hb_buffer_get_glyph_infos(buf, &len);
  hb_glyph_position_t *pos = hb_buffer_get_glyph_positions(buf, &len);
  for (unsigned i = 0; i < len; i++)
    printf("%u %d %d %d\n", info[i].codepoint, pos[i].x_advance, pos[i].x_offset, pos[i].y_offset);
  return 0;
}
