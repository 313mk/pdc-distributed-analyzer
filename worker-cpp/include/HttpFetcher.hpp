#pragma once
#include <curl/curl.h>
#include <fstream>
#include <stdexcept>
#include <string>

class HttpFetcher {
public:
    explicit HttpFetcher(const std::string& caBundle = "") {
        handle_ = curl_easy_init();
        if (handle_ == nullptr) throw std::runtime_error("curl_easy_init failed");
        curl_easy_setopt(handle_, CURLOPT_NOSIGNAL, 1L);
        curl_easy_setopt(handle_, CURLOPT_FOLLOWLOCATION, 1L);
        curl_easy_setopt(handle_, CURLOPT_TIMEOUT, 15L);
        curl_easy_setopt(handle_, CURLOPT_CONNECTTIMEOUT, 5L);
        curl_easy_setopt(handle_, CURLOPT_USERAGENT, "pdc-analyzer/1.0");
        curl_easy_setopt(handle_, CURLOPT_WRITEFUNCTION, writeCallback);
        std::string ca = caBundle.empty() ? detectCaBundle() : caBundle;
        if (!ca.empty()) curl_easy_setopt(handle_, CURLOPT_CAINFO, ca.c_str());
    }

    ~HttpFetcher() {
        if (handle_ != nullptr) curl_easy_cleanup(handle_);
    }

    HttpFetcher(const HttpFetcher&) = delete;
    HttpFetcher& operator=(const HttpFetcher&) = delete;

    std::string fetch(const std::string& url, long& httpCode, double& elapsedMs) {
        std::string body;
        curl_easy_setopt(handle_, CURLOPT_WRITEDATA, &body);
        curl_easy_setopt(handle_, CURLOPT_URL, url.c_str());
        CURLcode rc = curl_easy_perform(handle_);
        if (rc != CURLE_OK) throw std::runtime_error(curl_easy_strerror(rc));
        double totalTimeSec = 0.0;
        curl_easy_getinfo(handle_, CURLINFO_RESPONSE_CODE, &httpCode);
        curl_easy_getinfo(handle_, CURLINFO_TOTAL_TIME, &totalTimeSec);
        elapsedMs = totalTimeSec * 1000.0;
        return body;
    }

private:
    static std::string detectCaBundle() {
        for (const char* name : {"curl-ca-bundle.crt", "ca-bundle.crt"}) {
            std::ifstream probe(name);
            if (probe.good()) return name;
        }
        return "";
    }

    static std::size_t writeCallback(char* ptr, std::size_t size, std::size_t nmemb, void* userdata) {
        auto* out = static_cast<std::string*>(userdata);
        out->append(ptr, size * nmemb);
        return size * nmemb;
    }

    CURL* handle_ = nullptr;
};
