#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "raceParticipant.h"
#include "cars.h"
#include "classic_rivals.h"
#include "diagnostics.h"
#include "sfx/minifmod/fmod.h"

extern RaceParticipant raceParticipant[4];
extern RaceParticipantIngame raceParticipantIngame[4];
extern int numberOfLaps, firstRacePlayed_464F44, raceFrame_481E14;
extern char raceFilePrefix_45EA50[8];
extern int __argc;
extern char **__argv;
void startRace(int, int);
int setWindowCaption2(void);
void drmp_restore_window(int);
int extractFromBpa(char *, void *, char *);
long long recalculateSDLTicks_43C740(void);

extern int drmp_humans, drmp_demo;
extern int framesAfterEndRaceOrCrash_4AA508;
extern float drvdat_4796A0[256], trxDRVDat_501280[2048];
void drmp_net_open(void);
static int smoke_frames;
static int legacy_bot_steering;
int drmp_quickrace_active;
int drmp_pickup_value;
int drmp_unlimited_mines, drmp_unlimited_turbo;
extern FMUSIC_MODULE *musicModule;

float drmp_steering_factor(int driver, unsigned char zone) {
    int humans = drmp_demo ? 0 : (drmp_humans ? drmp_humans : 1);
    if (legacy_bot_steering && driver >= humans) {
        /* Dree copied from float 400. Its zero-initialized buffer extended
           beyond the 512 floats actually present in the track file. */
        int index = 400 + zone;
        return index < 512 ? trxDRVDat_501280[index] : 0.0f;
    }
    return drvdat_4796A0[zone];
}

static int number(const char *s, int lo, int hi) {
    char *end;
    long value = strtol(s, &end, 10);
    if (!*s || *end || value < lo || value > hi) {
        diagnosticLog("Invalid option: %s", s);
        exit(2);
    }
    return (int)value;
}

void drmp_sfx_meter(int tick);
int drmp_dree_frame(void) {
    if (drmp_quickrace_active) drmp_sfx_meter(raceFrame_481E14);
    if (raceFrame_481E14 == 70 && musicModule) {
        diagnosticLog("Music %s-MUS.CMF: output=%d playing=%d time_ms=%d volume=%d",
                      raceFilePrefix_45EA50, FSOUND_GetOutput(), FMUSIC_IsPlaying(musicModule),
                      FMUSIC_GetTime(musicModule), FMUSIC_GetMasterVolume(musicModule));
    }
    if (smoke_frames && raceFrame_481E14 >= smoke_frames) {
        int i;
        for (i = 0; i < 4; ++i)
            diagnosticLog("SMOKE car=%d frame=%d lap=%d position=%d mines=%d spikes=%d", i, raceFrame_481E14,
                          raceParticipantIngame[i].currentLap_4A7E08,
                          raceParticipantIngame[i].racePosition_4A7E09, raceParticipant2[i].mines,
                          raceParticipant2[i].spikes);
        return 1;
    }
    return 0;
}

static void publish_solo_places(void) {
    const char *key = getenv("DRMP_SOLO_PLACES");
    if (drmp_humans || !key || framesAfterEndRaceOrCrash_4AA508 <= 300) return;
    HANDLE mapping = OpenFileMappingA(FILE_MAP_WRITE, FALSE, key);
    if (!mapping) return;
    unsigned char *places = MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, 4);
    if (places) {
        for (int i = 0; i < 4; ++i) places[i] = raceParticipantIngame[i].racePosition_4A7E09;
        UnmapViewOfFile(places);
    }
    CloseHandle(mapping);
}

/* DOS Watcom 10.6 career draws: money, engine, tires, armor, in rank order.
   Keep this seed separate from simulation and rendering randomness. */
static unsigned career_roll(unsigned *seed) {
    *seed = *seed * 0x41c64e6du + 0x3039u;
    return (*seed >> 16) & 0x7fffu;
}

