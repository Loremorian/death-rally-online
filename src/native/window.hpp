#pragma once
#include "engine.hpp"
#include "dx_presenter.hpp"
#include "../race_windows_input.h"
#include <windowsx.h>
#include <commctrl.h>
#include <iphlpapi.h>

inline HICON rallyIcon(bool small) {
    auto load = [](bool compact) {
        int w=GetSystemMetrics(compact ? SM_CXSMICON : SM_CXICON);
        int h=GetSystemMetrics(compact ? SM_CYSMICON : SM_CYICON);
        auto icon=(HICON)LoadImageW(GetModuleHandleW(nullptr),MAKEINTRESOURCEW(103),IMAGE_ICON,w,h,LR_SHARED);
        if(icon) return icon;
        wchar_t exe[32768]{};
        GetModuleFileNameW(nullptr,exe,32768);
        return (HICON)LoadImageW(nullptr,(fs::path(exe).parent_path()/L"DR.ICO").c_str(),IMAGE_ICON,w,h,LR_LOADFROMFILE);
    };
    static HICON large=load(false), little=load(true);
    return small ? little : large;
}
inline void setRallyIcons(HWND hwnd) {
    SendNotifyMessageW(hwnd, WM_SETICON, ICON_BIG, (LPARAM)rallyIcon(false));
    SendNotifyMessageW(hwnd, WM_SETICON, ICON_SMALL, (LPARAM)rallyIcon(true));
}

