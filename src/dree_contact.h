#ifndef DRMP_DREE_CONTACT_H
#define DRMP_DREE_CONTACT_H
#include "raceParticipant.h"

/* dRally race___4dcach / race___514d8h and Windows dr.exe 0x40D3C3,
   0x40FAAC. Collision masks are the selected rotation's 40x40 sprite. */
static int drmp_car_pixel_hit(const unsigned char *sprite, int dx, int dy)
{
    return dx > -20 && dx < 20 && dy > -20 && dy < 20
        && sprite[(20 + dy)*40 + 20 + dx] > 3;
}

static int drmp_spikes_hit(const RaceParticipantIngame *car, const RaceParticipantIngame *target,
                           const unsigned char *sprites)
{
    if (target->hasFinishedTheRace_4A7E0C) return 0;
    const unsigned char *mask = sprites + target->participantBpkOffser_4A7D10;
    int x = (int)target->absolutePositionX_4A7DB4;
    int y = (int)target->absolutePositionY_4A7DB8;
    int frontX = (int)((double)car->absolutePositionX_4A7DB4 + car->dword_4A7DCC);
    int frontY = (int)((double)car->absolutePositionY_4A7DB8 + car->dword_4A7DD0);
    int otherX = (int)((double)car->absolutePositionX_4A7DB4 + car->dword_4A7DC4);
    int otherY = (int)((double)car->absolutePositionY_4A7DB8 + car->dword_4A7DC8);
    return drmp_car_pixel_hit(mask, x-frontX, y-frontY) || drmp_car_pixel_hit(mask, x-otherX, y-otherY);
}

static int drmp_mine_hit(const RaceParticipantIngame *car, const Mines *mine, const unsigned char *sprites)
{
    int dx = (int)car->absolutePositionX_4A7DB4 - mine->dword_481C00;
    int dy = (int)car->absolutePositionY_4A7DB8 - mine->dword_481C04;
    return mine->unk_481C08 == -1 && drmp_car_pixel_hit(sprites + car->participantBpkOffser_4A7D10, dx, dy);
}
#endif

