#!/usr/bin/env bash
# Phase 5 benchmark suite launcher (Linux / macOS / Git Bash on Windows).
# Thin wrapper around the cross-platform orchestrator - see scripts/run_benchmarks.py
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON=python3
command -v python3 >/dev/null 2>&1 || PYTHON=python
exec "$PYTHON" scripts/run_benchmarks.py "$@"
