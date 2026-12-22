#pragma once
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <csignal>
#include <netdb.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include <cstring>
#include <mutex>
#include <stdexcept>
#include <string>

class TcpSocket {
public:
    TcpSocket() {
        std::call_once(startupFlag, initialize);
    }

    ~TcpSocket() {
        close();
    }

    TcpSocket(const TcpSocket&) = delete;
    TcpSocket& operator=(const TcpSocket&) = delete;

    void connect(const std::string& host, int port) {
        addrinfo hints;
        std::memset(&hints, 0, sizeof(hints));
        hints.ai_family = AF_INET;
        hints.ai_socktype = SOCK_STREAM;
        addrinfo* result = nullptr;
        std::string portStr = std::to_string(port);
        if (getaddrinfo(host.c_str(), portStr.c_str(), &hints, &result) != 0 || result == nullptr) {
            throw std::runtime_error("cannot resolve host " + host);
        }
        bool connected = false;
        for (addrinfo* p = result; p != nullptr; p = p->ai_next) {
            sock_ = ::socket(p->ai_family, p->ai_socktype, p->ai_protocol);
            if (sock_ == kInvalid) continue;
            if (::connect(sock_, p->ai_addr, static_cast<int>(p->ai_addrlen)) == 0) {
                connected = true;
                break;
            }
            closeHandle();
        }
        freeaddrinfo(result);
        if (!connected) throw std::runtime_error("cannot connect to " + host + ":" + portStr);
    }

    bool readLine(std::string& line, int timeoutSec) {
        line.clear();
        for (;;) {
            std::size_t newline = buffer_.find('\n');
            if (newline != std::string::npos) {
                line = buffer_.substr(0, newline);
                buffer_.erase(0, newline + 1);
                if (!line.empty() && line.back() == '\r') line.pop_back();
                return true;
            }
            fd_set readSet;
            FD_ZERO(&readSet);
            FD_SET(sock_, &readSet);
            timeval tv;
            tv.tv_sec = timeoutSec;
            tv.tv_usec = 0;
            int ready;
#ifdef _WIN32
            ready = select(0, &readSet, nullptr, nullptr, &tv);
#else
            ready = select(sock_ + 1, &readSet, nullptr, nullptr, &tv);
#endif
            if (ready <= 0) return false;
            char chunk[4096];
#ifdef _WIN32
            int received = recv(sock_, chunk, sizeof(chunk), 0);
#else
            ssize_t received = recv(sock_, chunk, sizeof(chunk), 0);
#endif
            if (received <= 0) return false;
            buffer_.append(chunk, chunk + received);
        }
    }

    void writeLine(const std::string& data) {
        std::string out = data;
        out.push_back('\n');
        const char* cursor = out.data();
        std::size_t remaining = out.size();
        while (remaining > 0) {
#ifdef _WIN32
            int sent = send(sock_, cursor, static_cast<int>(remaining), 0);
#else
            ssize_t sent = send(sock_, cursor, remaining, 0);
#endif
            if (sent <= 0) throw std::runtime_error("send failed");
            cursor += sent;
            remaining -= static_cast<std::size_t>(sent);
        }
    }

    void close() {
        if (sock_ != kInvalid) {
            closeHandle();
            sock_ = kInvalid;
        }
    }

private:
    static void initialize() {
#ifdef _WIN32
        WSADATA data;
        if (WSAStartup(MAKEWORD(2, 2), &data) != 0) throw std::runtime_error("WSAStartup failed");
#else
        // A dead master must surface as a send() error (EPIPE), not terminate
        // the whole worker, so the reconnect loop can recover.
        signal(SIGPIPE, SIG_IGN);
#endif
    }

    void closeHandle() {
#ifdef _WIN32
        closesocket(sock_);
#else
        ::close(sock_);
#endif
    }

#ifdef _WIN32
    using Handle = SOCKET;
    static constexpr Handle kInvalid = INVALID_SOCKET;
#else
    using Handle = int;
    static constexpr Handle kInvalid = -1;
#endif

    inline static std::once_flag startupFlag;
    Handle sock_ = kInvalid;
    std::string buffer_;
};
