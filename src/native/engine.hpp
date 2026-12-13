#pragma once
#include "../race_frame.h"
#include "race_filter.hpp"
#include "race_motion.hpp"
#include "common.hpp"
#include <functional>
#include <set>
#include <cwchar>
#include <utility>

using Environment = std::map<wstring, wstring>;
class SoloPlaces {
    HANDLE mapping = nullptr;
public:
    ~SoloPlaces() { clear(); }
    void clear() {
        if (mapping) CloseHandle(mapping);
        mapping = nullptr;
    }
    wstring create() {
        clear();
        GUID guid{};
        wchar_t token[40];
        require(SUCCEEDED(CoCreateGuid(&guid)), "Не удалось создать идентификатор заезда.");
        StringFromGUID2(guid, token, 40);
        wstring key = wstring(L"Local\\DreePlaces-") + token;
        mapping = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, 4, key.c_str());
        require(mapping, "Не удалось выделить память заезда.");
        return key;
    }
    std::array<int,4> take() {
        std::array<int,4> places{};
        if (mapping) {
            auto data = static_cast<const BYTE *>(MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, 4));
            if (data) {
                std::copy_n(data, 4, places.begin());
                UnmapViewOfFile(data);
            }
            clear();
        }
        return places;
    }
};
class Process {
    HANDLE process = nullptr, pipe = nullptr;

public:
    Process() = default;
    Process(const Process &) = delete;
    ~Process() { close(); }
    bool running() const { return process && WaitForSingleObject(process, 0) == WAIT_TIMEOUT; }
    DWORD pid() const { return GetProcessId(process); }
    void menuEffect(char command) {
        DWORD written;
        if (pipe && running()) WriteFile(pipe,&command,1,&written,nullptr);
    }
    void close() {
        if (pipe) {
            CloseHandle(pipe);
            pipe = nullptr;
            if (process)
                WaitForSingleObject(process, 800);
        }
        if (process) {
            if (running())
                TerminateProcess(process, 0);
            WaitForSingleObject(process, 2000);
            CloseHandle(process);
            process = nullptr;
        }
    }
    void launch(const fs::path &exe, const fs::path &cwd, wstring args, Environment changes = {},
                bool music = false) {
        close();
        LPWCH env = GetEnvironmentStringsW();
        require(env, "Нет окружения Windows.");
        std::vector<wchar_t> block;
        for (auto p = env; *p; p += wcslen(p) + 1) {
            wstring item(p);
            auto name = item.substr(0, item.find(L'='));
            if (_wcsnicmp(name.c_str(), L"DRMP_", 5) == 0)
                continue;
            if (std::none_of(changes.begin(), changes.end(),
                             [&](auto &v) { return !_wcsicmp(v.first.c_str(), name.c_str()); }))
                block.insert(block.end(), p, p + item.size() + 1);
        }
        FreeEnvironmentStringsW(env);
        for (auto &[name, value] : changes) {
            auto line = name + L"=" + value;
            block.insert(block.end(), line.begin(), line.end());
            block.push_back(0);
        }
        block.push_back(0);
        STARTUPINFOW si{sizeof si};
        PROCESS_INFORMATION pi{};
        HANDLE reader = nullptr, sink = nullptr;
        SECURITY_ATTRIBUTES sa{sizeof sa, nullptr, TRUE};
        if (music) {
            require(CreatePipe(&reader, &pipe, &sa, 0), "Не удалось открыть музыкальный канал.");
            SetHandleInformation(pipe, HANDLE_FLAG_INHERIT, 0);
            sink = CreateFileW(L"NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_EXISTING, 0,
                               nullptr);
            si.dwFlags = STARTF_USESTDHANDLES;
            si.hStdInput = reader;
            si.hStdOutput = si.hStdError = sink;
        }
        auto command = L"\"" + exe.wstring() + L"\" " + args;
        BOOL ok =
            CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, music,
                           CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT, block.data(), cwd.c_str(), &si, &pi);
        if (reader)
            CloseHandle(reader);
        if (sink && sink != INVALID_HANDLE_VALUE)
            CloseHandle(sink);
        require(ok, "Не удалось запустить DreeRally.exe.");
        CloseHandle(pi.hThread);
        process = pi.hProcess;
    }
};
inline wstring engine_args(const J &cfg, const Arr &slots) {
    auto num = [](int n) { return L" " + std::to_wstring(n); };
    int model = index_of(cfg["car"], 0, modelCount-1);
    wstring args = L"--quick-race --track" + num(index_of(cfg["track"], 1, trackCount)) + L" --laps" +
                   num(index_of(cfg["laps"], 1, 20)) + L" --car" + num(model);
    for (int i = 0; i < 3; ++i)
        args += L" --" + wide(upgrades[i]) + num(index_of(cfg[upgrades[i]], 0, limits[model][i]));
    args += cfg["bot_mode"].string_value() == "dree" ? L" --bot-mode dree" : L" --bot-mode original";
    args += L" --mines" + num(index_of(cfg["mines"], 0, 1)) + L" --spikes" + num(index_of(cfg["spikes"], 0, 1));
    if(cfg["unlimited_mines"].int_value()==1) args+=L" --unlimited-mines 1";
    if(cfg["unlimited_turbo"].int_value()==1) args+=L" --unlimited-turbo 1";
    args += L" --bot-car" + num(index_of(cfg["bot_car"], -1, modelCount-1)) + L" --bot-cars";
    require(cfg["bot_cars"].array_items().size() == 3 && slots.size() == 4, "Неполный состав гонки.");
    for (auto &bot : cfg["bot_cars"].array_items())
        args += num(index_of(bot, -1, modelCount-1));
    if(cfg["pickup_value"].is_number()) args += L" --pickup-value"+num(index_of(cfg["pickup_value"],1,500));
    args += L" --paints";
    for (auto &s : slots)
        args += num(s["paint"].is_number() ? index_of(s["paint"],0,255) : paint_index[index_of(s["color"], 0, 7)]);
    args += L" --rivals";
    for (auto &s : slots)
        args += num(s["kind"].string_value() == "bot" ? index_of(s["rival"], 0, 19) : 0);
    for (int i=0;i<4;++i) {
        int equipment=0;
        for(const auto &item:slots[i]["supplies"].array_items()) {
            if(item.string_value()=="mines") equipment|=1;
            if(item.string_value()=="spikes") equipment|=2;
            if(item.string_value()=="rocket") equipment|=4;
        }
        args+=L" --equipment"+num(i)+num(equipment)+num(slots[i]["sabotage_damage"].is_null()?0:index_of(slots[i]["sabotage_damage"],0,49));
        const auto &d=slots[i]["loadout"];
        if (!d.is_object()) continue;
        int car=index_of(d["car"],0,5);
        args += L" --driver" + num(i) + num(car);
        for (int j=0;j<3;++j) args += num(index_of(d[upgrades[j]],0,limits[car][j]));
        args += num(index_of(d["damage"],0,99));
    }
    return args;
}

