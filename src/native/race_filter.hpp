#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#if defined(__SSE2__) || defined(_M_X64)
#include <emmintrin.h>
#endif

namespace race_filter {
using Color = uint32_t;

inline Color mix(Color from, Color to, int weight) {
    constexpr Color rb=0x00ff00ff, g=0xff00;
    const auto a=(from&rb)*(256-weight)+(to&rb)*weight;
    const auto b=(from&g)*(256-weight)+(to&g)*weight;
    return ((a>>8)&rb)|((b>>8)&g);
}

// A single time coordinate for every pixel, including high-contrast edges.
inline void blend_frames(const Color *a, const Color *b, Color *out, int count, int weight) {
    int i=0;
#if defined(__SSE2__) || defined(_M_X64)
    // Four BGRA pixels at once. Complementary weights keep every sum below 65536.
    const auto left=_mm_set1_epi16(short(256-weight)),right=_mm_set1_epi16(short(weight));
    const auto zero=_mm_setzero_si128();
    auto blend=[&](__m128i x,__m128i y) {
        return _mm_srli_epi16(_mm_add_epi16(_mm_mullo_epi16(x,left),_mm_mullo_epi16(y,right)),8);
    };
    for (;i+4<=count;i+=4) {
        auto x=_mm_loadu_si128(reinterpret_cast<const __m128i *>(a+i));
        auto y=_mm_loadu_si128(reinterpret_cast<const __m128i *>(b+i));
        auto lo=blend(_mm_unpacklo_epi8(x,zero),_mm_unpacklo_epi8(y,zero));
        auto hi=blend(_mm_unpackhi_epi8(x,zero),_mm_unpackhi_epi8(y,zero));
        _mm_storeu_si128(reinterpret_cast<__m128i *>(out+i),_mm_packus_epi16(lo,hi));
    }
#endif
    for (;i<count;++i) out[i]=mix(a[i],b[i],weight);
}

inline int difference(Color a, Color b) {
    return std::abs(int(a&255)-int(b&255)) +
        std::abs(int((a>>8)&255)-int((b>>8)&255)) +
        std::abs(int((a>>16)&255)-int((b>>16)&255));
}

inline Color corner(Color center, Color side, Color vertical, int sideDiff, int verticalDiff) {
    // Carry a contour through the corner only when its two neighbours agree.
    if (sideDiff>48 && verticalDiff>48 && (side==vertical || difference(side,vertical)<24))
        return mix(center,side==vertical ? side : mix(side,vertical,128),176);
    // Suppress fine shimmer without averaging across the edge of a car or road.
    if (sideDiff && sideDiff<44) center=mix(center,side,32);
    if (verticalDiff<44 && center!=vertical) center=mix(center,vertical,32);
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
