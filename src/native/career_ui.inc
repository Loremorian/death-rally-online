    static constexpr const char *supplyKeys[]={"mines","spikes","rocket","sabotage"};
    static constexpr const wchar_t *supplyNames[]={L"Мины",L"Шипы",L"Ракетное топливо",L"Саботаж"};
    void initCareerUI() {
        button(MarketButton,L"В магазин");
        button(GarageAck,L"Продолжить");
        captions[PlayersFirst]=L"Боты после игроков";
        add(PlayersFirst,L"BUTTON",captions[PlayersFirst].c_str(),BS_AUTOCHECKBOX);
        SetWindowTheme(h(PlayersFirst),L"",L"");
        button(RoundStart,L"Начать заезды");
        for(int i=0;i<4;++i) button(SupplyFirst+i,L"Купить");
        button(RoomType,L"Создать карьерную комнату");
        for(int i=0;i<3;++i) button(ClearBotsFirst+i,L"Сбросить ботов");
        button(GarageTab,L"Гараж"); button(PaperTab,L"Газета"); button(ServerStats,L"Сервер");
        button(BuyCar,L"Купить"); button(DriveCar,L"Выбрать"); button(RepairCar,L"Ремонт");
        for(int i=0;i<3;++i) {button(PartFirst+i,L"+"); button(HeatFirst+i,L"Записаться");}
        button(ReturnBoard,L"К заездам"); button(Rematch,L"Реванш"); button(NewsPrev,L"‹"); button(NewsNext,L"›");
        add(PaintSlider,TRACKBAR_CLASSW,L"",TBS_HORZ|TBS_NOTICKS);
        SendMessageW(h(PaintSlider),TBM_SETRANGE,TRUE,MAKELPARAM(0,255));
        auto data=FindResourceW(nullptr,MAKEINTRESOURCEW(113),RT_RCDATA);
        if(data && SizeofResource(nullptr,data)==modelCount*75*39)
            bodyMask=(const BYTE*)LockResource(LoadResource(nullptr,data));
        else {
            localBodyMask=read_file(runtime/L"previews/car-mask.bin");
            require(localBodyMask.size()==modelCount*75*39,"Run PrepareClient.exe to prepare the car paint masks.");
            bodyMask=reinterpret_cast<const BYTE*>(localBodyMask.data());
        }
        auto saved=pref(L"paint");
        paintChosen=!saved.empty();
        paletteIndex=std::clamp(_wtoi(saved.c_str()),0,255);
        SendMessageW(h(PaintSlider),TBM_SETPOS,TRUE,paletteIndex);
        recolor();
    }
    void recolor() {
        const auto *rgb=(const BYTE*)copper.data()+paletteIndex*3;
        for(int model=0;model<modelCount;++model) {
            tinted[model]=models[0][model];
            auto &pic=tinted[model];
            int pitch=(pic.width*3+3)&~3;
            for(int y=0;y<pic.height;++y) for(int x=0;x<pic.width;++x) {
                int shade=bodyMask[(model*39+y)*75+x]-64;
                if(shade<0 || shade>=16) continue;
                for(int c=0;c<3;++c) {
                    int base=rgb[2-c];
                    int v=shade<8 ? int(base*(.1+.9*shade/8)) : int(base+(63-base)*(shade-8)/8.);
                    pic.bits[y*pitch+3*x+c]=BYTE(v*255/63);
                }
            }
        }
    }
    void changePaint(int code) {
        int next=int(SendMessageW(h(PaintSlider),TBM_GETPOS,0,0));
        if(next!=paletteIndex) {
            paletteIndex=next; recolor();
            for(int i=0;i<modelCount;++i) InvalidateRect(h(CarFirst+i),nullptr,FALSE);
        }
        if(code!=TB_THUMBTRACK) {
            paintChosen=true;
            pref(L"paint",std::to_wstring(paletteIndex));
            if(joined() && waiting() && code!=TB_THUMBPOSITION) net.send(Obj{{"type","paint"},{"paint",paletteIndex}});
        }
    }
    const J &ownLoadout() const {
        for(const auto &p:room["players"].array_items())
            if(p["id"].string_value()==player) return p["loadout"];
        static J empty;
        return empty;
    }
    int displayedCar() const {
        if(page==Page::Garage) return garageCar;
        return careerRoom() ? ownLoadout()["car"].int_value() : val("car");
    }
    void openGarage() {
        page=Page::Garage;
        garageSelectActive=true;
        net.send(Obj{{"type","garage"}});
    }
    void showBoard() {
        if(atBoard()) {
            page=Page::Race;
            notice=L"Выберите заезд для записи.";
        } else if(careerRoom() && (waiting() || room["state"].string_value()=="boarding")) {
            boardRequested=true;
            net.send(Obj{{"type","board"}});
        }
    }
    wstring balance() const {
        return language.tr(L"Баланс")+L"   $"+std::to_wstring(garage["money"].int_value());
    }
    void layoutCareerRoom() {
        panels.push_back({276,72,736,557});
        text(302,95,680,42,language.tr(leagues[index_of(room["tier"],0,2)]),2);
        text(302,162,660,45,tracks[val("track")-1],2);
        text(302,222,650,35,language.tr(L"Круги")+L"   "+std::to_wstring(val("laps")),0,gold);
        int y=284;
        for(const auto &p:room["players"].array_items()) {
            text(302,y,320,35,wide(p["name"].string_value()),0);
            text(630,y,175,35,cars[index_of(p["loadout"]["car"],0,5)],0,gold);
            if(room["players_first"].bool_value()) text(810,y,170,35,language.tr(p["ready"].bool_value()?L"Готов":L"Ожидает"),1,muted);
            y+=48;
        }
        if(room["state"].string_value()=="boarding" && room["players_first"].bool_value()) {
            place(Ready,450,546,255,42);
            enable(Ready,true);
            label(h(Ready),language.tr(ready ? L"Снять готовность" : L"Готов"));
        } else if(room["state"].string_value()=="boarding" && room["meet_host"].string_value()==player)
            place(RoundStart,450,546,255,42);
        if(waiting() || room["state"].string_value()=="boarding") place(ReturnBoard,728,546,255,42);
    }
    void layoutBoard() {
        panels.push_back({276,72,736,557});
        place(PlayersFirst,294,587,440,30);
        check(PlayersFirst,meet["players_first"].bool_value());
        enable(PlayersFirst,meet["host"].string_value()==player);
        text(294,87,427,38,wide(meet["title"].string_value()),2);
        if(garage.is_object()) text(727,87,256,38,balance(),0,gold,DT_RIGHT|DT_VCENTER|DT_SINGLELINE);
        for(int i=0;i<3;++i) {
            const auto &heat=meet["heats"][i]; int x=294+234*i;
            panels.push_back({x,145,225,455});
            text(x+10,163,200,36,language.tr(leagues[i]),2,i==selectedHeat?gold:ink);
            int t=index_of(heat["track"],1,9);
            text(x+10,213,200,28,tracks[t-1],0,gold);
            text(x+10,239,202,18,language.tr(L"Призовые")+L"  $"+std::to_wstring(heat["purse"].int_value()),1,muted);
            text(x+10,263,200,20,language.tr(L"Круги")+L"  "+std::to_wstring(heat["laps"].int_value()),1,muted);
            int y=295;
            for(const auto &n:heat["humans"].array_items()) {
                text(x+11,y,202,34,wide(n.string_value()),0); y+=49;
            }
            int j=0;
            for(const auto &n:heat["bots"].array_items()) {
                if(y>480) break;
                portraits.emplace_back(rect(x+11,y,38,38),faceIndex(n.string_value()));
                text(x+57,y,156,20,wide(n.string_value()),1);
                text(x+57,y+18,156,20,cars[index_of(heat["models"][j++],0,5)],1,muted); y+=49;
            }
            if(meet["host"].string_value()==player &&
               heat["open"].bool_value() && !heat["bots"].array_items().empty())
                place(ClearBotsFirst+i,x+11,494,202,32);
            place(HeatFirst+i,x+11,538,202,39);
            bool waiting=heat["open"].bool_value();
            label(h(HeatFirst+i),language.tr(waiting?(!meet["players_first"].bool_value() && meet["host"].string_value()==player?L"Начать заезды":L"Записаться"):L"Заезд идёт"));
            enable(HeatFirst+i,waiting);
        }
    }
    void layoutGarage() {
        panels.push_back({276,72,736,557});
        text(296,88,360,38,language.tr(L"Мастерская"),2);
        if(!garage.is_object()) return;
        if(garage["notice"].is_object()) {
            layoutGarageNotice();
            return;
        }
        int money=garage["money"].int_value(), active=garage["active"].int_value();
        text(675,88,307,36,balance(),2,gold,DT_RIGHT|DT_VCENTER|DT_SINGLELINE);
        for(int i=0;i<6;++i) {
            int x=296+i*116;
            place(CarFirst+i,x,151,108,77);
            enable(CarFirst+i,true);
            const auto &g=garage["cars"][i];
            auto tag=g["owned"].bool_value()?language.tr(i==active?L"На старте":L"В гараже"):
                     L"$"+std::to_wstring(g["price"].int_value());
            text(x,234,108,24,tag,1,i==active?gold:muted,DT_CENTER|DT_SINGLELINE);
        }
        const auto &offer=garage["cars"][garageCar];
        bool can=!joined() || (waiting() && !ready);
        text(296,275,380,38,cars[garageCar],2,gold);
        if(offer["owned"].bool_value()) {
            place(DriveCar,735,272,250,38);
            label(h(DriveCar),language.tr(garageCar==active?L"На старте":L"Выбрать"));
            enable(DriveCar,can && garageCar!=active);
            const wchar_t *names[]={L"Мотор",L"Шины",L"Броня",L"Ремонт"};
            for(int kind=0;kind<4;++kind) {
                int x=296+kind*174;
                bool repair=kind==3;
                int damage=offer["damage"].int_value();
                int level=repair?0:offer["levels"][kind].int_value();
                int cost=repair?offer["repair"].int_value():offer["parts"][kind].int_value();
                int id=repair?RepairCar:PartFirst+kind;
                text(x,342,162,31,language.tr(names[kind]),0,gold,DT_CENTER|DT_VCENTER|DT_SINGLELINE);
                wstring detail=repair?language.tr(L"Урон")+L" "+std::to_wstring(damage)+L"%":
                    std::to_wstring(level)+L" / "+std::to_wstring(limits[garageCar][kind]);
                text(x,374,162,23,detail,1,ink,DT_CENTER|DT_VCENTER|DT_SINGLELINE);
                place(id,x,404,162,104);
                wstring price=cost?L"$"+std::to_wstring(cost):repair?language.tr(L"Исправна"):L"MAX";
                if(repair && damage) price=L"−"+std::to_wstring(std::min(10,damage))+L"%   "+price;
                label(h(id),price);
                enable(id,can && cost>0 && money>=cost);
            }
        } else {
            int cost=offer["price"].int_value();
            place(BuyCar,735,272,250,38);
            label(h(BuyCar),language.tr(L"Купить")+L"   $"+std::to_wstring(cost));
            enable(BuyCar,can && money>=cost);
        }
        text(296,528,403,35,language.tr(L"На старте")+L"   "+cars[active],0);
        text(296,573,82,30,language.tr(L"Цвет кузова"),1,muted);
        place(PaintSlider,379,573,245,25);
        enable(PaintSlider,can);
        if(atBoard() || (careerRoom() && waiting())) {
            place(MarketButton,731,544,254,43);
        }
    }
    void layoutGarageNotice() {
        text(695,88,290,38,balance(),2,gold,DT_RIGHT|DT_VCENTER|DT_SINGLELINE);
        int y=174;
        for(const auto &event:garage["notice"]["events"].array_items()) {
            const auto kind=event["kind"].string_value();
            const wchar_t *title=kind=="reaper"?L"Жнец":L"Спонсор";
            const wchar_t *detail=kind=="streak"?L"Три победы подряд":
                kind=="clean"?L"Кузов почти без повреждений":
                kind=="reaper"?L"Все соперники разбиты":L"Лидер обогнал на круг. Выплаты за заезд нет.";
            panels.push_back({299,y,686,76});
            noticePortraits.emplace_back(rect(312,y+4,55,68),kind=="reaper");
            text(381,y+4,440,31,language.tr(title),0,gold);
            text(381,y+37,560,26,language.tr(detail),1);
            auto amount=event["amount"].int_value();
            if(amount>0) text(839,y+5,124,32,L"+$"+std::to_wstring(amount),0,gold,DT_RIGHT|DT_SINGLELINE);
            y+=86;
        }
        place(GarageAck,731,544,254,43);
    }
    void layoutMarket() {
        panels.push_back({276,72,736,557});
        text(298,94,440,42,language.tr(L"Чёрный рынок"),2);
        if(!garage.is_object()) return;
        text(715,94,270,42,balance(),0,gold,DT_RIGHT|DT_VCENTER|DT_SINGLELINE);
        text(298,162,680,40,cars[garage["active"].int_value()]+wstring(L"   ·   ")+language.tr(L"На один заезд"),0,gold);
        for(int i=0;i<4;++i) {
            int x=298+174*i;
            int cost=garage["market"][supplyKeys[i]].int_value();
            bool owned=false;
            for(auto &entry:garage["supplies"].array_items()) if(entry.string_value()==supplyKeys[i]) owned=true;
            place(SupplyFirst+i,x,232,163,235);
            label(h(SupplyFirst+i),owned?language.tr(L"Куплено"):L"$"+std::to_wstring(cost));
            enable(SupplyFirst+i,!owned && cost>0 && cost<=garage["money"].int_value());
        }
        place(ReturnBoard,731,544,254,43);
    }
    void layoutStats() {
        panels.push_back({276,72,736,557});
        text(302,96,665,38,language.tr(L"Доска почёта сервера"),2);
        if(!serverStats.is_object()) return;
        auto line=[&](int y,const wchar_t *key,const wstring &value) {
            text(308,y,300,40,language.tr(key),0); text(615,y,374,40,value,0,gold);
        };
        line(168,L"Завершено заездов",std::to_wstring(serverStats["races"].int_value()));
        line(226,L"Рекорд онлайна",std::to_wstring(serverStats["peak"].int_value()));
        const char *keys[]={"rich","poor","wreck","best"};
        const wchar_t *labels[]={L"Богач карьеры",L"На мели",L"Больше всего сгоревших машин",L"Самая дорогая машина"};
        for(int i=0;i<4;++i) {
            auto &v=serverStats[keys[i]];
            wstring value=L"—";
            if(v.is_array()) {
                value=wide(v[0].string_value())+L"  ·  ";
                if(i==3) value+=wstring(cars[index_of(v[1],0,5)])+L"  $"+std::to_wstring(v[2].int_value());
                else value+=(i<2?L"$":L"")+std::to_wstring(v[1].int_value());
            }
            line(304+60*i,labels[i],value);
        }
    }
    void layoutPaper() {
        place(NewsPrev,845,560,65,38); place(NewsNext,919,560,65,38);
        enable(NewsPrev,newsPage>0); enable(NewsNext,(newsPage+1)*3<int(paper["stories"].array_items().size()));
    }
    void drawPaper(HDC dc) {
        fill(dc,rect(276,72,736,557),RGB(224,216,188));
        auto rule=[&](int y,int weight){fill(dc,rect(299,y,691,weight),RGB(43,36,28));};
        auto print=[&](int x,int y,int w,int height,int size,bool bold,const wstring &value,UINT flags) {
            HFONT font=CreateFontW(-pos(size),0,0,0,bold?FW_BOLD:FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
                OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,FF_ROMAN,L"Georgia");
            auto old=SelectObject(dc,font); SetTextColor(dc,RGB(40,33,27)); SetBkMode(dc,TRANSPARENT);
            auto r=rect(x,y,w,height); DrawTextW(dc,value.c_str(),-1,&r,flags|DT_NOPREFIX); SelectObject(dc,old); DeleteObject(font);
        };
        print(299,86,691,65,46,true,language.tr(L"Гаражная газета"),DT_CENTER|DT_SINGLELINE);
        rule(154,3); rule(160,1);
        auto &stories=paper["stories"].array_items();
        if(stories.empty()) print(308,198,660,65,22,false,language.tr(L"Первый выпуск выйдет после финиша."),DT_WORDBREAK);
        for(int i=0;i<3 && newsPage*3+i<int(stories.size());++i) {
            const auto &s=stories[newsPage*3+i]; int y=182+i*121;
            auto meta=L"№ "+std::to_wstring(s["id"].int_value())+L"   ·   "+wide(s["date"].string_value())+
                L" UTC   ·   "+language.tr(s["mode"].string_value()=="career"?L"Карьера":L"Аркада");
            print(305,y,673,24,15,false,meta,DT_SINGLELINE);
            auto headline=language.tr(L"{} побеждает на трассе");
            auto token=headline.find(L"{}"); if(token!=wstring::npos) headline.replace(token,2,wide(s["winner"].string_value()));
            headline+=L" "+wstring(tracks[index_of(s["track"],1,trackCount)-1]);
            print(305,y+24,675,41,29,true,headline,DT_SINGLELINE|DT_END_ELLIPSIS);
            auto line=language.tr(L"Второе место")+L" — "+wide(s["runner"].string_value());
            auto &record=s["record"];
            if(record.is_array()) {
                int ms=int(std::llround(record[2].int_value()*1000./70));
                std::wostringstream lap;
                lap<<ms/60000<<L":"<<std::setfill(L'0')<<std::setw(2)<<(ms/1000)%60<<L"."<<std::setw(3)<<ms%1000;
                line=language.tr(L"Рекорд круга")+L" · "+wide(record[0].string_value())+L" / "+
                     cars[index_of(record[1],0,modelCount-1)]+L" / "+lap.str();
            }
            print(306,y+71,670,26,18,false,line,DT_SINGLELINE|DT_END_ELLIPSIS);
            rule(y+105,1);
        }
    }
    bool careerAction(int id,int code) {
        if(code!=BN_CLICKED) return false;
        if(id==GarageTab || id==PaperTab || id==ServerStats) {
            if(!online()) return true;
            page=id==GarageTab?Page::Garage:id==PaperTab?Page::Newspaper:Page::Stats;
            garageSelectActive=id==GarageTab; newsPage=0;
            net.send(Obj{{"type",id==GarageTab?"garage":id==PaperTab?"news":"server_stats"}});
        } else if(id==NewsPrev || id==NewsNext) newsPage=std::max(0,newsPage+(id==NewsNext?1:-1));
        else if(id==MarketButton) {
            page=Page::Market;
            selectedSupply=-1;
        }
        else if(id==GarageAck && page==Page::Garage) {
            net.send(Obj{{"type","garage_ack"},{"race",garage["notice"]["id"]}});
        }
        else if(id==PlayersFirst && atBoard() && meet["host"].string_value()==player)
            net.send(Obj{{"type","players_first"},{"value",checked(PlayersFirst)}});
        else if(id==RoundStart) net.send(Obj{{"type","start_round"}});
        else if(page==Page::Market && id>=SupplyFirst && id<SupplyFirst+4) {
            selectedSupply=id-SupplyFirst;
            net.send(Obj{{"type","shop"},{"car",garage["active"]},{"revision",garage["revision"]},{"item",supplyKeys[id-SupplyFirst]}});
        }
        else if(id==ReturnBoard || id==Rematch) {
            if(id==ReturnBoard) showBoard();
            else { net.send(Obj{{"type","rematch"}}); notice=L"Реванш · ждём остальных"; }
        } else if(id>=ClearBotsFirst && id<ClearBotsFirst+3 && atBoard()) {
            net.send(Obj{{"type","clear_bots"},{"tier",id-ClearBotsFirst}});
        } else if(id>=HeatFirst && id<HeatFirst+3 && atBoard()) {
            int tier=id-HeatFirst;
            selectedHeat=tier;
            Obj signup{{"type",!meet["players_first"].bool_value() && meet["host"].string_value()==player?"start_round":"heat"},{"tier",tier},{"track",meet["heats"][tier]["track"]}};
            if(paintChosen) signup["paint"]=paletteIndex;
            net.send(signup);
        }
        else if(page==Page::Garage && id>=CarFirst && id<CarFirst+6) garageCar=id-CarFirst;
        else if(page==Page::Garage && (id==BuyCar || id==DriveCar || id==RepairCar || (id>=PartFirst && id<PartFirst+3))) {
            const char *item=id==BuyCar?"buy":id==DriveCar?"drive":id==RepairCar?"repair":upgrades[id-PartFirst];
            net.send(Obj{{"type","shop"},{"car",garageCar},{"revision",garage["revision"]},{"item",item}});
        } else return false;
        layout();
        if(id==MarketButton) SetFocus(h(ReturnBoard));
        return true;
    }
