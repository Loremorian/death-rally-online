#pragma once
#include "common.hpp"
#include <numeric>
#include <random>

// Local Arcade Random. The spectator follows slot zero, which sets the class.
class DemoSeries {
    std::array<int,trackCount> tracksLeft{};
    int remaining=0, previous=0;
public:
    J next(std::mt19937 &rng, int laps, const J &botMode) {
        auto roll=[&](int lo,int hi){return std::uniform_int_distribution<int>(lo,hi)(rng);};
        if(!remaining) {
            std::iota(tracksLeft.begin(),tracksLeft.end(),1);
            std::shuffle(tracksLeft.begin(),tracksLeft.end(),rng);
            if(tracksLeft.back()==previous) std::swap(tracksLeft.front(),tracksLeft.back());
            remaining=trackCount;
        }
        previous=tracksLeft[--remaining];
        Obj settings=defaults();
        settings.erase("bot_same");
        settings["track"]=previous;
        settings["laps"]=laps;
        settings["bot_mode"]=botMode;
        const int base=roll(0,modelCount-1);
        settings["car"]=base;
        std::array<int,20> order{};
        std::iota(order.begin(),order.end(),0);
        std::shuffle(order.begin(),order.end(),rng);
        unsigned used=0;
        Arr slots,others;
        for(int i=0;i<4;++i) {
            int model=i?roll(std::max(0,base-1),std::min(modelCount-1,base+1)):base;
            if(i) others.emplace_back(model);
            int rival=pick_classic_rival(model,order.data(),used);
            used|=1u<<rival;
            Arr supplies;
            for(auto item:{"mines","spikes"}) if(roll(0,1)) supplies.emplace_back(item);
            Obj driver{{"kind","bot"},{"rival",rival},{"name",rivals[rival]},{"color",i},{"supplies",supplies}};
            // Adversary has no shop upgrades and keeps its native setup.
            if(model!=6) {
                Obj parts{{"car",model},{"damage",0}};
                for(int j=0;j<3;++j) parts[upgrades[j]]=roll(0,limits[model][j]);
                driver["loadout"]=parts;
            }
            slots.emplace_back(driver);
        }
        settings["bot_cars"]=others;
        return Obj{{"id","demo"},{"settings",settings},{"slots",slots},{"seed",roll(0,INT_MAX)}};
    }
};
