#include <windows.h>
#include <mmsystem.h>
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "raceParticipant.h"
#include "race/powerup.h"
#include "sfx/sound.h"
#include "race_frame.h"

#define HISTORY 256
#define CHECK_INTERVAL 70

typedef struct {
    int32_t tick;
    uint32_t hash;
    int32_t cars[4][5]; /* x, y, lap, place, finished */
    int32_t laps[4][2]; /* number of crossings and tick of the latest crossing */
} State;

/* All pixels stay in this client-local mapping. Only inputs and checkpoints
   cross the network. History lets the UI skip paints without skipping physics. */
typedef struct {
    LONG loaded, available, completed, finished;
    unsigned char inputs[HISTORY][4];
    State checks[4];
    LONG sequence;
    State visible;
    uint32_t palette[256];
    unsigned char pixels[320*200];
    int32_t damage[4], cash_units[4], progress[4];
    unsigned char wide_pixels[DRMP_FRAME_HEIGHT*DRMP_WIDE_WIDTH];
    DrmpPostFx post_fx[DRMP_FRAME_HEIGHT*DRMP_WIDE_WIDTH];
} RaceMemory;

extern RaceParticipantIngame raceParticipantIngame[4];
extern int palette[256], screenPtr, userRaceOrder_4A9EA8, framesAfterEndRaceOrCrash_4AA508;
extern int dword_503500, dword_4A9EA4;
extern int deployedMines_464F60, circuitVaiZones_4A685C;
extern int dword_464F14, raceEffectiveWidth_445010, raceEffectiveHalfWidth_445014;
extern int leftMenuInRaceWidth_456AA0;
static RaceMemory *memory;
static int slot;
static int widescreen, classic_width, classic_half_width;
int drmp_view_width = DRMP_CLASSIC_WIDTH;
int drmp_enhanced_graphics;
extern DrmpPostFx drmp_post_fx[DRMP_FRAME_HEIGHT][DRMP_WIDE_WIDTH];
static unsigned seed;
static HANDLE parent;
static unsigned char keys[4];
static LONGLONG tick_period, next_frame;
int drmp_humans, drmp_clock;
static int32_t laps[4][2];

void drmp_lap_crossed(int car, int frame) {
    if (!memory || (unsigned)car >= 4 || frame <= 190 || frame <= laps[car][1]) return;
    ++laps[car][0];
    laps[car][1] = frame;
}

static void release_tick_timer(void) { timeEndPeriod(1); }

void drmp_net_open(void) {
    const char *name = getenv("DRMP_MAPPING");
    if (!name) return;
    drmp_humans = atoi(getenv("DRMP_HUMANS"));
    slot = atoi(getenv("DRMP_SLOT"));
    seed = (unsigned)atoi(getenv("DRMP_SEED"));
    if (drmp_humans < 1 || drmp_humans > 4 || slot < 0 || slot >= drmp_humans) exit(2);
    parent = OpenProcess(SYNCHRONIZE, FALSE, (DWORD)atoi(getenv("DRMP_PARENT")));
    HANDLE handle = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (!handle || !parent) exit(3);
    const char *wide = getenv("DRMP_WIDESCREEN");
    widescreen = wide && !strcmp(wide, "1");
    const char *enhanced = getenv("DRMP_ENHANCED_GRAPHICS");
    drmp_enhanced_graphics = enhanced && !strcmp(enhanced,"1");
    size_t view_size = drmp_enhanced_graphics ? sizeof(RaceMemory) :
        widescreen ? offsetof(RaceMemory,post_fx) : offsetof(RaceMemory,wide_pixels);
    memory = MapViewOfFile(handle, FILE_MAP_ALL_ACCESS, 0, 0, view_size);
    CloseHandle(handle);
    if (!memory) exit(3);
    if (timeBeginPeriod(1) == TIMERR_NOERROR) atexit(release_tick_timer);
    LARGE_INTEGER frequency;
    QueryPerformanceFrequency(&frequency);
    tick_period = frequency.QuadPart / 70;
}

