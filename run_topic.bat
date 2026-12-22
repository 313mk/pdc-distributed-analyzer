@echo off
setlocal
if "%~1"=="" (
    echo usage: run_topic.bat "artificial intelligence" [limit]
    exit /b 1
)
set "TOPIC=%~1"
set "LIMIT=%~2"
if "%LIMIT%"=="" set "LIMIT=40"
python scripts\build_seeds.py --topic "%TOPIC%" --limit %LIMIT%
if errorlevel 1 exit /b 1
java -cp master-java MasterServer --urls data\topic_urls.txt --batch-size 4