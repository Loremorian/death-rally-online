#include "native/race_filter.hpp"
#include "native/race_motion.hpp"
#include <vector>
#include <random>
#include <cassert>
#include <cstdio>

int main() {
    struct Image {
        int tick;
        race_motion::Field flow{};
        std::vector<unsigned char> pixels;
        std::vector<uint32_t> scaled;
    };
    for(int width:{320,427,560}) {
        Image first{10}, second{11};
        std::mt19937 rng(71);
        for(auto f:{&first,&second}){
            f->pixels.resize(width*200);
            f->scaled.resize(width*800);
        }
        std::vector<uint32_t> result(width*800);
        for(auto &p:first.pixels)p=rng()&255;
        for(int step:{-7,-3,2,7}){
            for(int y=0;y<200;++y)for(int x=0;x<width;++x){
                int offset=y*width+x;
                second.pixels[offset]=first.pixels[((y+200+step)%200)*width+(x+width-step)%width];
                for(auto f:{&first,&second})for(int j:{0,1})for(int i:{0,1})
                    f->scaled[4*width*y+2*x+j*2*width+i]=f->pixels[offset]*0x010101u;
            }
            first.flow.valid=second.flow.valid=true;
            second.flow.camera={-step,step};
            for(int t:{1,128,255}){
                second.flow.draw(first.flow,first.scaled.data(),second.scaled.data(),result.data(),width,t,true);
                for(int y=0;y<400;++y)for(int x=0;x<128;++x){
                    int i=2*width*y+x;
                    assert(result[i]==race_filter::mix(first.scaled[i],second.scaled[i],t));
                }
                if(t==128)for(int y=40;y<360;++y)for(int x=170;x<2*width-50;++x)
                    assert(result[2*width*y+x]==first.scaled[2*width*(y+step)+x-step]);
            }
        }
        second.flow.draw(first.flow,first.scaled.data(),second.scaled.data(),result.data(),width,129,false);
        assert(result==second.scaled);
        // A thin moving silhouette with a hole. Even inside its bounding box,
        // every transparent pixel must be identical to the car-free road.
        std::vector<uint32_t> road(width*200,0x213243), background(width*800,0x213243);
        uint32_t palette[256]={0x213243};
        DrmpMotion data{};
        data.valid=1;
        auto &car=data.car[0];
        car.y=100;
        for(int i=6;i<34;i++)car.mask[20*40+i]=i!=20;
        for(auto f:{&first,&second}){
            car.x=f==&first?160:164;
            for(int i=6;i<34;++i)if(i!=20)road[width*100+car.x+i-20]=0xff0000;
            f->flow.separate(data,road.data(),width,palette);
            for(auto p:road)assert(p==0x213243);
        }
        for(int t:{0,32,64,96,128,160,192,224,256}){
            second.flow.draw(first.flow,background.data(),background.data(),result.data(),width,t,true);
            for(int y=0;y<400;y++)for(int x=0;x<2*width;x++){
                int dx=x-320-t/32;
                bool red=y>=200&&y<202&&dx>=-28&&dx<28&&(dx<0||dx>1);
                assert(result[2*width*y+x]==(red?0xff0000u:0x213243u));
            }
        }
    }
    puts("PASS camera translation, HUD isolation and missing-frame fallback at all three widths");
    // A white edge advances one source pixel per simulation tick. Its integrated
    // brightness should follow time even when each tick spans several refreshes.
    using race_filter::Color;
    Color from[259],to[259],pixels[259];
    for (int i=0;i<259;++i) {
        from[i]=(i*0xd37f1bu)&0xffffff;
        to[i]=(i*0xa92341u+0x789abc)&0xffffff;
    }
    for (int w=0;w<=256;++w) {
        race_filter::blend_frames(from,to,pixels,259,w);
        for (int i=0;i<259;++i) assert(pixels[i]==race_filter::mix(from[i],to[i],w));
    }
    constexpr Color a[]={0,0xFFFFFF,0x303030,0x404040};
    constexpr Color b[]={0xFFFFFF,0,0x404040,0x303030};
    for (int hz : {60,75,120,144,165,240,360}) {
        int previous=0;
        for (int i=1;i<=hz;++i) {
            int tick=i*70/hz, weight=(i*70%hz)*256/hz;
            Color out[4];
            race_filter::blend_frames(a,b,out,4,weight);
            int position=tick*255+int(out[0]&255);
            assert(position>previous);
            assert(std::abs(position-previous-70.*255/hz)<2.1);
            for (int p=0;p<4;++p)
                assert(out[p]==race_filter::mix(a[p],b[p],weight));
            previous=position;
        }
        std::printf("PASS constant edge velocity at %d Hz\n",hz);
    }
}
