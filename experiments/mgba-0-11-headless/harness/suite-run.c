/* suite-run: drive the mGBA test suite ROM through libmgba, with no window.
 *
 * The suite is interactive (pick a suite, press A, read the result, press B).
 * mGBA 0.10.5 has no tool that can press buttons from a script, so this is the
 * C you had to write before 0.11.0. It builds unchanged against 0.10.5 and
 * 0.11.0 (one #if for a renamed type), so it also serves as the control for
 * mgba-headless + Lua on 0.11.0.
 *
 *   suite-run ROM OUT.json LOG.txt
 *
 * Results come from the ROM's own debug output ("BEGIN: name", "END: p/t"),
 * which mGBA routes to the log category "GBA Debug".
 */
#include <mgba/core/config.h>
#include <mgba/core/core.h>
#include <mgba/core/log.h>
#include <mgba/internal/gba/input.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define MAX_SUITES 32
#define SUITE_TIMEOUT 36000 /* frames (10 emulated minutes) */

static FILE* dbglog;
static int began, ended;
static char names[MAX_SUITES][64];
static int passes[MAX_SUITES], totals[MAX_SUITES];

static void logger(struct mLogger* l, int category, enum mLogLevel level, const char* fmt, va_list args) {
	(void) l;
	(void) level;
	if (strcmp(mLogCategoryName(category), "GBA Debug") != 0) {
		return;
	}
	char line[512];
	vsnprintf(line, sizeof(line), fmt, args);
	fprintf(dbglog, "%s\n", line);
	if (!strncmp(line, "BEGIN: ", 7) && began < MAX_SUITES) {
		snprintf(names[began++], sizeof(names[0]), "%.63s", line + 7);
	} else if (!strncmp(line, "END: ", 5) && ended < began) {
		sscanf(line + 5, "%d/%d", &passes[ended], &totals[ended]);
		++ended;
	}
}

static struct mLogger log_sink = { .log = logger };
static struct mCore* core;

static void frames(int n) {
	while (n-- > 0) {
		core->runFrame(core);
	}
}

static void press(int key) {
	core->setKeys(core, 1 << key);
	frames(2);
	core->setKeys(core, 0);
	frames(4);
}

static double now(void) {
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char** argv) {
	if (argc != 4) {
		fprintf(stderr, "usage: %s ROM OUT.json LOG.txt\n", argv[0]);
		return 2;
	}
	dbglog = fopen(argv[3], "w");
	mLogSetDefaultLogger(&log_sink);
	core = mCoreFind(argv[1]);
	if (!core || !core->init(core)) {
		fprintf(stderr, "cannot open %s\n", argv[1]);
		return 1;
	}
	mCoreInitConfig(core, NULL);
	/* the same default mgba-headless sets */
	mCoreConfigSetDefaultValue(&core->config, "idleOptimization", "remove");
	mCoreLoadConfig(core);
	static uint32_t video[256 * 256];
#ifdef MGBA_011
	core->setVideoBuffer(core, (mColor*) video, 256);
#else
	core->setVideoBuffer(core, (color_t*) video, 256);
#endif
	if (!mCoreLoadFile(core, argv[1])) {
		fprintf(stderr, "cannot load %s\n", argv[1]);
		return 1;
	}
	core->reset(core);

	double t0 = now();
	frames(30); /* boot to the suite menu */
	int nSuites = 13, timeouts = 0; /* the 14th, video tests, is look-only (no run function, no END line) */
	for (int i = 0; i < nSuites; ++i) {
		int want = ended + 1, waited = 0;
		press(GBA_KEY_A);
		while (ended < want && waited < SUITE_TIMEOUT) {
			frames(1);
			++waited;
		}
		if (ended < want) {
			fprintf(stderr, "suite %d timed out\n", i);
			++timeouts;
			break;
		}
		frames(4);
		press(GBA_KEY_B);
		press(GBA_KEY_DOWN);
	}
	double wall = now() - t0;
	uint32_t nframes = core->frameCounter(core);

	FILE* out = fopen(argv[2], "w");
	int p = 0, t = 0;
	fprintf(out, "{\n  \"tool\": \"suite-run (C, libmgba)\",\n  \"frames\": %u,\n  \"wall_s\": %.4f,\n  \"timeouts\": %d,\n  \"suites\": [\n",
	        nframes, wall, timeouts);
	for (int i = 0; i < ended; ++i) {
		fprintf(out, "    {\"name\": \"%s\", \"passes\": %d, \"total\": %d}%s\n", names[i], passes[i], totals[i],
		        i + 1 < ended ? "," : "");
		p += passes[i];
		t += totals[i];
	}
	fprintf(out, "  ],\n  \"passes\": %d,\n  \"total\": %d\n}\n", p, t);
	fclose(out);
	fclose(dbglog);
	printf("%d suites, %d/%d passed, %u frames in %.2f s (%.0f fps)\n", ended, p, t, nframes, wall, nframes / wall);
	core->unloadROM(core);
	mCoreConfigDeinit(&core->config);
	core->deinit(core);
	return timeouts ? 1 : 0;
}
