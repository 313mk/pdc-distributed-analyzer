#pragma once
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

struct Config {
    std::string baseUrl = "http://127.0.0.1:8000";
    std::string lexiconDir = "lexicon";
    std::string csvPath = "../results/worker_run.csv";
    std::string urlsFile;
    std::string caInfo;
    std::string master;
    std::string workerId = "w1";
    int pages = 100;
    int threads = 4;
    int batchRequest = 100;
    std::size_t queueCapacity = 256;
    double rateLimit = 0.0;
};

void printUsage() {
    std::cout << "usage: worker [--master HOST:PORT] [--id NAME] [--base URL] [--pages N] [--urls FILE]\n"
                 "              [--threads N] [--batch-size N] [--lexicon-dir DIR] [--csv PATH] [--ca FILE]\n"
                 "              [--queue-capacity N] [--rate-limit RATE]\n";
}

Config parseArgs(int argc, char** argv) {
    Config config;
    bool csvSet = false;
    for (int i = 1; i < argc; i += 2) {
        if (i + 1 >= argc) {
            printUsage();
            std::exit(1);
        }
        std::string flag = argv[i];
        std::string value = argv[i + 1];
        try {
            if (flag == "--base") config.baseUrl = value;
            else if (flag == "--pages") config.pages = std::stoi(value);
            else if (flag == "--threads") config.threads = std::stoi(value);
            else if (flag == "--lexicon-dir") config.lexiconDir = value;
            else if (flag == "--csv") { config.csvPath = value; csvSet = true; }
            else if (flag == "--queue-capacity") config.queueCapacity = static_cast<std::size_t>(std::stoul(value));
            else if (flag == "--urls") config.urlsFile = value;
            else if (flag == "--ca") config.caInfo = value;
            else if (flag == "--master") config.master = value;
            else if (flag == "--id") config.workerId = value;
            else if (flag == "--batch-size") config.batchRequest = std::stoi(value);
            else if (flag == "--rate-limit") config.rateLimit = std::stod(value);
            else {
                printUsage();
                std::exit(1);
            }
        } catch (const std::exception&) {
            printUsage();
            std::exit(1);
        }
    }
    if (config.pages < 1 || config.threads < 1 || config.queueCapacity < 1 || config.batchRequest < 1
            || config.rateLimit < 0.0) {
        printUsage();
        std::exit(1);
    }
    if (!config.master.empty() && !csvSet) config.csvPath = "results/" + config.workerId + "_run.csv";
    return config;
}

std::string trimCopy(const std::string& text) {
    const char* whitespace = " \t\r\n";
    std::size_t start = text.find_first_not_of(whitespace);
    if (start == std::string::npos) return "";
    std::size_t end = text.find_last_not_of(whitespace);
    return text.substr(start, end - start + 1);
}

std::vector<std::string> loadUrlList(const std::string& path) {
    std::vector<std::string> urls;
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open url list: " + path);
    std::string line;
    while (std::getline(in, line)) {
        std::string url = trimCopy(line);
        if (!url.empty() && url[0] != '#') urls.push_back(url);
    }
    return urls;
}
