#pragma once
#include <windows.h>

/* Shift is turbo in the race. Deliver its scan code to the active race
   directly so Windows never treats it as a layout modifier alongside Alt. */
#define DRMP_TURBO_KEY (WM_APP + 37)
static HWND turbo_window;
static HHOOK turbo_hook;
static unsigned turbo_down;

static LRESULT CALLBACK race_shift(int code, WPARAM msg, LPARAM info) {
    if (code == HC_ACTION && GetForegroundWindow() == turbo_window) {
        const KBDLLHOOKSTRUCT *key = (const KBDLLHOOKSTRUCT *)info;
        if (key->vkCode == VK_LSHIFT || key->vkCode == VK_RSHIFT) {
            unsigned bit = key->vkCode == VK_LSHIFT ? 1u : 2u;
            int down = msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN;
            /* Let Windows receive key-up if the press belonged to another window. */
            if (down || (turbo_down & bit)) {
                if (down) turbo_down |= bit;
                else turbo_down &= ~bit;
                PostMessageW(turbo_window, DRMP_TURBO_KEY, key->scanCode, down);
                return 1;
            }
        }
    }
    return CallNextHookEx(NULL, code, msg, info);
}

static void race_input_focus(HWND hwnd) {
    if (turbo_hook) UnhookWindowsHookEx(turbo_hook);
    turbo_window = hwnd;
    turbo_down = 0;
    turbo_hook = hwnd ? SetWindowsHookExW(WH_KEYBOARD_LL, race_shift, GetModuleHandleW(NULL), 0) : NULL;
}

static void race_cursor(HWND hwnd, int full) {
    POINT point;
    if (GetCursorPos(&point) && WindowFromPoint(point) == hwnd)
        SetCursor(full ? NULL : LoadCursorW(NULL, MAKEINTRESOURCEW(32512)));
}
