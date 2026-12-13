#include "network.hpp"
#include "window.hpp"
#include "demo.hpp"
#include "menu_art.hpp"
#include "market_art.hpp"
#include "locale.hpp"
#include "client_version.h"
#include <shellapi.h>
#include <commdlg.h>
#include <uxtheme.h>
#include <deque>
#include <cmath>
#include <iomanip>
#include <cwctype>
#include <numeric>
#include <random>

enum Id {
    Address = 10,
    Nick,
    Password,
    Remember,
    Login,
    Filter,
    Rooms,
    Join,
    Title,
    Create,
    Leave = 21,
    Ready,
    Start,
    Reset,
    Solo,
    RaceTab,
    ScoresTab,
    ScoreTrack,
    ScoreCar,
    WinList,
    LapList,
    Laps,
    Mode,
    BotCar,
    Motor,
    Tires,
    Armour,
    Mines,
    Spikes,
    Presence,
    Language, Licenses, Continue, OpenProfile, ProfileNick, SearchProfile, MyProfile, Ping, Account,
    BotFirst = 50,
    SameCars = 53,
    ChoosePortrait, AvatarFirst,
    GarageTab=65, PaperTab, ServerStats, RoomType, BuyCar, DriveCar, RepairCar, PartFirst,
    ReturnBoard=75, HeatFirst, Rematch=80, NewsPrev, NewsNext, PaintSlider, InfiniteMines=85, InfiniteTurbo, RandomGrid, PlayersFirst,
    ClearBotsFirst=90, RegisteredCount=93, MarketButton, SupplyFirst, RoundStart=99, GarageAck=110,
    TrackFirst = 100,
    CarFirst = 120,
    PaintFirst = 140,
    GraphicsTab = 148, AspectFirst, ClassicGraphics = 152, DoubleGraphics, ShowFps = 156, DebugLogs, DirectX,
    SmoothMotion, Demo
};
constexpr UINT NetworkEvent = WM_APP + 1;
constexpr DWORD lobbyStyle = WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_CLIPCHILDREN;
static RECT lobbySize() {
    RECT size{0, 0, 900, 600};
    AdjustWindowRect(&size, lobbyStyle, FALSE);
    return size;
}
constexpr COLORREF canvas = RGB(12, 5, 4), field = RGB(22, 16, 15), buttonFace = RGB(48, 34, 28),
                   ink = RGB(239, 229, 210), muted = RGB(196, 173, 149), edge = RGB(122, 78, 46),
                   gold = RGB(255, 185, 97), selectedFace = RGB(103, 47, 21);
struct Node {
    HWND h;
    int x = 0, y = 0, w = 0, height = 0;
    bool show = false;
};
struct Copy {
    int x, y, w, h, font;
    wstring text;
    COLORREF color;
    UINT flags;
};
struct Panel {
    int x, y, w, h;
};
static void fill(HDC dc, RECT r, COLORREF color) {
    SetDCBrushColor(dc, color);
    FillRect(dc, &r, (HBRUSH)GetStockObject(DC_BRUSH));
}
static void outline(HDC dc, RECT r, COLORREF color) {
    SetDCBrushColor(dc, color);
    FrameRect(dc, &r, (HBRUSH)GetStockObject(DC_BRUSH));
}
static void face(HDC dc, RECT r, COLORREF bg, COLORREF trim) {
    fill(dc, r, bg);
    outline(dc, r, RGB(9,5,4));
    InflateRect(&r,-1,-1);
    fill(dc,{r.left,r.top,r.right,r.top+1},trim);
    fill(dc,{r.left,r.top,r.left+1,r.bottom},trim);
}
static wstring lower(wstring s) {
    for (auto &c : s)
        c = towlower(c);
    return s;
}
class Client {
    enum class Page { Race, Scores, Profile, Results, Portraits, Garage, Market, Newspaper, Stats, Graphics };
    Page page = Page::Race;
    J profile, grid, rankings;
    string profileQuery;
    int resultTrack = 1;
    std::array<J,4> standings;
    bool offlineRace=false;
    std::optional<DemoSeries> demo;
    ULONGLONG demoNext=0;
    int demoLaps=0, demoAspect=0;
    bool demoEnhanced=false, demoSmooth=false;
    J demoBotMode;
    int offlineKeys=0;
    HANDLE frameTimer=nullptr;
    std::array<int,20> rivalOrder{};
    std::mt19937 random{std::random_device{}()};
    fs::path runtime;
    MenuArt art;
    MarketArt marketArt;
    Locale language;
    std::map<int,wstring> captions, hints;
    J countsShown;
    int latency = -1;
    bool newAccount = false;
    HWND main = nullptr;
    std::map<int, Node> ui;
    std::vector<Copy> words;
    std::vector<Panel> panels;
    std::vector<std::pair<RECT,int>> portraits;
    std::vector<std::pair<RECT,bool>> noticePortraits;
    int avatar = 0;
    bool avatarChanged = false, serverPortraits = false;
    static constexpr const wchar_t *guestNames[] = {L"Шлем", L"Гаечка", L"Ветеран", L"Искра", L"Механик", L"Альтушка", L"Скуф"};
    static int faceIndex(const string &name) {
        auto it = std::find(std::begin(rivals), std::end(rivals), name);
        return it == std::end(rivals) ? -1 : int(it - std::begin(rivals));
    }
    int driverFace(const J &driver) const {
        if(driver["kind"].string_value()!="bot")
            return 20 + std::clamp(driver["avatar"].int_value(),0,6);
        const auto &id=driver["rival"];
        return id.is_number() && id.int_value()>=0 && id.int_value()<20
            ? id.int_value() : faceIndex(driver["name"].string_value());
    }
    void rememberAvatar(int value) {
        avatar = value;
        pref(L"portrait", std::to_wstring(avatar));
    }
    HFONT fonts[4]{};
    double scale = 1;
    int ox = 0, oy = 0;
    bool initialized = false, closing = false;
    Picture maps[trackCount], models[8][modelCount];
    COLORREF paint[8]{};
    wstring ip, notice = L"Выберите трассу для одиночной гонки или войдите на сервер.";
    string player, match;
    J room, rooms = Arr{};
    Obj cfg = defaults();
    std::optional<Obj> creating;
    int settingsSeq = 0, pendingSettings = 0;
    bool connecting = false, ready = false, savePass = false, loginFailed = false,
         musicAttempted = false, customPreset = false;
    int color = 0;
    int paletteIndex=0, garageCar=0, newsPage=0, selectedHeat=0, selectedSupply=-1;
    bool garageSelectActive=false, paintChosen=false, boardRequested=false;
    int aspect = 0;
    bool enhancedGraphics = false, directX = false, smoothMotion = false;
    bool showFps = false, debugLogs = false;
    DiagnosticLog diagnostics;
    string copper;
    Picture tinted[modelCount];
    const BYTE *bodyMask=nullptr;
    string localBodyMask;
    J garage,meet,paper,serverStats,receipt;
    static constexpr const wchar_t *leagues[]={L"Новички",L"Продвинутые",L"Профи"};
    bool careerRoom() const { return room["mode"].string_value()=="career"; }
    bool atBoard() const { return meet.is_object() && !joined(); }
    bool funRace() const {
        for(auto key:{"unlimited_mines","unlimited_turbo"}) {
            auto it=cfg.find(key);
            if(it!=cfg.end() && it->second.int_value()) return true;
        }
        return false;
    }
    bool resultFun=false;
#include "career_ui.inc"
    wstring loginKey, loginAddress;
    string loginPass;
    std::vector<J> visibleRooms;
    Connection net;
    bool liveDirectory = false;
    std::mutex inboxLock;
    std::deque<J> inbox;
    Process music;

