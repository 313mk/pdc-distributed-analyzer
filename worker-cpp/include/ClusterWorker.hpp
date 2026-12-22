#pragma once
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <iomanip>
#include <iostream>
#include <mutex>
#include <nlohmann/json.hpp>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "HtmlStripper.hpp"
#include "SafeQueue.hpp"
#include "SentimentAnalyzer.hpp"
#include "TcpSocket.hpp"
#include "WorkerConfig.hpp"
#include "WorkerPipeline.hpp"

using json = nlohmann::json;

struct BatchOutcome {
    long batchId = 0;
    ThreadAggregate aggregate;
    std::vector<std::string> failedUrls;
};

void stopHeartbeat(std::atomic<bool>& running, std::condition_variable& cv,
                   std::mutex& mutex) {
    {
        std::lock_guard<std::mutex> lock(mutex);
        running.store(false);
    }
    cv.notify_all();
}

void processBatch(const std::vector<std::string>& urls, long batchId, const Config& config,
                  const SentimentAnalyzer& analyzer, std::atomic<long>& busy,
                  RateLimiter* limiter, BatchOutcome& outcome) {
    outcome.batchId = batchId;
    SafeQueue<FetchItem> queue(urls.size() + 1);
    std::atomic<long> failedPages{0};
    std::vector<ThreadAggregate> locals(static_cast<std::size_t>(config.threads));

    std::thread producer(producerLoop, std::cref(urls), std::cref(config.caInfo), std::ref(queue),
                         std::ref(failedPages), std::ref(outcome.failedUrls), limiter);
    std::vector<std::thread> consumers;
    consumers.reserve(static_cast<std::size_t>(config.threads));
    for (int t = 0; t < config.threads; ++t) {
        consumers.emplace_back([&queue, &analyzer, &locals, &busy, t]() {
            consumerLoop(t, queue, analyzer, locals[static_cast<std::size_t>(t)], &busy);
        });
    }
    producer.join();
    for (auto& consumer : consumers) consumer.join();
    outcome.aggregate = mergeAggregates(locals);
}

