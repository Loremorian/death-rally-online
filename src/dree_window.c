/* Position the standalone SDL race using the same Win32 placement as the LAN client. */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>
#include <wchar.h>
#include "SDL.h"
#include "SDL_syswm.h"
#include "race_windows_input.h"

static HWND window;
static WNDPROC previous;
static WINDOWPLACEMENT normal;
static LONG_PTR style;
static int fullscreen, changing, gl_video;
static wchar_t filename[MAX_PATH], last[128];

static void save_window(void) {
    if (!window || changing || !IsWindow(window) || !filename[0]) return;
    if (!fullscreen && !GetWindowPlacement(window, &normal)) return;
    RECT r = normal.rcNormalPosition;
    if (r.right <= r.left || r.bottom <= r.top) return;
    int zoom = normal.showCmd == SW_SHOWMAXIMIZED ||
               (normal.showCmd == SW_SHOWMINIMIZED && (normal.flags & WPF_RESTORETOMAXIMIZED));
    wchar_t value[128];
    swprintf(value, 128, L"%ld %ld %ld %ld %d %d", r.left, r.top, r.right, r.bottom, zoom, fullscreen);
    if (wcscmp(value, last) && WritePrivateProfileStringW(L"client", L"race", value, filename))
        wcscpy(last, value);
}

static void viewport(void) {
    RECT r;
    if (!GetClientRect(window, &r) || !gl_video) return;
    int unit = min(r.right / 4, r.bottom / 3);
    glViewport((r.right-4*unit)/2, (r.bottom-3*unit)/2, 4*unit, 3*unit);
}

static LRESULT CALLBACK race_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_SETFOCUS) {
        race_input_focus(hwnd);
        race_cursor(hwnd,fullscreen);
    }
    if (msg == WM_KILLFOCUS || msg == WM_NCDESTROY) {
        race_input_focus(NULL);
        race_cursor(hwnd,0);
    }
    if (msg == WM_SETCURSOR && fullscreen && LOWORD(lp)==HTCLIENT && GetForegroundWindow()==hwnd) {
        SetCursor(NULL);
        return TRUE;
    }
    if (msg == DRMP_TURBO_KEY) {
        if (GetFocus()==hwnd) {
            SDL_Event event = {0};
            event.type = lp ? SDL_KEYDOWN : SDL_KEYUP;
            event.key.state = lp ? SDL_PRESSED : SDL_RELEASED;
            event.key.keysym.scancode = (Uint8)wp;
            event.key.keysym.sym = wp==0x36 ? SDLK_RSHIFT : SDLK_LSHIFT;
            SDL_PushEvent(&event);
        }
        return 0;
    }
    if (msg == WM_SIZING && !fullscreen) {
        RECT outer, client, *r = (RECT *)lp;
        GetWindowRect(hwnd, &outer);
        GetClientRect(hwnd, &client);
        int bx = outer.right - outer.left - client.right, by = outer.bottom - outer.top - client.bottom;
        int width = r->right-r->left-bx, height = r->bottom-r->top-by;
        int vertical = wp == WMSZ_TOP || wp == WMSZ_BOTTOM ||
            (wp > WMSZ_TOP && abs(height-client.bottom)*4 > abs(width-client.right)*3);
        int unit = max(80, vertical ? (height+1)/3 : (width+2)/4);
        if (wp == WMSZ_LEFT || wp == WMSZ_TOPLEFT || wp == WMSZ_BOTTOMLEFT) r->left = r->right-4*unit-bx;
        else r->right = r->left+4*unit+bx;
        if (wp == WMSZ_TOP || wp == WMSZ_TOPLEFT || wp == WMSZ_TOPRIGHT) r->top = r->bottom-3*unit-by;
        else r->bottom = r->top+3*unit+by;
        return TRUE;
    }
    if (msg == WM_CLOSE || msg == WM_DESTROY || msg == WM_EXITSIZEMOVE) save_window();
    LRESULT result = CallWindowProcW(previous, hwnd, msg, wp, lp);
    if (msg == WM_SIZE) viewport();
    if (msg == WM_NCDESTROY) window = NULL;
    return result;
}

