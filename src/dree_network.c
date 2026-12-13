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
int drawLeftRaceBar_414220(void);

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
    unsigned char wide_pixels[DRMP_FRAME_HEIGHT*DRMP_ULTRA_WIDTH];
    DrmpPostFx post_fx[DRMP_FRAME_HEIGHT*DRMP_ULTRA_WIDTH];
    DrmpMotion motion;
} RaceMemory;

extern RaceParticipantIngame raceParticipantIngame[4];
extern int palette[256], screenPtr, userRaceOrder_4A9EA8, framesAfterEndRaceOrCrash_4AA508;
extern int dword_503500, dword_4A9EA4;
extern int deployedMines_464F60, circuitVaiZones_4A685C;
extern int dword_464F14, raceEffectiveWidth_445010, raceEffectiveHalfWidth_445014;
extern int leftMenuInRaceWidth_456AA0;
static RaceMemory *memory;
static int motion_enabled;
static DrmpMotion layers;
static int slot;
static int camera_width, classic_width, classic_half_width;
static int classic_buffer;
static unsigned char ultra_buffer[768 * (DRMP_FRAME_HEIGHT + 48)];
int drmp_view_stride = 512;
int drmp_view_width = DRMP_CLASSIC_WIDTH;
int drmp_enhanced_graphics;
extern DrmpPostFx drmp_post_fx[DRMP_FRAME_HEIGHT][DRMP_ULTRA_WIDTH];
static unsigned seed;
static HANDLE parent;
static unsigned char keys[4];
static LONGLONG tick_period, next_frame;
int drmp_humans, drmp_clock, drmp_demo;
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
    const char *demo = getenv("DRMP_DEMO");
    drmp_demo = demo && !strcmp(demo,"1") && drmp_humans == 1 && slot == 0;
    parent = OpenProcess(SYNCHRONIZE, FALSE, (DWORD)atoi(getenv("DRMP_PARENT")));
    HANDLE handle = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name);
    if (!handle || !parent) exit(3);
    const char *wide = getenv("DRMP_WIDESCREEN");
    camera_width = wide && !strcmp(wide, "2") ? DRMP_ULTRA_WIDTH :
        wide && !strcmp(wide, "1") ? DRMP_WIDE_WIDTH : DRMP_CLASSIC_WIDTH;
    const char *enhanced = getenv("DRMP_ENHANCED_GRAPHICS");
    drmp_enhanced_graphics = enhanced && !strcmp(enhanced,"1");
    const char *motion = getenv("DRMP_MOTION");
    motion_enabled = drmp_enhanced_graphics && motion && !strcmp(motion,"1");
    size_t view_size = motion_enabled ? sizeof(RaceMemory) :
        drmp_enhanced_graphics ? offsetof(RaceMemory,motion) :
        camera_width != DRMP_CLASSIC_WIDTH ? offsetof(RaceMemory,post_fx) : offsetof(RaceMemory,wide_pixels);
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
    if (!memory || drmp_demo || index < 0 || index >= 16) return;
    for (int car = 0; car < drmp_humans; ++car)
        raceParticipantIngame[car].dword_4A7D20[index] = keys[car];
}