// SDL owns the solo window in a separate process. Cover both an already visible
// window and windows SDL shows after the launcher returns from CreateProcess.
class SoloWindowIcons {
    HWINEVENTHOOK hook = nullptr;
    static void apply(HWND hwnd) {
        if (hwnd && IsWindowVisible(hwnd) && GetAncestor(hwnd, GA_ROOT) == hwnd && !GetWindow(hwnd, GW_OWNER))
            setRallyIcons(hwnd);
    }
    static void CALLBACK shown(HWINEVENTHOOK, DWORD, HWND hwnd, LONG object, LONG child, DWORD, DWORD) {
        if (object == OBJID_WINDOW && child == CHILDID_SELF)
            apply(hwnd);
    }
    static BOOL CALLBACK existing(HWND hwnd, LPARAM pid) {
        DWORD owner = 0;
        GetWindowThreadProcessId(hwnd, &owner);
        if (owner == DWORD(pid))
            apply(hwnd);
        return TRUE;
    }
public:
    void clear() {
        if (hook) UnhookWinEvent(hook);
        hook = nullptr;
    }
    ~SoloWindowIcons() { clear(); }
    void watch(DWORD pid) {
        clear();
        hook = SetWinEventHook(EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, nullptr, shown, pid, 0, WINEVENT_OUTOFCONTEXT);
        EnumWindows(existing, pid);
    }
};
inline wstring caption(HWND h) {
    int n = GetWindowTextLengthW(h);
    wstring s(n + 1, 0);
    GetWindowTextW(h, s.data(), n + 1);
    s.resize(n);
    return s;
}
inline void label(HWND h, const wstring &s) { SetWindowTextW(h, s.c_str()); }
inline void restore_pos(HWND h, const wchar_t *name, bool *full = nullptr) {
    std::wistringstream in(pref(name));
    RECT r;
    int zoom, f;
    if (in >> r.left >> r.top >> r.right >> r.bottom >> zoom >> f && r.right > r.left && r.bottom > r.top &&
        MonitorFromRect(&r, MONITOR_DEFAULTTONULL)) {
        WINDOWPLACEMENT p{sizeof p};
        GetWindowPlacement(h, &p);
        p.rcNormalPosition = r;
        p.showCmd = zoom ? SW_SHOWMAXIMIZED : SW_SHOWNORMAL;
        SetWindowPlacement(h, &p);
        if (full)
            *full = f != 0;
    }
}
inline void store_pos(HWND h, const wchar_t *name, bool full = false, const WINDOWPLACEMENT *saved = nullptr) {
    WINDOWPLACEMENT p{sizeof p};
    GetWindowPlacement(h, &p);
    if (saved)
        p = *saved;
    RECT r = p.rcNormalPosition;
    std::wostringstream s;
    s << r.left << L' ' << r.top << L' ' << r.right << L' ' << r.bottom << L' '
      << (p.showCmd == SW_SHOWMAXIMIZED) << L' ' << full;
    pref(name, s.str());
}
inline wstring lan_ip() {
    ULONG size = 16384;
    std::vector<BYTE> data(size);
    auto adapters = [&]() { return (IP_ADAPTER_ADDRESSES *)data.data(); };
    ULONG err = GetAdaptersAddresses(AF_INET,
                                     GAA_FLAG_SKIP_ANYCAST | GAA_FLAG_SKIP_MULTICAST | GAA_FLAG_SKIP_DNS_SERVER,
                                     nullptr, adapters(), &size);
    if (err == ERROR_BUFFER_OVERFLOW) {
        data.resize(size);
        err = GetAdaptersAddresses(AF_INET, 0, nullptr, adapters(), &size);
    }
    wstring ip;
    if (err == NO_ERROR)
        for (auto a = adapters(); a; a = a->Next) {
            if (a->OperStatus != IfOperStatusUp || a->IfType == IF_TYPE_SOFTWARE_LOOPBACK)
                continue;
            for (auto u = a->FirstUnicastAddress; u; u = u->Next) {
                wchar_t buf[64];
                if (u->Address.lpSockaddr->sa_family != AF_INET)
                    continue;
                if (InetNtopW(AF_INET, &((sockaddr_in *)u->Address.lpSockaddr)->sin_addr, buf, 64)) {
                    if (!ip.empty())
                        ip += L" · ";
                    ip += buf;
                }
            }
        }
    return ip.empty() ? L"LAN не подключена" : L"LAN  " + ip;
}
class DiagnosticLog {
    bool enabled = false;
public:
    int latency = -1;
    void enable(bool value) {
        if (enabled == value) return;
        enabled = value;
        if (enabled) write("diagnostics enabled");
    }
    void write(const string &message) const {
        if (!enabled) return;
        std::error_code ec;
        const auto directory = profile().parent_path();
        fs::create_directories(directory,ec);
        auto file = directory / L"client-debug.log";
        auto size = fs::file_size(file,ec);
        const auto mode = !ec && size >= 1024*1024 ? std::ios::trunc : std::ios::app;
        std::ofstream log(file,mode);
        const auto now = std::chrono::system_clock::now().time_since_epoch();
        log << std::chrono::duration_cast<std::chrono::seconds>(now).count() << " " << message << '\n';
    }
};

