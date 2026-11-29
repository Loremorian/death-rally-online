/* Dree's effect banks are XM instruments. FMOD owns the decoded samples and
   loop points; Death Rally supplies its own channel, volume and pitch events. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "sfx/sound.h"
#include "sfx/soundEffects.h"
#include "diagnostics.h"

enum { VOICES = 14, FIRST_CHANNEL = 48, MAX_INSTRUMENTS = 128 };
typedef struct { FSOUND_SAMPLE *sample; int hz, volume, period_at_zero; } Effect;
typedef struct { const Effect *effect; int volume; } Voice;
static FMUSIC_MODULE *bank;
static Effect effects[MAX_INSTRUMENTS+1];
static Voice voices[VOICES];
static int master, trace, race_bank, menu_bank;

static unsigned word(const unsigned char *p) { return p[0] | ((unsigned)p[1] << 8); }
static uint32_t dword(const unsigned char *p) { return word(p) | ((uint32_t)word(p+2) << 16); }

/* FMOD numbers samples consecutively. Game events use 1-based instrument
   numbers, including empty instruments. XM relative note and fine tune give
   the playback rate at C-4; FMOD's raw sample default is the device rate. */
static int index_bank(const unsigned char *p, size_t len) {
    if (len < 80 || memcmp(p, "Extended Module: ", 17) || dword(p+60) > len-60) return 0;
    size_t pos = 60 + dword(p+60);
    unsigned instruments = word(p+72), sample = 0;
    if (instruments > MAX_INSTRUMENTS) return 0;
    for (unsigned i = 0; i < word(p+70); ++i) {
        if (len-pos < 9) return 0;
        uint32_t header = dword(p+pos);
        unsigned packed = word(p+pos+7);
        if (header < 9 || header > len-pos || packed > len-pos-header) return 0;
        pos += header + packed;
    }
    for (unsigned i = 1; i <= instruments; ++i) {
        if (len-pos < 29) return 0;
        uint32_t header = dword(p+pos);
        unsigned count = word(p+pos+27);
        if (header < 29 || header > len-pos) return 0;
        if (!count) { pos += header; continue; }
        if (header < 33+96) return 0;
        uint32_t stride = dword(p+pos+29);
        unsigned mapped = p[pos+33+48]; /* C-4 in this instrument's key map */
        pos += header;
        if (stride < 40 || count > (len-pos)/stride || mapped >= count) return 0;
        size_t data = pos + count*stride;
        for (unsigned j = 0; j < count; ++j, ++sample) {
            const unsigned char *h = p+pos+j*stride;
            uint32_t bytes = dword(h);
            if (bytes > len-data) return 0;
            data += bytes;
            if (j == mapped && bytes) {
                effects[i].sample = FMUSIC_GetSample(bank, sample);
                double note = (int8_t)h[16] + (int8_t)h[13]/128.0;
                effects[i].hz = (int)(8363.0 * pow(2.0, note/12.0) + .5);
                effects[i].volume = h[12];
                effects[i].period_at_zero = 7680 - (46 + (int8_t)h[16]) * 64 - (int8_t)h[13] / 2;
            }
        }
        pos = data;
    }
    return 1;
}

void drmp_sfx_close(void) {
    if (!bank) return;
    for (int i = 0; i < VOICES; ++i) {
        FSOUND_StopSound(FIRST_CHANNEL+i);
        FSOUND_SetReserved(FIRST_CHANNEL+i, FALSE);
    }
    memset(voices, 0, sizeof(voices));
    memset(effects, 0, sizeof(effects));
    FMUSIC_FreeSong(bank);
    bank = NULL;
}

void drmp_sfx_open(const void *data, int size, const char *name) {
    drmp_sfx_close();
    if (!data || size <= 0) return;
    bank = FMUSIC_LoadSongEx(data, 0, size, FSOUND_LOADMEMORY, NULL, 0);
    if (!bank || !index_bank(data, size)) {
        diagnosticLog("Unable to load XM sound effects");
        drmp_sfx_close();
        return;
    }
    master = 255;
    race_bank = name && !_stricmp(name, "GEN-EFE.CMF");
    menu_bank = name && !_stricmp(name, "MEN-SAM.CMF");
    trace = getenv("DRMP_TRACE_AUDIO") != NULL;
    for (int i = 0; i < VOICES; ++i) FSOUND_SetReserved(FIRST_CHANNEL+i, TRUE);
}

