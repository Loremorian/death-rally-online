#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define UNICODE
#define _UNICODE
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <objbase.h>
#include <wincrypt.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#include "json11/json11.hpp"

namespace fs = std::filesystem;
using J = json11::Json;
using Obj = J::object;
using Arr = J::array;
using std::string;
using std::wstring;

inline void require(bool ok, const char *message) {
    if (!ok)
        throw std::runtime_error(message);
}
inline wstring wide(const string &s) {
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), int(s.size()), nullptr, 0);
    wstring out(n, 0);
    if (n)
        MultiByteToWideChar(CP_UTF8, 0, s.data(), int(s.size()), out.data(), n);
    return out;
}
inline string utf8(const wstring &s) {
    int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0, nullptr, nullptr);
    string out(n, 0);
    if (n)
        WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), out.data(), n, nullptr, nullptr);
    return out;
}
inline string read_file(const fs::path &p) {
    std::ifstream in(p, std::ios::binary);
    require(in.good(), "Не удалось открыть файл игры.");
    return {std::istreambuf_iterator<char>(in), {}};
}
inline string digest(const string &data) {
    BYTE bytes[32];
    DWORD size = sizeof bytes;
    require(CryptHashCertificate2(L"SHA256", 0, nullptr, (const BYTE *)data.data(), DWORD(data.size()), bytes,
                                  &size),
            "Ошибка SHA-256.");
    string out;
    const char *hex = "0123456789abcdef";
    for (BYTE b : bytes) {
        out += hex[b >> 4];
        out += hex[b & 15];
    }
    return out;
}
inline J parse(const string &data) {
    string error;
    J v = J::parse(data, error);
    require(error.empty() && v.is_object(), "Некорректный JSON.");
    return v;
}
inline int index_of(const J &value, int low, int high) {
    require(value.is_number() && value.number_value() >= low && value.number_value() <= high &&
                value.number_value() == value.int_value(),
            "Некорректное значение в настройках сервера.");
    return value.int_value();
}
inline string asset_id(const fs::path &dir) {
    J manifest = parse(read_file(dir / L"assets.json"));
    const J &files = manifest["files"];
    require(files["DreeRally.exe"].is_string(), "Нет описания сборки.");
    for (auto &[name, hash] : files.object_items()) {
        fs::path p = wide(name);
        require(p.is_relative() && std::find(p.begin(), p.end(), fs::path("..")) == p.end(),
                "Некорректный путь в описании сборки.");
        if (digest(read_file(dir / p)) != hash.string_value())
            throw std::runtime_error("Файл отличается от сборки: " + name);
    }
    return digest(files.dump());
}
inline fs::path profile() {
    wchar_t buf[32768]{};
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", buf, 32768);
    require(n && n < 32768, "Недоступен профиль Windows.");
    return fs::path(buf) / L"DreeRally" / L"client.ini";
}
inline wstring pref(const wstring &key) {
    wchar_t buf[4096]{};
    GetPrivateProfileStringW(L"client", key.c_str(), L"", buf, 4096, profile().c_str());
    return buf;
}
inline void pref(const wstring &key, const wstring &value) {
    auto p = profile();
    fs::create_directories(p.parent_path());
    HANDLE h = CreateFileW(p.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_NEW,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h != INVALID_HANDLE_VALUE) {
        DWORD n;
        WORD bom = 0xfeff;
        WriteFile(h, &bom, 2, &n, nullptr);
        CloseHandle(h);
    }
    require(WritePrivateProfileStringW(L"client", key.c_str(), value.c_str(), p.c_str()),
            "Не удалось записать профиль Windows.");
}
inline string upper(string s) {
    for (char &c : s)
        if (c >= 'a' && c <= 'z')
            c -= 32;
    return s;
}
struct Endpoint {
    string host, port;
    explicit Endpoint(const wstring &address) {
        auto pos = address.rfind(L':');
        require(pos != wstring::npos && pos > 0, "Укажите адрес и порт сервера.");
        host = utf8(address.substr(0, pos));
        port = utf8(address.substr(pos + 1));
        if (host.size() > 2 && host.front() == '[' && host.back() == ']')
            host = host.substr(1, host.size() - 2);
        require(!port.empty() && port.size() <= 5 && port.find_first_not_of("0123456789") == string::npos,
                "Некорректный порт.");
        int number = std::stoi(port);
        require(number >= 1 && number <= 65535, "Некорректный порт.");
        port = std::to_string(number);
    }
    wstring key(string name = {}) const {
        string id = host;
        for (char &c : id)
            c = char(std::tolower((unsigned char)c));
        id += ":" + port;
        if (!name.empty())
            id += "/" + upper(name);
        return (name.empty() ? L"tls-" : L"pass-") + wide(digest(id));
    }
};
inline string password_read(const wstring &key) {
    auto enc = pref(key);
    if (enc.empty())
        return {};
    DWORD n = DWORD(enc.size());
    std::vector<BYTE> buf(n);
    if (!CryptStringToBinaryW(enc.c_str(), 0, CRYPT_STRING_BASE64, buf.data(), &n, nullptr, nullptr))
        return {};
    DATA_BLOB in{n, buf.data()}, out{};
    if (!CryptUnprotectData(&in, nullptr, nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &out))
        return {};
    string result((char *)out.pbData, out.cbData);
    SecureZeroMemory(out.pbData, out.cbData);
    LocalFree(out.pbData);
    return result;
}
inline void password_write(const wstring &key, const string &pwd) {
    if (pwd.empty()) {
        pref(key, L"");
        return;
    }
    DATA_BLOB in{DWORD(pwd.size()), (BYTE *)pwd.data()}, out{};
    require(CryptProtectData(&in, nullptr, nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &out),
            "Ошибка хранилища паролей Windows.");
    DWORD n = 0;
    DWORD flags = CRYPT_STRING_BASE64 | CRYPT_STRING_NOCRLF;
    CryptBinaryToStringW(out.pbData, out.cbData, flags, nullptr, &n);
    wstring enc(n, 0);
    auto ok = CryptBinaryToStringW(out.pbData, out.cbData, flags, enc.data(), &n);
    LocalFree(out.pbData);
    require(ok, "Ошибка сохранения пароля.");
    pref(key, enc);
}
inline const wchar_t *tracks[] = {L"Suburbia", L"Downtown",  L"Utopia",    L"Rock Zone", L"Snake Alley",
                                  L"Oasis",    L"Velodrome", L"Holocaust", L"Bogota", L"Adversary"};
