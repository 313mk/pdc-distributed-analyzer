@echo off
cd /d "%~dp0"
if "%~1"=="" (
  echo usage: run_worker.bat MASTER_IP WORKER_ID
  echo example: run_worker.bat 192.168.43.10 w2
  pause
  exit /b 1
)
rem dlls folder must be on PATH so worker.exe finds libcurl etc. on a clean machine
set PATH=%~dp0dlls;%PATH%
set MASTER_IP=%~1
set WORKER_ID=%~2
if "%WORKER_ID%"=="" set WORKER_ID=w2
worker.exe --master %MASTER_IP%:9000 --id %WORKER_ID% --threads 4
pause