void drmp_camera_begin(void) {
    if (drmp_demo && (raceParticipant2[slot].damageBar_4A6898 <= 0 ||
                      raceParticipantIngame[slot].hasFinishedTheRace_4A7E0C)) {
        int best = 5;
        for (int i=0; i<4; ++i) {
            int place = raceParticipantIngame[i].racePosition_4A7E09;
            if (raceParticipant2[i].damageBar_4A6898 > 0 &&
                !raceParticipantIngame[i].hasFinishedTheRace_4A7E0C && place < best) {
                best = place;
                slot = i;
            }
        }
    }
    if (memory) userRaceOrder_4A9EA8 = slot;
    if (camera_width > DRMP_CLASSIC_WIDTH) {
        classic_width = raceEffectiveWidth_445010;
        classic_half_width = raceEffectiveHalfWidth_445014;
        drmp_view_width = camera_width;
        raceEffectiveWidth_445010 = camera_width - leftMenuInRaceWidth_456AA0;
        raceEffectiveHalfWidth_445014 = raceEffectiveWidth_445010 / 2;
        /* Reclaim 32 pixels from the original 96-pixel left pad. This keeps
           the visible 427-pixel row, plus its right pad, within stride 512. */
        classic_buffer = dword_464F14;
        if (camera_width == DRMP_ULTRA_WIDTH) {
            drmp_view_stride = 768;
            dword_464F14 = (int)(uintptr_t)(ultra_buffer + 24*drmp_view_stride);
        } else {
            dword_464F14 -= 32;
        }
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

/* Keep the original HUD's packed offsets and blitters on its 512-byte surface. */
void drmp_draw_large_hud(void) {
    if (drmp_view_stride == 512) {
        drawLeftRaceBar_414220();
        return;
    }
    const int surface = dword_464F14, stride = drmp_view_stride;
    dword_464F14 = classic_buffer;
    drmp_view_stride = 512;
    drawLeftRaceBar_414220();
    dword_464F14 = surface;
    drmp_view_stride = stride;
    for (int y=0; y<DRMP_FRAME_HEIGHT; ++y)
        memcpy((void *)(uintptr_t)(surface + 96 + stride*y),
               (const void *)(uintptr_t)(classic_buffer + 96 + 512*y), leftMenuInRaceWidth_456AA0);
}

static void capture_wide_frame(void) {
    const unsigned char *source = (const unsigned char *)(uintptr_t)dword_464F14 + 96;
    const int hud = leftMenuInRaceWidth_456AA0, width = camera_width;
    /* The network race times the effect on each car. The old global flag
       belongs to Dree's transition effect and stays clear on this path. */
    const int warped = raceParticipantIngame[slot].mushroomPendingTime_4A8050 > 0;
    int vertical[DRMP_ULTRA_WIDTH];
    const double phase = drmp_clock*0.12;
    if (warped)
        for (int x=hud; x<width; ++x)
            vertical[x]=(int)(6.0*sin(x*0.074-phase));
    for (int y=0; y<DRMP_FRAME_HEIGHT; ++y) {
        const unsigned char *row = source + drmp_view_stride*y;
        unsigned char *out = memory->wide_pixels + width*y;
        if (!warped) {
            memcpy(out,row,width);
        } else {
            int horizontal=(int)(9.0*sin(y*0.083+phase));
            memcpy(out,row,hud);
            for (int x=hud; x<width; ++x) {
                int sx=clamp_pixel(x+horizontal,hud,width-1);
                int sy=clamp_pixel(y+vertical[x],0,DRMP_FRAME_HEIGHT-1);
                out[x]=source[drmp_view_stride*sy+sx];
            }
        }
    }
    dword_464F14 = classic_buffer;
    drmp_view_stride = 512;
    raceEffectiveWidth_445010 = classic_width;
    raceEffectiveHalfWidth_445014 = classic_half_width;
    drmp_view_width = DRMP_CLASSIC_WIDTH;
}

/* Called after the headlight pass and before the first car. Save only the
   underlying road covered by each non-transparent sprite pixel. */
void drmp_capture_road(void) {
    if (!motion_enabled) return;
    extern int circuitImageOffsetX_456ABC, circuitImageOffsetY_456AC0;
    extern void *participantCarBpk_5034FC;
    layers.valid = !raceParticipantIngame[slot].mushroomPendingTime_4A8050 &&
                   leftMenuInRaceWidth_456AA0 == 64;
    if (!layers.valid) return;
    layers.camera_x = circuitImageOffsetX_456ABC;
    layers.camera_y = circuitImageOffsetY_456AC0;
    const unsigned char *screen=(const unsigned char *)(uintptr_t)dword_464F14+96;
    for (int i=0;i<4;i++) {
        const RaceParticipantIngame *p=&raceParticipantIngame[i];
        DrmpCarLayer *layer=&layers.car[i];
        layer->x=p->inScreenPositionX_4A7D04;
        layer->y=p->inScreenPositionY_4A7D08;
        memset(layer->mask,0,sizeof(layer->mask));
        if (layer->x<=44 || layer->x>=camera_width+20 || layer->y<=-20 || layer->y>=220) continue;
        const unsigned char *sprite=(const unsigned char *)participantCarBpk_5034FC+p->participantBpkOffser_4A7D10;
        for (int y=0;y<40;++y) {
            int sy=layer->y+y-20;
            if ((unsigned)sy>=200) continue;
            for (int x=0;x<40;++x) {
                int sx=layer->x+x-20, j=y*40+x;
                if (sx<64 || sx>=camera_width || !sprite[j]) continue;
                layer->mask[j]=sprite[j];
                layer->road[j]=screen[sy*drmp_view_stride+sx];
            }
        }
    }
}

static void publish_motion(void) {
    extern int trxVARJOTab_466F00[257];
    const unsigned char *shadow=(const unsigned char *)trxVARJOTab_466F00;
    const unsigned char *pixels=camera_width==320 ? memory->pixels : memory->wide_pixels;
    if (raceParticipantIngame[slot].mushroomPendingTime_4A8050>0) layers.valid=0;
    if (layers.valid) for(int i=0;i<4;i++) {
        DrmpCarLayer *layer=&layers.car[i];
        for(int j=0;j<DRMP_CAR_AREA;j++) {
            unsigned char index=layer->mask[j];
            if(!index) continue;
            int x=layer->x+j%40-20, y=layer->y+j/40-20;
            unsigned char final=pixels[y*camera_width+x];
            /* Keep scenery and effects drawn over the car in the world layer. */
            if (final!=index) {
                if (final==shadow[index]) layer->road[j]=shadow[layer->road[j]];
                else layer->mask[j]=0;
            }
        }
    }
    memory->motion=layers;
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
    if (camera_width > DRMP_CLASSIC_WIDTH) capture_wide_frame();
    if (motion_enabled) publish_motion();
    InterlockedIncrement(&memory->sequence);
    InterlockedExchange(&memory->completed, drmp_clock);
    if (framesAfterEndRaceOrCrash_4AA508 > 300)
        InterlockedExchange(&memory->finished, drmp_clock);
}

int drmp_listener(void) {
    return memory ? slot : userRaceOrder_4A9EA8;
}
