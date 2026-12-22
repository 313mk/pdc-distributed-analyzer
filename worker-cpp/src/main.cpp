#include <atomic>
#include <curl/curl.h>
#include <iomanip>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include "ClusterWorker.hpp"
#include "SentimentAnalyzer.hpp"
#include "WorkerConfig.hpp"
#include "WorkerPipeline.hpp"

int runStandalone(const Config& config) {
    std::vector<std::string> urls;
    try {
        if (!config.urlsFile.empty()) {
            urls = loadUrlList(config.urlsFile);
        } else {
            urls.reserve(static_cast<std::size_t>(config.pages));
            for (int i = 0; i < config.pages; ++i) {
                urls.push_back(config.baseUrl + "/page/" + std::to_string(i));
            }
        }
    } catch (const std::exception& e) {
        std::cerr << "[worker] " << e.what() << "\n";
        return 1;
    }
    if (urls.empty()) {
        std::cerr << "[worker] no urls to process\n";
        return 1;
    }

    SentimentAnalyzer* analyzer = nullptr;
    try {
        analyzer = new SentimentAnalyzer(config.lexiconDir + "/positive-words.txt",
                                         config.lexiconDir + "/negative-words.txt");
    } catch (const std::exception& e) {
        std::cerr << "[worker] " << e.what() << " (run this program from the worker-cpp directory)\n";
        return 2;
    }

    std::cout << "[worker] mode=standalone pages=" << urls.size() << " threads=" << config.threads << "\n";
    if (!config.urlsFile.empty()) std::cout << "[worker] url list: " << config.urlsFile << "\n";
    std::cout << "[worker] lexicon loaded: " << analyzer->positiveCount() << " positive / "
              << analyzer->negativeCount() << " negative words\n";
    RateLimiter limiter(config.rateLimit, 5.0);
    RateLimiter* limiterPtr = limiter.enabled() ? &limiter : nullptr;
    if (limiterPtr != nullptr) {
        std::cout << "[worker] rate limit: " << config.rateLimit << " req/s per host (burst 5)\n";
    }
    std::cout << "[worker] starting pipeline\n";

    SafeQueue<FetchItem> queue(config.queueCapacity);
    std::atomic<long> failedPages{0};
    std::vector<std::string> failedUrls;
    std::vector<ThreadAggregate> locals(static_cast<std::size_t>(config.threads));

    auto start = Clock::now();
    std::thread producer(producerLoop, std::cref(urls), std::cref(config.caInfo), std::ref(queue),
                         std::ref(failedPages), std::ref(failedUrls), limiterPtr);
    std::vector<std::thread> consumers;
    consumers.reserve(static_cast<std::size_t>(config.threads));
    for (int t = 0; t < config.threads; ++t) {
        consumers.emplace_back(consumerLoop, t, std::ref(queue), std::cref(*analyzer),
                               std::ref(locals[static_cast<std::size_t>(t)]), nullptr);
    }
    producer.join();
    for (auto& consumer : consumers) consumer.join();
    double elapsedMs = std::chrono::duration<double, std::milli>(Clock::now() - start).count();

    ThreadAggregate total = mergeAggregates(locals);
    double throughput = (elapsedMs > 0.0)
        ? (static_cast<double>(total.pages) * 1000.0 / elapsedMs) : 0.0;

    std::cout << std::fixed << std::setprecision(2);
    std::cout << "[worker] done in " << elapsedMs << " ms\n";
    std::cout << "[worker] fetched=" << total.pages << " failed=" << failedPages.load() << "\n";
    if (!failedUrls.empty()) {
        std::cout << "[worker] failed urls (first 5):\n";
        for (std::size_t i = 0; i < failedUrls.size() && i < 5; ++i) {
            std::cout << "[worker]   " << failedUrls[i] << "\n";
        }
    }
    std::cout << "[worker] words=" << total.words
              << " positive_words=" << total.positiveWords
              << " negative_words=" << total.negativeWords << "\n";
    std::cout << "[worker] pages positive=" << total.positivePages
              << " negative=" << total.negativePages
              << " neutral=" << total.neutralPages << "\n";
    std::cout << "[worker] throughput=" << throughput << " pages/s\n";
    for (int t = 0; t < config.threads; ++t) {
        std::cout << "[worker] thread " << t << " processed "
                  << locals[static_cast<std::size_t>(t)].pages << " pages\n";
    }
    if (total.pages > 0) {
        std::cout << "[worker] avg fetch=" << total.fetchMs / static_cast<double>(total.pages)
                  << " ms | avg analyze=" << total.analyzeMs / static_cast<double>(total.pages) << " ms\n";
    }
    if (limiterPtr != nullptr && limiter.throttledRequests() > 0) {
        std::cout << "[worker] rate limiter: " << limiter.throttledRequests()
                  << " throttled requests, " << limiter.waitedMs() << " ms total wait\n";
    }
    if (writeCsv(config.csvPath, total.rows)) {
        std::cout << "[worker] csv written: " << config.csvPath << "\n";
    } else {
        std::cout << "[worker] csv FAILED to open: " << config.csvPath << "\n";
    }

    delete analyzer;
    return 0;
}

int main(int argc, char** argv) {
    Config config = parseArgs(argc, argv);
    curl_global_init(CURL_GLOBAL_ALL);
    int exitCode = 0;
    if (!config.master.empty()) {
        exitCode = runClusterWorker(config);
    } else {
        exitCode = runStandalone(config);
    }
    curl_global_cleanup();
    return exitCode;
}