struct Snapshot {
    int32_t tick;
    uint32_t hash;
    int32_t cars[4][5], laps[4][2];
};
struct SharedRace {
    LONG loaded, available, completed, finished;
    BYTE inputs[256][4];
    Snapshot checks[4];
    LONG sequence;
    Snapshot visible;
    RGBQUAD palette[256];
    BYTE pixels[64000];
    int32_t damage[4], cash_units[4], progress[4];
    BYTE widePixels[DRMP_ULTRA_WIDTH*DRMP_FRAME_HEIGHT];
    DrmpPostFx postFx[DRMP_ULTRA_WIDTH*DRMP_FRAME_HEIGHT];
    DrmpMotion motion;
};
static_assert(sizeof(Snapshot) == 120 && offsetof(SharedRace, pixels) == 2668 &&
              offsetof(SharedRace, widePixels) == 66716 &&
              offsetof(SharedRace, postFx) == 178716 && sizeof(DrmpPostFx)==8 &&
              offsetof(SharedRace,motion)==1074716 && sizeof(DrmpMotion)==12844);
inline LONG shared_read(LONG &word) { return InterlockedCompareExchange(&word, 0, 0); }
class Engine {
    fs::path scratch;
    HANDLE mapping = nullptr;
    SharedRace *mem = nullptr;
    Process process;
    string id;
    int accepted = 0, checked = 0;
    unsigned previousKeys = 0;
    bool loaded = false, done = false;
    int playerSlot = -1;
    J report(const char *kind, const Snapshot &s) const {
        Arr cars, laps;
        for (auto &c : s.cars)
            cars.emplace_back(Arr(c, c + 5));
        for (auto &p : s.laps)
            laps.emplace_back(Arr(p, p + 2));
        return Obj{{"type", kind},           {"id", id},     {"tick", s.tick},
                   {"hash", double(s.hash)}, {"cars", cars}, {"laps", laps}};
    }

public:
    bool finishedLocally() const { return done || (mem && shared_read(mem->finished) != 0); }
    bool playerDestroyed() const {
        return mem && loaded && playerSlot >= 0 && mem->damage[playerSlot] >= 100;
    }
    struct Bitmap {
        BITMAPINFOHEADER header;
        RGBQUAD palette[256];
    };
    struct Frame {
        Bitmap bitmap;
        std::vector<BYTE> pixels;
        std::vector<uint32_t> scaled;
        race_motion::Field flow{};
        int tick = 0;
    };
private:
    std::array<Frame,8> frames{};
    Frame stagingFrame{};
    using Clock=std::chrono::steady_clock;
    Clock::time_point presentTime{}, soloEpoch{}, lastFrameTime{};
    double longestFrameGap = 0.;
    int skippedFrames = 0;
    double presentTick = 0.;
    int nextFrame = 0, frameCount = 0;
    struct FrameBlend {
        int first = 0, second = 0, weight = -1;
        bool operator==(const FrameBlend &other) const {
            return first==other.first && second==other.second && weight==other.weight;
        }
    };
    FrameBlend selection{}, lastBlend{};
    std::array<uint32_t,DRMP_ULTRA_WIDTH*DRMP_FRAME_HEIGHT> blended{};
    int aspect=0;
    bool enhancedGraphics=false, smoothMotion=false;
    int pendingScale=-1;
    std::vector<DrmpPostFx> postFx;
    DrmpMotion motion{};
    std::vector<uint32_t> softened, filtered;