int drmp_toggle_window(void) {
    if (!window) return 0;
    changing = 1;
    if (!fullscreen) {
        GetWindowPlacement(window, &normal);
        MONITORINFO monitor = {sizeof(monitor)};
        GetMonitorInfoW(MonitorFromWindow(window, MONITOR_DEFAULTTONEAREST), &monitor);
        RECT r = monitor.rcMonitor;
        fullscreen = 1;
        ShowWindow(window, SW_RESTORE);
        SetWindowLongPtrW(window, GWL_STYLE, (style & ~WS_OVERLAPPEDWINDOW) | WS_POPUP);
        SetWindowPos(window, NULL, r.left,r.top,r.right-r.left,r.bottom-r.top,SWP_NOZORDER|SWP_FRAMECHANGED);
    } else {
        fullscreen = 0;
        SetWindowLongPtrW(window, GWL_STYLE, style);
        SetWindowPos(window, NULL, 0,0,0,0,SWP_NOZORDER|SWP_NOMOVE|SWP_NOSIZE|SWP_FRAMECHANGED);
        SetWindowPlacement(window, &normal);
    }
    SDL_ShowCursor(!fullscreen);
    race_cursor(window,fullscreen && GetForegroundWindow()==window);
    changing = 0;
    viewport();
    save_window();
    return 1;
}

void drmp_restore_window(int gl) {
    SDL_SysWMinfo info;
    SDL_VERSION(&info.version);
    if (getenv("DRMP_MAPPING") || SDL_GetWMInfo(&info) != 1 || !info.window) return;
    window = info.window;
    gl_video = gl;
    changing = 1;
    wchar_t dir[MAX_PATH];
    DWORD count = GetEnvironmentVariableW(L"LOCALAPPDATA", dir, MAX_PATH);
    if (count && count + 24 < MAX_PATH) {
        wcscat(dir, L"\\DreeRally");
        CreateDirectoryW(dir, NULL);
        swprintf(filename, MAX_PATH, L"%ls\\client.ini", dir);
        HANDLE f = CreateFileW(filename, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_NEW, 0, NULL);
        if (f != INVALID_HANDLE_VALUE) {
            WORD bom = 0xfeff;
            DWORD written;
            WriteFile(f, &bom, sizeof(bom), &written, NULL);
            CloseHandle(f);
        }
        GetPrivateProfileStringW(L"client", L"race", L"", last, 128, filename);
    }
    style = GetWindowLongPtrW(window, GWL_STYLE) | WS_THICKFRAME | WS_MAXIMIZEBOX;
    SetWindowLongPtrW(window, GWL_STYLE, style);
    RECT r = {0,0,640,480};
    AdjustWindowRectEx(&r, style, FALSE, GetWindowLongPtrW(window, GWL_EXSTYLE));
    SetWindowPos(window, NULL, 0,0,r.right-r.left,r.bottom-r.top,SWP_NOMOVE|SWP_NOZORDER|SWP_FRAMECHANGED);
    normal.length = sizeof(normal);
    GetWindowPlacement(window, &normal);
    previous = (WNDPROC)SetWindowLongPtrW(window, GWLP_WNDPROC, (LONG_PTR)race_proc);
    if(GetFocus()==window) race_input_focus(window);
    int zoom = 0, full = 0;
    if (swscanf(last, L"%ld %ld %ld %ld %d %d", &r.left,&r.top,&r.right,&r.bottom,&zoom,&full) == 6 &&
        r.right > r.left && r.bottom > r.top && r.right-r.left <= 32768 && r.bottom-r.top <= 32768) {
        normal.rcNormalPosition = r;
        normal.showCmd = zoom == 1 ? SW_SHOWMAXIMIZED : SW_SHOWNORMAL;
        SetWindowPlacement(window, &normal);
    } else full = 0;
    changing = 0;
    if (full == 1) drmp_toggle_window();
    viewport();
    atexit(save_window);
}

/* SDL 1.2 keeps a fixed 640x480 software surface. Scale that buffer at presentation. */
int drmp_present_software(SDL_Surface *surface) {
    RECT r;
    if (!window || !GetClientRect(window, &r) || (r.right == surface->w && r.bottom == surface->h)) return 0;
    int unit = min(r.right/4, r.bottom/3);
    if (unit <= 0) return 1;
    int x = (r.right-4*unit)/2, y = (r.bottom-3*unit)/2;
    BITMAPINFO bitmap = {0};
    bitmap.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bitmap.bmiHeader.biWidth = surface->pitch/4;
    bitmap.bmiHeader.biHeight = -surface->h;
    bitmap.bmiHeader.biPlanes = 1;
    bitmap.bmiHeader.biBitCount = 32;
    HDC dc = GetDC(window);
    if (dc) {
        ExcludeClipRect(dc, x,y,x+4*unit,y+3*unit);
        FillRect(dc, &r, (HBRUSH)GetStockObject(BLACK_BRUSH));
        SelectClipRgn(dc, NULL);
        StretchDIBits(dc, x,y,4*unit,3*unit,0,0,surface->w,surface->h,surface->pixels,&bitmap,DIB_RGB_COLORS,SRCCOPY);
        ReleaseDC(window, dc);
    }
    return 1;
}