static int original_pickup_effect(const Effect *effect) {
    return race_bank && (effect==effects+GEN_EFE_MINE || effect==effects+GEN_EFE_SIENI);
}

static void volume(int i) {
    const Voice *v = &voices[i];
    if (original_pickup_effect(v->effect))
        FSOUND_SetVolume(FIRST_CHANNEL+i, master*(v->volume>>10)/64);
    else if (v->effect)
        FSOUND_SetVolume(FIRST_CHANNEL+i, (int)((int64_t)master*v->volume*v->effect->volume/(65536*64)));
}

int drmp_sfx_master(int value) {
    master = value < 0 ? 0 : value > 255 ? 255 : value;
    for (int i = 0; i < VOICES; ++i) volume(i);
    return 1;
}

int drmp_sfx_adjust(int channel, int loudness, int pitch) {
    int i = channel-1;
    if ((unsigned)i >= VOICES || !voices[i].effect) return 0;
    voices[i].volume = loudness < 0 ? 0 : loudness > 65536 ? 65536 : loudness;
    volume(i);
    const Effect *effect = voices[i].effect;
    int hz;
    if (original_pickup_effect(effect) ||
        (race_bank && channel == 1 && effect >= effects + 25 && effect <= effects + 30) ||
        (menu_bank && (effect == effects+28 || effect == effects+31 || effect == effects+4))) {
        /* Windows dr.exe 0x43EBD0 quantizes the XM period, then 0x43E8C0
           converts it to Hz. Six semitones per pitch unit is exponential. */
        int period = (int)(effect->period_at_zero - pitch * (384.0 / 65536.0));
        hz = (int)(8363.0 * pow(2.0, (4608 - period) * (double)(1.0f / 768.0f)));
    } else {
        hz = (int)((int64_t)effect->hz * pitch / 65536);
    }
    return FSOUND_SetFrequency(FIRST_CHANNEL+i, hz);
}

int drmp_sfx_play(int channel, unsigned id, int offset, int loudness, int pitch) {
    int i = channel-1;
    if ((unsigned)i >= VOICES || id > MAX_INSTRUMENTS || !effects[id].sample) return 0;
    if (FSOUND_PlaySoundEx(FIRST_CHANNEL+i, effects[id].sample, NULL, TRUE) < 0) return 0;
    voices[i].effect = &effects[id];
    drmp_sfx_adjust(channel, loudness, pitch);
    FSOUND_SetPan(FIRST_CHANNEL+i, 128);
    if (offset > 0) FSOUND_SetCurrentPosition(FIRST_CHANNEL+i, offset);
    FSOUND_SetPaused(FIRST_CHANNEL+i, FALSE);
    if (trace) diagnosticLog("SFX play voice=%d id=%u rate=%d volume=%d playing=%d",
        channel, id, FSOUND_GetFrequency(FIRST_CHANNEL+i), FSOUND_GetVolume(FIRST_CHANNEL+i),
        FSOUND_IsPlaying(FIRST_CHANNEL+i));
    return 1;
}

int drmp_sfx_stop(int channel) {
    int i = channel-1;
    if ((unsigned)i >= VOICES || !voices[i].effect) return 0;
    voices[i].effect = NULL;
    if (trace) diagnosticLog("SFX stop voice=%d", channel);
    return FSOUND_StopSound(FIRST_CHANNEL+i);
}

/* Simulation always uses the same driver index on all peers; sound follows
   the local listener without changing gameplay state or random decisions. */
#include "raceParticipant.h"
extern RaceParticipantIngame raceParticipantIngame[4];
extern int numberOfParticipants_508D24, drmp_humans;
int drmp_listener(void);

