#pragma once
#include <cctype>
#include <cstddef>
#include <string>
#include <utility>

class HtmlStripper {
public:
    static std::string strip(const std::string& html) {
        std::string text = removeBlock(html, "<script", "</script>");
        text = removeBlock(text, "<style", "</style>");
        text = removeComments(text);
        text = removeTags(text);
        return decodeEntities(text);
    }

private:
    static std::string toLower(const std::string& input) {
        std::string out = input;
        for (char& c : out) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        return out;
    }

    static std::size_t findNoCase(const std::string& haystack, const std::string& needle, std::size_t from) {
        return toLower(haystack).find(toLower(needle), from);
    }

    static std::string removeBlock(const std::string& text, const std::string& openTag, const std::string& closeTag) {
        std::string out = text;
        std::size_t pos = 0;
        while (true) {
            std::size_t start = findNoCase(out, openTag, pos);
            if (start == std::string::npos) break;
            std::size_t end = findNoCase(out, closeTag, start);
            std::size_t eraseTo = (end == std::string::npos) ? out.size() : end + closeTag.size();
            out.erase(start, eraseTo - start);
            pos = start;
        }
        return out;
    }

    static std::string removeComments(const std::string& text) {
        std::string out = text;
        std::size_t pos = 0;
        while (true) {
            std::size_t start = out.find("<!--", pos);
            if (start == std::string::npos) break;
            std::size_t end = out.find("-->", start);
            std::size_t eraseTo = (end == std::string::npos) ? out.size() : end + 3;
            out.erase(start, eraseTo - start);
            pos = start;
        }
        return out;
    }

    static std::string removeTags(const std::string& text) {
        std::string out;
        out.reserve(text.size());
        bool inTag = false;
        for (char c : text) {
            if (c == '<') {
                inTag = true;
                out += ' ';
            } else if (c == '>') {
                inTag = false;
            } else if (!inTag) {
                out += c;
            }
        }
        return out;
    }

    static std::string decodeEntities(std::string text) {
        const std::pair<const char*, const char*> table[] = {
            {"&amp;", "&"}, {"&lt;", "<"}, {"&gt;", ">"}, {"&quot;", "\""},
            {"&#39;", "'"}, {"&apos;", "'"}, {"&nbsp;", " "}
        };
        for (const auto& entry : table) {
            const std::string from = entry.first;
            const std::string to = entry.second;
            std::size_t pos = 0;
            while ((pos = text.find(from, pos)) != std::string::npos) {
                text.replace(pos, from.size(), to);
                pos += to.size();
            }
        }
        return text;
    }
};
