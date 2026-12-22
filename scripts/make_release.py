import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "worker-cpp" / "package"
DIST = ROOT / "dist"

README = """PDC Distributed Analyzer - worker package
==========================================

What this is
------------
A zero-dependency worker node for the distributed scraping and sentiment cluster.
No compiler, no Python, no Java needed on this machine: the runtime DLLs ship in dlls\\.

How to join a running cluster
-----------------------------
1. Connect to the same network as the host laptop (mobile hotspot works best).
2. Ask the host for their IP (host can see it with: ipconfig).
3. Run, from this folder:

   run_worker.bat <HOST_IP> w2

4. Watch the live dashboard the host shares: http://<HOST_IP>:8080

Notes
-----
- Windows may ask to allow the worker through the firewall on first run: click Allow.
- If the window closes instantly, make sure the dlls folder is next to run_worker.bat.
- To stop the worker: close the window or press Ctrl+C.
"""


def main():
    parser = argparse.ArgumentParser(description="Package the worker for distribution")
    parser.add_argument("--name", default="pdc-worker-package")
    args = parser.parse_args()

    bat = PACKAGE / "run_worker.bat"
    dlls = PACKAGE / "dlls"
    if not bat.exists() or not dlls.exists():
        raise SystemExit("[release] worker package incomplete, run scripts/copy_worker_dlls.sh first")

    DIST.mkdir(parents=True, exist_ok=True)
    target = DIST / f"{args.name}.zip"
    files = [path for path in PACKAGE.rglob("*") if path.is_file()]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README_WORKER.txt", README)
        for path in files:
            archive.write(path, path.relative_to(PACKAGE).as_posix())
    size_kb = target.stat().st_size / 1024
    print(f"[release] wrote {target} ({len(files) + 1} files, {size_kb:.0f} KB)")
    print("[release] hand this zip to your friend: extract anywhere, run run_worker.bat <host-ip> w2")


if __name__ == "__main__":
    main()