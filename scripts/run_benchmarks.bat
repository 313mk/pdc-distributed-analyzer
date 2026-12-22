@echo off
rem Phase 5 benchmark suite launcher (Windows).
rem Thin wrapper around the cross-platform orchestrator - see scripts\run_benchmarks.py
setlocal
cd /d "%~dp0.."
python scripts\run_benchmarks.py %*
endlocal