class RaceView {
    std::vector<uint32_t> results;
    bool resultsPending=false;
    static LRESULT CALLBACK proc(HWND h, UINT msg, WPARAM w, LPARAM l) {
        auto self = (RaceView *)GetWindowLongPtrW(h, GWLP_USERDATA);
        if (msg == WM_NCCREATE) {
            self = (RaceView *)((CREATESTRUCTW *)l)->lpCreateParams;
            SetWindowLongPtrW(h, GWLP_USERDATA, (LONG_PTR)self);
            self->hwnd = h;
        }
        if (!self)
            return DefWindowProcW(h, msg, w, l);
        switch (msg) {
        case WM_ENTERSIZEMOVE:
            self->moving=true;
            return 0;
        case WM_EXITSIZEMOVE:
            self->moving=false;
            return 0;
        case WM_DISPLAYCHANGE:
            self->updateRefreshRate(true);
            break;
        case WM_MOVE:
            self->updateRefreshRate(false);
            break;
        case WM_SETCURSOR:
            if (self->full && LOWORD(l)==HTCLIENT && GetForegroundWindow()==h) {
                SetCursor(nullptr);
                return TRUE;
            }
            break;
        case WM_SETFOCUS:
            race_input_focus(h);
            race_cursor(h,self->full);
            break;
        case DRMP_TURBO_KEY: {
            if(GetFocus()!=h) return 0;
            int key=w==0x36?VK_RSHIFT:VK_LSHIFT;
            if(l) self->pressed.insert(key);
            else self->pressed.erase(key);
            self->controls();
            return 0;
        }
        case WM_ERASEBKGND:
            return 1;
        case WM_PRINT:
            if (self->dx && self->engine.shown && (l&PRF_CLIENT)) {
                RECT window{};
                POINT top{};
                GetWindowRect(h,&window);
                ClientToScreen(h,&top);
                int saved=SaveDC((HDC)w);
                OffsetViewportOrgEx((HDC)w,top.x-window.left,top.y-window.top,nullptr);
                SendMessageW(h,WM_PRINTCLIENT,w,l);
                RestoreDC((HDC)w,saved);
                return 0;
            }
            break;
        case WM_PRINTCLIENT:
        case WM_PAINT: {
            PAINTSTRUCT ps;
            HDC dc = msg == WM_PAINT ? BeginPaint(h, &ps) : (HDC)w;
            int saved = SaveDC(dc);
            RECT r;
            GetClientRect(h, &r);
            const int ax=self->engine.aspectWidth(), ay=self->engine.aspectHeight();
            const int height=std::min(int(r.bottom),MulDiv(r.right,ay,ax));
            const int width=std::min(int(r.right),MulDiv(height,ax,ay));
            const int x=(r.right-width)/2, y=(r.bottom-height)/2;
            if (self->engine.shown && width>0 && height>0) {
                const auto started=Clock::now();
                SetStretchBltMode(dc, COLORONCOLOR);
                BITMAPINFO info{};
                const int scale=self->engine.displayScale();
                const int sourceWidth=self->engine.frameWidth()*scale, sourceHeight=DRMP_FRAME_HEIGHT*scale;
                bool racing=self->results.empty();
                const auto *pixels=racing?self->engine.displayPixels():self->results.data();
                if (self->dx) {
                    HRESULT hr=self->dx->render(pixels,r.right,r.bottom,x,y,width,height,racing && self->showFps?self->fps:-1);
                    if (msg==WM_PRINTCLIENT) {
                        size_t colors=0;
                        bool printed=SUCCEEDED(hr) && self->dx->print(dc,colors);
                        self->diagnostics.write("D3D11 readback right_colors="+std::to_string(colors));
                        if (printed) {
                            RestoreDC(dc,saved);
                            return 0;
                        }
                    } else {
                        if (SUCCEEDED(hr)) hr=self->dx->present();
                        if (SUCCEEDED(hr) || hr==DXGI_ERROR_WAS_STILL_DRAWING) {
                            if (!racing) self->resultsPending=hr==DXGI_ERROR_WAS_STILL_DRAWING;
                            else if (hr==DXGI_ERROR_WAS_STILL_DRAWING) ++self->queueBusy;
                            else {
                                if (hr==DXGI_STATUS_OCCLUDED) ++self->occluded;
                                self->countPaint(Clock::now()-started,width,height);
                            }
                            RestoreDC(dc,saved);
                            if (msg==WM_PAINT) EndPaint(h,&ps);
                            return 0;
                        }
                        self->diagnostics.write("renderer=GDI fallback=present hr="+std::to_string(hr));
                        self->dx.reset();
                    }
                }
                info.bmiHeader={sizeof(BITMAPINFOHEADER),sourceWidth,-sourceHeight,1,32,BI_RGB};
                StretchDIBits(dc,x,y,width,height,0,0,sourceWidth,sourceHeight,pixels,
                              &info,DIB_RGB_COLORS,SRCCOPY);
                if (!racing) self->resultsPending=false;
                else if (msg==WM_PAINT)
                    self->countPaint(Clock::now()-started,width,height);
                if (racing && self->showFps) {
                    RECT badge{x+width-90,y+4,x+width-4,y+24};
                    FillRect(dc,&badge,(HBRUSH)GetStockObject(BLACK_BRUSH));
                    SetBkMode(dc,TRANSPARENT);
                    SetTextColor(dc,RGB(247,184,110));
                    SelectObject(dc,GetStockObject(DEFAULT_GUI_FONT));
                    auto value=std::to_wstring(self->fps)+L" FPS ";
                    DrawTextW(dc,value.c_str(),-1,&badge,DT_RIGHT|DT_VCENTER|DT_SINGLELINE|DT_NOPREFIX);
                }
                ExcludeClipRect(dc, x, y, x + width, y + height);
            }
            FillRect(dc, &r, (HBRUSH)GetStockObject(BLACK_BRUSH));
            if (!self->engine.shown) {
                SetBkMode(dc,TRANSPARENT);
                SetTextColor(dc,RGB(247,184,110));
                SelectObject(dc,GetStockObject(DEFAULT_GUI_FONT));
                DrawTextW(dc,self->loading.c_str(),-1,&r,DT_SINGLELINE|DT_CENTER|DT_VCENTER|DT_NOPREFIX);
            }
            RestoreDC(dc, saved);
            if (msg == WM_PAINT)
                EndPaint(h, &ps);
            return 0;
        }
        case WM_GETMINMAXINFO: {
            RECT r{0, 0, MulDiv(240,self->engine.aspectWidth(),self->engine.aspectHeight()), 240};
            AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
            ((MINMAXINFO *)l)->ptMinTrackSize = {r.right - r.left, r.bottom - r.top};
            return 0;
        }
        case WM_SIZING: {
            if (self->full)
                break;
            RECT border{0, 0, 0, 0};
            AdjustWindowRect(&border, WS_OVERLAPPEDWINDOW, FALSE);
            auto &r = *(RECT *)l;
            int bw = border.right - border.left, bh = border.bottom - border.top;
            const bool vertical=w==WMSZ_TOP || w==WMSZ_BOTTOM;
            const int ax=self->engine.aspectWidth(), ay=self->engine.aspectHeight();
            const int height=std::max(240,vertical?int(r.bottom-r.top-bh):MulDiv(r.right-r.left-bw,ay,ax));
            const int width=MulDiv(height,ax,ay);
            if (w == WMSZ_LEFT || w == WMSZ_TOPLEFT || w == WMSZ_BOTTOMLEFT)
                r.left = r.right - width - bw;
            else
                r.right = r.left + width + bw;
            if (w == WMSZ_TOP || w == WMSZ_TOPLEFT || w == WMSZ_TOPRIGHT)
                r.top = r.bottom - height - bh;
            else
                r.bottom = r.top + height + bh;
            return TRUE;
        }
        case WM_CLOSE:
            self->leave();
            return 0;
        case WM_SYSCHAR:
            return 0;
        case WM_KILLFOCUS:
            race_input_focus(nullptr);
            race_cursor(h,false);
            self->pressed.clear();
            self->controls();
            return 0;
        case WM_KEYUP:
        case WM_SYSKEYUP:
        case WM_KEYDOWN:
        case WM_SYSKEYDOWN: {
            bool down = msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN;
            if (w == VK_ESCAPE) {
                if (down && !(l & (1u << 30)))
                    self->leave();
                return 0;
            }
            if (w == VK_RETURN && (l & (1u << 29))) {
                if (down && !(l & (1u << 30)))
                    self->toggle();
                return 0;
            }
            int vk = int(w);
            if (w == VK_SHIFT || w == VK_CONTROL || w == VK_MENU)
                vk = int(
                    MapVirtualKeyW(((l >> 16) & 255) | ((l & (1u << 24)) ? 0xe000 : 0), MAPVK_VSC_TO_VK_EX));
            if (down)
                self->pressed.insert(vk);
            else
                self->pressed.erase(vk);
            self->controls();
            return 0;
        }
        case WM_SYSCOMMAND:
            if ((w & 0xfff0) == SC_KEYMENU)
                return 0;
            break;
        }
        return DefWindowProcW(h, msg, w, l);
    }
    std::set<int> pressed;
    int keys = 0;
    wstring baseTitle;
    using Clock=std::chrono::steady_clock;
    const bool showFps;
    DiagnosticLog &diagnostics;
    std::unique_ptr<DxPresenter> dx;
    int queueBusy=0, occluded=0;
    HMONITOR displayMonitor = nullptr;
    int refreshRate = 165;
    void updateRefreshRate(bool force) {
        auto monitor=MonitorFromWindow(hwnd,MONITOR_DEFAULTTONEAREST);
        if (monitor==displayMonitor && !force) return;
        displayMonitor=monitor;
        MONITORINFOEXW info{};
        info.cbSize=sizeof(info);
        DEVMODEW mode{};
        mode.dmSize=sizeof(mode);
        refreshRate=165;
        if (GetMonitorInfoW(monitor,&info) && EnumDisplaySettingsW(info.szDevice,ENUM_CURRENT_SETTINGS,&mode)
            && mode.dmDisplayFrequency>1)
            refreshRate=std::clamp(int(mode.dmDisplayFrequency),24,360);
    }
    int painted=0, fps=0, windowsMeasured=0, slowestFps=0;
    double longestPaint=0., longestPresentGap=0.;
    Clock::time_point fpsStart=Clock::now(), lastPaint{};
    void countPaint(Clock::duration duration,int width,int height) {
        ++painted;
        longestPaint=std::max(longestPaint,std::chrono::duration<double,std::milli>(duration).count());
        auto now=Clock::now();
        if (lastPaint!=Clock::time_point{})
            longestPresentGap=std::max(longestPresentGap,std::chrono::duration<double,std::milli>(now-lastPaint).count());
        lastPaint=now;
        double seconds=std::chrono::duration<double>(now-fpsStart).count();
        if (seconds<1) return;
        fps=int(painted/seconds+.5);
        // Keep the title useful for automated checks and the corner overlay optional.
        label(hwnd,baseTitle+L"  ·  "+std::to_wstring(fps)+L" FPS");
        painted=0; fpsStart=now;
        slowestFps=windowsMeasured ? std::min(slowestFps,fps) : fps;
        if (++windowsMeasured < 5) return;
        std::ostringstream line;
        line << "race frames tick=" << engine.shown << " fps=" << fps
             << " min_fps=" << slowestFps << " worst_paint_ms=" << std::fixed << std::setprecision(1) << longestPaint
             << " worst_present_gap_ms=" << longestPresentGap << " worst_frame_gap_ms=" << engine.takeLongestFrameGap()
             << " skipped_frames=" << engine.takeSkippedFrames()
             << " renderer=" << (dx?"D3D11":"GDI") << " queue_busy=" << std::exchange(queueBusy,0)
             << " occluded=" << std::exchange(occluded,0)
             << " viewport=" << width << "x" << height << " limit_fps=" << refreshRate
             << " ping_ms=" << diagnostics.latency;
        diagnostics.write(line.str());
        windowsMeasured=0; longestPaint=longestPresentGap=0.;
    }
    void controls() {
        int mask = 0;
        for (int k : pressed)
            switch (k) {
            case 'A':
            case VK_UP:
                mask |= 1;
                break;
            case 'Z':
            case VK_DOWN:
                mask |= 2;
                break;
            case VK_LEFT:
                mask |= 4;
                break;
            case VK_RIGHT:
                mask |= 8;
                break;
            case VK_LSHIFT:
            case VK_RSHIFT:
                mask |= 16;
                break;
            case VK_LCONTROL:
            case VK_RCONTROL:
                mask |= 32;
                break;
            case VK_SPACE:
                mask |= 66;
                break;
            case VK_LMENU:
            case VK_RMENU:
                mask |= 64;
                break;
            }
        if ((mask & 66) == 66 && !pressed.count(VK_SPACE))
            mask &= ~2;
        if (mask != keys) {
            keys = mask;
            input(mask);
        }
    }
    WINDOWPLACEMENT normal{sizeof normal};
    void toggle() {
        pressed.clear();
        controls();
        if (!full) {
            GetWindowPlacement(hwnd, &normal);
            MONITORINFO m{sizeof m};
            GetMonitorInfoW(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), &m);
            full = true;
            SetWindowLongPtrW(hwnd, GWL_STYLE, WS_POPUP | WS_VISIBLE);
            SetWindowPos(hwnd, HWND_TOP, m.rcMonitor.left, m.rcMonitor.top,
                         m.rcMonitor.right - m.rcMonitor.left, m.rcMonitor.bottom - m.rcMonitor.top,
                         SWP_FRAMECHANGED);
        } else {
            full = false;
            SetWindowLongPtrW(hwnd, GWL_STYLE, WS_OVERLAPPEDWINDOW | WS_VISIBLE);
            SetWindowPlacement(hwnd, &normal);
            SetWindowPos(hwnd, nullptr, 0, 0, 0, 0, SWP_NOZORDER | SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED);
        }
        race_cursor(hwnd,full && GetForegroundWindow()==hwnd);
    }

