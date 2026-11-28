#ifndef DRMP_RACE_FRAME_H
#define DRMP_RACE_FRAME_H

enum {
    DRMP_FRAME_HEIGHT = 200,
    DRMP_CLASSIC_WIDTH = 320,
    /* The game's 320x200 image has 6:5 pixel aspect correction. */
    DRMP_WIDE_WIDTH = 427
};

/* Optional local rendering data. The indexed frame still carries the fully
   lit pixels. The presenter uses these values at light and shadow edges. */
typedef struct {
    unsigned char source, target, index, coverage;
} DrmpSoftEdge;

typedef struct {
    DrmpSoftEdge light, shadow;
} DrmpPostFx;

#endif
