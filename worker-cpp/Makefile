CXX := g++
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra -pthread
INCLUDES := -Iinclude
BUILD_DIR := build
TARGET := $(BUILD_DIR)/worker
HEADERS := include/SafeQueue.hpp include/HttpFetcher.hpp include/HtmlStripper.hpp include/SentimentAnalyzer.hpp

all: $(TARGET)

$(TARGET): src/main.cpp $(HEADERS)
	$(CXX) $(CXXFLAGS) $(INCLUDES) src/main.cpp -o $(TARGET) -lcurl

run: $(TARGET)
	$(TARGET)

clean:
	rm -rf $(BUILD_DIR)

.PHONY: all run clean
