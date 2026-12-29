/* espeak-ng 1.51, in process: libespeak-ng with synchronous output, voice en-us, default rate. */
#include "bench.h"
#include <espeak-ng/speak_lib.h>

static int cb(short *wav, int n, espeak_EVENT *ev) { (void)ev; if (wav && n > 0) keep(wav, n); return 0; }
static int synth(const char *text) {
    return espeak_Synth(text, strlen(text) + 1, 0, POS_CHARACTER, 0, espeakCHARS_UTF8, NULL, NULL) != EE_OK;
}

int main(int argc, char **argv) {
    const char *data = getenv("ESPEAK_DATA_PARENT");  /* folder that holds espeak-ng-data */
    int rate = espeak_Initialize(AUDIO_OUTPUT_SYNCHRONOUS, 0, data, 0);
    if (rate <= 0 || espeak_SetVoiceByName("en-us") != EE_OK) { fprintf(stderr, "espeak-ng init failed\n"); return 1; }
    espeak_SetSynthCallback(cb);
    return run_lines(argc, argv, rate, synth);
}