void drmp_next_tick(void) {
    if (!memory) return;
    int next = drmp_clock + 1;
    InterlockedExchange(&memory->loaded, 1);
    while (InterlockedCompareExchange(&memory->available, 0, 0) < next) {
        if (WaitForSingleObject(parent, 1) != WAIT_TIMEOUT) exit(0);
    }
    /* Render runs of unchanged input at simulation speed. After a larger
       delivery gap consume the backlog without dropping any physics steps. */
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    if (!next_frame || memory->available - next >= 3)
        next_frame = now.QuadPart;
    while (now.QuadPart < next_frame) {
        if (WaitForSingleObject(parent, 1) != WAIT_TIMEOUT) exit(0);
        QueryPerformanceCounter(&now);
    }
    if (now.QuadPart - next_frame > 2 * tick_period) next_frame = now.QuadPart;
    next_frame += tick_period;
    if (next == 1) musicPlayMusic();
    memcpy(keys, memory->inputs[next % HISTORY], sizeof(keys));
    drmp_clock = next;
    ++dword_503500;
    dword_4A9EA4 = 1;
    /* Visual effects can consume random numbers depending on the camera.
       Give every physics step the same random stream on every machine. */
    unsigned mix = seed + (unsigned)next * 0x9e3779b9u;
    mix ^= mix >> 16;
    srand(mix * 0x85ebca6bu);
}

void drmp_input(int index) {
    if (!memory || index < 0 || index >= 16) return;
    for (int car = 0; car < drmp_humans; ++car)
        raceParticipantIngame[car].dword_4A7D20[index] = keys[car];
}

void drmp_camera_begin(void) {
    if (memory) userRaceOrder_4A9EA8 = slot;
    if (widescreen) {
        classic_width = raceEffectiveWidth_445010;
        classic_half_width = raceEffectiveHalfWidth_445014;
        drmp_view_width = DRMP_WIDE_WIDTH;
        raceEffectiveWidth_445010 = DRMP_WIDE_WIDTH - leftMenuInRaceWidth_456AA0;
        raceEffectiveHalfWidth_445014 = raceEffectiveWidth_445010 / 2;
        /* Reclaim 32 pixels from the original 96-pixel left pad. This keeps
           the visible 427-pixel row, plus its right pad, within stride 512. */
        dword_464F14 -= 32;
    }
}

static uint32_t hash_bytes(uint32_t hash, const void *value, size_t length) {
    const unsigned char *bytes = value;
    while (length--) hash = (hash ^ *bytes++) * 16777619u;
    return hash;
}

static int clamp_pixel(int value, int first, int last) {
    return value<first ? first : value>last ? last : value;
}

static void capture_wide_frame(void) {
    const unsigned char *source = (const unsigned char *)(uintptr_t)dword_464F14 + 96;
    const int hud = leftMenuInRaceWidth_456AA0;
    /* The network race times the effect on each car. The old global flag
       belongs to Dree's transition effect and stays clear on this path. */
    const int warped = raceParticipantIngame[slot].mushroomPendingTime_4A8050 > 0;
    int vertical[DRMP_WIDE_WIDTH];
    const double phase = drmp_clock*0.12;
    if (warped)
        for (int x=hud; x<DRMP_WIDE_WIDTH; ++x)
            vertical[x]=(int)(6.0*sin(x*0.074-phase));
    for (int y=0; y<DRMP_FRAME_HEIGHT; ++y) {
        const unsigned char *row = source + 512*y;
        unsigned char *out = memory->wide_pixels + DRMP_WIDE_WIDTH*y;
        if (!warped) {
            memcpy(out,row,DRMP_WIDE_WIDTH);
        } else {
            int horizontal=(int)(9.0*sin(y*0.083+phase));
            memcpy(out,row,hud);
            for (int x=hud; x<DRMP_WIDE_WIDTH; ++x) {
                int sx=clamp_pixel(x+horizontal,hud,DRMP_WIDE_WIDTH-1);
                int sy=clamp_pixel(y+vertical[x],0,DRMP_FRAME_HEIGHT-1);
                out[x]=source[512*sy+sx];
            }
        }
    }
    dword_464F14 += 32;
    raceEffectiveWidth_445010 = classic_width;
    raceEffectiveHalfWidth_445014 = classic_half_width;
    drmp_view_width = DRMP_CLASSIC_WIDTH;
}

