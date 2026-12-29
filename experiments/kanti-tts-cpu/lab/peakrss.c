/* peakrss CMD ARGS...   run CMD, then print "peakrss_kb <n> exit <code>" to stderr.
 * A small C parent on purpose: Linux counts the forked child's pre-exec memory in ru_maxrss, so
 * forking from Python would put a ~16 MB floor under every number (the same idea as GNU time). */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: peakrss CMD ARGS...\n"); return 2; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execvp(argv[1], argv + 1); perror(argv[1]); _exit(127); }
    int status; struct rusage ru;
    if (wait4(pid, &status, 0, &ru) < 0) { perror("wait4"); return 1; }
    int code = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    fprintf(stderr, "peakrss_kb %ld exit %d\n", ru.ru_maxrss, code);
    return code;
}
