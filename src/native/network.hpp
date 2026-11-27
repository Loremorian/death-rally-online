#pragma once
#include "common.hpp"
#define SECURITY_WIN32
#include <security.h>
#include <schannel.h>
#include <deque>
#include <functional>

class Transport {
    SOCKET sock = INVALID_SOCKET;
    CredHandle cred{};
    CtxtHandle context{};
    bool credentials = false, initialized = false;
    SecPkgContext_StreamSizes sizes{};
    string wire, lines;

    void write_bytes(const void *ptr, size_t size) {
        auto p = (const char *)ptr;
        while (size) {
            int n = ::send(sock, p, int(size), 0);
            require(n > 0, "Соединение прервано при отправке.");
            p += n;
            size -= n;
        }
    }
    void read_more() {
        char data[16384];
        int n = recv(sock, data, sizeof data, 0);
        require(n > 0, "Соединение с сервером закрыто.");
        wire.append(data, n);
        require(wire.size() <= 256 * 1024, "Слишком большой пакет TLS.");
    }
    void keep_extra(SecBuffer *buffers, int count) {
        size_t remaining = 0;
        for (int i = 0; i < count; ++i)
            if (buffers[i].BufferType == SECBUFFER_EXTRA)
                remaining = buffers[i].cbBuffer;
        wire.erase(0, wire.size() - remaining);
    }

public:
    ~Transport() {
        if (initialized)
            DeleteSecurityContext(&context);
        if (credentials)
            FreeCredentialsHandle(&cred);
        if (sock != INVALID_SOCKET)
            closesocket(sock);
    }
    string open(const Endpoint &ep, std::atomic<bool> &stop) {
        addrinfo hints{}, *addresses = nullptr;
        hints.ai_socktype = SOCK_STREAM;
        hints.ai_family = AF_UNSPEC;
        require(!getaddrinfo(ep.host.c_str(), ep.port.c_str(), &hints, &addresses), "Адрес сервера не найден.");
        auto first = std::unique_ptr<addrinfo, decltype(&freeaddrinfo)>(addresses, freeaddrinfo);
        for (auto a = addresses; a && !stop; a = a->ai_next) {
            sock = socket(a->ai_family, SOCK_STREAM, IPPROTO_TCP);
            if (sock == INVALID_SOCKET)
                continue;
            u_long one = 1;
            ioctlsocket(sock, FIONBIO, &one);
            bool connected = ::connect(sock, a->ai_addr, int(a->ai_addrlen)) == 0;
            if (!connected && WSAGetLastError() == WSAEWOULDBLOCK) {
                for (int i = 0; i < 80 && !stop; ++i) {
                    WSAPOLLFD fd{sock, POLLWRNORM, 0};
                    int rc = WSAPoll(&fd, 1, 100);
                    if (rc) {
                        int err = 1, len = sizeof err;
                        getsockopt(sock, SOL_SOCKET, SO_ERROR, (char *)&err, &len);
                        connected = rc > 0 && !err;
                        break;
                    }
                }
            }
            if (connected) {
                u_long zero = 0;
                ioctlsocket(sock, FIONBIO, &zero);
                break;
            }
            closesocket(sock);
            sock = INVALID_SOCKET;
        }
        require(sock != INVALID_SOCKET && !stop, "Не удалось подключиться к серверу.");
        DWORD timeout = 8000;
        BOOL yes = TRUE;
        setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, (char *)&timeout, sizeof timeout);
        setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, (char *)&timeout, sizeof timeout);
        setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, (char *)&yes, sizeof yes);
        SCHANNEL_CRED sc{};
        sc.dwVersion = SCHANNEL_CRED_VERSION;
        sc.grbitEnabledProtocols = SP_PROT_TLS1_2_CLIENT;
        sc.dwFlags = SCH_CRED_MANUAL_CRED_VALIDATION | SCH_CRED_NO_DEFAULT_CREDS | SCH_USE_STRONG_CRYPTO;
        TimeStamp expiry;
        ULONG flags;
        require(AcquireCredentialsHandleW(nullptr, (wchar_t *)UNISP_NAME_W, SECPKG_CRED_OUTBOUND, nullptr, &sc,
                                          nullptr, nullptr, &cred, &expiry) == SEC_E_OK,
                "Windows не удалось открыть TLS.");
        credentials = true;
        auto hostname = wide(ep.host);
        for (;;) {
            if (stop)
                throw std::runtime_error("Подключение отменено.");
            SecBuffer input[2] = {{ULONG(wire.size()), SECBUFFER_TOKEN, wire.data()},
                                  {0, SECBUFFER_EMPTY, nullptr}};
            SecBuffer token{0, SECBUFFER_TOKEN, nullptr};
            SecBufferDesc in{SECBUFFER_VERSION, 2, input}, out{SECBUFFER_VERSION, 1, &token};
            auto rc = InitializeSecurityContextW(
                &cred, initialized ? &context : nullptr, hostname.data(),
                ISC_REQ_ALLOCATE_MEMORY | ISC_REQ_STREAM | ISC_REQ_CONFIDENTIALITY | ISC_REQ_SEQUENCE_DETECT |
                    ISC_REQ_REPLAY_DETECT | ISC_REQ_MANUAL_CRED_VALIDATION,
                0, SECURITY_NATIVE_DREP, initialized ? &in : nullptr, 0, &context, &out, &flags, &expiry);
            std::unique_ptr<void, decltype(&FreeContextBuffer)> held(token.pvBuffer, FreeContextBuffer);
            if (token.cbBuffer)
                write_bytes(token.pvBuffer, token.cbBuffer);
            if (rc != SEC_E_INCOMPLETE_MESSAGE) {
                require(rc == SEC_E_OK || rc == SEC_I_CONTINUE_NEEDED,
                        "Не удалось согласовать TLS с сервером.");
                initialized = true;
                keep_extra(input, 2);
                if (rc == SEC_E_OK)
                    break;
                if (!wire.empty())
                    continue;
            }
            read_more();
        }
        PCCERT_CONTEXT cert = nullptr;
        require(QueryContextAttributesW(&context, SECPKG_ATTR_REMOTE_CERT_CONTEXT, &cert) == SEC_E_OK && cert,
                "Сервер не предъявил сертификат.");
        string der((char *)cert->pbCertEncoded, cert->cbCertEncoded);
        CertFreeCertificateContext(cert);
        require(QueryContextAttributesW(&context, SECPKG_ATTR_STREAM_SIZES, &sizes) == SEC_E_OK,
                "Ошибка параметров TLS.");
        return digest(der);
    }
    void write(const string &message) {
        require(message.size() <= sizes.cbMaximumMessage, "Слишком большое сообщение.");
        string record(sizes.cbHeader + message.size() + sizes.cbTrailer, 0);
        memcpy(record.data() + sizes.cbHeader, message.data(), message.size());
        SecBuffer b[4] = {
            {sizes.cbHeader, SECBUFFER_STREAM_HEADER, record.data()},
            {ULONG(message.size()), SECBUFFER_DATA, record.data() + sizes.cbHeader},
            {sizes.cbTrailer, SECBUFFER_STREAM_TRAILER, record.data() + sizes.cbHeader + message.size()},
            {}};
        SecBufferDesc d{SECBUFFER_VERSION, 4, b};
        require(EncryptMessage(&context, 0, &d, 0) == SEC_E_OK, "Ошибка шифрования TLS.");
        write_bytes(record.data(), b[0].cbBuffer + b[1].cbBuffer + b[2].cbBuffer);
    }
    void receive(const std::function<void(J)> &emit) {
        WSAPOLLFD fd{sock, POLLRDNORM, 0};
        int ready = WSAPoll(&fd, 1, wire.empty() ? 5 : 0);
        require(ready >= 0, "Ошибка сокета.");
        if (ready)
            read_more();
        while (!wire.empty()) {
            SecBuffer b[4] = {{ULONG(wire.size()), SECBUFFER_DATA, wire.data()}, {}, {}, {}};
            SecBufferDesc d{SECBUFFER_VERSION, 4, b};
            auto rc = DecryptMessage(&context, &d, 0, nullptr);
            if (rc == SEC_E_INCOMPLETE_MESSAGE) {
                if (!ready)
                    Sleep(2);
                return;
            }
            require(rc == SEC_E_OK, "Соединение TLS закрыто.");
            for (auto &block : b)
                if (block.BufferType == SECBUFFER_DATA)
                    lines.append((char *)block.pvBuffer, block.cbBuffer);
            keep_extra(b, 4);
            for (size_t e; (e = lines.find('\n')) != string::npos;) {
                require(e <= 32768, "Слишком длинное сообщение сервера.");
                emit(parse(lines.substr(0, e)));
                lines.erase(0, e + 1);
            }
            require(lines.size() <= 32768, "Слишком длинное сообщение сервера.");
        }
    }
};