    std::unique_ptr<Engine> engine;
    std::unique_ptr<RaceView> view;
    bool online() const { return !player.empty(); }
    bool joined() const { return room.is_object(); }
    bool waiting() const { return room["state"].string_value() == "waiting"; }
    bool admin() const { return online() && room["host"].string_value() == player; }
    bool editable() const { return (!joined() && !connecting) || (admin() && waiting()); }
    int val(const char *k) const { return cfg.at(k).int_value(); }
    int pos(int x) const { return int(std::lround(x * scale)); }
    RECT rect(int x, int y, int w, int h) const {
        return {ox + pos(x), oy + pos(y), ox + pos(x + w), oy + pos(y + h)};
    }
    HWND h(int id) { return ui.at(id).h; }
    int selected(int id) { return int(SendMessageW(h(id), CB_GETCURSEL, 0, 0)); }
    void select(int id, int v) { SendMessageW(h(id), CB_SETCURSEL, v, 0); }
    bool checked(int id) { return SendMessageW(h(id), BM_GETCHECK, 0, 0) == BST_CHECKED; }
    void check(int id, bool v) { SendMessageW(h(id), BM_SETCHECK, v ? BST_CHECKED : BST_UNCHECKED, 0); }
    void enable(int id, bool yes) { EnableWindow(h(id), yes); }
    void add(int id, const wchar_t *cls, const wchar_t *title, DWORD style, DWORD ex = 0) {
        HWND child = CreateWindowExW(ex, cls, title, WS_CHILD | (id == Presence || id == Ping || id == Account || id == RegisteredCount ? 0 : WS_TABSTOP) | style, 0, 0, 1, 1, main,
                                     (HMENU)(INT_PTR)id, GetModuleHandleW(nullptr), nullptr);
        require(child, "Не удалось создать элемент лобби.");
        ui.emplace(id, Node{child});
    }
    void edit(int id, const wchar_t *hint, int limit, bool secret = false) {
        add(id, L"EDIT", L"", ES_AUTOHSCROLL | WS_BORDER | (secret ? ES_PASSWORD : 0));
        hints[id] = hint;
        SendMessageW(h(id), EM_SETLIMITTEXT, limit, 0);
        SendMessageW(h(id), EM_SETMARGINS, EC_LEFTMARGIN | EC_RIGHTMARGIN, MAKELPARAM(6, 6));
    }
    void button(int id, const wchar_t *title) { add(id, L"BUTTON", title, BS_OWNERDRAW); captions[id] = title; }
    void combo(int id) { add(id, L"COMBOBOX", L"", CBS_OWNERDRAWFIXED | CBS_DROPDOWNLIST | WS_VSCROLL | CBS_HASSTRINGS); }
    void item(int id, const wstring &s) { SendMessageW(h(id), CB_ADDSTRING, 0, (LPARAM)s.c_str()); }
    void ranges(int id, int start, int end) {
        SendMessageW(h(id), CB_RESETCONTENT, 0, 0);
        for (int i = start; i <= end; ++i)
            item(id, std::to_wstring(i));
    }
    void place(int id, int x, int y, int w, int height) {
        auto &n = ui.at(id);
        n.x = x;
        n.y = y;
        n.w = w;
        n.height = height;
        n.show = true;
    }
    void text(int x, int y, int w, int height, wstring s, int f = 0, COLORREF c = ink,
              UINT flags = DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS) {
        words.push_back({x, y, w, height, f, std::move(s), c, flags | DT_NOPREFIX});
    }
    void makeFonts() {
        int sizes[] = {14, 13, 20, 29};
        for (int i = 0; i < 4; ++i) {
            HFONT old = fonts[i];
            fonts[i] = CreateFontW(-pos(sizes[i]), 0, 0, 0, i >= 2 ? FW_BOLD : FW_NORMAL, i >= 2, FALSE,
                                   FALSE, DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                                   CLEARTYPE_QUALITY, DEFAULT_PITCH, language.font(i >= 2));
            if (i == 0)
                for (auto &[id, n] : ui)
                    SendMessageW(n.h, WM_SETFONT, (WPARAM)fonts[i], FALSE);
            if (old)
                DeleteObject(old);
        }
    }
    void init() {
        std::iota(rivalOrder.begin(), rivalOrder.end(), 0);
        // Only Setup ships this file. User settings, including explicit zeros,
        // take precedence and are never rewritten by the installer.
        const auto defaultsFile = runtime / L"setup-graphics.ini";
        auto graphicsFlag = [&](const wchar_t *key) {
            const auto saved = pref(key);
            return saved.empty() ? GetPrivateProfileIntW(L"graphics",key,0,defaultsFile.c_str())==1
                                 : saved==L"1";
        };
        auto savedAspect = pref(L"graphics_aspect"), savedScale = pref(L"graphics_scale");
        aspect = savedAspect.empty() ? int(pref(L"graphics_widescreen")==L"1") : std::clamp(_wtoi(savedAspect.c_str()),0,2);
        if (savedScale.empty()) {
            const auto legacy = pref(L"graphics_enhanced");
            savedScale = legacy.empty() ? std::to_wstring(GetPrivateProfileIntW(L"graphics",L"graphics_scale",1,defaultsFile.c_str()))
                                        : (legacy==L"1" ? L"2" : L"1");
        }
        const bool oldScale = savedScale==L"4" || savedScale==L"8";
        enhancedGraphics = savedScale==L"2" || oldScale;
        if (oldScale) pref(L"graphics_scale",L"2");
        showFps = graphicsFlag(L"show_fps");
        directX = graphicsFlag(L"directx11");
        smoothMotion = graphicsFlag(L"smooth_motion");
        debugLogs = graphicsFlag(L"debug_logs");
        diagnostics.enable(debugLogs);
        button(GraphicsTab,L"Графика");
        const wchar_t *aspects[] = {L"4:3", L"16:9", L"21:9"};
        for (int i=0; i<3; ++i) {
            captions[AspectFirst+i] = aspects[i];
            add(AspectFirst+i,L"BUTTON",aspects[i],BS_RADIOBUTTON);
            SetWindowTheme(h(AspectFirst+i),L"",L"");
        }
        captions[ClassicGraphics] = L"Классическая";
        captions[DoubleGraphics] = L"×2";
        for (int id : {ClassicGraphics,DoubleGraphics}) {
            add(id,L"BUTTON",captions[id].c_str(),BS_RADIOBUTTON);
            SetWindowTheme(h(id),L"",L"");
        }
        captions[ShowFps] = L"Показывать FPS";
        captions[DebugLogs] = L"Журнал диагностики";
        captions[DirectX] = L"DirectX 11 · VSync";
        captions[SmoothMotion] = L"Плавное движение ×2 (тест)";
        for (int id : {ShowFps,DebugLogs,DirectX,SmoothMotion}) {
            add(id,L"BUTTON",captions[id].c_str(),BS_AUTOCHECKBOX);
            SetWindowTheme(h(id),L"",L"");
        }
        art.load(runtime);
        marketArt.load(runtime);
        add(Presence, L"STATIC", L"Онлайн —     ·     Гоняет —", SS_CENTERIMAGE | SS_NOPREFIX);
        add(RegisteredCount, L"STATIC", L"", SS_CENTERIMAGE | SS_NOPREFIX);
        add(Ping, L"STATIC", L"", SS_CENTERIMAGE | SS_NOPREFIX);
        add(Account, L"STATIC", L"", SS_CENTERIMAGE | SS_NOPREFIX);
        for (int i = 0; i < trackCount; ++i)
            maps[i].load(runtime / L"previews" / (L"TR" + std::to_wstring(i + 1) + L".ppm"));
        auto palette = read_file(runtime / L"previews/copper.pal");
        copper=palette;
        require(palette.size() >= 768, "Нет палитры машин.");
        for (int c = 0; c < 8; ++c) {
            auto p = (const BYTE *)palette.data() + paint_index[c] * 3;
            paint[c] = RGB(p[0] * 255 / 63, p[1] * 255 / 63, p[2] * 255 / 63);
            for (int i = 0; i < modelCount; ++i)
                models[c][i].load(runtime / L"previews" /
                                  (L"car" + std::to_wstring(i) + L"-" + std::to_wstring(c) + L".ppm"));
        }
        combo(Language);
        initCareerUI();
        for (auto name : {L"English",L"Русский",L"Español",L"简体中文"}) item(Language,name);
        select(Language,language.index()==1 ? 0 : language.index()==0 ? 1 : language.index());
        button(Licenses,L"Лицензии");
        edit(Address, L"Сервер:порт", 255);
        edit(Nick, L"Ник игрока", 11);
        edit(Password, L"Пароль", 128, true);
        add(Remember, L"BUTTON", L"Запомнить пароль", BS_AUTOCHECKBOX);
        SetWindowTheme(h(Remember), L"", L"");
        add(SameCars, L"BUTTON", L"Как у игрока", BS_AUTOCHECKBOX);
        SetWindowTheme(h(SameCars), L"", L"");
        captions[SameCars] = L"Как у игрока";
        avatar = std::clamp(_wtoi(pref(L"portrait").c_str()),0,6);
        button(ChoosePortrait,L"Портрет");
        for (int i=0; i<7; ++i) button(AvatarFirst+i,guestNames[i]);
        button(Login, L"Войти на сервер");
        edit(Filter, L"Поиск комнаты", 32);
        edit(Title, L"Название комнаты", 32);
        for (int id : std::initializer_list<int>{Rooms, WinList, LapList})
            add(id, L"LISTBOX", L"", LBS_OWNERDRAWFIXED | LBS_HASSTRINGS | LBS_NOTIFY | LBS_NOINTEGRALHEIGHT | WS_VSCROLL | WS_BORDER);
        button(Join, L"Войти в комнату");
        button(Create, L"Создать аркадную комнату");
        button(Leave, L"Выйти из комнаты");
        button(Ready, L"Готов");
        button(Start, L"Старт");
        button(Reset, L"Сброс");
        button(Solo, L"Одиночная гонка с ботами");
        button(Demo,L"ДЕМО (гонка ботов)");
        button(RaceTab, L"Заезд");
        button(ScoresTab, L"Рейтинги");
        button(Continue, L"В лобби");
        button(OpenProfile, L"Профили гонщиков");
        edit(ProfileNick, L"Ник игрока", 11);
        button(SearchProfile, L"Найти");
        button(MyProfile, L"Мой профиль");
        for (int id : std::initializer_list<int>{ScoreTrack, ScoreCar, Laps, Mode, BotCar, Motor, Tires, Armour,
                                                 BotFirst, BotFirst + 1, BotFirst + 2})
            combo(id);
        ranges(Laps, 1, 20);
        item(Mode, L"Like original");
        item(Mode, L"Dree");
        for (auto name : tracks)
            item(ScoreTrack, name);
        for (auto name : cars)
            item(ScoreCar, name);
        select(ScoreTrack, 0);
        select(ScoreCar, 0);
        for (int id : std::initializer_list<int>{BotCar, BotFirst, BotFirst + 1, BotFirst + 2}) {
            item(id, id == BotCar ? L"Авто" : L"Общая машина");
            for (auto name : cars)
                item(id, name);
        }
        captions[RandomGrid]=L"Случайный комплект";
        add(RandomGrid,L"BUTTON",captions[RandomGrid].c_str(),BS_AUTOCHECKBOX);
        SetWindowTheme(h(RandomGrid),L"",L"");
        button(Mines, L"Мины");
        button(Spikes, L"Шипастый бампер");
        for(int id:{InfiniteMines,InfiniteTurbo}) {
            captions[id]=id==InfiniteMines?L"Бесконечные мины":L"Бесконечное ускорение";
            add(id,L"BUTTON",captions[id].c_str(),BS_AUTOCHECKBOX);
            SetWindowTheme(h(id),L"",L"");
        }
        for (int i = 0; i < trackCount; ++i)
            button(TrackFirst + i, tracks[i]);
        for (int i = 0; i < modelCount; ++i)
            button(CarFirst + i, cars[i]);
        for (int i = 0; i < 8; ++i)
            button(PaintFirst + i, paints[i]);
        auto address = pref(L"address"), nick = pref(L"nickname");
        label(h(Address), address.empty() ? L"109.69.17.59:27960" : address);
        label(h(Nick), nick.empty() ? L"PLAYER" : nick);
        captions[Remember] = L"Запомнить пароль";
        applyLanguage();
        loadPass();
        ip = lan_ip();
        sync();
        updateRooms();
        initialized = true;
        net.emit = [this](J m) {
            std::lock_guard guard(inboxLock);
            if (inbox.empty())
                PostMessageW(main, NetworkEvent, 0, 0);
            if (inbox.size() < 1024)
                inbox.push_back(std::move(m));
            else
                net.stop = true;
        };
        SetTimer(main, 1, 10, nullptr);
    }
    void applyLanguage() {
        label(main,language.tr(L"Death Rally — лобби") + L"  ·  " + wide(DRMP_CLIENT_VERSION));
        for (auto &[id,key] : captions) label(h(id),language.tr(key));
        for (auto &[id,key] : hints) SendMessageW(h(id),EM_SETCUEBANNER,TRUE,(LPARAM)language.tr(key).c_str());
        for (int id : {int(Mode),int(BotCar),int(BotFirst),int(BotFirst)+1,int(BotFirst)+2}) {
            int active=selected(id);
            auto name=language.tr(id==Mode ? L"Like original" : id==BotCar ? L"Авто" : L"Общая машина");
            SendMessageW(h(id),CB_DELETESTRING,0,0);
            SendMessageW(h(id),CB_INSERTSTRING,0,(LPARAM)name.c_str());
            select(id,active);
        }
        showPresence(countsShown);
        showPing();
        if (initialized) {
            makeFonts();
            layout();
            if (page == Page::Scores && online()) scoresRequest();
        }
    }
    void loadPass() {
        string pass;
        try {
            auto name = utf8(caption(h(Nick)));
            if (!name.empty())
                pass = password_read(Endpoint(caption(h(Address))).key(name));
        } catch (const std::exception &) {
        }
        label(h(Password), wide(pass));
        check(Remember, !pass.empty());
    }
    void sync() {
        int model = val("car");
        require(model >= 0 && model < modelCount && val("track") >= 1 && val("track") <= trackCount,
                "Некорректные настройки комнаты.");
        for (int i = 0; i < 3; ++i) {
            ranges(Motor + i, 0, limits[model][i]);
            select(Motor + i, std::clamp(val(upgrades[i]), 0, limits[model][i]));
        }
        select(Laps, val("laps") - 1);
        select(Mode, cfg["bot_mode"].string_value() == "dree");
        select(BotCar, val("bot_car") + 1);
        check(RandomGrid, cfg.count("random_grid") && val("random_grid"));
        check(SameCars, cfg.count("bot_same") && val("bot_same") == 1);
        check(InfiniteMines,cfg.count("unlimited_mines") && val("unlimited_mines"));
        check(InfiniteTurbo,cfg.count("unlimited_turbo") && val("unlimited_turbo"));
        for (int i = 0; i < 3; ++i)
            select(BotFirst + i, cfg["bot_cars"][i].int_value() + 1);
    }
    static wstring roomType(const J &room) {
        if (room["room_type"].is_string()) return wide(room["room_type"].string_value());
        return room["mode"].string_value()=="career" ? L"Career" : L"Arcade";
    }
    void updateRooms() {
        int cur = int(SendMessageW(h(Rooms), LB_GETCURSEL, 0, 0));
        int top = int(SendMessageW(h(Rooms), LB_GETTOPINDEX, 0, 0));
        string prev = cur >= 0 && cur < (int)visibleRooms.size() ? visibleRooms[cur]["id"].string_value() : "";
        visibleRooms.clear();
        SendMessageW(h(Rooms), LB_RESETCONTENT, 0, 0);
        auto filter = lower(caption(h(Filter)));
        int chosen = 0;
        for (const auto &r : rooms.array_items()) {
            if (r["state"].string_value() != "waiting")
                continue;
            auto name = wide(r["title"].string_value());
            auto type = roomType(r);
            auto track = type.find(L"-random") == wstring::npos ? tracks[index_of(r["track"], 1, trackCount) - 1] : L"";
            if (lower(name + L" " + track + L" " + type).find(filter) == wstring::npos)
                continue;
            if (r["id"].string_value() == prev)
                chosen = int(visibleRooms.size());
            visibleRooms.push_back(r);
            bool career=r["mode"].string_value()=="career";
            wstring row = L"[" + type + L"] " + name + L" " + std::to_wstring(r["players"].int_value()) + (career?L"/12":L"/4");
            SendMessageW(h(Rooms), LB_ADDSTRING, 0, (LPARAM)row.c_str());
        }
        if (!visibleRooms.empty()) {
            SendMessageW(h(Rooms), LB_SETCURSEL, chosen, 0);
            SendMessageW(h(Rooms), LB_SETTOPINDEX, std::clamp(top, 0, int(visibleRooms.size()) - 1), 0);
        }
    }
    bool canJoin() {
        int i = int(SendMessageW(h(Rooms), LB_GETCURSEL, 0, 0));
        return online() && !joined() && !atBoard() && i >= 0 && i < (int)visibleRooms.size() &&
               visibleRooms[i]["state"].string_value() == "waiting" &&
               visibleRooms[i]["players"].int_value() < (visibleRooms[i]["mode"].string_value()=="career" ? 12 : 4);
    }
    void layout() {
        if (!initialized || IsIconic(main))
            return;
        RECT client;
        GetClientRect(main, &client);
        double next = std::clamp(std::min(client.right / 1032., client.bottom / 698.), .65, 1.8);
        bool resized = !fonts[0] || fabs(scale - next) > .003;
        scale = next;
        ox = (client.right - pos(1032)) / 2;
        oy = (client.bottom - pos(698)) / 2;
        if (resized)
            makeFonts();
        for (auto &[id, n] : ui)
            n.show = false;
        words.clear();
        panels.clear();
        portraits.clear();
        noticePortraits.clear();

        place(Language, 369, 20, 93, 180);
        place(GraphicsTab,467,19,89,32);
        place(Licenses, 875, 644, 137, 32);
        place(Presence, 211, 19, 165, 32);
        place(RegisteredCount, 211, 46, 240, 20);
        place(RaceTab, 679, 19, 65, 32);
        place(ScoresTab, 749, 19, 94, 32);
        place(GarageTab,848,19,77,32); place(PaperTab,930,19,82,32);
        enable(GarageTab,online()); enable(PaperTab,online());
        panels.push_back({18, 72, 246, 557});
        if (!online()) {
            text(34, 83, 210, 32, language.tr(L"Подключение"), 2);
            text(34, 120, 210, 19, language.tr(L"Адрес сервера"), 1, muted);
            place(Address, 34, 142, 214, 27);
            text(34, 177, 98, 17, language.tr(L"Ник"), 1, muted);
            text(137, 177, 105, 17, language.tr(L"Пароль"), 1, muted);
            place(Nick, 34, 197, 97, 28);
            place(Password, 137, 197, 111, 28);
            place(Remember, 34, 231, 206, 24);
            place(Login, 34, 261, 214, 30);
            text(34, 300, 214, 19, ip, 1, muted);
            text(34, 355, 214, 32, language.tr(L"Комнаты"), 2);
            text(34, 397, 214, 45, language.tr(L"Войдите на сервер, чтобы увидеть свободные комнаты."), 0, muted, DT_WORDBREAK);
            for (int id : {Address, Nick, Password, Remember})
                enable(id, !connecting);
        } else {
            place(Login, 561, 19, 113, 32);
            text(34, 83, 214, 32, language.tr(L"Комнаты"), 2);
            place(Filter, 34, 122, 214, 27);
            place(Rooms, 34, 158, 214, 320);
            // Fit twenty complete rows even at the smallest supported window scale.
            SendMessageW(h(Rooms), LB_SETITEMHEIGHT, 0, std::max(1, (pos(320) - 4) / 20));
            if (visibleRooms.empty())
                text(34, 479, 214, 18, language.tr(L"Подходящих комнат нет"), 1, muted);
            if (joined() || atBoard())
                place(Leave, 34, 502, 214, 27);
            else
                place(Join, 34, 502, 214, 27);
            place(Title, 34, 534, 214, 26);
            place(Create, 34, 565, 214, 25);
            place(RoomType, 34, 594, 214, 25);
            enable(Create, !joined() && !atBoard());
            enable(RoomType, !joined() && !atBoard());
            enable(Title, !joined() && !atBoard());
            enable(Join, canJoin());
            label(h(Account), caption(h(Nick)) + L"  ·  " + language.tr(newAccount ? L"Зарегистрирован" : L"В сети"));
            place(Account, 34, 648, 230, 18);
            text(34, 661, 133, 18, ip, 1, muted);
            place(Ping, 169, 660, 94, 20);
        }
        label(h(Login), language.tr(online() ? L"Отключиться" : connecting ? L"Подключение…" : L"Войти на сервер"));
        enable(Login, !connecting);
        if (page==Page::Graphics) {
            panels.push_back({276,72,736,557});
            text(303,96,670,42,language.tr(L"Графика"),2);
            text(303,157,665,30,language.tr(L"Соотношение сторон"),0,gold);
            for (int i=0; i<3; ++i) {
                place(AspectFirst+i,305+142*i,196,134,30);
                check(AspectFirst+i,aspect==i);
            }
            text(303,261,665,30,language.tr(L"Разрешение отрисовки"),0,gold);
            place(ClassicGraphics,305,300,196,30);
            place(DoubleGraphics,514,300,100,30);
            check(ClassicGraphics,!enhancedGraphics);
            check(DoubleGraphics,enhancedGraphics);
            text(303,349,665,38,language.tr(L"Применяется со следующего заезда."),0,muted);
            place(ShowFps,305,428,300,34);
            place(DebugLogs,305,476,480,34);
            place(DirectX,305,524,480,34);
            place(SmoothMotion,305,572,630,34);
            check(SmoothMotion,smoothMotion);
            enable(SmoothMotion,enhancedGraphics);
            check(DirectX,directX);
            check(ShowFps,showFps);
            check(DebugLogs,debugLogs);
        }
        else if (page == Page::Market) layoutMarket();
        else if (page == Page::Garage) layoutGarage();
        else if(page==Page::Stats) layoutStats();
        else if(page==Page::Newspaper) layoutPaper();
        else if(page==Page::Race && atBoard()) layoutBoard();
        else if(page==Page::Race && careerRoom()) layoutCareerRoom();
        else if (page == Page::Portraits) {
            panels.push_back({276,72,736,557});
            text(306,94,650,36,language.tr(L"Выберите портрет"),2);
            for (int i=0; i<7; ++i) {
                int x=320+(i%4)*169, y=160+(i/4)*190;
                place(AvatarFirst+i,x,y,132,132);
                text(x,y+137,132,28,language.tr(guestNames[i]),0,ink,DT_CENTER | DT_SINGLELINE);
                enable(AvatarFirst+i,!connecting && (!joined() || waiting()));
            }
            place(Continue,794,553,185,40);
        } else if (page == Page::Results) {
            panels.push_back({276, 72, 736, 557});
            text(306, 96, 665, 40, language.tr(L"Результаты заезда"), 2);
            text(306, 146, 650, 36, tracks[resultTrack - 1], 0, gold);
            if(resultFun) text(660,146,323,36,language.tr(L"Fun · вне зачёта"),0,gold,DT_RIGHT|DT_VCENTER|DT_SINGLELINE);
            for (int i = 0; i < 4; ++i) {
                int y = 200 + 80*i;
                const auto &driver = standings[i];
                auto name = wide(driver["name"].string_value());
                auto tint = i == 0 ? gold : ink;
                text(308, y, 64, 36, std::to_wstring(i + 1), 2, tint);
                portraits.emplace_back(rect(352,y-19,74,74), driverFace(driver));
                text(446, y, 286, 36, name, 2, tint);
                text(742, y, 226, 36, language.tr(driver["kind"].string_value() == "bot" ? L"Бот" : L"Игрок"), 0, muted);
            }
            place(Continue, 794, 553, 185, 40);
            if(joined() && room["rematch"].bool_value()) {
                place(Rematch,595,553,180,40);
                enable(Rematch,!ready);
            }
            if(receipt.is_object()) {
                auto line = receipt["game_over"].bool_value() ? language.tr(L"Конец игры · Vagabond и $100") :
                    language.tr(L"Призовые") + L" $" + std::to_wstring(receipt["earned"].int_value()) + L"   ·   " +
                    language.tr(L"Урон") + L" " + std::to_wstring(receipt["damage"].int_value()) + L"%";
                if(receipt["pickups"].int_value()) line+=L"   ·   "+language.tr(L"Подобрано")+L" $"+std::to_wstring(receipt["pickups"].int_value());
                if(receipt["money"].is_number())
                    line+=L"   ·   "+language.tr(L"Баланс")+L" $"+std::to_wstring(receipt["money"].int_value());
                text(306,505,666,32,line,0,gold);
            }
        } else if (page == Page::Profile) {
            layoutProfile();
        } else if (page == Page::Scores) {
            panels.push_back({276, 72, 365, 557});
            panels.push_back({651, 72, 361, 557});
            text(294, 86, 330, 34, language.tr(L"Топ-100 по победам"), 2);
            text(669, 86, 325, 34, language.tr(L"Топ-15 по кругу"), 2);
            place(OpenProfile, 294, 127, 177, 32);
            place(ServerStats,477,127,145,32); enable(ServerStats,online());
            enable(OpenProfile, online());
            place(ScoreTrack, 669, 131, 149, 200);
            place(ScoreCar, 825, 131, 168, 200);
            place(WinList, 294, 172, 328, 432);
            place(LapList, 669, 172, 324, 432);
        } else {
            panels.push_back({276, 72, 428, 557});
            panels.push_back({716, 72, 296, 557});
            bool arcade = joined() && !careerRoom();
            bool randomGrid = arcade && checked(RandomGrid);
            text(292, 84, 380, 30, language.tr(L"Трасса"), 2);
            if (randomGrid) text(292,173,395,70,language.tr(L"Случайная трасса · раскрывается на старте"),1,gold,DT_WORDBREAK);
            for (int i = 0; !randomGrid && i < trackCount; ++i)
                place(TrackFirst + i, 292 + 100 * (i % 4), 118 + 70 * (i / 4), 95, 66);
            if (arcade) {
                place(RandomGrid,455,329,232,30);
                enable(RandomGrid,editable());
            }
            if (randomGrid)
                text(292,374,395,76,language.tr(L"Машины и оснащение откроются на старте."),1,gold,DT_WORDBREAK);
            text(292, 329, 158, 32, language.tr(L"Машина"), 2);
            for (int i = 0; i < modelCount && !randomGrid; ++i)
                place(CarFirst + i, 292 + 100 * (i % 4), 363 + 53 * (i / 4), 95, 50);
            text(292, 555, 250, 20, language.tr(L"Цвет кузова"), 1, muted);
            place(PaintSlider,292,582,247,26);
            enable(PaintSlider,!connecting && (!joined() || waiting()));
            text(550, 575, 76, 26, language.tr(L"Портрет"),1,muted);
            place(ChoosePortrait,625,551,62,62);
            enable(ChoosePortrait,!connecting && (!online() || serverPortraits) && (!joined() || waiting()));
            text(733, 84, 258, 30, joined() ? wide(room["title"].string_value()) : language.tr(L"Настройки заезда"), 2);
            if (joined()) text(733,111,258,16,L"[" + roomType(room) + L"]",1,gold);
            text(733, 128, 121, 18, language.tr(L"Круги"), 1, muted);
            text(854, 128, 137, 18, language.tr(L"Механика ботов"), 1, muted);
            place(Laps, 733, 151, 104, 250);
            place(Mode, 847, 151, 148, 190);
            for (int i = 0; i < 3 && !randomGrid; ++i) {
                const wchar_t *name[] = {L"Мотор", L"Шины", L"Броня"};
                text(733 + 89 * i, 197, 82, 18, language.tr(name[i]), 1, muted);
                place(Motor + i, 733 + 89 * i, 221, 82, 170);
            }
            if (!randomGrid) text(733, 266, 220, 18, language.tr(L"Оснащение"), 1, muted);
            panels.push_back({292,473,395,77});
            text(304,479,368,24,funRace() ? language.tr(L"Fun · вне зачёта") : L"Fun",1,gold);
            place(InfiniteMines,304,508,179,29);
            place(InfiniteTurbo,485,508,192,29);
            enable(InfiniteMines,editable() && !randomGrid);
            enable(InfiniteTurbo,editable());
            if (!randomGrid) place(Mines, 733, 290, 83, 30);
            if (!randomGrid) place(Spikes, 823, 290, 172, 30);
            text(733, 337, 254, 30, language.tr(joined() ? L"Состав заезда" : L"Машины ботов"), 2);
            if (!randomGrid) place(SameCars, 733, 373, 123, 27);
            if (!randomGrid) place(BotCar, 858, 373, 137, 180);
            int row = 0;
            for (auto &p : room["players"].array_items()) {
                auto name = wide(p["name"].string_value());
                if (p["id"] == room["host"]) name += L" ★";
                portraits.emplace_back(rect(731,409+row*35,26,26),driverFace(p));
                text(760, 409 + row * 35, 102, 27, name, 1);
                text(858, 409 + row * 35, 137, 27, language.tr(p["ready"].bool_value() ? L"Готов" : L"Ожидает"), 1, muted);
                ++row;
            }
            int count = joined() ? room["bots"].int_value() : 3;
            for (int i = 0; i < std::min(count, 3); ++i, ++row) {
                auto name = language.tr(L"Бот") + L" " + std::to_wstring(i+1);
                text(733, 409 + row * 35, 123, 27, name, 1, muted);
                if (!randomGrid) place(BotFirst + i, 858, 409 + row * 35, 137, 180);
            }
            if (joined()) {
                place(Ready, 733, 561, 118, 33);
                place(Start, 857, 561, 72, 33);
                place(Reset, 935, 561, 61, 33);
                label(h(Ready), language.tr(ready ? L"Снять готовность" : L"Готов"));
                enable(Ready, waiting() || room["state"].string_value() == "countdown");
                auto &players = room["players"].array_items();
                enable(Start, admin() && waiting() && std::all_of(players.begin(), players.end(),
                       [](const auto &p) { return p["ready"].bool_value(); }));
                enable(Reset, admin());
                place(Solo, 674, 644, 193, 32);
            } else {
                place(Solo,733,526,262,39);
                place(Demo,733,574,262,39);
                enable(Demo,!connecting && !engine && !atBoard());
            }
            enable(Solo, !randomGrid && !connecting && !engine && (!joined() || waiting()));
            for (int id : std::initializer_list<int>{Laps, Mode, Motor, Tires, Armour, Mines, Spikes, SameCars})
                enable(id, editable());
            for (int id : {int(BotCar), int(BotFirst), int(BotFirst)+1, int(BotFirst)+2})
                enable(id, editable() && !checked(SameCars));
            for (int i = 0; i < trackCount; ++i)
                enable(TrackFirst + i, editable() && !randomGrid);
            for (int i = 0; i < modelCount; ++i)
                enable(CarFirst + i, editable());
            for (int i = 0; i < 8; ++i) {
                bool occupied = false;
                for (auto &p : room["players"].array_items())
                    if (p["id"].string_value() != player && p["color"].int_value() == i)
                        occupied = true;
                enable(PaintFirst + i, !connecting && (!online() || (waiting() && !occupied)));
            }
        }
        int statusX = online() ? 292 : 22;
        if(ui.at(Continue).show) {
            const auto back=language.tr(page==Page::Results && receipt.is_object()?L"В мастерскую":L"В лобби");
            if(caption(h(Continue))!=back) label(h(Continue),back);
        }
        int statusRight = joined() && page == Page::Race ? 668 : 862;
        text(statusX, 642, statusRight - statusX, 42, language.tr(notice), 0, ink, DT_WORDBREAK);
        for (auto &[id, n] : ui) {
            if (n.show) {
                auto r = rect(n.x, n.y, n.w, n.height);
                SetWindowPos(n.h, nullptr, r.left, r.top, r.right - r.left, r.bottom - r.top,
                             SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW);
            } else
                ShowWindow(n.h, SW_HIDE);
        }
        InvalidateRect(main, nullptr, FALSE);
        for (auto &[id, n] : ui)
            if (n.show)
                InvalidateRect(n.h, nullptr, FALSE);
    }
    void paintMain(HDC out) {
        RECT client;
        GetClientRect(main, &client);
        HDC dc = CreateCompatibleDC(out);
        HBITMAP bmp = CreateCompatibleBitmap(out, client.right, client.bottom);
        auto old = SelectObject(dc, bmp);
        HBRUSH bg = CreateSolidBrush(canvas);
        FillRect(dc, &client, bg);
        DeleteObject(bg);
        art.background(dc, client);
        fill(dc, rect(0,0,1032,66), RGB(10,5,4));
        art.logo(dc,rect(18,22,190,23));
        fill(dc,rect(18,65,994,1),edge);
        fill(dc,rect(18,633,994,52),canvas);
        for (auto p : panels) {
            RECT panel = rect(p.x,p.y,p.w,p.h);
            RECT inner = panel;
            InflateRect(&inner,-pos(2),-pos(2));
            outline(dc,inner,RGB(125,48,8));
            art.corners(dc,panel,pos(20));
        }
        if(page==Page::Newspaper) drawPaper(dc);
        if(page==Page::Garage || (page==Page::Race && !atBoard() && !careerRoom())) {
            for(int i=0;i<256;++i) {
                auto p=(const BYTE*)copper.data()+i*3;
                RECT stripe=page==Page::Garage?rect(383+238*i/256,601,2,5):rect(295+238*i/256,576,2,5);
                fill(dc,stripe,RGB(p[0]*255/63,p[1]*255/63,p[2]*255/63));
            }
        }
        for (const auto &[bounds,index] : portraits) {
            art.portrait(dc,bounds,index);
            if(page==Page::Results) {
                RECT frame=bounds;
                InflateRect(&frame,1,1);
                outline(dc,frame,bounds.top==portraits.front().first.top?gold:edge);
            }
        }
        for (const auto &[bounds,reaper] : noticePortraits) marketArt.portrait(dc,bounds,reaper);
        SetBkMode(dc, TRANSPARENT);
        for (auto &t : words) {
            auto r = rect(t.x, t.y, t.w, t.h);
            SelectObject(dc, fonts[t.font]);
            if(t.font == 2) {
                RECT shadow = r;
                OffsetRect(&shadow, pos(1), pos(2));
                SetTextColor(dc, RGB(0,0,0));
                DrawTextW(dc, t.text.c_str(), -1, &shadow, t.flags);
            }
            SetTextColor(dc, t.font == 2 ? gold : t.color);
            DrawTextW(dc, t.text.c_str(), -1, &r, t.flags);
        }
        BitBlt(out, 0, 0, client.right, client.bottom, dc, 0, 0, SRCCOPY);
        SelectObject(dc, old);
        DeleteObject(bmp);
        DeleteDC(dc);
    }
    void draw(const DRAWITEMSTRUCT &d) {
        int id = d.CtlID;
        RECT r = d.rcItem;
        if (d.CtlType == ODT_LISTBOX || d.CtlType == ODT_COMBOBOX) {
            bool list = d.CtlType == ODT_LISTBOX;
            bool selected = (d.itemState & ODS_SELECTED) != 0;
            fill(d.hDC,r,selected ? selectedFace : field);
            if (d.itemID != UINT(-1)) {
                auto len = SendMessageW(d.hwndItem,list ? LB_GETTEXTLEN : CB_GETLBTEXTLEN,d.itemID,0);
                if (len >= 0) {
                    wstring value(len+1,L'\0');
                    SendMessageW(d.hwndItem,list ? LB_GETTEXT : CB_GETLBTEXT,d.itemID,(LPARAM)value.data());
                    SetBkMode(d.hDC,TRANSPARENT);
                    SetTextColor(d.hDC,selected ? gold : ink);
                    SelectObject(d.hDC,fonts[0]);
                    r.left += pos(4);
                    DrawTextW(d.hDC,value.c_str(),-1,&r,DT_SINGLELINE|DT_VCENTER|DT_NOPREFIX|DT_END_ELLIPSIS);
                }
            }
            if (d.itemState & ODS_FOCUS) DrawFocusRect(d.hDC,&d.rcItem);
            return;
        }
        bool disabled = d.itemState & ODS_DISABLED;
        bool track = id >= TrackFirst && id < TrackFirst + trackCount, car = id >= CarFirst && id < CarFirst + modelCount,
             swatch = id >= PaintFirst && id < PaintFirst + 8;
        bool active = (track && id - TrackFirst + 1 == val("track")) || (car && id - CarFirst == displayedCar()) ||
                      (id==GraphicsTab && page==Page::Graphics) ||
                      (id==GarageTab && page==Page::Garage) || (id==PaperTab && page==Page::Newspaper) ||
                      (id == Mines && val("mines")) || (id == Spikes && val("spikes")) ||
                      (swatch && id - PaintFirst == color) || (id == RaceTab && page == Page::Race) ||
                      (id == ScoresTab && (page == Page::Scores || page == Page::Profile));
        bool primary = (id == Login && !online()) || id == Start || (id == Solo && !online()) || id == Ready ||
                       id==ReturnBoard || (id>=HeatFirst && id<HeatFirst+3);
        auto dc = d.hDC;
        bool pressed = (d.itemState & ODS_SELECTED) != 0;
        COLORREF bg = active || (primary && !disabled) ? selectedFace : disabled ? field : buttonFace;
        face(dc,r,pressed ? canvas : bg,active || (primary && !disabled) ? gold : edge);
        if (active) outline(dc, r, gold);
        SetBkMode(dc, TRANSPARENT);
        if (page==Page::Market && id>=SupplyFirst && id<SupplyFirst+4) {
            int supply=id-SupplyFirst;
            if(supply==selectedSupply) outline(dc,r,gold);
            int center=r.right/2;
            bool purchased=false;
            for(const auto &item:garage["supplies"].array_items())
                if(item.string_value()==supplyKeys[supply]) purchased=true;
            marketArt.item(dc,{center-pos(53),pos(23),center+pos(53),pos(129)},supply,purchased?2:0);
            RECT title={pos(6),pos(133),r.right-pos(6),pos(183)};
            SelectObject(dc,fonts[1]);
            SetTextColor(dc,ink);
            DrawTextW(dc,language.tr(supplyNames[supply]).c_str(),-1,&title,DT_CENTER|DT_WORDBREAK|DT_NOPREFIX);
            r.top=pos(182);
            SelectObject(dc,fonts[0]);
            SetTextColor(dc,disabled?muted:gold);
            DrawTextW(dc,caption(d.hwndItem).c_str(),-1,&r,DT_CENTER|DT_VCENTER|DT_SINGLELINE);
        } else if (page==Page::Garage && (id==RepairCar || (id>=PartFirst && id<PartFirst+3))) {
            int kind=id==RepairCar?3:id-PartFirst;
            int level=kind==3?0:std::min(3,garage["cars"][garageCar]["levels"][kind].int_value());
            int center=r.right/2;
            art.shopPart(dc,{center-pos(48),pos(6),center+pos(48),pos(70)},kind,level);
            r.top=pos(72);
            SelectObject(dc,fonts[0]);
            SetTextColor(dc,disabled?muted:gold);
            DrawTextW(dc,caption(d.hwndItem).c_str(),-1,&r,DT_CENTER|DT_VCENTER|DT_SINGLELINE);
        } else if (id == ChoosePortrait || (id >= AvatarFirst && id < AvatarFirst+7)) {
            int index = id == ChoosePortrait ? avatar : id - AvatarFirst;
            if (index == avatar) outline(dc,r,gold);
            RECT inner = r;
            InflateRect(&inner,-pos(4),-pos(4));
            art.portrait(dc,inner,20+index);
        } else if (swatch) {
            RECT inner = r;
            InflateRect(&inner, -pos(5), -pos(5));
            auto rgb = paint[id - PaintFirst];
            fill(dc, inner, rgb);
        } else {
            if (track || car) {
                auto &image = track ? maps[id - TrackFirst] : tinted[id - CarFirst];
                int height = r.bottom - pos(track ? 24 : 21);
                int width = std::min(int(r.right - pos(8)), height * image.width / image.height);
                height = width * image.height / image.width;
                image.draw(dc, (r.right - width) / 2, pos(3), width, height);
                r.top = r.bottom - pos(20);
                art.tileName(dc,r,caption(d.hwndItem));
            }
            if (!track && !car) {
            SelectObject(dc, fonts[0]);
            SetTextColor(dc, disabled ? RGB(160,144,131) : primary || active ? gold : ink);
            auto s = caption(d.hwndItem);
            if ((id == Mines || id == Spikes) && active)
                s = L"✓ " + s;
            if (d.itemState & ODS_SELECTED)
                OffsetRect(&r, 0, 1);
            DrawTextW(dc, s.c_str(), -1, &r,
                      DT_SINGLELINE | DT_CENTER | DT_VCENTER | DT_NOPREFIX | DT_END_ELLIPSIS);
            }
        }
        if (d.itemState & ODS_FOCUS) {
            r = d.rcItem;
            InflateRect(&r, -3, -3);
            DrawFocusRect(dc, &r);
        }
    }
    void layoutProfile() {
        panels.push_back({276, 72, 736, 557});
        text(296, 84, 680, 35, language.tr(L"Профиль гонщика"), 2);
        place(ProfileNick, 296, 135, 205, 30);
        place(SearchProfile, 509, 134, 110, 32);
        if (profileQuery != utf8(caption(h(Nick))))
            place(MyProfile, 628, 134, 166, 32);
        if (!profile["found"].bool_value()) {
            text(296, 195, 670, 48, language.tr(profile.is_null() ? L"Загрузка…" : L"Гонщик не найден."), 0, muted);
            return;
        }
        bool bot = profile["kind"].string_value() == "bot";
        portraits.emplace_back(rect(296,171,64,64),driverFace(profile));
        text(375, 186, 585, 34, wide(profile["name"].string_value()), 2, gold);
        text(296, 239, 310, 32, language.tr(L"Статистика"), 2);
        text(640, 239, 350, 32, language.tr(L"Достижения"), 2);
        struct Metric { const char *key; const wchar_t *title; };
        const Metric metrics[] = {{"wins",L"Победы за всё время"}, {"races",L"Заезды"},
            {"finished",L"Финиши"}, {"podiums",L"Подиумы"}, {"laps",L"Пройденные круги"},
            {"multiplayer",L"Заезды с соперниками онлайн"}};
        int y = 287;
        for (auto &metric : metrics) {
            text(296, y, 255, 36, language.tr(metric.title), 0);
            text(554, y, 75, 36, std::to_wstring(profile[metric.key].int_value()), 0, gold);
            y += 39;
        }
        struct Award { const char *key; const wchar_t *title; int goal; };
        const Award awards[] = {{"wins",L"Первая победа",1}, {"podiums",L"Десять подиумов",10},
            {"tracks",L"Круг на каждой трассе",trackCount}, {"models",L"Круг на каждой машине",modelCount}};
        y = 287;
        for (auto &award : awards) {
            int count = std::min(profile[award.key].int_value(), award.goal);
            auto tint = count == award.goal ? gold : muted;
            text(640, y, 261, 36, language.tr(award.title), 0, tint);
            text(909, y, 82, 36, std::to_wstring(count) + L" / " + std::to_wstring(award.goal), 0, tint);
            y += 39;
        }
        text(296, 548, 690, 65, language.tr(bot ? L"Здесь учтены заезды этого соперника во всех комнатах сервера." : L"Победы и рекорды круга учтены за всё время. Подробная статистика ведётся с обновления профилей."), 1, muted, DT_WORDBREAK);
        if(profile["duel"].is_array()) text(296,517,680,29,language.tr(L"Личный счёт") + L"   " +
            wide(upper(utf8(caption(h(Nick))))) + L"  " + std::to_wstring(profile["duel"][0].int_value())+L" : "+
            std::to_wstring(profile["duel"][1].int_value())+L"  "+wide(profile["name"].string_value()),0,gold);
    }
    void requestProfile(const wstring &name) {
        auto nick = upper(utf8(name));
        require(validNick(nick), "Ник — от 1 до 11 знаков латиницей, внутри допустимы цифры, пробел, дефис и подчёркивание.");
        profileQuery = nick;
        label(h(ProfileNick), wide(profileQuery));
        profile = J{};
        page = Page::Profile;
        net.send(Obj{{"type","profile"}, {"name",profileQuery}});
        layout();
    }
    bool orderPlaces(const std::array<int,4> &places) {
        if (grid.array_items().size() != 4 || std::set<int>(places.begin(), places.end()) != std::set<int>{1,2,3,4})
            return false;
        for (int i = 0; i < 4; ++i)
            standings[places[i] - 1] = grid[i];
        return true;
    }
    void showPlaces(const std::array<int,4> &places) {
        if(!orderPlaces(places)) return;
        page = Page::Results;
        notice = L"Финиш!";
        if (IsIconic(main)) ShowWindow(main, SW_RESTORE);
    }
    void scoresRequest() {
        if (online())
            net.send(
                Obj{{"type", "leaders"}, {"track", selected(ScoreTrack) + 1}, {"car", selected(ScoreCar)}});
    }
    void sendSettings() {
        settingsSeq = settingsSeq == INT_MAX ? 1 : settingsSeq + 1;
        pendingSettings = settingsSeq;
        net.send(Obj{{"type","settings"}, {"seq",settingsSeq}, {"settings",cfg}});
    }
    void settings() {
        if (!joined())
            customPreset = true;
        if (admin() && waiting())
            sendSettings();
        sync();
        layout();
    }
    void closeRace() {
        view.reset();
        if(demo) {
            demo.reset();
            demoNext=0;
            notice.clear();
        }
        offlineRace=false; offlineKeys=0;
        engine.reset();
        match.clear();
        musicAttempted = false;
    }
    void refreshMusic() {
        if (engine) {
            if (music.running())
                music.close();
            musicAttempted = false;
            return;
        }
        if (!musicAttempted) {
            musicAttempted = true;
            music.launch(runtime / L"DreeRally.exe", runtime, L"--menu-music", {}, true);
        }
    }
    static bool validNick(const string &name) {
        auto allowed = [](char c) { return (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'); };
        return !name.empty() && name.size() <= 11 && allowed(name.front()) && allowed(name.back()) &&
               std::all_of(name.begin(), name.end(), [&](char c) { return allowed(c) || c == ' ' || c == '-' || c == '_'; });
    }
    void login() {
        if (online()) {
            net.stop = true;
            return;
        }
        auto address = caption(h(Address));
        Endpoint ep(address);
        auto name = upper(utf8(caption(h(Nick))));
        require(validNick(name),
                "Ник — от 1 до 11 знаков латиницей, внутри допустимы цифры, пробел, дефис и подчёркивание.");
        auto pwd = caption(h(Password));
        require(pwd.size() >= 8 && pwd.size() <= 128, "Введите пароль длиной от 8 до 128 знаков.");
        loginPass = utf8(pwd);
        loginKey = ep.key(name);
        loginAddress = address;
        savePass = checked(Remember);
        pref(L"nickname", wide(name));
        label(h(Nick), wide(name)); // Editing the nick reloads its saved password.
        label(h(Password), pwd);
        check(Remember, savePass);
        notice = L"Проверка файлов игры и подключение…";
        connecting = true;
        loginFailed = false;
        layout();
        net.start(
            ep,
            Obj{{"type", "hello"}, {"version", 8}, {"client_version", DRMP_CLIENT_VERSION}, {"name", name}, {"password", loginPass}, {"color", color},
                {"presence", true}, {"compact_ticks", true}},
            runtime);
    }
    std::vector<int> drawSoloGrid(Obj &settings) {
        unsigned used = 0;
        std::shuffle(rivalOrder.begin(), rivalOrder.end(), random);
        int playerModel = val("car");
        int common = val("bot_car");
        bool same = settings.count("bot_same") && val("bot_same");
        std::vector<int> chosen;
        Arr models;
        for (const J &setting : settings.at("bot_cars").array_items()) {
            int model = same ? playerModel : setting.int_value();
            if (model < 0) model = common;
            if (model < 0) {
                if (!settings.count("bot_same")) model = playerModel;
                else if (playerModel == 0) model = 1;
                else if (playerModel >= 5) model = playerModel-1; // Auto draws showroom rivals.
                else model = playerModel + (std::uniform_int_distribution<int>(0,1)(random) ? 1 : -1);
            }
            models.emplace_back(model);
            int rival = pick_classic_rival(model, rivalOrder.data(), used);
            chosen.push_back(rival);
            used |= 1u << rival;
        }
        settings["bot_cars"] = models;
        return chosen;
    }
    void demoResults() {
        view->showResults([&](HDC dc,int w,int h) {
            // Same 320 x 200 safe area and pixel aspect for every race viewport.
            int s=h/200;
            auto box=[=](int x,int y,int width,int height)->RECT {
                int left=(w-320*s)/2+x*s;
                return {left,y*s,left+width*s,(y+height)*s};
            };
            art.background(dc,{0,0,w,h});
            art.logo(dc,box(70,5,180,17));
            art.tileName(dc,box(16,26,288,13),L"DEMO  /  "+wstring(tracks[resultTrack-1]));
            for(int i=0;i<4;++i) {
                int y=43+i*38;
                auto rim=i==0?gold:edge;
                fill(dc,box(41,y,238,36),RGB(19,8,6));
                fill(dc,box(78,y,43,36),rim);
                art.portrait(dc,box(79,y+1,41,34),driverFace(standings[i]));
                art.tileName(dc,box(45,y+10,29,16),std::to_wstring(i+1));
                art.tileName(dc,box(126,y+10,148,16),wide(standings[i]["name"].string_value()));
            }
        });
        demoNext=GetTickCount64()+4000;
        diagnostics.write("demo standings portraits=4");
    }
    void nextDemoRace() {
        demoNext=0;
        if(!demo) {
            music.close();
            musicAttempted=false;
            offlineRace=true;
            offlineKeys=0;
            engine=std::make_unique<Engine>();
            demo.emplace();
            demoLaps=val("laps");
            demoBotMode=cfg.at("bot_mode");
            demoAspect=aspect;
            demoEnhanced=enhancedGraphics;
            demoSmooth=smoothMotion;
        }
        auto race=demo->next(random,demoLaps,demoBotMode);
        int track=race["settings"]["track"].int_value();
        resultTrack=track;
        grid=race["slots"];
        engine->start(runtime,race,"",demoAspect,demoEnhanced,demoSmooth,true);
        wstring title=L"DEMO · "+wstring(tracks[track-1])+L" · Esc";
        if(view) view->nextDemoTrack(title);
        else view=std::make_unique<RaceView>(*engine,showFps,directX,diagnostics,title,
            language.tr(L"Загрузка трассы…"),[](int){},
            [this](){PostMessageW(main,WM_APP+4,0,0);});
        diagnostics.write("demo started track="+std::to_string(track)+" bots=4 car="+
                          std::to_string(race["settings"]["car"].int_value())+" neighbours="+
                          race["settings"]["bot_cars"].dump());
        notice=title;
        layout();
    }
    void soloRace() {
        string nick = upper(utf8(caption(h(Nick))));
        if (nick.empty() || nick.size() > 11 ||
            nick.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-") != string::npos)
            nick = "PLAYER";
        require(faceIndex(nick) < 0, "Это имя классического соперника. Выберите другой ник.");
        auto raceSettings = cfg;
        resultFun=funRace(); receipt=J{};
        auto pool = drawSoloGrid(raceSettings);
        Arr slots{Obj{{"kind", "human"}, {"name", nick}, {"color", color}, {"paint",paletteIndex}, {"avatar", avatar}}};
        for (int c = 0; slots.size() < 4; ++c)
            if (c != color)
                slots.emplace_back(Obj{{"kind", "bot"}, {"color", c}, {"rival", pool[slots.size() - 1]},
                                       {"name", rivals[pool[slots.size() - 1]]}});
        music.close();
        musicAttempted = false;
        offlineRace=true;
        grid=slots;
        resultTrack=val("track");
        engine=std::make_unique<Engine>();
        Obj local{{"slots",slots},{"id","offline"},{"settings",raceSettings},{"seed",int(random()&INT_MAX)}};
        engine->start(runtime,local,"",aspect,enhancedGraphics,smoothMotion);
        view=std::make_unique<RaceView>(*engine,showFps,directX,diagnostics,L"DreeRally — "+wstring(tracks[resultTrack-1]),
            language.tr(L"Загрузка трассы…"),[this](int keys){offlineKeys=keys;},
            [this](){PostMessageW(main,WM_APP+4,0,0);});
        notice = L"Одиночная гонка · " + wstring(tracks[val("track") - 1]);
        layout();
    }
    void action(int id, int code) {
        if (!initialized || closing)
            return;
        if(careerAction(id,code)) return;
        if (id == Language && code == CBN_SELCHANGE) {
            int i=selected(Language);
            language.choose(i==0 ? 1 : i==1 ? 0 : i);
            applyLanguage();
            return;
        }
        if (id == Licenses && code == BN_CLICKED) {
            auto path=runtime / L"licenses" / (wstring(Locale::codes[language.index()])+L".html");
            require((INT_PTR)ShellExecuteW(main,L"open",path.c_str(),nullptr,nullptr,SW_SHOWNORMAL)>32,"Could not open the licenses page.");
            return;
        }
        if ((id == Nick || id == Address) && code == EN_CHANGE && !connecting && !online()) {
            loadPass();
            if (id == Nick)
                layout();
            return;
        }
        if (id == Filter && code == EN_CHANGE) {
            updateRooms();
            layout();
            return;
        }
        if (id == Remember && code == BN_CLICKED && !checked(Remember)) {
            auto name = utf8(caption(h(Nick)));
            if (!name.empty())
                password_write(Endpoint(caption(h(Address))).key(name), "");
            return;
        }
        if (id == Rooms && code == LBN_SELCHANGE) {
            enable(Join, canJoin());
            return;
        }
        if ((id == WinList || id == LapList) && code == LBN_DBLCLK && online()) {
            auto &rows = rankings[id == WinList ? "wins" : "laps"].array_items();
            int index = int(SendMessageW(h(id), LB_GETCURSEL, 0, 0));
            if (index >= 0 && index < int(rows.size())) requestProfile(wide(rows[index][0].string_value()));
            return;
        }
        if (id == ScoreTrack || id == ScoreCar) {
            if (code == CBN_SELCHANGE)
                scoresRequest();
            return;
        }
        if (code == CBN_SELCHANGE && editable()) {
            if (id == Mode)
                cfg["bot_mode"] = selected(id) ? "dree" : "original";
            else if (id == Laps)
                cfg["laps"] = selected(id) + 1;
            else if (id == BotCar)
                cfg["bot_car"] = selected(id) - 1;
            else if (id >= Motor && id <= Armour)
                cfg[upgrades[id - Motor]] = selected(id);
            else if (id >= BotFirst && id < BotFirst + 3) {
                auto bots = cfg["bot_cars"].array_items();
                bots[id - BotFirst] = selected(id) - 1;
                cfg["bot_cars"] = bots;
            } else
                return;
            settings();
            return;
        }
        if (id == Rooms && code == LBN_DBLCLK)
            id = Join;
        else if (code != BN_CLICKED)
            return;
        if (id==GraphicsTab) {
            page=Page::Graphics;
            layout();
            return;
        }
        if (id>=AspectFirst && id<AspectFirst+3) {
            aspect=id-AspectFirst;
            pref(L"graphics_aspect",std::to_wstring(aspect));
            layout();
            return;
        }
        if (id==ClassicGraphics || id==DoubleGraphics) {
            enhancedGraphics=id==DoubleGraphics;
            pref(L"graphics_scale",enhancedGraphics?L"2":L"1");
            layout();
            return;
        }
        if (id==ShowFps || id==DebugLogs || id==DirectX || id==SmoothMotion) {
            smoothMotion=checked(SmoothMotion);
            pref(L"smooth_motion",smoothMotion?L"1":L"0");
            directX=checked(DirectX);
            pref(L"directx11",directX?L"1":L"0");
            showFps=checked(ShowFps);
            debugLogs=checked(DebugLogs);
            pref(L"show_fps",showFps?L"1":L"0");
            pref(L"debug_logs",debugLogs?L"1":L"0");
            diagnostics.enable(debugLogs);
            layout();
            return;
        }
        if (id == RaceTab || id == ScoresTab || id == Continue) {
            if(id==Continue && page==Page::Results && receipt.is_object() && online()) {
                openGarage(); layout(); return;
            }
            if(id==RaceTab && careerRoom() && waiting()) {
                showBoard(); layout(); return;
            }
            page = id == ScoresTab ? Page::Scores : Page::Race;
            if (page == Page::Scores) {
                if (!online())
                    notice = L"Для просмотра рейтингов войдите на сервер.";
                scoresRequest();
            }
            layout();
            return;
        }
        if (online() && (id == OpenProfile || id == MyProfile || id == SearchProfile)) {
            requestProfile(caption(h(id == SearchProfile ? ProfileNick : Nick)));
            return;
        }
        if (id == Login) {
            login();
            return;
        }
        if (id == ChoosePortrait) { page = Page::Portraits; layout(); return; }
        if (id >= AvatarFirst && id < AvatarFirst+7 && (!joined() || waiting())) {
            int choice = id - AvatarFirst;
            if (online()) {
                net.send(Obj{{"type","avatar"},{"avatar",choice}});
            } else {
                rememberAvatar(choice);
                avatarChanged = true;
            }
            page = Page::Race;
            layout();
            return;
        }
        if (id == Join && canJoin()) {
            auto i = SendMessageW(h(Rooms), LB_GETCURSEL, 0, 0);
            net.send(Obj{{"type", "join"}, {"room", visibleRooms[i]["id"]}});
            return;
        }
        if ((id == Create || id == RoomType) && online() && !joined() && !atBoard()) {
            if (customPreset)
                creating = cfg;
            if(id==RoomType) creating.reset();
            net.send(Obj{{"type", "create"}, {"title", utf8(caption(h(Title)))},{"mode",id==RoomType?"career":"arcade"}});
            return;
        }
        if (id == Ready) {
            net.send(Obj{{"type", "ready"}, {"value", !ready}});
            return;
        }
        if (id == Leave || id == Reset || id == Start) {
            net.send(Obj{{"type", id == Leave ? "leave" : id == Reset ? "reset" : "start"}});
            return;
        }
        if(id==Demo && page==Page::Race && !connecting && !engine && !joined() && !atBoard()) {
            nextDemoRace();
            return;
        }
        if (id == Solo && !connecting && !engine && (!joined() || waiting())) {
            soloRace();
            return;
        }
        if (id >= PaintFirst && id < PaintFirst + 8) {
            color = id - PaintFirst;
            if (joined())
                net.send(Obj{{"type", "color"}, {"color", color}});
            layout();
            return;
        }
        if (!editable())
            return;
        if (id == RandomGrid && joined() && !careerRoom()) {
            cfg["random_grid"] = int(checked(RandomGrid));
            if (checked(RandomGrid)) cfg["unlimited_mines"] = 0;
        } else if (id == SameCars)
            cfg["bot_same"] = int(checked(SameCars));
        else if(id==InfiniteMines || id==InfiniteTurbo)
            cfg[id==InfiniteMines?"unlimited_mines":"unlimited_turbo"]=int(checked(id));
        else if (id >= TrackFirst && id < TrackFirst + trackCount)
            cfg["track"] = id - TrackFirst + 1;
        else if (id >= CarFirst && id < CarFirst + modelCount) {
            int model = id - CarFirst;
            cfg["car"] = model;
            for (int i = 0; i < 3; ++i)
                cfg[upgrades[i]] = std::min(val(upgrades[i]), limits[model][i]);
        } else if (id == Mines || id == Spikes) {
            auto k = id == Mines ? "mines" : "spikes";
            cfg[k] = 1 - val(k);
        } else
            return;
        settings();
    }
    void showPing() {
        wstring value = latency < 0 ? L"—" : language.tr(std::to_wstring(latency) + L" мс");
        label(h(Ping), language.tr(L"Пинг") + L" " + value);
    }
    void showPresence(const J &counts) {
        countsShown=counts;
        wstring onlineCount=L"—", racingCount=L"—";
        if (!counts.is_null()) {
            int n=index_of(counts["online"],0,INT_MAX);
            onlineCount=std::to_wstring(n);
            racingCount=std::to_wstring(index_of(counts["racing"],0,n));
        }
        label(h(Presence),language.tr(L"Онлайн")+L" "+onlineCount+L"   ·   "+language.tr(L"Гоняет")+L" "+racingCount);
        wstring registered = counts["registered"].is_number()
            ? std::to_wstring(index_of(counts["registered"],0,INT_MAX)) : L"—";
        label(h(RegisteredCount),language.tr(L"Всего игроков")+L" "+registered);
    }
    void event(const J &m) {
        string internal = m["_event"].string_value(), kind = m["type"].string_value();
        if (internal == "latency") {
            latency = m["ms"].int_value();
            diagnostics.latency = latency;
            showPing();
            return;
        }
        if (internal == "closed") {
            diagnostics.write("connection closed");
            boardRequested=false;
            meet=garage=paper=serverStats=receipt=J{};
            if (page==Page::Market || page==Page::Garage || page==Page::Newspaper || page==Page::Stats) page=Page::Race;
            latency = -1;
            showPing();
            showPresence(J{});
            if(!offlineRace) closeRace();
            player.clear();
            pendingSettings = 0;
            if (page == Page::Profile) page = Page::Scores;
            profile = J{};
            profileQuery.clear();
            room = J{};
            rooms = Arr{};
            ready = connecting = false;
            creating.reset();
            loginPass.clear();
            if (!loginFailed)
                notice = m["message"].string_value().empty() ? L"Соединение закрыто."
                                                             : wide(m["message"].string_value());
            for (int id : std::initializer_list<int>{WinList, LapList})
                SendMessageW(h(id), LB_RESETCONTENT, 0, 0);
            updateRooms();
            layout();
            return;
        }
        if (kind == "welcome") {
            diagnostics.write("connected");
            newAccount = m["created"].bool_value();
            liveDirectory = m["presence"].is_object();
            showPresence(m["presence"]);
            player = m["id"].string_value();
            connecting = false;
            serverPortraits = m["avatar"].is_number();
            if (serverPortraits) {
                if (avatarChanged || newAccount)
                    net.send(Obj{{"type","avatar"},{"avatar",avatar}});
                else rememberAvatar(index_of(m["avatar"],0,6));
                avatarChanged = false;
            }
            password_write(loginKey, savePass ? loginPass : "");
            loginPass.clear();
            pref(L"address", loginAddress);
            notice = m["created"].bool_value() ? L"Аккаунт создан. Выберите комнату или создайте свою."
                                               : L"Вход выполнен. Выберите комнату.";
            if (page == Page::Scores)
                scoresRequest();
        } else if(kind=="garage") {
            garage=m;
            const auto &item=m["purchased"].string_value();
            if(item=="buy") music.menuEffect('C');
            else if(item=="repair") music.menuEffect('R');
            else if(!item.empty() && page==Page::Market) music.menuEffect('U');
            else if(item=="engine" || item=="tire" || item=="armour") music.menuEffect('U');
            if(garageSelectActive) { garageCar=index_of(m["active"],0,5); garageSelectActive=false; }
        } else if(kind=="news") { paper=m; }
        else if(kind=="server_stats") { serverStats=m; }
        else if(kind=="meet") {
            bool newHall=!meet.is_object();
            bool entering=newHall || joined();
            room=J{}; meet=m; ready=false; pendingSettings=0;
            if(boardRequested) {
                boardRequested=false; page=Page::Race; notice=L"Выберите заезд для записи.";
            } else if(entering) {
                creating.reset();
                if(newHall || page!=Page::Results) { openGarage(); notice=L""; }
            }
        } else if (kind == "avatar") {
            rememberAvatar(index_of(m["avatar"],0,6));
        } else if (kind == "presence") {
            showPresence(m);
            return;
        } else if (kind == "directory_update") {
            rooms = m["rooms"];
            updateRooms();
        } else if (kind == "rooms") {
            boardRequested=false;
            meet=J{};
            pendingSettings = 0;
            if (joined()) {
                closeRace();
                notice = L"Вы вышли из комнаты.";
            }
            room = J{};
            ready = false;
            rooms = m["rooms"];
            updateRooms();
        } else if (kind == "lobby") {
            if(demo) closeRace();
            bool entering = !joined(), wasRacing = engine && !offlineRace;
            if (entering && !liveDirectory) {
                rooms = Arr{};
                updateRooms();
            }
            const J &settings = m["settings"];
            int model = index_of(settings["car"], 0, modelCount-1);
            index_of(settings["track"], 1, trackCount);
            index_of(settings["laps"], 1, 20);
            index_of(settings["spikes"], 0, 1);
            index_of(settings["mines"], 0, 1);
            index_of(settings["bot_car"], -1, modelCount-1);
            require(settings["bot_cars"].array_items().size() == 3, "Некорректный список машин ботов.");
            for (int i = 0; i < 3; ++i) {
                index_of(settings[upgrades[i]], 0, limits[model][i]);
                index_of(settings["bot_cars"][i], -1, modelCount-1);
            }
            room = m;
            const J &ack = m["settings_ack"];
            if (!admin() || !waiting() || !m.object_items().count("settings_ack") ||
                (ack[0].string_value() == player && ack[1].int_value() == pendingSettings))
                pendingSettings = 0;
            if (!pendingSettings) cfg = settings.object_items();
            sync();
            for (auto &p : m["players"].array_items()) {
                if (p["id"].string_value() == player) {
                    ready = p["ready"].bool_value();
                    color = index_of(p["color"], 0, 7);
                }
            }
            if (waiting() && wasRacing) {
                closeRace();
                notice = L"Заезд остановлен. Можно подготовить следующий.";
            }
            if (entering && careerRoom()) {
                page=Page::Race;
                notice=m["state"].string_value()=="boarding"?(m["players_first"].bool_value()?L"Подтвердите готовность в своей лиге.":L"Ожидаем старта админа."):L"Загрузка трассы…";
            } else if (entering)
                notice = L"Вы в комнате «" + wide(m["title"].string_value()) +
                         L"». Когда будете готовы, нажмите «Готов».";
            if (creating) {
                auto wanted = *creating;
                creating.reset();
                if (admin() && waiting() && J(wanted) != J(cfg)) {
                    cfg = wanted;
                    sendSettings();
                    sync();
                }
            }
            if (entering)
                customPreset = false;
            if(entering && waiting() && paintChosen && !careerRoom()) net.send(Obj{{"type","paint"},{"paint",paletteIndex}});
            if(entering && !paintChosen) {
                paletteIndex=paint_index[color]; recolor();
                SendMessageW(h(PaintSlider),TBM_SETPOS,TRUE,paletteIndex);
            }
        } else if (kind == "countdown")
            notice = L"Все готовы. Старт через " +
                     std::to_wstring((int)std::ceil(m["seconds"].number_value())) + L" с.";
        else if (kind == "match" || kind == "result_pending") {
            closeRace();
            grid = m["slots"];
            resultFun=m["settings"]["unlimited_mines"].int_value() || m["settings"]["unlimited_turbo"].int_value();
            receipt=J{};
            resultTrack = index_of(m["settings"]["track"], 1, trackCount);
            page = Page::Race;
            match = m["id"].string_value();
            if (kind == "result_pending") {
                notice=L"Сервер проверяет результат…";
                layout();
                return;
            }
            music.close();
            engine = std::make_unique<Engine>();
            engine->start(runtime,m,player,aspect,enhancedGraphics,smoothMotion);
            view = std::make_unique<RaceView>(
                *engine, showFps, directX, diagnostics,
                L"DreeRally — " + caption(h(Nick)) + L" — " +
                    tracks[index_of(m["settings"]["track"], 1, trackCount) - 1],
                language.tr(L"Загрузка трассы…"),
                [this](int keys) { if(engine && !engine->finishedLocally()) net.send(Obj{{"type", "input"}, {"id", match}, {"keys", keys}}); },
                [this]() {
                    if (engine && view && (engine->finishedLocally() || engine->playerDestroyed())) {
                        view->hideAfterRace();
                        notice = engine->finishedLocally() ? L"Сервер проверяет результат…" : L"Машина уничтожена. Ожидаем окончания гонки.";
                        layout();
                    } else {
                        net.send(Obj{{"type", "leave"}, {"race",match}});
                    }
                });
            notice = L"Идёт гонка.";
        } else if (kind == "t") {
            if (engine && !offlineRace) engine->inputRun(m);
            return;
        } else if (kind == "tick") {
            if (engine && m["id"].string_value() == match)
                engine->input(m);
            return;
        } else if (kind == "finish") {
            if (!offlineRace && !match.empty() && m["id"].string_value() == match) {
                std::array<int,4> places{};
                for (int i = 0; i < 4; ++i)
                    places[i] = index_of(m["cars"][i][3], 1, 4);
                showPlaces(places);
                receipt=m["receipt"];
                closeRace();
            }
        } else if (kind == "profile") {
            if (page != Page::Profile || m["name"].string_value() != profileQuery) return;
            profile = m;
        } else if (kind == "leaders") {
            if (m["track"].int_value() != selected(ScoreTrack) + 1 ||
                m["car"].int_value() != selected(ScoreCar))
                return;
            rankings = m;
            for (int id : std::initializer_list<int>{WinList, LapList}) {
                SendMessageW(h(id), LB_RESETCONTENT, 0, 0);
                int place = 0;
                for (auto &row : m[id == WinList ? "wins" : "laps"].array_items()) {
                    auto v = row[1].int_value();
                    std::wostringstream s;
                    s << ++place << L".   " << wide(row[0].string_value()) << L"     ";
                    if (id == WinList)
                        s << v;
                    else {
                        int ms = int(std::llround(v * 1000. / 70));
                        s << ms / 60000 << L":" << std::setfill(L'0') << std::setw(2) << (ms / 1000) % 60
                          << L"." << std::setw(3) << ms % 1000;
                    }
                    if (m["classic_rivals"].bool_value() && faceIndex(row[0].string_value()) >= 0)
                        s << L"   ·   " << language.tr(L"Бот");
                    SendMessageW(h(id), LB_ADDSTRING, 0, (LPARAM)s.str().c_str());
                }
                if (!place)
                    SendMessageW(h(id), LB_ADDSTRING, 0, (LPARAM)language.tr(L"Пока нет результатов").c_str());
            }
        } else if (kind == "race_error" || kind == "error") {
            diagnostics.write(kind);
            creating.reset();
            if (kind == "error" && m["code"].string_value() == "client_version") {
                auto message = language.tr(L"Версия клиента устарела. Нужная версия:") + L" " +
                    wide(m["required_version"].string_value()) + L"\n\n" +
                    language.tr(L"Открыть страницу загрузки последнего выпуска?");
                if (MessageBoxW(main,message.c_str(),L"Death Rally Online",MB_YESNO|MB_ICONINFORMATION) == IDYES)
                    ShellExecuteW(main,L"open",L"https://github.com/Loremorian/death-rally-online/releases/latest",nullptr,nullptr,SW_SHOWNORMAL);
            }
            if (pendingSettings && room["settings"].is_object()) {
                pendingSettings = 0;
                cfg = room["settings"].object_items();
                sync();
            }
            if (kind == "race_error")
                closeRace();
            notice = wide(m["message"].string_value());
            if (connecting)
                loginFailed = true;
        } else
            return;
        layout();
    }
    void poll() {
        if(engine && view) {
            if(demo && demoNext) {
                if(GetTickCount64()>=demoNext) nextDemoRace();
                else view->retryResults();
                return;
            }
            if(offlineRace) engine->advanceSolo(offlineKeys);
            std::array<int,4> places{};
            engine->poll([&](J p){
                if(!offlineRace) net.send(std::move(p));
                else if(p["type"].string_value()=="done")
                    for(int i=0;i<4;++i) places[i]=p["cars"][i][3].int_value();
            });
            if(demo && (places[0] || engine->shown>70*(60+120*demoLaps))) {
                diagnostics.write("demo ended tick="+std::to_string(engine->shown));
                if(orderPlaces(places)) demoResults();
                else nextDemoRace();
            }
            else if(places[0]) {closeRace();showPlaces(places);}
            else if(view->paintDue() && engine->displayPending() && IsWindowVisible(view->hwnd) && !IsIconic(view->hwnd)) {
                InvalidateRect(view->hwnd,nullptr,FALSE);
                UpdateWindow(view->hwnd);
            }
            if(engine) engine->finishScale();
        }
        if (!engine && !musicAttempted) {
            refreshMusic();
            layout();
        }
    }
    LRESULT dispatch(UINT msg, WPARAM w, LPARAM l) {
        switch (msg) {
        case WM_CREATE:
            init();
            return 0;
        case WM_ERASEBKGND:
            return 1;
        case WM_PAINT: {
            PAINTSTRUCT ps;
            HDC dc = BeginPaint(main, &ps);
            paintMain(dc);
            EndPaint(main, &ps);
            return 0;
        }
        case WM_PRINTCLIENT:
            paintMain((HDC)w);
            return 0;
        case WM_MEASUREITEM:
            if (auto item=(MEASUREITEMSTRUCT *)l) {
                item->itemHeight=pos(item->CtlID==Rooms ? 18 : 20);
                return TRUE;
            }
            break;
        case WM_DRAWITEM:
            if (l) {
                draw(*(DRAWITEMSTRUCT *)l);
                return TRUE;
            }
            break;
        case WM_CTLCOLOREDIT:
        case WM_CTLCOLORLISTBOX:
        case WM_CTLCOLORSTATIC:
        case WM_CTLCOLORBTN:
            // Owner draw fills the entire button. Avoid erasing it with the
            // edit-field brush during a layout/paint transition.
            if(msg==WM_CTLCOLORBTN && (GetWindowLongW((HWND)l,GWL_STYLE)&BS_TYPEMASK)==BS_OWNERDRAW)
                return (LRESULT)GetStockObject(NULL_BRUSH);
            if (GetDlgCtrlID((HWND)l) == Presence || GetDlgCtrlID((HWND)l) == Ping || GetDlgCtrlID((HWND)l) == Account || GetDlgCtrlID((HWND)l) == RegisteredCount) {
                SetTextColor((HDC)w, muted);
                SetBkColor((HDC)w, canvas);
                SetDCBrushColor((HDC)w, canvas);
                return (LRESULT)GetStockObject(DC_BRUSH);
            }
            SetTextColor((HDC)w, ink);
            SetBkColor((HDC)w, field);
            SetDCBrushColor((HDC)w, field);
            return (LRESULT)GetStockObject(DC_BRUSH);
        case WM_SIZE:
            layout();
            return 0;
        case WM_GETMINMAXINFO:
        {
            auto size = lobbySize();
            auto info = (MINMAXINFO *)l;
            info->ptMinTrackSize = info->ptMaxTrackSize = {size.right - size.left, size.bottom - size.top};
            return 0;
        }
        case WM_COMMAND:
            action(LOWORD(w), HIWORD(w));
            return 0;
        case WM_HSCROLL:
            if((HWND)l==h(PaintSlider)) changePaint(LOWORD(w));
            return 0;
        case NetworkEvent: {
            std::deque<J> events;
            {
                std::lock_guard guard(inboxLock);
                events.swap(inbox);
            }
            for (auto &m : events)
                event(m);
            return 0;
        }
        case WM_APP+4:
            if(offlineRace) {closeRace();layout();}
            return 0;
        case WM_APP+5:
            poll(); return 0;
        case WM_TIMER:
            // Windows runs a nested message loop during interactive move/resize.
            // Keep processing inputs and checkpoints while the main timer is suspended.
            if (w == 1 && (!engine || !frameTimer || (view && view->moving)))
                poll();
            return 0;
        case WM_CLOSE:
            closing = true;
            KillTimer(main, 1);
            net.stop = true;
            closeRace();
            music.close();
            store_pos(main, L"lobby");
            if (!caption(h(Nick)).empty())
                pref(L"nickname", caption(h(Nick)));
            DestroyWindow(main);
            return 0;
        case WM_DESTROY:
            PostQuitMessage(0);
            return 0;
        }
        return DefWindowProcW(main, msg, w, l);
    }
    static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM w, LPARAM l) {
        auto app = (Client *)GetWindowLongPtrW(hwnd, GWLP_USERDATA);
        if (msg == WM_NCCREATE) {
            app = (Client *)((CREATESTRUCTW *)l)->lpCreateParams;
            app->main = hwnd;
            SetWindowLongPtrW(hwnd, GWLP_USERDATA, (LONG_PTR)app);
        }
        if (!app)
            return DefWindowProcW(hwnd, msg, w, l);
        try {
            return app->dispatch(msg, w, l);
        } catch (const std::exception &e) {
            if (msg == WM_CREATE) {
                MessageBoxW(hwnd, wide(e.what()).c_str(), L"Death Rally", MB_ICONERROR);
                return -1;
            }
            if (msg == WM_CLOSE) {
                DestroyWindow(hwnd);
                return 0;
            }
            if (app->engine) {
                if(!app->offlineRace && !app->engine->finishedLocally())
                    app->net.send(Obj{{"type","leave"},{"race",app->match}});
                app->closeRace();
            }
            app->notice = wide(e.what());
            if (msg != WM_PAINT)
                InvalidateRect(hwnd, nullptr, FALSE);
            if (app->initialized && msg != WM_SIZE)
                app->layout();
            return 0;
        }
    }

public:
    explicit Client(fs::path dir) : runtime(std::move(dir)) {}
    int run() {
        WNDCLASSW wc{};
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpfnWndProc = proc;
        wc.lpszClassName = L"DreeLobbyNative";
        wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        wc.hIcon = rallyIcon(false);
        RegisterClassW(&wc);
        RECT work;
        SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0);
        auto size = lobbySize();
        int width = size.right - size.left, height = size.bottom - size.top;
        int x = work.left + (work.right - work.left - width) / 2;
        int y = work.top + (work.bottom - work.top - height) / 2;
        int savedX, savedY;
        std::wistringstream saved(pref(L"lobby"));
        if (saved >> savedX >> savedY) {
            POINT point{savedX, savedY};
            MONITORINFO monitor{sizeof monitor};
            if (GetMonitorInfoW(MonitorFromPoint(point, MONITOR_DEFAULTTONULL), &monitor)) {
                auto area = monitor.rcWork;
                x = std::clamp<LONG>(savedX, area.left, std::max(area.left, area.right - width));
                y = std::clamp<LONG>(savedY, area.top, std::max(area.top, area.bottom - height));
            }
        }
        require(CreateWindowW(wc.lpszClassName, L"Death Rally — лобби", lobbyStyle,
                              x, y, width, height, nullptr, nullptr,
                              wc.hInstance, this),
                "Не удалось открыть лобби.");
        setRallyIcons(main);
        ShowWindow(main, SW_SHOW);
        layout();
        MSG msg{};
        frameTimer=CreateWaitableTimerExW(nullptr,nullptr,2,TIMER_ALL_ACCESS);
        if(!frameTimer) frameTimer=CreateWaitableTimerW(nullptr,FALSE,nullptr);
        using Clock=std::chrono::steady_clock;
        auto next=Clock::now();
        for(;;) {
            if(engine && frameTimer) {
                auto now=Clock::now();
                if(now>=next) {
                    const auto period=std::chrono::nanoseconds(1000000000/(view?view->presentationHz()*view->pollsPerFrame():165));
                    SendMessageW(main,WM_APP+5,0,0);
                    next+=period;
                    if(next<=now) next=now+period;
                }
                if(!engine) continue;
                if(!PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
                    LARGE_INTEGER due{};
                    due.QuadPart=-std::max<long long>(1,std::chrono::duration_cast<std::chrono::nanoseconds>(next-Clock::now()).count()/100);
                    if(SetWaitableTimer(frameTimer,&due,0,nullptr,nullptr,FALSE))
                        MsgWaitForMultipleObjectsEx(1,&frameTimer,INFINITE,QS_ALLINPUT,MWMO_INPUTAVAILABLE);
                    else {CloseHandle(frameTimer);frameTimer=nullptr;}
                    continue;
                }
                if(msg.message==WM_QUIT) break;
            } else if(GetMessageW(&msg,nullptr,0,0)<=0) break;
            if (msg.message == WM_KEYDOWN && GetAncestor(msg.hwnd,GA_ROOT)==main) {
                int id = GetDlgCtrlID(msg.hwnd);
                if (msg.wParam == VK_RETURN && !(msg.lParam & (1u<<30))) {
                    if(page==Page::Garage && IsWindowVisible(h(GarageAck))) { action(GarageAck,BN_CLICKED); continue; }
                    if(page==Page::Garage && IsWindowVisible(h(MarketButton))) { action(MarketButton,BN_CLICKED); continue; }
                    if(page==Page::Market) {
                        int choice=id>=SupplyFirst && id<SupplyFirst+4?id-SupplyFirst:selectedSupply;
                        if(id==ReturnBoard || choice<0) action(ReturnBoard,BN_CLICKED);
                        else if(IsWindowEnabled(h(SupplyFirst+choice))) action(SupplyFirst+choice,BN_CLICKED);
                        continue;
                    }
                    if(page==Page::Race && atBoard()) {
                        int choice=id>=HeatFirst && id<HeatFirst+3?id-HeatFirst:selectedHeat;
                        if(IsWindowEnabled(h(HeatFirst+choice))) action(HeatFirst+choice,BN_CLICKED);
                        continue;
                    }
                    if (page==Page::Graphics && id>=AspectFirst && id<=SmoothMotion) {
                        SendMessageW(msg.hwnd,BM_CLICK,0,0);
                        continue;
                    }
                    if (page==Page::Results && id!=Rematch) {
                        action(Continue,BN_CLICKED);
                        continue;
                    }
                    if ((id==Address || id==Nick || id==Password) && !online()) {
                        action(Login,BN_CLICKED);
                        continue;
                    }
                    if (id==Rooms && canJoin()) {
                        action(Join,BN_CLICKED);
                        continue;
                    }
                    wchar_t cls[32]{};
                    GetClassNameW(msg.hwnd,cls,32);
                    const bool textEntry = wcscmp(cls,L"Edit")==0 ||
                        (wcscmp(cls,L"ComboBox")==0 && SendMessageW(msg.hwnd,CB_GETDROPPEDSTATE,0,0));
                    const bool roomAction = msg.hwnd==main || id==Ready || id==Start || id==RoundStart ||
                        (id>=TrackFirst && id<TrackFirst+trackCount) || (id>=CarFirst && id<CarFirst+modelCount) ||
                        wcscmp(cls,L"Button")!=0;
                    if (page==Page::Race && joined() && !engine && !textEntry && roomAction) {
                        if (IsWindowVisible(h(RoundStart)) && IsWindowEnabled(h(RoundStart))) action(RoundStart,BN_CLICKED);
                        else if (IsWindowVisible(h(Start)) && IsWindowEnabled(h(Start)) && ready) action(Start,BN_CLICKED);
                        else if (!ready && IsWindowVisible(h(Ready)) && IsWindowEnabled(h(Ready))) action(Ready,BN_CLICKED);
                        if (IsWindowVisible(h(Ready)) || IsWindowVisible(h(RoundStart))) continue;
                    }
                    if (wcscmp(cls,L"Button")==0 && IsWindowEnabled(msg.hwnd)) {
                        SendMessageW(msg.hwnd,BM_CLICK,0,0);
                        continue;
                    }
                }
                if (page==Page::Graphics && msg.wParam>=VK_LEFT && msg.wParam<=VK_DOWN) {
                    const bool isAspect=id>=AspectFirst && id<AspectFirst+3;
                    const bool isQuality=id==ClassicGraphics || id==DoubleGraphics;
                    if (isAspect || isQuality) {
                        const int first=isAspect?AspectFirst:ClassicGraphics, count=isAspect?3:2;
                        const int step=msg.wParam==VK_LEFT || msg.wParam==VK_UP ? -1 : 1;
                        const int next=first+(id-first+step+count)%count;
                        action(next,BN_CLICKED);
                        SetFocus(h(next));
                        continue;
                    }
                }
                if(page==Page::Market && (msg.wParam==VK_LEFT || msg.wParam==VK_RIGHT)) {
                    int previous=id>=SupplyFirst && id<SupplyFirst+4?id-SupplyFirst:selectedSupply;
                    int step=msg.wParam==VK_LEFT?-1:1;
                    selectedSupply=previous<0?(step>0?0:3):(previous+step+4)%4;
                    HWND card=h(SupplyFirst+selectedSupply);
                    SetFocus(IsWindowEnabled(card)?card:main);
                    layout();
                    continue;
                }
                if (msg.wParam>=VK_LEFT && msg.wParam<=VK_DOWN) {
                    if(page==Page::Race && atBoard()) {
                        int step=msg.wParam==VK_LEFT || msg.wParam==VK_UP?-1:1;
                        for(int n=0;n<3;++n) {
                            selectedHeat=(selectedHeat+step+3)%3;
                            if(IsWindowEnabled(h(HeatFirst+selectedHeat))) break;
                        }
                        SetFocus(h(HeatFirst+selectedHeat)); layout(); continue;
                    }
                    int first=-1, count=0, columns=1;
                    if (id>=TrackFirst && id<TrackFirst+trackCount) {first=TrackFirst;count=trackCount;columns=4;}
                    else if (id>=CarFirst && id<CarFirst+modelCount) {first=CarFirst;count=page==Page::Garage?6:modelCount;columns=page==Page::Garage?6:4;}
                    else if (id>=AvatarFirst && id<AvatarFirst+7) {first=AvatarFirst;count=7;columns=4;}
                    else if (id>=PaintFirst && id<PaintFirst+8) {first=PaintFirst;count=8;columns=8;}
                    if (first>=0) {
                        int offset=msg.wParam==VK_LEFT?-1:msg.wParam==VK_RIGHT?1:msg.wParam==VK_UP?-columns:columns;
                        int next=id+offset;
                        if (next>=first && next<first+count && IsWindowVisible(h(next)) && IsWindowEnabled(h(next)))
                            SetFocus(h(next));
                        continue;
                    }
                }
            }
            if (!IsDialogMessageW(main, &msg)) {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
        }
        if(frameTimer) CloseHandle(frameTimer);
        net.join();
        for (auto f : fonts)
            if (f)
                DeleteObject(f);
        return int(msg.wParam);
    }
};
static bool prepareFirstLaunch(const fs::path &runtime) {
    if (FindResourceW(nullptr, MAKEINTRESOURCEW(110), RT_BITMAP)) return true;
    if (fs::exists(runtime / L"previews" / L"menu.bmp") &&
        fs::exists(runtime / L"previews" / L"car-mask.bin") && fs::exists(runtime / L"MENU.BPA")) return true;
    auto helper = runtime / L"PrepareClient.exe";
    require(fs::exists(helper), "Extract the entire Windows client archive. / Распакуйте архив клиента целиком.");
    fs::path original = runtime;
    if (!fs::exists(runtime / L"MENU.BPA")) {
        wchar_t selected[32768] = L"MENU.BPA";
        OPENFILENAMEW picker{};
        picker.lStructSize = sizeof(picker);
        picker.lpstrFile = selected;
        picker.nMaxFile = 32768;
        picker.lpstrFilter = L"Death Rally for Windows (MENU.BPA)\0MENU.BPA\0";
        picker.lpstrTitle = L"Select MENU.BPA in Death Rally (Classic) / Выберите MENU.BPA в папке оригинальной игры";
        picker.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_EXPLORER;
        if (!GetOpenFileNameW(&picker)) {
            require(CommDlgExtendedError()==0, "Could not open the file picker.");
            return false;
        }
        original = fs::path(selected).parent_path();
    }
    auto command = L"\"" + helper.wstring() + L"\" --source \"" + (original/L".").wstring() + L"\"";
    STARTUPINFOW startup{sizeof(startup)};
    PROCESS_INFORMATION process{};
    require(CreateProcessW(helper.c_str(),command.data(),nullptr,nullptr,FALSE,CREATE_NO_WINDOW,nullptr,
                           runtime.c_str(),&startup,&process), "Could not start PrepareClient.exe.");
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess,INFINITE);
    DWORD result = 1;
    GetExitCodeProcess(process.hProcess,&result);
    CloseHandle(process.hProcess);
    require(result==0, "Could not prepare the game. Check the Windows edition and write access to Client. / Проверьте версию оригинальной игры и права на запись в папку Client.");
    return true;
}

int WINAPI wWinMain(HINSTANCE, HINSTANCE, LPWSTR, int) {
    try {
        SetProcessDPIAware();
        INITCOMMONCONTROLSEX cc{sizeof cc, ICC_STANDARD_CLASSES|ICC_BAR_CLASSES};
        InitCommonControlsEx(&cc);
        WSADATA wsa;
        require(!WSAStartup(MAKEWORD(2, 2), &wsa), "Не удалось открыть сеть Windows.");
        wchar_t exe[32768];
        GetModuleFileNameW(nullptr, exe, 32768);
        auto runtime = fs::path(exe).parent_path();
        if (!prepareFirstLaunch(runtime)) { WSACleanup(); return 0; }
        Client app(runtime);
        int result = app.run();
        WSACleanup();
        return result;
    } catch (const std::exception &e) {
        MessageBoxW(nullptr, wide(e.what()).c_str(), L"Death Rally", MB_OK | MB_ICONERROR);
        return 1;
    }
}