    void soften(Frame &frame) {
        uint32_t palette[256];
        for(int i=0;i<256;++i) {
            auto p=frame.bitmap.palette[i];
            palette[i]=(uint32_t(p.rgbRed)<<16)|(uint32_t(p.rgbGreen)<<8)|p.rgbBlue;
        }
        for(size_t i=0;i<postFx.size();++i) {
            auto index=frame.pixels[i];
            auto &fx=postFx[i];
            bool shade=fx.shadow.coverage && fx.shadow.index==index;
            auto beneath=shade?fx.shadow.source:index;
            auto value=palette[beneath];
            if(fx.light.coverage && fx.light.index==beneath)
                value=race_filter::mix(palette[fx.light.source],palette[fx.light.target],fx.light.coverage);
            if(shade)
                value=race_filter::mix(value,palette[fx.shadow.target],fx.shadow.coverage);
            softened[i]=value;
        }
        if(smoothMotion) frame.flow.separate(motion,softened.data(),frameWidth(),palette);
        race_filter::scale_world(softened.data(),frame.scaled.data(),frameWidth(),DRMP_FRAME_HEIGHT,64);
    }

    void chooseDisplayFrame() {
        if (!frameCount) return;
        const auto now=Clock::now();
        const int oldest=(nextFrame+int(frames.size())-frameCount)%int(frames.size());
        const double elapsed=std::max(0.,std::chrono::duration<double>(now-presentTime).count());
        presentTime=std::max(now,presentTime);
        // Keep roughly two ticks in reserve to smooth out deliveries of several input ticks together.
        const double rate=std::clamp(1.0+(shown-presentTick-2.)*.04,.90,1.10);
        presentTick=std::clamp(presentTick+elapsed*70.*rate,double(frames[oldest].tick),double(shown));
        int first=oldest;
        for (int i=1;i<frameCount;++i) {
            const int second=(oldest+i)%int(frames.size());
            if (presentTick < frames[second].tick) {
                const int gap=frames[second].tick-frames[first].tick;
                selection={first,second,int((presentTick-frames[first].tick)*256/gap)};
                return;
            }
            first=second;
        }
        selection={first,first,256};
    }

public:
    int aspectWidth() const { return aspect == 0 ? 4 : aspect == 1 ? 16 : 21; }
    int aspectHeight() const { return aspect == 0 ? 3 : 9; }
    int frameWidth() const {
        return aspect == 0 ? DRMP_CLASSIC_WIDTH : aspect == 1 ? DRMP_WIDE_WIDTH : DRMP_ULTRA_WIDTH;
    }
    const wchar_t *windowPreference() const {
        return aspect == 0 ? L"race" : aspect == 1 ? L"race_wide" : L"race_ultrawide";
    }
    int displayScale() const { return enhancedGraphics?2:1; }
    double takeLongestFrameGap() { return std::exchange(longestFrameGap,0.); }
    int takeSkippedFrames() { return std::exchange(skippedFrames,0); }
    bool displayPending() const { return shown && !(selection==lastBlend); }
    const uint32_t *displayPixels() {
        if (pendingScale==selection.first || pendingScale==selection.second) finishScale();
        // Mix palette colours, never palette indices.
        const auto &a=frames[selection.first], &b=frames[selection.second];
        const int weight=selection.weight;
        if (enhancedGraphics && !smoothMotion && (weight==0 || weight==256)) {
            lastBlend=selection;
            return (weight==0?a:b).scaled.data();
        }
        if (selection==lastBlend) return enhancedGraphics?filtered.data():blended.data();
        lastBlend=selection;
        const int size=frameWidth()*DRMP_FRAME_HEIGHT;
        if(enhancedGraphics) {
            if (smoothMotion)
                b.flow.draw(a.flow,a.scaled.data(),b.scaled.data(),filtered.data(),frameWidth(),weight,b.tick==a.tick+1);
            else race_filter::blend_frames(a.scaled.data(), b.scaled.data(), filtered.data(), size*4, weight);
            return filtered.data();
        }
        for(int i=0;i<size;++i) {
            auto x=a.bitmap.palette[a.pixels[i]], y=b.bitmap.palette[b.pixels[i]];
            auto mix=[weight](int p,int q){return (p*(256-weight)+q*weight)>>8;};
            blended[i]=(mix(x.rgbRed,y.rgbRed)<<16)|(mix(x.rgbGreen,y.rgbGreen)<<8)|mix(x.rgbBlue,y.rgbBlue);
        }
        return blended.data();
    }
    void advanceSolo(int keys) {
        if(!loaded || done) return;
        auto now=Clock::now();
        if(soloEpoch==Clock::time_point{}) soloEpoch=now;
        int target=int(std::chrono::duration<double>(now-soloEpoch).count()*70)+1;
        if(target>accepted+4) {
            soloEpoch=now-std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(accepted/70.0));
            target=accepted+1;
        }
        int end=std::min({target,accepted+3,int(shared_read(mem->completed))+140});
        if(end>accepted) inputRun(Obj{{"t",end},{"k",keys}});
    }
    int shown = 0;
    ~Engine() { release(); }
