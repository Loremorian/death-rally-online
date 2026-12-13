#include <stdint.h>
#include <string.h>
#include "raceParticipant.h"
#include "race_frame.h"

/* The track light table maps palette indices, not light intensities.
   Neighbouring triangles and intersecting beams share one light pass. */
extern int drmp_view_width, drmp_view_stride;
extern int dword_464F14, leftMenuInRaceWidth_456AA0;
extern int drmp_enhanced_graphics;

/* The start lights and finish flag both slide out through the top right. */
int drmp_draw_race_banner(int image, int slide)
{
    enum { width = 80, height = 60, left_pad = 96 };
    int destination = dword_464F14 + left_pad + drmp_view_width - width + slide;
    /* The classic blitter copies the whole sprite into the right padding.
       The wide camera has only 21 spare columns, so clip at its edge. */
    int columns = drmp_view_width == DRMP_CLASSIC_WIDTH ? width : width - slide;
    if (columns > 0) {
        for (int row = 0; row < height; ++row)
            memcpy((void *)(uintptr_t)(destination + row * drmp_view_stride),
                   (const void *)(uintptr_t)(image + row * width), columns);
    }
    return destination + height * drmp_view_stride;
}

static uint8_t lit[DRMP_FRAME_HEIGHT][DRMP_ULTRA_WIDTH];
DrmpPostFx drmp_post_fx[DRMP_FRAME_HEIGHT][DRMP_ULTRA_WIDTH];
static const uint8_t *soft_table;
static int soft_left, soft_top, soft_right, soft_bottom;

static void reset_coverage(void)
{
    memset(lit, 0, sizeof(lit));
    soft_table = NULL;
    soft_left = drmp_view_width;
    soft_top = DRMP_FRAME_HEIGHT;
    soft_right = soft_bottom = 0;
}

void drmp_begin_headlights(void)
{
    reset_coverage();
    if (drmp_enhanced_graphics) memset(drmp_post_fx, 0, sizeof(drmp_post_fx));
}

static void soft_span(int y,int left,int right,const uint8_t *table)
{
    if (right<=left) return;
    soft_table=table;
    memset(&lit[y][left],1,right-left);
    if (left<soft_left) soft_left=left;
    if (right>soft_right) soft_right=right;
    if (y<soft_top) soft_top=y;
    if (y+1>soft_bottom) soft_bottom=y+1;
}

/* Filter the union of the triangles. A pixel in multiple triangles gets
   one table lookup, and triangle seams inside a beam do not get softened. */
static void apply_soft_coverage(int shade)
{
    if (!drmp_enhanced_graphics || !soft_table) return;
    const int left=soft_left>leftMenuInRaceWidth_456AA0?soft_left-1:soft_left;
    const int right=soft_right<drmp_view_width?soft_right+1:soft_right;
    const int top=soft_top>0?soft_top-1:soft_top;
    const int bottom=soft_bottom<DRMP_FRAME_HEIGHT?soft_bottom+1:soft_bottom;
    for (int y=top; y<bottom; ++y) {
        const uint8_t *prev=lit[y>0?y-1:y], *mid=lit[y], *next=lit[y+1<DRMP_FRAME_HEIGHT?y+1:y];
        uint8_t *row=(uint8_t *)(uintptr_t)dword_464F14+96+drmp_view_stride*y;
        for (int x=left; x<right; ++x) {
            const int a=x>leftMenuInRaceWidth_456AA0?x-1:x, b=x+1<drmp_view_width?x+1:x;
            const int coverage=prev[a]+2*prev[x]+prev[b]+2*(mid[a]+2*mid[x]+mid[b])+
                next[a]+2*next[x]+next[b];
            if (!coverage) continue;
            const uint8_t original=row[x], target=soft_table[original];
            if (target==original) continue;
            if (mid[x]) row[x]=target;
            if (coverage==16) continue;
            DrmpSoftEdge *edge=shade?&drmp_post_fx[y][x].shadow:&drmp_post_fx[y][x].light;
            *edge=(DrmpSoftEdge){original,target,row[x],coverage*16};
        }
    }
}

void drmp_finish_headlights(void)
{
    if (!drmp_enhanced_graphics) return;
    apply_soft_coverage(0);
    reset_coverage();
}

void drmp_finish_shadows(void)
{
    apply_soft_coverage(1);
}

static void headlight_span(uint8_t *row, int y, int left, int right, const uint8_t *table)
{
    if (y < 0 || y >= 200) return;
    if (left < 0) left = 0;
    if (right > drmp_view_width) right = drmp_view_width;
    if (drmp_enhanced_graphics) {
        soft_span(y,left,right,table);
        return;
    }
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
        headlight_span(buffer+96+drmp_view_stride*y,y,left,a>b?a:b,table);
    }
    return 0;
}

/* BLOWI has five transparent 16x16 animation frames, followed by the
   scorch mark. Slot 5 is a delay before recycling the mine. */
extern void *blowiBpk;
extern int circuitImageOffsetX_456ABC, circuitImageOffsetY_456AC0, deployedMines_464F60;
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
            if (frame < 5 && x >= 8 && x + 8 < drmp_view_width && y >= 8 && y + 8 < 200) {
                const uint8_t *sprite = (const uint8_t *)blowiBpk + 256 * frame;
                for (int dy = 0; dy < 16; ++dy) {
                    uint8_t *dst = (uint8_t *)(uintptr_t)dword_464F14 + 96 + drmp_view_stride*(y-8+dy) + x-8;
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

