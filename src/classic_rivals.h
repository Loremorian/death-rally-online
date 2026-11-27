#pragma once
#include <stdlib.h>
#include "classic_grid.h"

/* Same ordering as select_rivals() on the server. A reserved nickname can
   exhaust a model's roster; keep the selected vehicle and use the next class. */
static inline int pick_classic_rival(int model, const int order[20], unsigned used) {
    int chosen = -1, distance = 6;
    for (int i = 0; i < 20; ++i) {
        int rival = order[i];
        int diff = abs(rival_models[rival] - model);
        if (!(used & (1u << rival)) && diff < distance) {
            chosen = rival;
            distance = diff;
        }
    }
    return chosen;
}
