#include "native/demo.hpp"
#include <cassert>
#include <cstdio>

int main() {
    std::mt19937 rng(91822);
    DemoSeries series;
    int last=0, seen=0, items=0;
    bool pairs[7][7]={};
    for(int n=0;n<2000;++n) {
        J race=series.next(rng,3,"original");
        auto &cfg=race["settings"];
        int base=index_of(cfg["car"],0,6), track=index_of(cfg["track"],1,10);
        assert(track!=last && cfg["laps"].int_value()==3);
        last=track;
        if(n%trackCount==0)seen=0;
        assert(!(seen&(1<<track)));
        seen|=1<<track;
        unsigned used=0;
        assert(race["slots"].array_items().size()==4);
        for(int i=0;i<4;++i) {
            const auto &s=race["slots"][i];
            assert(s["kind"].string_value()=="bot");
            int model=i?index_of(cfg["bot_cars"][i-1],0,6):base;
            assert(std::abs(model-base)<=1);
            if(i) pairs[base][model]=true;
            int rank=index_of(s["rival"],0,19);
            assert(!(used&(1u<<rank)));
            used|=1u<<rank;
            if(model==6) {
                assert(base>=5 && s["loadout"].is_null());
            } else {
                auto &d=s["loadout"];
                assert(index_of(d["car"],0,5)==model);
                for(int k=0;k<3;++k)index_of(d[upgrades[k]],0,limits[model][k]);
            }
            int mask=0;
            for(auto &item:s["supplies"].array_items()){
                assert(item=="mines" || item=="spikes");
                mask |= item=="mines"?1:2;
            }
            items|=1<<mask;
        }
    }
    for(int i=0;i<7;++i)for(int j=0;j<7;++j)assert(pairs[i][j]==(std::abs(i-j)<=1));
    assert(items==15);
    puts("PASS 2000 demo grids, unique rivals, rotations, upgrades, equipment and Adversary neighbours");
}
