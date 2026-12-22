#pragma once
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>

// Per-host token bucket that keeps real-world crawling polite: at most
// `rate` requests per second to the same host with a small burst allowance.
// acquire() blocks the calling (producer) thread until that host's next
// token, so consumers keep working on already-fetched pages meanwhile.
// Buckets refill lazily on access (no background timer thread needed).
class RateLimiter {
public:
    RateLimiter(double requestsPerSec, double burst)
        : rate_(requestsPerSec), burst_(burst) {}

    void acquire(const std::string& url) {
        std::string host = hostOf(url);
        std::chrono::steady_clock::time_point now = std::chrono::steady_clock::now();
        double waitMs = 0.0;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            Bucket& bucket = buckets_.try_emplace(host, burst_, seconds(now)).first->second;
            refill(bucket, now);
            if (bucket.tokens >= 1.0) {
                bucket.tokens -= 1.0;
            } else {
                waitMs = (1.0 - bucket.tokens) / rate_ * 1000.0;
            }
        }
        if (waitMs > 0.0) {
            std::this_thread::sleep_for(
                std::chrono::milliseconds(static_cast<long long>(waitMs) + 1));
            std::lock_guard<std::mutex> lock(mutex_);
            Bucket& bucket = buckets_[host];
            refill(bucket, std::chrono::steady_clock::now());
            bucket.tokens -= 1.0;  // reserve the token; may dip slightly negative
            throttledRequests_++;
            totalWaitMs_ += static_cast<long long>(waitMs);
        }
    }

    bool enabled() const { return rate_ > 0.0; }
    long long throttledRequests() const { return throttledRequests_.load(); }
    long long waitedMs() const { return totalWaitMs_.load(); }

    // host[:port] of a url, lowercased, userinfo stripped - the politeness key
    static std::string hostOf(const std::string& url) {
        std::size_t scheme = url.find("://");
        std::size_t start = (scheme == std::string::npos) ? 0 : scheme + 3;
        std::size_t end = url.find('/', start);
        std::string authority = (end == std::string::npos)
            ? url.substr(start) : url.substr(start, end - start);
        std::size_t at = authority.rfind('@');
        if (at != std::string::npos) authority = authority.substr(at + 1);
        if (!authority.empty() && authority.front() == '[') {  // ipv6 literal
            std::size_t close = authority.find(']');
            return authority.substr(0, close == std::string::npos
                                            ? std::string::npos : close + 1);
        }
        std::size_t colon = authority.rfind(':');
        if (colon != std::string::npos) authority = authority.substr(0, colon);
        for (char& c : authority) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        return authority;
    }

private:
    struct Bucket {
        Bucket() : tokens(0.0), lastRefillSec(0.0) {}
        Bucket(double tokens_, double lastRefillSec_)
            : tokens(tokens_), lastRefillSec(lastRefillSec_) {}
        double tokens;
        double lastRefillSec;
    };

    static double seconds(const std::chrono::steady_clock::time_point& t) {
        return std::chrono::duration<double>(t.time_since_epoch()).count();
    }

    void refill(Bucket& bucket, const std::chrono::steady_clock::time_point& now) {
        double nowSec = seconds(now);
        bucket.tokens = std::min(burst_, bucket.tokens + (nowSec - bucket.lastRefillSec) * rate_);
        bucket.lastRefillSec = nowSec;
    }

    std::mutex mutex_;
    std::unordered_map<std::string, Bucket> buckets_;
    double rate_;
    double burst_;
    std::atomic<long long> throttledRequests_{0};
    std::atomic<long long> totalWaitMs_{0};
};
