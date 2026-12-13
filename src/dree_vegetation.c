#include "race/3dSystem.h"
#include <stdint.h>
#include <stdlib.h>

extern int dword_464F14, leftMenuInRaceWidth_456AA0;
extern int drmp_view_width, drmp_view_stride;

/* SCE materials 0x80 and 0x8a select gradients in the track palette.
   Both interpolate a palette index across the triangle. */
static int vegetation_colour(const Sce3DObject *obj, int object, int vertex, int material)
{
    if (material == 0x8a)
        return 108 + dword_467020[75*object + vertex];

    const int shift = (54*((100 - obj->dword_4B4328[vertex]) >> 8) + 8) & 31;
    return 109 + (abs((75 * obj->dword_4B4454[vertex]) >> shift) & 7);
}

void drmp_draw_vegetation(int object, int face, int material)
{
    const Sce3DObject *obj = &sce2Texture[object];
    const int indices[3] = {obj->dword_4B46BC[face], obj->dword_4B484C[face], obj->dword_4B49DC[face]};
    int x[3], y[3], colour[3];
    int left = drmp_view_width - 1, right = 0, top = 199, bottom = 0;
    for (int i=0; i<3; ++i) {
        int vertex = indices[i];
        x[i] = obj->dword_4B4D0C[vertex] + leftMenuInRaceWidth_456AA0;
        y[i] = obj->dword_4B4E38[vertex];
        colour[i] = vegetation_colour(obj, object, vertex, material);
        if (x[i] < left) left = x[i];
        if (x[i] > right) right = x[i];
        if (y[i] < top) top = y[i];
        if (y[i] > bottom) bottom = y[i];
    }
    if (left < leftMenuInRaceWidth_456AA0) left = leftMenuInRaceWidth_456AA0;
    if (right >= drmp_view_width) right = drmp_view_width-1;
    if (top < 0) top = 0;
    if (bottom > 199) bottom = 199;

    /* The caller has culled back-facing triangles. Use clockwise edge weights. */
    int area = (y[1]-y[0])*(x[2]-x[0]) - (x[1]-x[0])*(y[2]-y[0]);
    if (area <= 0) return;
    unsigned char *screen = (unsigned char *)(uintptr_t)dword_464F14 + 96;
    for (int row=top; row<=bottom; ++row) {
        int a = (y[2]-y[1])*(left-x[1]) - (x[2]-x[1])*(row-y[1]);
        int b = (y[0]-y[2])*(left-x[2]) - (x[0]-x[2])*(row-y[2]);
        for (int col=left; col<=right; ++col) {
            int c = area-a-b;
            if (a>=0 && b>=0 && c>=0)
                screen[drmp_view_stride*row+col] = (a*colour[0]+b*colour[1]+c*colour[2]+area/2)/area;
            a += y[2]-y[1];
            b += y[0]-y[2];
        }
    }
}
