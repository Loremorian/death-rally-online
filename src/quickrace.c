/* Quick-race entry point. Game simulation, assets and AI remain in dRally. */
#include "drally.h"
#include "drally_race.h"
#include "drally_display.h"
#include "drally_structs_free.h"

extern unsigned char ___1de7d0h[];
extern char ___19bd64h[16];
extern int NUM_OF_LAPS;
extern unsigned int ___243d44h;
extern unsigned char CONFIG_SOUND_TYPE, CONFIG_SOUND_IRQ, CONFIG_SOUND_DMA;
extern unsigned int CONFIG_SOUND_ADDR;
void dRally_System_init(void);
void dRally_System_clean(void);
void dRally_Keyboard_init(void);
void dRally_Sound_init(unsigned char);
void dRally_Sound_quit(void);
void ___60466h(int, int);
void ___3e3cch(void);
void ___3e1c4h(void);
void CONFIG_READ(void);
void srand_watcom106(unsigned int);
void race_main(int, int);
extern unsigned char ___1e6ed0h[];
static int smoke_frames = 0;

/* Bounded unattended engine check, usable with SDL dummy video/audio drivers. */
int drmp_frame(void) {
    static int frame = 0;
    int i;
    struct_35e_t *cars = (struct_35e_t *)___1e6ed0h;
    if (!smoke_frames) return 0;
    ++frame;
    if (frame == 1 || frame == smoke_frames) {
        for (i = 0; i < 4; ++i)
            printf("SMOKE frame=%d car=%d x=%.3f y=%.3f lap=%u\n", frame, i,
                   cars[i].XLocation, cars[i].YLocation, cars[i].Lap);
        fflush(stdout);
    }
    return frame >= smoke_frames;
}

static int number(const char *s, int min, int max) {
    char *end;
    long value = strtol(s, &end, 10);
    if (!*s || *end || value < min || value > max) {
        fprintf(stderr, "Invalid numeric option: %s (expected %d..%d)\n", s, min, max);
        exit(2);
    }
    return (int)value;
}

int drmp_quickrace(int argc, char **argv) {
    int i, track = 1, car = 0, laps = 4, weapons = 1, difficulty = 1;
    const unsigned int colors[4][3] = {{63,8,8},{8,25,63},{63,55,5},{8,55,20}};
    if (argc < 2 || strcmp(argv[1], "--quick-race")) return 0;
    setvbuf(stdout, NULL, _IONBF, 0);
    printf("DRMP quick-race initialization\n");
    for (i = 2; i < argc; ++i) {
        if (!strcmp(argv[i], "--no-weapons")) weapons = 0;
        else if (!strcmp(argv[i], "--track") && i+1 < argc) track = number(argv[++i], 1, 9);
        else if (!strcmp(argv[i], "--car") && i+1 < argc) car = number(argv[++i], 0, 5);
        else if (!strcmp(argv[i], "--laps") && i+1 < argc) laps = number(argv[++i], 1, 20);
        else if (!strcmp(argv[i], "--difficulty") && i+1 < argc) difficulty = number(argv[++i], 0, 2);
        else if (!strcmp(argv[i], "--smoke-frames") && i+1 < argc) smoke_frames = number(argv[++i], 1, 10000);
        else { fprintf(stderr, "Unknown or incomplete option: %s\n", argv[i]); exit(2); }
    }
    SDL_SetMainReady();
    dRally_System_init();
    printf("System initialized\n");
    dRally_Display_init(W_LETTERBOX);
    printf("Display initialized\n");
    ___60466h(70, 1);
    dRally_Keyboard_init();
    ___3e3cch();
    ___3e1c4h();
    printf("Game assets checked\n");
    CONFIG_READ();
    printf("Configuration read\n");
    dRally_Sound_init(CONFIG_SOUND_TYPE || !(CONFIG_SOUND_IRQ || CONFIG_SOUND_DMA || CONFIG_SOUND_ADDR));
    printf("Audio initialized\n");
    srand_watcom106(1);
    snprintf(___19bd64h, 16, "TR%d", track);
    NUM_OF_LAPS = laps;
    ___243d44h = 0;
    memset(___1de7d0h, 0, 4*0x54);
    for (i = 0; i < 4; ++i) {
        unsigned char *racer = ___1de7d0h + i*0x54;
        if (i == 0) strcpy((char *)racer, "PLAYER");
        else snprintf((char *)racer, 12, "BOT %d", i);
        D(racer+0x2c) = weapons;
        D(racer+0x30) = car;
        D(racer+0x34) = colors[i][0];
        D(racer+0x38) = colors[i][1];
        D(racer+0x3c) = colors[i][2];
        D(racer+0x44) = i == 0 ? 3 : difficulty;
    }
    dRally_Race_setSettings(RACE_MSX);
    dRally_Race_setSettings(RACE_SFX);
    dRally_Race_setSettings(RACE_TEXTURES);
    dRally_Race_setSettings(RACE_SHADOWS);
    race_main(0, 4);
    for (i = 0; i < 4; ++i)
        printf("RESULT %s position=%u\n", ___1de7d0h+i*0x54, D(___1de7d0h+i*0x54+0x40));
    dRally_Sound_quit();
    dRally_Display_clean();
    dRally_System_clean();
    return 1;
}
