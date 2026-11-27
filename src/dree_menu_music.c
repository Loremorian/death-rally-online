#include <stdio.h>
#include <stdlib.h>
#include "sfx/sound.h"

static void shop_sound(int channel, int sample, int pitch) {
    int playing = loadMenuSoundEffect(channel, sample, 0, 65536, pitch);
    if (getenv("DRMP_TRACE_AUDIO")) {
        fprintf(stderr, "shop sample=%d playing=%d rate=%d\n", sample, playing,
                FSOUND_GetFrequency(48+channel-1));
        fflush(stderr);
    }
}

/* Audio-only entry point. Closing the launcher's pipe also stops playback
   if the launcher exits unexpectedly. No SDL window or game config needed. */
int drmp_menu_music(void) {
    if (!FSOUND_Init(44100, 64, FSOUND_INIT_GLOBALFOCUS)) return 1;
    loadMusic(1, "MEN-MUS.CMF", 2, "MEN-SAM.CMF");
    extern FMUSIC_MODULE *musicModule;
    int started = musicModule && FMUSIC_SetLooping(musicModule, 1) && musicPlayMusic();
    if (started) {
        musicSetOrder(11520);
        int command;
        while ((command=getchar()) != EOF) {
            if (command=='R') shop_sound(1, 31, 163840);
            if (command=='U' || command=='C') shop_sound(1, 28, 163840);
            if (command=='C') shop_sound(5, 4, 147456);
        }
        fprintf(stdout, "MEN-MUS.CMF playing=%d time_ms=%d volume=%d\n",
                FMUSIC_IsPlaying(musicModule), FMUSIC_GetTime(musicModule), FMUSIC_GetMasterVolume(musicModule));
    }
    if (musicModule) FMUSIC_FreeSong(musicModule);
    freeMusic();
    return started ? 0 : 1;
}