class Connection {
    std::thread worker;
    std::mutex lock;
    std::deque<string> pending;

public:
    std::atomic<bool> stop{false};
    std::function<void(J)> emit;
    ~Connection() {
        stop = true;
        if (worker.joinable())
            worker.join();
    }
    void join() {
        stop = true;
        if (worker.joinable())
            worker.join();
    }
    void send(J packet) {
        std::lock_guard guard(lock);
        if (pending.size() < 256)
            pending.push_back(packet.dump() + "\n");
    }
    void start(Endpoint ep, Obj hello, fs::path runtime) {
        if (worker.joinable())
            worker.join();
        {
            std::lock_guard guard(lock);
            pending.clear();
        }
        stop = false;
        worker = std::thread([this, ep, hello = std::move(hello), runtime]() mutable {
            string error;
            try {
                hello["assets"] = asset_id(runtime);
                Transport wire;
                string fingerprint = wire.open(ep, stop);
                auto key = ep.key(), pin = pref(key);
                require(pin.empty() || pin == wide(fingerprint),
                            "Отпечаток сервера изменился. Сверьте адрес и сертификат с администратором.");
                wire.write(J(hello).dump() + "\n");
                hello.clear();
                auto last = GetTickCount64();
                using Clock = std::chrono::steady_clock;
                Clock::time_point sentAt{}, nextPing{};
                bool authenticated = false, awaitingPong = false;
                int sequence = 0;
                while (!stop) {
                    std::deque<string> send;
                    {
                        std::lock_guard guard(lock);
                        send.swap(pending);
                    }
                    for (auto &s : send)
                        wire.write(s);
                    auto now = Clock::now();
                    if (authenticated && awaitingPong && now - sentAt >= std::chrono::seconds(6)) {
                        awaitingPong = false;
                        emit(Obj{{"_event","latency"}, {"ms",-1}});
                    }
                    if (authenticated && !awaitingPong && now >= nextPing) {
                        sequence = sequence == INT_MAX ? 1 : sequence + 1;
                        auto probe = J(Obj{{"type","ping"},{"seq",sequence}}).dump() + "\n";
                        sentAt = Clock::now();
                        wire.write(probe);
                        nextPing = sentAt + std::chrono::seconds(3);
                        awaitingPong = true;
                    }
                    wire.receive([&](J p) {
                        require(p["_event"].is_null() && p["type"].is_string(), "Неизвестный ответ сервера.");
                        last = GetTickCount64();
                        if (!authenticated && p["type"].string_value() == "welcome") {
                            if (pin.empty()) pref(key, wide(fingerprint));
                            authenticated = true;
                        }
                        if (p["type"].string_value() == "pong") {
                            if (awaitingPong && p["seq"].int_value() == sequence) {
                                auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now()-sentAt);
                                awaitingPong = false;
                                emit(Obj{{"_event","latency"}, {"ms",int(ms.count())}});
                            }
                            return;
                        }
                        emit(std::move(p));
                    });
                    require(GetTickCount64() - last < 50000, "Сервер перестал отвечать.");
                }
            } catch (const std::exception &e) {
                if (!stop)
                    error = e.what();
            }
            emit(Obj{{"_event", "closed"}, {"message", error}});
        });
    }
};
