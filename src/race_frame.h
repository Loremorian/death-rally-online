#ifndef DRMP_RACE_FRAME_H
#define DRMP_RACE_FRAME_H

enum {
    DRMP_FRAME_HEIGHT = 200,
    DRMP_CLASSIC_WIDTH = 320,
    /* The game's 320x200 image has 6:5 pixel aspect correction. */
    DRMP_WIDE_WIDTH = 427,
    DRMP_ULTRA_WIDTH = 560
};

/* Optional local rendering data. The indexed frame still carries the fully
   lit pixels. The presenter uses these values at light and shadow edges. */
typedef struct {
    unsigned char source, target, index, coverage;
} DrmpSoftEdge;

typedef struct {
    DrmpSoftEdge light, shadow;
} DrmpPostFx;

/* Optional local-only layers, requested by the smooth x2 presenter. The
   engine sprite uses index 0 for transparency. Coordinates are screen pixels. */
enum { DRMP_CAR_SIDE=40, DRMP_CAR_AREA=DRMP_CAR_SIDE*DRMP_CAR_SIDE };
typedef struct {
    int x,y;
    unsigned char mask[DRMP_CAR_AREA], road[DRMP_CAR_AREA];
} DrmpCarLayer;

typedef struct {
    int valid, camera_x, camera_y;
    DrmpCarLayer car[4];
} DrmpMotion;

#endif
