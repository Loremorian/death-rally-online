#pragma once
#include "../race_frame.h"
#include "race_filter.hpp"
#include <vector>

namespace race_motion {
using Pixel=uint32_t;
struct Vec { int x=0,y=0; };

// Keep the transparent border for subpixel sampling, including clipped sprites.
struct Sprite {
    static constexpr int side=DRMP_CAR_SIDE*2, stride=side+2;
    Vec centre;
    std::vector<Pixel> rgba;
    int x0=0,y0=0,x1=0,y1=0;
    bool visible=false;
    void extract(const DrmpCarLayer &layer,Pixel *road,int width,const Pixel *palette) {
        centre={layer.x,layer.y};
        visible=false;
        if(centre.x<=44||centre.x>=width+20||centre.y<=-20||centre.y>=220)return;
        x0=y0=side;
        x1=y1=0;
        Pixel source[DRMP_CAR_AREA]{};
        for(int j=0;j<DRMP_CAR_AREA;++j){
            int x=j%40,y=j/40,sx=centre.x+x-20,sy=centre.y+y-20;
            if(layer.mask[j] && sx>=64 && sx<width && unsigned(sy)<200){
                int i=sy*width+sx;
                source[j]=road[i]|0xff000000u;
                road[i]=palette[layer.road[j]];
                x0=std::min(x0,2*x); x1=std::max(x1,2*x+2);
                y0=std::min(y0,2*y); y1=std::max(y1,2*y+2);
                visible=true;
            }
        }
        if(!visible)return;
        rgba.assign(stride*stride,0);
        for(int y=y0/2;y<y1/2;y++)for(int x=x0/2;x<x1/2;x++){
            int j=y*40+x;
            if(!source[j])continue;
            Pixel c=source[j]&0xffffff;
            // Apply the same x2 filter inside each car, without pulling road
            // colours into the body or filling transparent gaps in the mask.
            auto corner=[&](int h,int v){
                Pixel a=source[h]?source[h]&0xffffff:c,b=source[v]?source[v]&0xffffff:c;
                return 0xff000000u|race_filter::corner(c,a,b,race_filter::difference(c,a),race_filter::difference(c,b));
            };
            int l=x?j-1:j,r=x<39?j+1:j,u=y?j-40:j,d=y<39?j+40:j;
            Pixel *p=rgba.data()+(2*y+1)*stride+2*x+1;
            p[0]=corner(l,u);p[1]=corner(r,u);p[stride]=corner(l,d);p[stride+1]=corner(r,d);
        }
    }
};

struct Field {
    Vec camera{};
    Sprite car[4];
    bool valid=false;
    void separate(const DrmpMotion &data,Pixel *road,int width,const Pixel *palette) {
        valid=data.valid==1;
        if(!valid)return;
        camera={data.camera_x,data.camera_y};
        for(int i=0;i<4;i++)car[i].extract(data.car[i],road,width,palette);
    }

    static inline __m128i mix(__m128i a,__m128i b,__m128i weight){
        auto z=_mm_setzero_si128();
        auto lerp=[&](__m128i x,__m128i y){
            return _mm_add_epi16(x,_mm_srai_epi16(_mm_mullo_epi16(_mm_sub_epi16(y,x),weight),7));
        };
        return _mm_packus_epi16(lerp(_mm_unpacklo_epi8(a,z),_mm_unpacklo_epi8(b,z)),
                                lerp(_mm_unpackhi_epi8(a,z),_mm_unpackhi_epi8(b,z)));
    }
    static inline __m128i get(const Pixel* p){return _mm_loadu_si128((const __m128i*)p);}

