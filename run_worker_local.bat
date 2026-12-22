@echo off
if exist "C:\msys64\ucrt64\bin" set PATH=C:\msys64\ucrt64\bin;%PATH%
cd /d "%~dp0worker-cpp"
if not exist build\worker.exe (
  echo worker.exe not found - build it first:
  echo   mkdir build
  echo   g++ -std=c++17 -O2 -Wall -Iinclude src\main.cpp -o build\worker.exe -lcurl -lws2_32
  pause
  exit /b 1
)
build\worker.exe --master 127.0.0.1:9000 --id w1 --threads 4
pause
