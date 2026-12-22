#pragma once
#include <cctype>
#include <fstream>
#include <stdexcept>
#include <string>
#include <unordered_set>

struct SentimentResult {
    int words = 0;
    int positive = 0;
    int negative = 0;
    int score = 0;
    std::string label;
};

class SentimentAnalyzer {
public:
    SentimentAnalyzer(const std::string& positivePath, const std::string& negativePath) {
        loadWords(positivePath, positive_);
        loadWords(negativePath, negative_);
    }

    std::size_t positiveCount() const { return positive_.size(); }
    std::size_t negativeCount() const { return negative_.size(); }

    SentimentResult analyze(const std::string& text) const {
        SentimentResult result;
        std::string token;
        for (char c : text) {
            if (std::isalpha(static_cast<unsigned char>(c)) || c == '\'') {
                token.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
            } else if (!token.empty()) {
                countToken(token, result);
                token.clear();
            }
        }
        if (!token.empty()) countToken(token, result);
        result.score = result.positive - result.negative;
        if (result.score > 0) result.label = "positive";
        else if (result.score < 0) result.label = "negative";
        else result.label = "neutral";
        return result;
    }

private:
    std::unordered_set<std::string> positive_;
    std::unordered_set<std::string> negative_;

    static void loadWords(const std::string& path, std::unordered_set<std::string>& set) {
        std::ifstream in(path);
        if (!in) throw std::runtime_error("cannot open lexicon file: " + path);
        std::string word;
        while (std::getline(in, word)) {
            if (!word.empty()) set.insert(word);
        }
    }

    void countToken(const std::string& token, SentimentResult& result) const {
        ++result.words;
        if (positive_.count(token) > 0) ++result.positive;
        else if (negative_.count(token) > 0) ++result.negative;
    }
};
