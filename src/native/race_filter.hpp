#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdlib>

namespace race_filter {
using Color = uint32_t;

inline Color mix(Color from, Color to, int weight) {
    constexpr Color rb=0x00ff00ff, g=0xff00;
    const auto a=(from&rb)*(256-weight)+(to&rb)*weight;
    const auto b=(from&g)*(256-weight)+(to&g)*weight;
    return ((a>>8)&rb)|((b>>8)&g);
}

inline int difference(Color a, Color b) {
    return std::abs(int(a&255)-int(b&255)) +
        std::abs(int((a>>8)&255)-int((b>>8)&255)) +
        std::abs(int((a>>16)&255)-int((b>>16)&255));
}

inline Color corner(Color center, Color side, Color vertical, int sideDiff, int verticalDiff) {
    // Carry a contour through the corner only when its two neighbours agree.
    if (sideDiff>48 && verticalDiff>48 && (side==vertical || difference(side,vertical)<24))
        return mix(center,mix(side,vertical,128),176);
    // Suppress fine shimmer without averaging across the edge of a car or road.
    if (sideDiff<44) center=mix(center,side,32);
    if (verticalDiff<44) center=mix(center,vertical,32);
    return center;
}

inline void scale_world(const Color *src, Color *dst, int width, int height, int hud) {
    for (int y=0;y<height;++y) {
        const auto row=src+width*y, up=src+width*std::max(0,y-1), down=src+width*std::min(height-1,y+1);
        auto top=dst+4*width*y, bottom=top+2*width;
        for (int x=0;x<hud;++x) {
            top[2*x]=top[2*x+1]=bottom[2*x]=bottom[2*x+1]=row[x];
        }
        for (int x=hud;x<width;++x) {
            const auto c=row[x], l=row[std::max(hud,x-1)], r=row[std::min(width-1,x+1)], n=up[x], s=down[x];
            const int dl=difference(c,l), dr=difference(c,r), dn=difference(c,n), ds=difference(c,s);
            top[2*x]=corner(c,l,n,dl,dn);
            top[2*x+1]=corner(c,r,n,dr,dn);
            bottom[2*x]=corner(c,l,s,dl,ds);
            bottom[2*x+1]=corner(c,r,s,dr,ds);
        }
    }
}
}