public:
    HWND hwnd = nullptr;
    bool full = false;
    bool moving = false;
    Engine &engine;
    void retryResults() {
        if(!resultsPending || IsIconic(hwnd)) return;
        InvalidateRect(hwnd,nullptr,FALSE);
        UpdateWindow(hwnd);
    }
    // Draw once, then use the same framebuffer for D3D11, GDI and window resizes.
    void showResults(const std::function<void(HDC,int,int)> &draw) {
        int w=engine.frameWidth()*engine.displayScale(), h=DRMP_FRAME_HEIGHT*engine.displayScale();
        results.resize(w*h);
        BITMAPINFO info{};
        info.bmiHeader={sizeof(BITMAPINFOHEADER),w,-h,1,32,BI_RGB};
        void *pixels=nullptr;
        HDC dc=CreateCompatibleDC(nullptr);
        HBITMAP image=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&pixels,nullptr,0);
        if(dc && image) {
            auto old=SelectObject(dc,image);
            draw(dc,w,h);
            GdiFlush();
            memcpy(results.data(),pixels,results.size()*sizeof(uint32_t));
            SelectObject(dc,old);
            resultsPending=true;
        } else results.clear();
        if(image) DeleteObject(image);
        if(dc) DeleteDC(dc);
        retryResults();
    }
    void nextDemoTrack(const wstring &title) {
        results.clear();
        resultsPending=false;
        baseTitle=title;
        label(hwnd,title);
        painted=fps=windowsMeasured=slowestFps=queueBusy=occluded=0;
        longestPaint=longestPresentGap=0.;
        fpsStart=Clock::now();
        lastPaint=Clock::time_point{};
    }
    int presentationHz() const { return refreshRate; }
    // Sample the single shared frame more often than 70 Hz even on slow displays.
    int pollsPerFrame() const { return (140+refreshRate-1)/refreshRate; }
    int pollPhase=0;
    bool paintDue() {
        if (moving || ++pollPhase>=pollsPerFrame()) { pollPhase=0; return true; }
        return false;
    }
    wstring loading;
    std::function<void(int)> input;
    std::function<void()> leave;
    void hideAfterRace() {
        pressed.clear();
        controls();
        race_input_focus(nullptr);
        race_cursor(hwnd,false);
        ShowWindow(hwnd,SW_HIDE);
    }
    RaceView(Engine &eng, bool overlay, bool useDx, DiagnosticLog &log, wstring title, wstring message, std::function<void(int)> keys, std::function<void()> quit)
        : showFps(overlay), diagnostics(log), engine(eng), loading(std::move(message)), input(keys), leave(quit) {
        baseTitle=title;
        diagnostics.write("race started aspect=" + std::to_string(engine.aspectWidth()) + ":" +
                          std::to_string(engine.aspectHeight()) + " scale=" + std::to_string(engine.displayScale()));
        WNDCLASSW wc{};
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpfnWndProc = proc;
        wc.lpszClassName = L"DreeRaceNative";
        wc.hIcon = rallyIcon(false);
        wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        RegisterClassW(&wc);
        RECT r{0, 0, MulDiv(480,engine.aspectWidth(),engine.aspectHeight()), 480};
        AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
        require(CreateWindowW(wc.lpszClassName, title.c_str(), WS_OVERLAPPEDWINDOW, CW_USEDEFAULT,
                              CW_USEDEFAULT, r.right - r.left, r.bottom - r.top, nullptr, nullptr, wc.hInstance,
                              this),
                "Не удалось открыть игровое окно.");
        setRallyIcons(hwnd);
        bool f = false;
        ShowWindow(hwnd, SW_SHOW);
        restore_pos(hwnd, engine.windowPreference(), &f);
        if(engine.aspectWidth()!=4 && pref(engine.windowPreference()).empty()) {
            std::wistringstream saved(pref(L"race"));
            RECT old{};
            int zoom=0, full=0;
            if(saved>>old.left>>old.top>>old.right>>old.bottom>>zoom>>full) f=full!=0;
        }
        if (f)
            toggle();
        updateRefreshRate(true);
        if (useDx) {
            dx=std::make_unique<DxPresenter>();
            int scale=engine.displayScale();
            if (!dx->open(hwnd,engine.frameWidth()*scale,DRMP_FRAME_HEIGHT*scale)) dx.reset();
        }
        diagnostics.write(dx?"renderer=D3D11 vsync=1":useDx?"renderer=GDI fallback=init":"renderer=GDI");
        SetForegroundWindow(hwnd);
        SetFocus(hwnd);
    }
    ~RaceView() {
        dx.reset();
        diagnostics.write("race window closed tick=" + std::to_string(engine.shown));
        if (hwnd) {
            race_input_focus(nullptr);
            race_cursor(hwnd,false);
            try {
                store_pos(hwnd,engine.windowPreference(),full,full?&normal:nullptr);
            } catch (...) {
            }
            DestroyWindow(hwnd);
        }
    }
};

struct Picture {
    int width = 0, height = 0;
    std::vector<BYTE> bits;
    void load(const fs::path &p) {
        std::ifstream in(p, std::ios::binary);
        string magic;
        int max = 0;
        in >> magic >> width >> height >> max;
        require(magic == "P6" && width > 0 && width <= 512 && height > 0 && height <= 512 && max == 255,
                "Некорректное превью.");
        in.get();
        int pitch = (width * 3 + 3) & ~3;
        bits.resize(height * pitch);
        for (int y = 0; y < height; ++y) {
            auto row = bits.data() + y * pitch;
            in.read((char *)row, width * 3);
            for (int x = 0; x < width; ++x)
                std::swap(row[x * 3], row[x * 3 + 2]);
        }
        require(bool(in), "Не удалось прочитать превью.");
    }
    void draw(HDC dc, int x, int y, int w, int h) const {
        BITMAPINFO info{};
        info.bmiHeader = {sizeof(BITMAPINFOHEADER), width, -height, 1, 24, BI_RGB};
        SetStretchBltMode(dc, COLORONCOLOR);
        StretchDIBits(dc, x, y, w, h, 0, 0, width, height, bits.data(), &info, DIB_RGB_COLORS, SRCCOPY);
    }
};
