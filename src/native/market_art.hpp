#pragma once
#include "common.hpp"
#include <string_view>

// Read the original sprites from the installed game archive, without an atlas on disk.
class MarketArt {
    HBITMAP bitmap = nullptr;
    HDC source = nullptr;
    HGDIOBJ previous = nullptr;

    static uint32_t uint32_at(std::string_view data, size_t pos) {
        uint32_t value;
        memcpy(&value,data.data()+pos,sizeof value);
        return value;
    }

    static std::string_view entry(std::string_view archive, const char *name) {
        constexpr size_t header=4+255*17;
        require(archive.size()>=header,"Invalid MENU.BPA header.");
        auto count=uint32_at(archive,0);
        require(count<=255,"Invalid MENU.BPA file count.");
        size_t offset=header;
        for(uint32_t i=0;i<count;++i) {
            size_t at=4+17*i;
            string decoded;
            for(size_t j=0;j<13 && archive[at+j];++j) {
                auto ch=static_cast<unsigned char>(archive[at+j]-0x75+3*int(j));
                decoded.push_back(char(ch>='a' && ch<='z'?ch-'a'+'A':ch));
            }
            auto size=uint32_at(archive,at+13);
            require(size<=archive.size()-offset,"Invalid MENU.BPA entry size.");
            if(decoded==name) return archive.substr(offset,size);
            offset+=size;
        }
        throw std::runtime_error(string("Missing MENU.BPA resource: ")+name);
    }

    static string decode(std::string_view data, size_t expected) {
        std::vector<string> table(258);
        for(unsigned i=0;i<256;++i) table[i]=char((i>>3)|(i<<5));
        string output, previousCode;
        size_t bit=0;
        unsigned width=9;
        while(bit+width<=data.size()*8) {
            unsigned code=0;
            for(unsigned j=0;j<width;++j)
                code|=((static_cast<unsigned char>(data[(bit+j)/8])>>((bit+j)%8))&1u)<<j;
            bit+=width;
            if(code==256) break;
            if(code==257) {
                table.resize(258);
                previousCode.clear();
                width=9;
                continue;
            }
            require(code<table.size() || (code==table.size() && !previousCode.empty()),"Invalid BPK sprite code.");
            string current=code<table.size()?table[code]:previousCode+previousCode.front();
            require(!current.empty() && current.size()<=expected-output.size(),"Invalid BPK sprite size.");
            if(!previousCode.empty() && table.size()<4096) {
                table.push_back(previousCode+current.front());
                if(table.size()==(1u<<width) && width<12) ++width;
            }
            output+=current;
            previousCode=std::move(current);
        }
        require(output.size()==expected,"Incomplete BPK sprite.");
        return output;
    }

    void draw(HDC dc, RECT dest, int x, int y, int w, int h) const {
        TransparentBlt(dc,dest.left,dest.top,dest.right-dest.left,dest.bottom-dest.top,source,x,y,w,h,RGB(0,0,0));
    }

public:
    void load(const fs::path &runtime) {
        const auto archive=read_file(runtime/L"MENU.BPA");
        const auto palette=entry(archive,"MENU.PAL");
        const auto market=decode(entry(archive,"MARKET1E.BPK"),12*96*96);
        const auto sponsor=decode(entry(archive,"SPONS1B.BPK"),104*128);
        const auto reaper=decode(entry(archive,"REAPER_X.BPK"),104*128);
        require(palette.size()>=768,"Incomplete MENU.PAL palette.");
        constexpr int width=384, height=3*96+128;
        BITMAPINFO info{};
        info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
        info.bmiHeader.biWidth=width;
        info.bmiHeader.biHeight=-height;
        info.bmiHeader.biPlanes=1;
        info.bmiHeader.biBitCount=32;
        void *pixels=nullptr;
        bitmap=CreateDIBSection(nullptr,&info,DIB_RGB_COLORS,&pixels,nullptr,0);
        source=CreateCompatibleDC(nullptr);
        require(bitmap && source && pixels,"Could not load market artwork.");
        previous=SelectObject(source,bitmap);
        auto image=static_cast<uint32_t *>(pixels);
        std::fill_n(image,width*height,0);
        auto put=[&](std::string_view sprite,int x,int y,int w,int h) {
            for(int row=0;row<h;++row) {
                for(int col=0;col<w;++col) {
                    auto color=static_cast<unsigned char>(sprite[row*w+col])*3;
                    auto channel=[&](int i) { return static_cast<unsigned char>(palette[color+i])*255u/63u; };
                    image[(y+row)*width+x+col]=(channel(0)<<16)|(channel(1)<<8)|channel(2);
                }
            }
        };
        for(int frame=0;frame<12;++frame)
            put(std::string_view(market).substr(frame*96*96,96*96),(frame%4)*96,(frame/4)*96,96,96);
        put(sponsor,0,3*96,104,128);
        put(reaper,104,3*96,104,128);
    }
    ~MarketArt() {
        if(source) {
            if(previous) SelectObject(source,previous);
            DeleteDC(source);
        }
        if(bitmap) DeleteObject(bitmap);
    }
    void item(HDC dc, RECT dest, int item, int row) const { draw(dc,dest,item*96,row*96,96,96); }
    void portrait(HDC dc, RECT dest, bool reaper) const { draw(dc,dest,reaper?104:0,3*96,104,128); }
};
