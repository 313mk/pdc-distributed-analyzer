#pragma once
#include <algorithm>
#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <string>
#include <vector>

#include "HttpFetcher.hpp"
#include "HtmlStripper.hpp"
#include "RateLimiter.hpp"
#include "SafeQueue.hpp"
#include "SentimentAnalyzer.hpp"

using Clock = std::chrono::steady_clock;

struct FetchItem {
    int pageId = 0;
    std::string url;
    std::string html;
    double fetchMs = 0.0;
};

struct ResultRow {
    int pageId = 0;
    int threadId = 0;
    std::string url;
    int words = 0;
    int positive = 0;
    int negative = 0;
    int score = 0;
    std::string label;
    double fetchMs = 0.0;
    double analyzeMs = 0.0;
};

struct ThreadAggregate {
    long pages = 0;
    long words = 0;
    long positiveWords = 0;
    long negativeWords = 0;
    long positivePages = 0;
    long negativePages = 0;
    long neutralPages = 0;
    double fetchMs = 0.0;
    double analyzeMs = 0.0;
    std::vector<ResultRow> rows;
};

void producerLoop(const std::vector<std::string>& urls, const std::string& caBundle,
                  SafeQueue<FetchItem>& queue, std::atomic<long>& failedPages,
                  std::vector<std::string>& failedUrls, RateLimiter* limiter = nullptr) {
    HttpFetcher fetcher(caBundle);
    for (std::size_t i = 0; i < urls.size(); ++i) {
        if (limiter != nullptr) limiter->acquire(urls[i]);  // one token per page, not per retry
        FetchItem item;
        item.pageId = static_cast<int>(i);
        item.url = urls[i];
        bool ok = false;
        for (int attempt = 0; attempt < 2 && !ok; ++attempt) {
            try {
                long httpCode = 0;
                double elapsedMs = 0.0;
                item.html = fetcher.fetch(item.url, httpCode, elapsedMs);
                item.fetchMs = elapsedMs;
                ok = (httpCode == 200);
            } catch (const std::exception&) {
                ok = false;
            }
        }
        if (ok) queue.push(std::move(item));
        else {
            ++failedPages;
            failedUrls.push_back(item.url);
        }
    }
    queue.close();
}

void consumerLoop(int threadId, SafeQueue<FetchItem>& queue, const SentimentAnalyzer& analyzer,
                  ThreadAggregate& local, std::atomic<long>* busy) {
    while (true) {
        FetchItem item;
        if (!queue.pop(item)) break;
        if (busy != nullptr) ++(*busy);
        auto t0 = Clock::now();
        std::string text = HtmlStripper::strip(item.html);
        SentimentResult sentiment = analyzer.analyze(text);
        auto t1 = Clock::now();
        double analyzeMs = std::chrono::duration<double, std::milli>(t1 - t0).count();

        ++local.pages;
        local.words += sentiment.words;
        local.positiveWords += sentiment.positive;
        local.negativeWords += sentiment.negative;
        local.fetchMs += item.fetchMs;
        local.analyzeMs += analyzeMs;
        if (sentiment.label == "positive") ++local.positivePages;
        else if (sentiment.label == "negative") ++local.negativePages;
        else ++local.neutralPages;

        ResultRow row;
        row.pageId = item.pageId;
        row.threadId = threadId;
        row.url = item.url;
        row.words = sentiment.words;
        row.positive = sentiment.positive;
        row.negative = sentiment.negative;
        row.score = sentiment.score;
        row.label = sentiment.label;
        row.fetchMs = item.fetchMs;
        row.analyzeMs = analyzeMs;
        local.rows.push_back(std::move(row));
        if (busy != nullptr) --(*busy);
    }
}

ThreadAggregate mergeAggregates(const std::vector<ThreadAggregate>& locals) {
    ThreadAggregate total;
    for (const auto& local : locals) {
        total.pages += local.pages;
        total.words += local.words;
        total.positiveWords += local.positiveWords;
        total.negativeWords += local.negativeWords;
        total.positivePages += local.positivePages;
        total.negativePages += local.negativePages;
        total.neutralPages += local.neutralPages;
        total.fetchMs += local.fetchMs;
        total.analyzeMs += local.analyzeMs;
        total.rows.insert(total.rows.end(), local.rows.begin(), local.rows.end());
    }
    return total;
}

bool ensureCsvDir(const std::string& path) {
    try {
        std::filesystem::path parent = std::filesystem::path(path).parent_path();
        if (!parent.empty() && !std::filesystem::exists(parent)) {
            std::filesystem::create_directories(parent);
        }
        return true;
    } catch (const std::filesystem::filesystem_error&) {
        return false;
    }
}

bool writeCsv(const std::string& path, const std::vector<ResultRow>& rows) {
    if (!ensureCsvDir(path)) return false;
    std::vector<ResultRow> sorted = rows;
    std::sort(sorted.begin(), sorted.end(), [](const ResultRow& a, const ResultRow& b) {
        return a.pageId < b.pageId;
    });
    std::ofstream csv(path);
    if (!csv) return false;
    csv << std::fixed << std::setprecision(3);
    csv << "page_id,thread_id,url,words,positive_words,negative_words,score,label,fetch_ms,analyze_ms\n";
    for (const auto& row : sorted) {
        csv << row.pageId << ',' << row.threadId << ",\"" << row.url << "\"," << row.words << ','
            << row.positive << ',' << row.negative << ',' << row.score << ',' << row.label << ','
            << row.fetchMs << ',' << row.analyzeMs << '\n';
    }
    return true;
}