inline const wchar_t *cars[] = {L"Vagabond", L"Dervish", L"Sentinel", L"Shrieker", L"Wraith", L"Deliverator", L"Adversary"};
inline constexpr int trackCount = sizeof(tracks) / sizeof(tracks[0]);
inline constexpr int modelCount = sizeof(cars) / sizeof(cars[0]);
inline const wchar_t *paints[] = {L"Красный",   L"Синий",     L"Жёлтый",     L"Зелёный",
                                  L"Оранжевый", L"Бирюзовый", L"Фиолетовый", L"Розовый"};
inline const int paint_index[] = {0, 160, 40, 80, 24, 128, 184, 224};
#include "../classic_rivals.h"
inline const int limits[][3] = {{1, 2, 1}, {2, 2, 2}, {2, 3, 2}, {3, 3, 3}, {3, 4, 3}, {4, 4, 4}, {0, 0, 0}};
inline const char *upgrades[] = {"engine", "tire", "armour"};
inline Obj defaults() {
    return {{"track", 1},
            {"laps", 4},
            {"car", 0},
            {"engine", 0},
            {"tire", 0},
            {"armour", 0},
            {"bot_mode", "original"},
            {"bot_car", -1},
            {"bot_same", 0},
            {"bot_cars", Arr{-1, -1, -1}},
            {"mines", 0},
            {"unlimited_mines", 0}, {"unlimited_turbo", 0},
            {"spikes", 0}};
}