private:
    void release() {
        process.close();
        if (mem)
            UnmapViewOfFile(std::exchange(mem,nullptr));
        if (mapping)
            CloseHandle(std::exchange(mapping,nullptr));
        if (!scratch.empty()) {
            std::error_code ec;
            fs::remove_all(scratch, ec);
            scratch.clear();
        }
    }
public:
    void start(const fs::path &runtime, const J &match, const string &player, int camera=0, bool enhanced=false,
               bool smooth=false, bool demo=false) {
        // The demo keeps the window and its swap chain alive across tracks.
        if (demo && mem) {
            release();
            accepted=checked=shown=previousKeys=0;
            loaded=done=false;
            presentTime=soloEpoch=lastFrameTime=Clock::time_point{};
            presentTick=longestFrameGap=0.;
            skippedFrames=nextFrame=frameCount=0;
            selection=lastBlend=FrameBlend{};
            pendingScale=-1;
            for(auto &frame:frames) frame.tick=0;
        }
        aspect = camera;
        enhancedGraphics = enhanced;
        smoothMotion = enhanced && smooth;
        const size_t pixels=frameWidth()*DRMP_FRAME_HEIGHT;
        auto prepareFrame=[&](Frame &frame) {
            frame.pixels.resize(pixels);
            if (enhancedGraphics) {
                frame.scaled.resize(pixels*4);
            }
        };
        prepareFrame(stagingFrame);
        for (auto &frame : frames) prepareFrame(frame);
        if(enhancedGraphics) {
            postFx.resize(pixels);
            softened.resize(pixels);
            filtered.resize(pixels*4);
        }
        id = match["id"].string_value();
        const auto &slots = match["slots"].array_items();
        auto args = engine_args(match["settings"], slots);
        GUID guid{};
        require(SUCCEEDED(CoCreateGuid(&guid)), "Не удалось создать идентификатор заезда.");
        wchar_t token[40];
        StringFromGUID2(guid, token, 40);
        auto path = fs::temp_directory_path() / (wstring(L"drmp-") + token);
        require(fs::create_directory(path), "Не удалось создать каталог заезда.");
        scratch = path;
        for (auto &file : fs::directory_iterator(runtime)) {
            auto ext = file.path().extension().wstring();
            if (_wcsicmp(ext.c_str(), L".bpa") && _wcsicmp(ext.c_str(), L".haf"))
                continue;
            auto out = scratch / file.path().filename();
            std::error_code ec;
            fs::create_hard_link(file.path(), out, ec);
            if (ec)
                fs::copy_file(file.path(), out);
        }
        for (auto name : {L"mods", L"lang"})
            fs::copy(runtime / name, scratch / name, fs::copy_options::recursive);
        wstring key = wstring(L"Local\\DRMP-") + token;
        const DWORD mapSize=smoothMotion?sizeof(SharedRace):enhancedGraphics?offsetof(SharedRace,motion):
            aspect?offsetof(SharedRace,postFx):offsetof(SharedRace,widePixels);
        mapping = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, mapSize,
                                     key.c_str());
        require(mapping, "Не удалось выделить память заезда.");
        mem = (SharedRace *)MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, 0, mapSize);
        require(mem, "Нет памяти для камеры.");
        Environment env{{L"DRMP_MAPPING", key},
                        {L"SDL_VIDEODRIVER", L"dummy"},
                        {L"DRMP_PARENT", std::to_wstring(GetCurrentProcessId())},
                        {L"DRMP_SEED", std::to_wstring(index_of(match["seed"], 0, INT_MAX))}};
        int humans = 0, slot = -1;
        for (auto &s : slots)
            if (s["kind"].string_value() == "human") {
                if (s["id"].string_value() == player)
                    slot = humans;
                auto name = wide(s["name"].string_value());
                require(!name.empty() && name.size() <= 11, "Некорректное имя гонщика.");
                env[L"DRMP_NAME" + std::to_wstring(humans++)] = name;
            }
        if(demo && humans==0) {
            // One clock source and camera, no human input. Never inferred from a server packet.
            env[L"DRMP_DEMO"]=L"1";
            humans=1;
            slot=0;
        }
        require(slot >= 0, "Игрок отсутствует в составе.");
        playerSlot = slot;
        env[L"DRMP_HUMANS"] = std::to_wstring(humans);
        env[L"DRMP_SLOT"] = std::to_wstring(slot);
        env[L"DRMP_WIDESCREEN"] = std::to_wstring(aspect);
        env[L"DRMP_ENHANCED_GRAPHICS"] = enhancedGraphics?L"1":L"0";
        if(smoothMotion) env[L"DRMP_MOTION"]=L"1";
        process.launch(runtime / L"DreeRally.exe", scratch, L"-window -gl " + args, env);
    }
    void input(const J &packet) {
        int tick = index_of(packet["tick"], 1, INT_MAX);
        require(tick == accepted + 1 && tick - shared_read(mem->completed) < 256 &&
                    packet["keys"].array_items().size() == 4,
                "Потерян такт гонки.");
        for (int i = 0; i < 4; ++i)
            mem->inputs[tick % 256][i] = BYTE(index_of(packet["keys"][i], 0, 127));
        InterlockedExchange(&mem->available, tick);
        accepted = tick;
    }
    void inputRun(const J &packet) {
        int end = index_of(packet["t"], 1, INT_MAX);
        require(end > accepted && end - accepted <= 3 && end - shared_read(mem->completed) < 256,
                "Потерян такт гонки.");
        unsigned keys = packet["k"].is_null() ? previousKeys : index_of(packet["k"], 0, 0x0fffffff);
        while (accepted < end) {
            ++accepted;
            unsigned current = accepted == end ? keys : previousKeys;
            for (int car = 0; car < 4; ++car)
                mem->inputs[accepted % 256][car] = BYTE((current >> (car * 7)) & 127);
        }
        previousKeys = keys;
        InterlockedExchange(&mem->available, end);
    }
    // Scale a newly arrived simulation frame after painting the current one.
    // Finish it early if a late delivery leaves no buffered frame to present.
    void finishScale() {
        if(pendingScale<0) return;
        int index=std::exchange(pendingScale,-1);
        auto &frame=frames[index];
        soften(frame);
    }
    bool poll(const std::function<void(J)> &send) {
        finishScale();
        if (!loaded && shared_read(mem->loaded)) {
            loaded = true;
            send(Obj{{"type", "loaded"}, {"id", id}});
        }
        int finished = shared_read(mem->finished), completed = shared_read(mem->completed);
        while (checked + 70 <= completed) {
            checked += 70;
            auto s = mem->checks[checked / 70 % 4];
            require(s.tick == checked, "Утрачен контрольный такт.");
            send(report("checkpoint", s));
        }
        bool changed = false;
        if (completed > shown || (finished && !done)) {
            auto sequence = shared_read(mem->sequence);
            if (!(sequence & 1)) {
                Snapshot s = mem->visible;
                // Stage the copy before replacing any cached frame the presenter can still use.
                auto &frame = stagingFrame;
                memcpy(frame.bitmap.palette, mem->palette, sizeof frame.bitmap.palette);
                memcpy(frame.pixels.data(), aspect?mem->widePixels:mem->pixels, frame.pixels.size());
                if(enhancedGraphics) memcpy(postFx.data(),mem->postFx,postFx.size()*sizeof(DrmpPostFx));
                if(smoothMotion) motion=mem->motion;
                if (shared_read(mem->sequence) == sequence) {
                    if (s.tick>shown) {
                        const auto now=Clock::now();
                        if (frameCount) {
                            longestFrameGap=std::max(longestFrameGap,std::chrono::duration<double,std::milli>(now-lastFrameTime).count());
                            skippedFrames+=s.tick-shown-1;
                        } else {
                            presentTick=s.tick;
                            presentTime=now+std::chrono::milliseconds(28);
                        }
                        lastFrameTime=now;
                        if (enhancedGraphics) pendingScale=nextFrame;
                        frame.tick=s.tick;
                        if (lastBlend.first==nextFrame || lastBlend.second==nextFrame) lastBlend.weight=-1;
                        std::swap(frame,frames[nextFrame]);
                        nextFrame=(nextFrame+1)%int(frames.size());
                        frameCount=std::min(frameCount+1,int(frames.size()));
                        shown=s.tick;
                        changed=true;
                    }
                    if (finished && !done && s.tick == finished && s.tick < checked + 70) {
                        auto final=report("done", s).object_items();
                        final["cash_units"]=Arr(mem->cash_units,mem->cash_units+4);
                        final["progress"]=Arr(mem->progress,mem->progress+4);
                        final["damage"]=Arr(mem->damage,mem->damage+4);
                        send(final);
                        done = true;
                    }
                }
            }
        }
        // The child can publish its finish and exit while this poll copies a frame.
        require(done || finished || process.running() || shared_read(mem->finished),
                "Движок завершился до финиша.");
        chooseDisplayFrame();
        return changed;
    }
};
