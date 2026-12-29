// LD_PRELOAD shim: counts fsync/fdatasync calls and optionally makes each one slower.
//
//   FSYNC_DELAY_US=2400   sleep this long after every real fsync/fdatasync (a slower disk)
//   FSYNC_STATS=path      at exit, write the counts as JSON
//   FSYNC_LOG=path        after each completed sync of a "-wal" file, append "<path> <size>",
//                         size taken before the sync started = the prefix that sync made durable
//
// Rust's File::sync_data and SQLite's unix VFS both call the libc symbols, so both are seen.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int (*real_fsync)(int);
static int (*real_fdatasync)(int);
static long delay_us;
static int log_fd = -1;
static atomic_long n_fsync, n_fdatasync, n_wal, n_other, ns_in_sync;

__attribute__((constructor)) static void init(void) {
    real_fsync = dlsym(RTLD_NEXT, "fsync");
    real_fdatasync = dlsym(RTLD_NEXT, "fdatasync");
    const char *d = getenv("FSYNC_DELAY_US");
    delay_us = d ? atol(d) : 0;
    const char *l = getenv("FSYNC_LOG");
    if (l && *l) log_fd = open(l, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
}

static long now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

static int wrapped(int fd, int (*real)(int), atomic_long *counter) {
    char link[64], path[4096];
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t len = readlink(link, path, sizeof path - 1);
    path[len > 0 ? len : 0] = 0;
    int wal = len > 4 && strcmp(path + len - 4, "-wal") == 0;
    struct stat st;
    long size = fstat(fd, &st) == 0 ? (long)st.st_size : -1;

    long t0 = now_ns();
    int r = real(fd);
    if (delay_us > 0) {
        struct timespec ts = {delay_us / 1000000, (delay_us % 1000000) * 1000};
        while (nanosleep(&ts, &ts) != 0) {}
    }
    atomic_fetch_add(&ns_in_sync, now_ns() - t0);
    atomic_fetch_add(counter, 1);
    atomic_fetch_add(wal ? &n_wal : &n_other, 1);
    if (wal && log_fd >= 0 && r == 0) {
        char line[4200];
        int n = snprintf(line, sizeof line, "%s %ld\n", path, size);
        if (write(log_fd, line, n) != n) abort();
    }
    return r;
}

int fsync(int fd) { return wrapped(fd, real_fsync, &n_fsync); }
int fdatasync(int fd) { return wrapped(fd, real_fdatasync, &n_fdatasync); }

__attribute__((destructor)) static void fini(void) {
    const char *p = getenv("FSYNC_STATS");
    if (!p || !*p) return;
    FILE *f = fopen(p, "w");
    if (!f) return;
    fprintf(f, "{\"fsync\":%ld,\"fdatasync\":%ld,\"wal\":%ld,\"other\":%ld,\"ms_in_sync\":%.3f,\"delay_us\":%ld}\n",
            atomic_load(&n_fsync), atomic_load(&n_fdatasync), atomic_load(&n_wal), atomic_load(&n_other),
            atomic_load(&ns_in_sync) / 1e6, delay_us);
    fclose(f);
}