    // Shift the road as one continuous surface. Only the newly exposed margins
    // and the HUD need the regular stationary blend.
    static void world(const Pixel* a,const Pixel* b,Pixel* out,int width,int t,Vec v){
        int pitch=2*width;
        if((!v.x&&!v.y)||std::abs(v.x)>12||std::abs(v.y)>12){
            race_filter::blend_frames(a,b,out,400*pitch,t);
            return;
        }
        int sx=-v.x*t, sy=-v.y*t;
        int ax=sx>>7, ay=sy>>7, bx=ax+2*v.x, by=ay+2*v.y;
        int first=ax+ay*pitch,second=bx+by*pitch;
        int left=128-std::min(ax,bx);
        int right=pitch-std::max(ax,bx)-int((sx&127)!=0);
        right-= (right-left)%4;
        int top=-std::min(ay,by),bottom=400-std::max(ay,by)-int((sy&127)!=0);
        auto wx=_mm_set1_epi16(sx&127),wy=_mm_set1_epi16(sy&127),wt=_mm_set1_epi16((t+1)/2);
        for(int y=0;y<400;y++){
            int start=y*pitch;
            if(y<top||y>=bottom){
                race_filter::blend_frames(a+start,b+start,out+start,pitch,t);
                continue;
            }
            race_filter::blend_frames(a+start,b+start,out+start,left,t);
            for(int i=start+left;i<start+right;i+=4){
                auto sample=[&](int n){return mix(get(a+i+first+n),get(b+i+second+n),wt);};
                auto row=[&](int n){auto p=sample(n);return (sx&127)?mix(p,sample(n+1),wx):p;};
                auto r=row(0);
                _mm_storeu_si128((__m128i*)(out+i),(sy&127)?mix(r,row(pitch),wy):r);
            }
            int i=start+right;
            race_filter::blend_frames(a+i,b+i,out+i,pitch-right,t);
        }
    }

    // Interpolate premultiplied colours and coverage together. Empty pixels
    // never contribute a sample of the road from a different camera position.
    static inline Pixel rgbaMix(Pixel a,Pixel b,int t) {
        unsigned alpha=((a>>24)*(256-t)+(b>>24)*t)>>8;
        return race_filter::mix(a,b,t)|(alpha<<24);
    }
    static void overlay(const Sprite &a,const Sprite &b,Pixel *out,int width,int t) {
        if(!a.visible&&!b.visible)return;
        if(!a.visible||!b.visible){
            const auto &s=a.visible?a:b;
            if((t<128)==a.visible)overlay(s,s,out,width,0);
            return;
        }
        const int stride=Sprite::stride;
        int x0=2*(a.centre.x-20)*256+2*t*(b.centre.x-a.centre.x);
        int y0=2*(a.centre.y-20)*256+2*t*(b.centre.y-a.centre.y);
        int left=x0>>8,top=y0>>8,fx=x0&255,fy=y0&255;
        const int end=std::min(2*width,left+std::max(a.x1,b.x1)+1);
        const int bottom=std::min(400,top+std::max(a.y1,b.y1)+1);
        for(int y=std::max(0,top+std::min(a.y0,b.y0));y<bottom;y++) {
            for(int x=std::max(128,left+std::min(a.x0,b.x0));x<end;++x) {
                int i=(y-top+1)*stride+(x-left+1);
                auto sample=[&](int n){return rgbaMix(a.rgba[n],b.rgba[n],t);};
                auto row=[&](int n){return fx?rgbaMix(sample(n),sample(n-1),fx):sample(n);};
                Pixel p=fy?rgbaMix(row(i),row(i-stride),fy):row(i);
                unsigned alpha=p>>24;
                if(!alpha)continue;
                auto &dst=out[y*width*2+x];
                dst=(p&0xffffffu)+(alpha==255?0:race_filter::mix(dst,0,alpha));
            }
        }
    }
    void draw(const Field &previous,const Pixel* a,const Pixel* b,Pixel* out,int width,int t,bool consecutive)const {
        Vec v{previous.camera.x-camera.x,previous.camera.y-camera.y};
        if(!valid&&!previous.valid) {
            race_filter::blend_frames(a,b,out,800*width,t);
            return;
        }
        if(!valid||!previous.valid||!consecutive||std::abs(v.x)>12||std::abs(v.y)>12){
            // During a warp, camera cut or missed tick use a complete source frame.
            const auto &field=t<128?previous:*this;
            std::copy_n(t<128?a:b,800*width,out);
            if(field.valid)for(auto &s:field.car)overlay(s,s,out,width,0);
            return;
        }
        world(a,b,out,width,t,v);
        for(int k=0;k<4;k++)overlay(previous.car[k],car[k],out,width,t);
    }
};
}
