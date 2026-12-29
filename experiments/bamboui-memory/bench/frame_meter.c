// frame_meter: an app-agnostic X11 frame meter for the measurement runs.
//
//   frame_meter <title-substring> <settle-s> <sample-s> <out.json> [shot.ppm]
//
// 1. Polls the X server every 1 ms until a viewable window whose WM_NAME
//    contains <title-substring> exists; prints "VISIBLE <CLOCK_MONOTONIC s>".
// 2. Waits <settle-s>, then for <sample-s> counts XDamage notifications on
//    that window (DamageReportNonEmpty, re-armed after every event). Each
//    present of a new frame damages the window once, so the event times
//    approximate presented frames; it never sees frames that are not shown.
// 3. Writes {"visible_t", "sample_start_t", "sample_end_t", "events": [t...]}
//    (CLOCK_MONOTONIC seconds, comparable with Python's time.monotonic()) and
//    optionally a PPM screenshot of the window.
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xdamage.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <poll.h>

static double now(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec + ts.tv_nsec / 1e9;
}

static Window find(Display *d, Window w, const char *want) {
  char *name = NULL;
  XWindowAttributes a;
  if (XFetchName(d, w, &name) && name) {
    int hit = strstr(name, want) != NULL;
    XFree(name);
    if (hit && XGetWindowAttributes(d, w, &a) && a.map_state == IsViewable) return w;
  }
  Window root, parent, *kids = NULL;
  unsigned n = 0;
  if (!XQueryTree(d, w, &root, &parent, &kids, &n)) return 0;
  Window found = 0;
  for (unsigned i = 0; i < n && !found; i++) found = find(d, kids[i], want);
  if (kids) XFree(kids);
  return found;
}

static int ignore(Display *d, XErrorEvent *e) { (void)d; (void)e; return 0; }

int main(int argc, char **argv) {
  if (argc < 5) { fprintf(stderr, "usage: frame_meter title settle sample out.json [shot.ppm]\n"); return 2; }
  const char *want = argv[1];
  double settle = atof(argv[2]), sample = atof(argv[3]);
  Display *d = XOpenDisplay(NULL);
  if (!d) { fprintf(stderr, "frame_meter: cannot open display\n"); return 1; }
  XSetErrorHandler(ignore);  // windows may vanish while the tree is walked
  int ev_base, err_base;
  if (!XDamageQueryExtension(d, &ev_base, &err_base)) { fprintf(stderr, "frame_meter: no DAMAGE extension\n"); return 1; }
  Window win = 0;
  double deadline = now() + 30;
  while (!(win = find(d, DefaultRootWindow(d), want))) {
    if (now() > deadline) { fprintf(stderr, "frame_meter: no window titled *%s* within 30 s\n", want); return 1; }
    struct timespec ms = {0, 1000000};
    nanosleep(&ms, NULL);
  }
  double visible = now();
  printf("VISIBLE %.6f\n", visible);
  fflush(stdout);

  Damage dmg = XDamageCreate(d, win, XDamageReportNonEmpty);
  XSync(d, False);
  double t0 = visible + settle, t1 = t0 + sample;
  size_t cap = 1 << 16, n = 0;
  double *ev = malloc(cap * sizeof *ev);
  int fd = ConnectionNumber(d);
  for (;;) {
    double t = now();
    if (t >= t1) break;
    while (XPending(d)) {
      XEvent e;
      XNextEvent(d, &e);
      if (e.type == ev_base + XDamageNotify) {
        double te = now();
        if (te >= t0 && te < t1 && n < cap) ev[n++] = te;
        XDamageSubtract(d, dmg, None, None);
      }
    }
    struct pollfd p = {fd, POLLIN, 0};
    int left = (int)((t1 - now()) * 1000) + 1;
    poll(&p, 1, left < 5 ? left : 5);
  }
  FILE *f = fopen(argv[4], "w");
  if (!f) { perror("frame_meter: out"); return 1; }
  fprintf(f, "{\"visible_t\": %.6f, \"sample_start_t\": %.6f, \"sample_end_t\": %.6f, \"events\": [", visible, t0, t1);
  for (size_t i = 0; i < n; i++) fprintf(f, "%s%.6f", i ? ", " : "", ev[i]);
  fprintf(f, "]}\n");
  fclose(f);
  if (argc > 5) {
    XWindowAttributes a;
    XGetWindowAttributes(d, win, &a);
    XImage *img = XGetImage(d, win, 0, 0, a.width, a.height, AllPlanes, ZPixmap);
    if (img) {
      FILE *s = fopen(argv[5], "wb");
      fprintf(s, "P6\n%d %d\n255\n", a.width, a.height);
      for (int y = 0; y < a.height; y++)
        for (int x = 0; x < a.width; x++) {
          unsigned long px = XGetPixel(img, x, y);
          unsigned char rgb[3] = {(px >> 16) & 255, (px >> 8) & 255, px & 255};
          fwrite(rgb, 1, 3, s);
        }
      fclose(s);
      XDestroyImage(img);
    }
  }
  printf("FRAMES %zu\n", n);
  return 0;
}