void drmp_pickup_sound(int driver) {
    int listener=drmp_listener();
    if (driver==listener) {
        loadMenuSoundEffect(4,GEN_EFE_MINE,0,0x9000,0x21000);
    } else {
        int dx=(int)(raceParticipantIngame[driver].absolutePositionX_4A7DB4 - raceParticipantIngame[listener].absolutePositionX_4A7DB4);
        int dy=(int)(raceParticipantIngame[driver].absolutePositionY_4A7DB8 - raceParticipantIngame[listener].absolutePositionY_4A7DB8);
        int level=0x9000-75*(int)sqrt((double)dx*dx+(double)dy*dy);
        if(level>0x1000) loadMenuSoundEffect(10,GEN_EFE_MINE,0,level,0x21000);
    }
}

static int distance_volume(int car, int listener, int start, int falloff) {
    double dx = raceParticipantIngame[car].absolutePositionX_4A7DB4 - raceParticipantIngame[listener].absolutePositionX_4A7DB4;
    double dy = raceParticipantIngame[car].absolutePositionY_4A7DB8 - raceParticipantIngame[listener].absolutePositionY_4A7DB8;
    return start - falloff*(int)sqrt(dx*dx + dy*dy);
}

void drmp_car_horns(int index) {
    int listener = drmp_listener();
    for (int i=0; i<numberOfParticipants_508D24; ++i) {
        RaceParticipantIngame *car = &raceParticipantIngame[i];
        int horn = (car->dword_4A7D20[index] & 0x42) == 0x42;
        if (horn) car->dword_4A7D20[index] &= ~0x42;
        int held = horn && !car->hasFinishedTheRace_4A7E0C;
        if (held != car->dword_4A8058) {
            car->dword_4A8058 = held;
            if (held) {
                int level = i == listener ? 65536 : distance_volume(i, listener, 38144, 88);
                if (level > 0) loadMenuSoundEffect(11+i, 33+(raceParticipant2[i].carType > 1),
                                                  0, level, (33+i)*4096);
            } else stopSoundChannel_43C3E0(11+i);
        }
    }
}

void drmp_pedestrian_hit(int driver) {
    int listener = drmp_listener();
    int level = driver == listener ? 36864 : distance_volume(driver, listener, 65536, 75);
    /* Consume the same random number for a network hit on every peer. */
    if (drmp_humans || level > 4096) {
        int id = 7 + rand()%3;
        if (level > 4096) {
            if (trace) diagnosticLog("SFX pedestrian collision driver=%d id=%d", driver, id);
            loadMenuSoundEffect(3, id, 0, level, 327680);
        }
    }
}

int drmp_engine_sample(void) {
    int model = raceParticipant2[drmp_listener()].carType;
    /* GEN-EFE has six engine loops. The sample after Deliverator is a voice. */
    return model == 6 ? GEN_EFE_DELIVERATOR : GEN_EFE_KUPLA + model;
}

void drmp_engine_pitch(void) {
    int i = drmp_listener();
    RaceParticipantIngame *car = &raceParticipantIngame[i];
    double engine = raceParticipant2[i].efectiveEngine_4A6884;
    if (engine <= 0 || raceParticipant2[i].damageBar_4A6898 <= 0 || car->hasFinishedTheRace_4A7E0C) {
        stopSoundChannel_43C3E0(1);
        return;
    }
    float speed = (float)fabs(car->carVelocity_4A7DB0 / engine);
    int pitch = 163840 + car->dword_4A7E9C + (int)(5*car->dword_4A7EA0*speed);
    sub_43C1B0(1, 65536, pitch);
}

void drmp_sfx_meter(int tick) {
    if (!trace || tick%14 != 0) return;
    for (int i=0; i<VOICES; ++i) {
        if (!voices[i].effect || !FSOUND_IsPlaying(FIRST_CHANNEL+i)) continue;
        float left=0, right=0;
        FSOUND_GetCurrentLevels(FIRST_CHANNEL+i, &left, &right);
        diagnosticLog("SFX mix tick=%d voice=%d id=%d hz=%d peak=%.5f pos=%u",
            tick, i+1, (int)(voices[i].effect-effects), FSOUND_GetFrequency(FIRST_CHANNEL+i),
            left>right ? left : right, FSOUND_GetCurrentPosition(FIRST_CHANNEL+i));
    }
}