bool clusterSession(const Config& config, const SentimentAnalyzer& analyzer,
                    std::vector<ResultRow>& accumulated) {
    std::size_t colon = config.master.rfind(':');
    if (colon == std::string::npos) throw std::runtime_error("--master must be HOST:PORT");
    std::string host = config.master.substr(0, colon);
    int port = std::stoi(config.master.substr(colon + 1));

    TcpSocket socket;
    socket.connect(host, port);

    unsigned cores = std::thread::hardware_concurrency();
    if (cores == 0) cores = 1;

    std::mutex sendMutex;
    socket.writeLine("REGISTER " + config.workerId + " " + std::to_string(cores));
    std::string line;
    if (!socket.readLine(line, 10) || line.rfind("WELCOME", 0) != 0) {
        throw std::runtime_error("master did not send WELCOME");
    }
    std::cout << "[worker] connected to master " << config.master << " as " << config.workerId
              << " (cores=" << cores << ")\n";

    std::atomic<bool> heartbeatRunning{true};
    std::atomic<long> busy{0};
    std::condition_variable heartbeatCv;
    std::mutex heartbeatMutex;

    RateLimiter limiter(config.rateLimit, 5.0);
    RateLimiter* limiterPtr = limiter.enabled() ? &limiter : nullptr;
    if (limiterPtr != nullptr) {
        std::cout << "[worker] rate limit: " << config.rateLimit << " req/s per host (burst 5)\n";
    }

    std::thread heartbeat([&]() {
        while (true) {
            // interruptible wait: exit immediately on shutdown instead of
            // after the next 3 s tick (used to stall process exit by ~3 s)
            std::unique_lock<std::mutex> lock(heartbeatMutex);
            heartbeatCv.wait_for(lock, std::chrono::seconds(3),
                                 [&] { return !heartbeatRunning.load(); });
            if (!heartbeatRunning.load()) break;
            double load = static_cast<double>(busy.load()) / static_cast<double>(config.threads);
            std::ostringstream message;
            message << std::fixed << std::setprecision(2)
                    << "HEARTBEAT " << config.workerId << " " << load;
            try {
                std::lock_guard<std::mutex> lock(sendMutex);
                socket.writeLine(message.str());
            } catch (const std::exception&) {
                break;
            }
        }
    });

    bool completed = false;
    try {
        while (true) {
            {
                std::lock_guard<std::mutex> lock(sendMutex);
                socket.writeLine("REQUEST_WORK " + config.workerId + " " + std::to_string(config.batchRequest));
            }
            if (!socket.readLine(line, 15)) throw std::runtime_error("no reply to REQUEST_WORK");
            std::istringstream fields(line);
            std::string command, workerToken, batchToken, countToken;
            fields >> command;
            if (command == "DONE") {
                completed = true;
                break;
            }
            if (command != "ASSIGN") throw std::runtime_error("unexpected reply: " + line);
            fields >> workerToken >> batchToken >> countToken;
            std::string jsonPart;
            std::getline(fields, jsonPart);
            jsonPart = trimCopy(jsonPart);
            int count = std::stoi(countToken);
            if (count <= 0) {
                std::this_thread::sleep_for(std::chrono::milliseconds(1000));
                continue;
            }
            long batchId = std::stol(batchToken);
            std::vector<std::string> urls = json::parse(jsonPart).get<std::vector<std::string>>();

            BatchOutcome outcome;
            processBatch(urls, batchId, config, analyzer, busy, limiterPtr, outcome);

            json payload;
            payload["batch_id"] = batchId;
            json results = json::array();
            for (const auto& row : outcome.aggregate.rows) {
                results.push_back({
                    {"url", row.url}, {"words", row.words}, {"positive", row.positive},
                    {"negative", row.negative}, {"score", row.score}, {"label", row.label}
                });
            }
            payload["results"] = results;
            payload["failed"] = outcome.failedUrls;

            {
                std::lock_guard<std::mutex> lock(sendMutex);
                socket.writeLine("SUBMIT_RESULT " + config.workerId + " " + std::to_string(batchId)
                                 + " " + payload.dump());
            }
            if (!socket.readLine(line, 15) || line.rfind("ACK " + std::to_string(batchId), 0) != 0) {
                throw std::runtime_error("no ACK for batch " + std::to_string(batchId));
            }
            accumulated.insert(accumulated.end(), outcome.aggregate.rows.begin(),
                               outcome.aggregate.rows.end());
            if (writeCsv(config.csvPath, accumulated)) {
                std::cout << "[worker] batch " << batchId << " done (" << outcome.aggregate.pages
                          << " ok, " << outcome.failedUrls.size() << " failed) | total "
                          << accumulated.size() << " pages | csv updated\n";
                for (std::size_t i = 0; i < outcome.failedUrls.size() && i < 3; ++i) {
                    std::cout << "[worker] failed: " << outcome.failedUrls[i] << "\n";
                }
            }
        }
    } catch (...) {
        stopHeartbeat(heartbeatRunning, heartbeatCv, heartbeatMutex);
        heartbeat.join();
        throw;
    }
    stopHeartbeat(heartbeatRunning, heartbeatCv, heartbeatMutex);
    heartbeat.join();
    if (limiter.enabled() && limiter.throttledRequests() > 0) {
        std::cout << "[worker] rate limiter: " << limiter.throttledRequests()
                  << " throttled requests, " << limiter.waitedMs() << " ms total wait\n";
    }
    socket.close();
    return completed;
}

int runClusterWorker(const Config& config) {
    SentimentAnalyzer* analyzer = nullptr;
    try {
        analyzer = new SentimentAnalyzer(config.lexiconDir + "/positive-words.txt",
                                         config.lexiconDir + "/negative-words.txt");
    } catch (const std::exception& e) {
        std::cerr << "[worker] " << e.what()
                  << " (run this program from the worker-cpp or worker package directory)\n";
        return 2;
    }

    std::vector<ResultRow> accumulated;
    for (int attempt = 1; attempt <= 10; ++attempt) {
        try {
            if (clusterSession(config, *analyzer, accumulated)) {
                writeCsv(config.csvPath, accumulated);
                double fetchSum = 0.0, analyzeSum = 0.0;
                for (const auto& row : accumulated) {
                    fetchSum += row.fetchMs;
                    analyzeSum += row.analyzeMs;
                }
                if (!accumulated.empty()) {
                    std::cout << std::fixed << std::setprecision(2);
                    std::cout << "[worker] avg fetch=" << fetchSum / accumulated.size()
                              << " ms | avg analyze=" << analyzeSum / accumulated.size() << " ms\n";
                }
                std::cout << "[worker] all work complete, " << accumulated.size()
                          << " pages analyzed | csv: " << config.csvPath << "\n";
                delete analyzer;
                return 0;
            }
        } catch (const std::exception& e) {
            std::cout << "[worker] connection problem: " << e.what()
                      << " | retry " << attempt << "/10 in 3s\n";
        }
        std::this_thread::sleep_for(std::chrono::seconds(3));
    }
    writeCsv(config.csvPath, accumulated);
    std::cout << "[worker] giving up after 10 attempts, " << accumulated.size()
              << " pages saved to csv\n";
    delete analyzer;
    return 1;
}