void drmp_camera_end(void) {
    if (!memory) return;
    userRaceOrder_4A9EA8 = 0;
    InterlockedIncrement(&memory->sequence);
    State *state = &memory->visible;
    state->tick = drmp_clock;
    memcpy(state->laps, laps, sizeof(laps));
    uint32_t hash = 2166136261u;
    for (int i = 0; i < 4; ++i) {
        RaceParticipantIngame *car = &raceParticipantIngame[i];
        state->cars[i][0] = (int)car->absolutePositionX_4A7DB4;
        state->cars[i][1] = (int)car->absolutePositionY_4A7DB8;
        state->cars[i][2] = car->currentLap_4A7E08;
        state->cars[i][3] = car->racePosition_4A7E09;
        state->cars[i][4] = car->hasFinishedTheRace_4A7E0C;
        /* Race position in fixed-point laps, using Dree's ordered AI sectors. */
        int zones = circuitVaiZones_4A685C;
        int sector = car->actualVaiZone_4A7D00;
        memory->progress[i] = car->hasFinishedTheRace_4A7E0C ? 65536 * car->currentLap_4A7E08 :
            65536 * (car->currentLap_4A7E08 - 1) +
            (zones > 0 && sector >= 0 && sector <= zones ? 65536 * sector / zones : 0);
        memory->cash_units[i] = raceParticipant2[i].moneyPicked;
        int life = raceParticipant2[i].damageBar_4A6898;
        memory->damage[i] = life <= 0 ? 100 : life >= 102400 ? 0 : (102400-life)/1024;
        hash = hash_bytes(hash, &car->absolutePositionX_4A7DB4, sizeof(float)*2);
        hash = hash_bytes(hash, &car->carAngle_4A7DAC, sizeof(float));
        hash = hash_bytes(hash, &car->carVelocity_4A7DB0, sizeof(double));
        hash = hash_bytes(hash, &raceParticipant2[i].damageBar_4A6898, sizeof(int));
        hash = hash_bytes(hash, &raceParticipant2[i].spikes, sizeof(int));
        hash = hash_bytes(hash, &raceParticipant2[i].mines, sizeof(int));
        hash = hash_bytes(hash, &raceParticipant2[i].weaponsBar_4A68B0, 2*sizeof(int));
    }
    for (int i = 0; i < 16; ++i)
        hash = hash_bytes(hash, &powerups[i], 3*sizeof(int));
    hash = hash_bytes(hash, &deployedMines_464F60, sizeof(int));
    hash = hash_bytes(hash, raceMines, deployedMines_464F60 * sizeof(raceMines[0]));
    state->hash = hash_bytes(hash, state->cars, sizeof(state->cars));
    if (drmp_clock % CHECK_INTERVAL == 0)
        memory->checks[(drmp_clock / CHECK_INTERVAL) % 4] = *state;
    memcpy(memory->palette, palette, sizeof(memory->palette));
    memcpy(memory->pixels, (const void *)screenPtr, sizeof(memory->pixels));
    if (drmp_enhanced_graphics) {
        /* The mushroom warps the indexed image after the light pass. Keep
           that effect intact rather than applying unwarped edge data. */
        const int width=drmp_view_width;
        if (raceParticipantIngame[slot].mushroomPendingTime_4A8050 > 0) {
            memset(memory->post_fx,0,sizeof(DrmpPostFx)*width*DRMP_FRAME_HEIGHT);
        } else {
            for (int y=0; y<DRMP_FRAME_HEIGHT; ++y)
                memcpy(memory->post_fx+y*width,drmp_post_fx[y],sizeof(DrmpPostFx)*width);
        }
    }
    if (widescreen) capture_wide_frame();
    InterlockedIncrement(&memory->sequence);
    InterlockedExchange(&memory->completed, drmp_clock);
    if (framesAfterEndRaceOrCrash_4AA508 > 300)
        InterlockedExchange(&memory->finished, drmp_clock);
}

int drmp_listener(void) {
    return memory ? slot : userRaceOrder_4A9EA8;
}
