#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../worker-cpp"
if [ ! -f build/worker.exe ]; then
  echo "build/worker.exe not found - compile it first (see README)"
  exit 1
fi
rm -rf package
mkdir -p package/dlls package/results
cp build/worker.exe package/
cp -r lexicon package/lexicon
cp ../scripts/windows-templates/run_worker.bat package/
cp ../docs/WORKER_PACKAGE_README.txt package/README.txt
ldd build/worker.exe | awk '{print $3}' | sort -u | while read -r dll; do
  if [ -n "$dll" ]; then
    p="$dll"
    if [ ! -f "$p" ]; then p=$(cygpath -u "$dll" 2>/dev/null || echo "$dll"); fi
    if [ -f "$p" ]; then
      case "$p" in
        *ucrt64*|*mingw64*|*clang64*|*msys*) cp "$p" package/dlls/ ;;
      esac
    fi
  fi
done
for cand in /ucrt64/etc/ssl/certs/ca-bundle.crt /mingw64/etc/ssl/certs/ca-bundle.crt /etc/ssl/certs/ca-bundle.crt /etc/ssl/certs/curl-ca-bundle.crt; do
  if [ -f "$cand" ]; then
    cp "$cand" package/curl-ca-bundle.crt
    break
  fi
done
dllcount=$(ls package/dlls | wc -l)
echo "worker package ready: worker-cpp/package (dlls copied: $dllcount)"
if [ "$dllcount" -lt 5 ]; then
  echo "WARNING: only $dllcount DLLs copied - run 'ldd build/worker.exe' manually and copy every DLL listed"
fi