int drmp_dree_quickrace(void) {
    int i, enabled = 0, track = 1, car = 0, laps = 4;
    int engine = 0, tire = 0, armour = 0;
    int equipment[4]={0}, sabotage_damage[4]={0};
    int mines = 0, spikes = 0;
    int bot_car = -1;
    int bot_cars[3] = {-1,-1,-1};
    int loadouts_by_slot[4][5] = {{-1},{-1},{-1},{-1}};
    int rival_ids[4] = {0}, custom_grid = 0;
    unsigned char rival_colors[256][3];
    extern char driverNames[20][20];
    int colors[4][3] = {{63,8,8},{8,25,63},{63,55,5},{8,55,20}};
    for (i = 1; i < __argc; ++i) if (!strcmp(__argv[i], "--quick-race")) enabled = 1;
    if (!enabled) return 0;
    drmp_quickrace_active = 1;
    drmp_restore_window(wglGetCurrentContext() != NULL);
    setWindowCaption2();
    recalculateSDLTicks_43C740();
    for (i = 1; i < __argc; ++i) {
        if (!strcmp(__argv[i], "--track") && i+1 < __argc) track = number(__argv[++i], 1, 10);
        else if (!strcmp(__argv[i], "--car") && i+1 < __argc) car = number(__argv[++i], 0, 6);
        else if (!strcmp(__argv[i], "--bot-car") && i+1 < __argc) bot_car = number(__argv[++i], -1, 6);
        else if (!strcmp(__argv[i], "--equipment") && i+3 < __argc) {
            int driver=number(__argv[++i],0,3);
            equipment[driver]=number(__argv[++i],0,7);
            sabotage_damage[driver]=number(__argv[++i],0,49);
        }
        else if (!strcmp(__argv[i], "--driver") && i+6 < __argc) {
            int *d = loadouts_by_slot[number(__argv[++i],0,3)];
            d[0] = number(__argv[++i],0,5);
            d[1] = number(__argv[++i],0,cars[d[0]].engineUpgrades);
            d[2] = number(__argv[++i],0,cars[d[0]].tireUpgrades);
            d[3] = number(__argv[++i],0,cars[d[0]].armourUpgrades);
            d[4] = number(__argv[++i],0,99);
        }
        else if (!strcmp(__argv[i], "--bot-cars") && i+3 < __argc) {
            for (int j = 0; j < 3; ++j) bot_cars[j] = number(__argv[++i], -1, 6);
        }
        else if (!strcmp(__argv[i], "--rivals") && i+4 < __argc) {
            custom_grid = 1;
            for (int slot = 0; slot < 4; ++slot) rival_ids[slot] = number(__argv[++i], 0, 19);
        }
        else if (!strcmp(__argv[i], "--laps") && i+1 < __argc) laps = number(__argv[++i], 1, 20);
        else if (!strcmp(__argv[i], "--engine") && i+1 < __argc) engine = number(__argv[++i], 0, 4);
        else if (!strcmp(__argv[i], "--tire") && i+1 < __argc) tire = number(__argv[++i], 0, 4);
        else if (!strcmp(__argv[i], "--armour") && i+1 < __argc) armour = number(__argv[++i], 0, 4);
        else if (!strcmp(__argv[i], "--pickup-value") && i+1 < __argc) drmp_pickup_value = number(__argv[++i],1,500);
        else if (!strcmp(__argv[i], "--mines") && i+1 < __argc) mines = number(__argv[++i], 0, 1);
        else if (!strcmp(__argv[i], "--unlimited-mines") && i+1 < __argc) drmp_unlimited_mines = number(__argv[++i], 0, 1);
        else if (!strcmp(__argv[i], "--unlimited-turbo") && i+1 < __argc) drmp_unlimited_turbo = number(__argv[++i], 0, 1);
        else if (!strcmp(__argv[i], "--spikes") && i+1 < __argc) spikes = number(__argv[++i], 0, 1);
        else if (!strcmp(__argv[i], "--paints")) {
            unsigned char palette[256][3];
            if (i + 4 >= __argc) exit(2);
            extractFromBpa("MENU.BPA", palette, "COPPER.PAL");
            for (int slot = 0; slot < 4; ++slot) {
                int index = number(__argv[++i], 0, 255);
                for (int rgb = 0; rgb < 3; ++rgb) colors[slot][rgb] = palette[index][rgb];
            }
        }
        else if (!strcmp(__argv[i], "--bot-mode")) {
            if (++i >= __argc || (strcmp(__argv[i], "original") && strcmp(__argv[i], "dree"))) {
                diagnosticLog("Expected --bot-mode original or dree");
                exit(2);
            }
            legacy_bot_steering = !strcmp(__argv[i], "dree");
        }
        else if (!strcmp(__argv[i], "--smoke-frames") && i+1 < __argc) smoke_frames = number(__argv[++i], 1, 10000);
    }
    if ((car == 6 && (engine || tire || armour)) || engine > cars[car].engineUpgrades || tire > cars[car].tireUpgrades || armour > cars[car].armourUpgrades) {
        diagnosticLog("Invalid upgrades for car %d", car);
        exit(2);
    }
    drmp_net_open();
    srand(drmp_humans ? (unsigned)atoi(getenv("DRMP_SEED")) : 1);
    const char *seed_text = getenv("DRMP_SEED");
    unsigned setup_seed = seed_text ? (unsigned)strtoul(seed_text, NULL, 10) : GetTickCount();
    unsigned loadouts[20][3], used = 0;
    int order[20];
    for (int rank = 0; rank < 20; ++rank) {
        order[rank] = rank;
        career_roll(&setup_seed);
        for (int part = 0; part < 3; ++part) loadouts[rank][part] = career_roll(&setup_seed);
    }
    numberOfLaps = laps;
    firstRacePlayed_464F44 = 0;
    snprintf(raceFilePrefix_45EA50, sizeof(raceFilePrefix_45EA50), "TR%d", track == 10 ? 0 : track);
    memset(raceParticipant, 0, sizeof(RaceParticipant)*4);
    extractFromBpa("MENU.BPA", rival_colors, "CARCOL.PAL");
    for (i = 0; i < 4; ++i) {
        RaceParticipant *p = &raceParticipant[i];
        int bot = drmp_demo || i >= (drmp_humans ? drmp_humans : 1);
        p->carType = car;
        if (!bot) {
            char key[] = "DRMP_NAME0";
            key[9] += i;
            const char *name = getenv(key);
            snprintf(p->name, sizeof(p->name), "%s", name ? name : "PLAYER");
            for (int rank = 0; rank < 20; ++rank)
                if (!_stricmp(driverNames[rank], p->name)) used |= 1u << rank;
            p->engine = engine;
            p->tire = tire;
            p->armour = armour;
        } else {
            int model = drmp_demo && i == 0 ? car : bot_cars[i - (drmp_humans ? drmp_humans : 1)];
            p->carType = model >= 0 ? model : bot_car >= 0 ? bot_car : car;
            if (!custom_grid) rival_ids[i] = pick_classic_rival(p->carType, order, used);
            int rival = rival_ids[i];
            used |= 1u << rival;
            snprintf(p->name, sizeof(p->name), "%s", driverNames[rival]);
            p->engine = loadouts[rival][0] % cars[p->carType].engineUpgrades;
            p->tire = loadouts[rival][1] % cars[p->carType].tireUpgrades;
            p->armour = loadouts[rival][2] % cars[p->carType].armourUpgrades;
        }
        if (loadouts_by_slot[i][0]>=0) {
            int *d=loadouts_by_slot[i];
            p->carType=d[0]; p->engine=d[1]; p->tire=d[2]; p->armour=d[3]; p->damage=d[4];
        }
        p->useWeapons = 1;
        p->mines = (mines || drmp_unlimited_mines) ? 8 : 0;
        p->spikes = spikes || (equipment[i] & 2);
        if (equipment[i] & 1) p->mines=8;
        p->rocket = !!(equipment[i] & 4);
        if (p->damage < sabotage_damage[i]) p->damage=sabotage_damage[i];
        p->difficulty = bot ? 1 : 3;
        if (p->carType == 6) {
            p->engine = p->tire = p->armour = 0;
            p->difficulty = 1; /* Original armed Adversary, medium difficulty. */
        }
        p->r = colors[i][0]; p->g = colors[i][1]; p->b = colors[i][2];
        if (bot) {
            p->r = rival_colors[rival_ids[i]][0];
            p->g = rival_colors[rival_ids[i]][1];
            p->b = rival_colors[rival_ids[i]][2];
        }
        diagnosticLog("GRID slot=%d name=%s model=%d engine=%d tires=%d armor=%d rgb=%d,%d,%d",
                      i, p->name, p->carType, p->engine, p->tire, p->armour, p->r, p->g, p->b);
    }
    diagnosticLog("DRMP quick race: track=%d car=%d laps=%d bots=%d", track, car, laps, drmp_demo ? 4 : 4-(drmp_humans ? drmp_humans : 1));
    diagnosticLog("Player upgrades: engine=%d tires=%d armour=%d", engine, tire, armour);
    diagnosticLog("Bot mechanics: %s", legacy_bot_steering ? "Dree" : "Like original");
    startRace(0, 4);
    publish_solo_places();
    for (i = 0; i < 4; ++i)
        diagnosticLog("RESULT car=%d lap=%d place=%d finished=%d x=%.1f y=%.1f", i,
                      raceParticipantIngame[i].currentLap_4A7E08, raceParticipantIngame[i].racePosition_4A7E09,
                      raceParticipantIngame[i].hasFinishedTheRace_4A7E0C,
                      raceParticipantIngame[i].absolutePositionX_4A7DB4, raceParticipantIngame[i].absolutePositionY_4A7DB8);
    diagnosticLog("DRMP quick race returned");
    return 1;
}
