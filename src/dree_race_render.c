#include <stdint.h>
#include <string.h>
#include "raceParticipant.h"

/* The track light table maps palette indices, not light intensities.
   Neighbouring triangles and intersecting beams share one light pass. */
static uint8_t lit[200][320];
void drmp_begin_headlights(void)
{
    memset(lit, 0, sizeof(lit));
}

static void headlight_span(uint8_t *row, int y, int left, int right, const uint8_t *table)
{
    if (y < 0 || y >= 200) return;
    if (left < 0) left = 0;
    if (right > 320) right = 320;
    for (int x = left; x < right; ++x) {
        if (!lit[y][x]) {
            row[x] = table[row[x]];
            lit[y][x] = 1;
        }
    }
}

typedef struct { int x, y; } LightPoint;

/* Same half-open 16.16 scanlines as dRally's gfx.c. Start the second
   short edge at the middle vertex, including on flat-topped cones. */
static int edge_x(LightPoint a, LightPoint b, int y)
{
    int slope = (b.x-a.x)*65536 / (b.y-a.y);
    return (a.x*65536 + 32768 + (y-a.y)*slope) >> 16;
}

extern int leftMenuInRaceWidth_456AA0;

int drmp_headlight_triangle(uint8_t *buffer, const uint8_t *table,
                            int x1, int y1, int x2, int y2, int x3, int y3)
{
    LightPoint p[3]={{x1,y1},{x2,y2},{x3,y3}};
    for (int i=0;i<2;++i)
        for (int j=i+1;j<3;++j)
            if (p[j].y < p[i].y) {
                LightPoint tmp=p[i]; p[i]=p[j]; p[j]=tmp;
            }
    int first = p[0].y > 0 ? p[0].y : 0;
    int end = p[2].y < 200 ? p[2].y : 200;
    for (int y=first;y<end;++y) {
        int mid = y < p[1].y ? 0 : 1;
        int a = edge_x(p[0],p[2],y);
        int b = edge_x(p[mid],p[mid+1],y);
        int left = a < b ? a : b;
        if (left < leftMenuInRaceWidth_456AA0) left = leftMenuInRaceWidth_456AA0;
        headlight_span(buffer+96+512*y,y,left,a>b?a:b,table);
    }
    return 0;
}

/* BLOWI has five transparent 16x16 animation frames, followed by the
   scorch mark. Slot 5 is a delay before recycling the mine. */
extern void *blowiBpk;
extern int dword_464F14, circuitImageOffsetX_456ABC, circuitImageOffsetY_456AC0;
extern int leftMenuInRaceWidth_456AA0, deployedMines_464F60;
extern int refreshScreenWithDelay(void);

void drmp_draw_mine_explosions(void)
{
    if (!deployedMines_464F60) return;
    const unsigned now = (unsigned)refreshScreenWithDelay();
    int count = 0;
    for (int i = 0; i < deployedMines_464F60; ++i) {
        Mines mine = raceMines[i];
        int frame = mine.unk_481C08;
        if (frame >= 0) {
            int x = leftMenuInRaceWidth_456AA0 + mine.dword_481C00 - circuitImageOffsetX_456ABC;
            int y = mine.dword_481C04 - circuitImageOffsetY_456AC0;
            if (frame < 5 && x >= 8 && x + 8 < 320 && y >= 8 && y + 8 < 200) {
                const uint8_t *sprite = (const uint8_t *)blowiBpk + 256 * frame;
                for (int dy = 0; dy < 16; ++dy) {
                    uint8_t *dst = (uint8_t *)(uintptr_t)dword_464F14 + 96 + 512*(y-8+dy) + x-8;
                    for (int dx = 0; dx < 16; ++dx) {
                        uint8_t color = sprite[dy*16+dx];
                        if (color) dst[dx] = color;
                    }
                }
            }
            if (now - (unsigned)mine.unk_481C0C >= 5) {
                mine.unk_481C0C = (int)now;
                if (++mine.unk_481C08 > 5) continue;
            }
        }
        raceMines[count++] = mine;
    }
    deployedMines_464F60 = count;
}

