#pragma once
#include "common.hpp"

class MenuArt {
    HBITMAP bitmap = nullptr;
    HBITMAP guests = nullptr;
    HDC source = nullptr;
    HGDIOBJ previous = nullptr;
    // Small menu font widths (space through DEL), from Dree's fontSpacing_445848.
    static constexpr BYTE advance[] = {
        10,5,8,11,11,13,11,5,6,6,9,11,5,11,4,10,11,5,9,10,10,10,10,10,10,10,4,5,9,11,8,8,
        12,11,11,10,11,10,10,12,11,5,9,11,10,14,11,11,10,11,11,10,10,11,12,15,11,11,10,7,10,6,10,10,
        5,11,10,9,10,9,9,10,10,5,8,10,9,12,10,10,9,10,10,9,9,10,10,14,10,10,9,7,4,7,9,11};

    void sprite(HDC dc, RECT r, int x, int y, int w, int h) const {
        TransparentBlt(dc, r.left, r.top, r.right-r.left, r.bottom-r.top, source, x,y,w,h, RGB(0,0,0));
    }
public:
    void load(const fs::path &runtime) {
        bitmap = (HBITMAP)LoadImageW(GetModuleHandleW(nullptr), MAKEINTRESOURCEW(110), IMAGE_BITMAP,
                                     0, 0, LR_CREATEDIBSECTION);
        if (!bitmap) {
            auto file = runtime / L"previews" / L"menu.bmp";
            bitmap = (HBITMAP)LoadImageW(nullptr,file.c_str(),IMAGE_BITMAP,0,0,LR_LOADFROMFILE|LR_CREATEDIBSECTION);
            if (!bitmap) {
                auto error = GetLastError();
                throw std::runtime_error("Cannot open menu bitmap (Windows " + std::to_string(error) + "): " + utf8(file.wstring()));
            }
        }
        guests = (HBITMAP)LoadImageW(GetModuleHandleW(nullptr), MAKEINTRESOURCEW(112), IMAGE_BITMAP,
                                     0, 0, LR_CREATEDIBSECTION);
        require(guests, "Could not load driver portraits.");
        source = CreateCompatibleDC(nullptr);
        require(source, "Could not open the Death Rally menu artwork.");
        previous = SelectObject(source, bitmap);
    }
    ~MenuArt() {
        if (source) { SelectObject(source, previous); DeleteDC(source); }
        if (bitmap) DeleteObject(bitmap);
        if (guests) DeleteObject(guests);
    }
    void background(HDC dc, RECT r) const {
        SetStretchBltMode(dc, COLORONCOLOR);
        StretchBlt(dc,r.left,r.top,r.right-r.left,r.bottom-r.top,source,0,70,640,410,SRCCOPY);
    }
    void logo(HDC dc, RECT r) const {
        StretchBlt(dc,r.left,r.top,r.right-r.left,r.bottom-r.top,source,0,0,640,70,SRCCOPY);
    }
    void shopPart(HDC dc, RECT r, int kind, int level) const {
        sprite(dc,r,level*96,680+kind*64,96,64);
    }
    void portrait(HDC dc, RECT r, int index) const {
        if (index >= 20 && index < 27) {
            auto old = SelectObject(source,guests);
            StretchBlt(dc,r.left,r.top,r.right-r.left,r.bottom-r.top,source,
                       (index-20)*64,0,64,64,SRCCOPY);
            SelectObject(source,old);
        } else if (index >= 0 && index < 20)
            StretchBlt(dc,r.left,r.top,r.right-r.left,r.bottom-r.top,source,
                       index%10*64,552+index/10*64,64,64,SRCCOPY);
    }
    void corners(HDC dc, RECT r, int size) const {
        for(int i=0;i<4;++i){
            int x=i%2?r.right-size:r.left, y=i/2?r.bottom-size:r.top;
            sprite(dc,{x,y,x+size,y+size},i*24,480,24,24);
        }
    }
    void tileName(HDC dc, RECT r, const wstring& s) const {
        int width=0;
        for(wchar_t c:s) { if(c<32 || c>127) return; width+=advance[c-32]; }
        double k=std::min((r.right-r.left-4.)/std::max(width,1), (r.bottom-r.top)/16.);
        int left=(r.left+r.right-int(width*k))/2, pen=0;
        int height=std::max(1,int(16*k)), top=(r.top+r.bottom-height)/2;
        for(wchar_t c:s){
            int i=c-32, x=left+int(pen*k);
            sprite(dc,{x,top,x+height,top+height},(i%32)*16,504+i/32*16,16,16);
            pen+=advance[i];
        }
    }
};
