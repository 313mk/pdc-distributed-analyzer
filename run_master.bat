@echo off
cd /d %~dp0
javac -encoding UTF-8 master-java\*.java
if errorlevel 1 (
  echo master compile failed - check JDK installation
  pause
  exit /b 1
)
start "mock-web-server" cmd /k "cd /d %~dp0benchmark-tools && python mock_web_server.py"
start "java-master" cmd /k "cd /d %~dp0 && java -cp master-java MasterServer --pages 1000 --batch-size 100"
echo master + mock server starting in separate windows
echo dashboard: http://localhost:8080
pause
