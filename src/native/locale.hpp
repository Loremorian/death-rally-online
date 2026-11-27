#pragma once
#include <array>
#include <sstream>

class Locale {
    std::map<wstring, std::array<wstring, 4>> lines;
    int current = 1;
public:
    inline static const wchar_t *codes[] = {L"ru",L"en",L"es",L"zh"};
    Locale() {
        auto resource = FindResourceW(nullptr, MAKEINTRESOURCEW(111), MAKEINTRESOURCEW(10));
        require(resource != nullptr, "Missing lobby translations.");
        auto bytes = static_cast<const char *>(LockResource(LoadResource(nullptr,resource)));
        std::wistringstream rows(wide(string(bytes,SizeofResource(nullptr,resource))));
        wstring row;
        while (std::getline(rows,row)) {
            if (!row.empty() && row.back() == L'\r') row.pop_back();
            if (row.empty()) continue;
            std::wistringstream stream(row);
            std::array<wstring,4> values;
            for (auto &entry : values) require(bool(std::getline(stream,entry,L'|')), "Invalid lobby translation.");
            lines.emplace(values[0],values);
        }
        const auto saved = pref(L"language");
        for (int i=0;i<4;++i) if (saved == codes[i]) current=i;
    }
    int index() const { return current; }
    void choose(int i) { if (i>=0 && i<4) { current=i; pref(L"language",codes[i]); } }
    const wchar_t *font(bool heading) const { return current==3 ? L"Microsoft YaHei UI" : heading ? L"Arial" : L"Tahoma"; }
    wstring tr(const wstring &s) const {
        auto found=lines.find(s);
        if (found!=lines.end()) return found->second[current];
        for (const auto &[pattern, values]: lines) {
            auto token=pattern.find(L"{}");
            if (token==wstring::npos || s.size()<pattern.size()-2) continue;
            auto suffix=pattern.substr(token+2);
            if (s.compare(0,token,pattern,0,token) || s.compare(s.size()-suffix.size(),suffix.size(),suffix)) continue;
            auto result=values[current];
            result.replace(result.find(L"{}"),2,s.substr(token,s.size()-suffix.size()-token));
            return result;
        }
        return s;
    }
};
