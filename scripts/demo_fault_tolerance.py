import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER_EXE = ROOT / "worker-cpp" / "build" / ("worker.exe" if os.name == "nt" else "worker")
MOCK_SERVER = ROOT / "benchmark-tools" / "mock_web_server.py"
DEFAULT_MASTER_CMD = "java -cp master-java MasterServer"
PORTS = (9000, 8080)


def banner(text):
    print()
    print("[demo] " + "=" * 66)
    print(f"[demo] {text}")
    print("[demo] " + "=" * 66)


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def windows_pids_listening(ports):
    result = subprocess.run(["netstat", "-ano"], capture_output=True, text=True)
    pids = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() == "LISTENING":
            for port in ports:
                if parts[1].endswith(f":{port}"):
                    pids.add(parts[4])
    return pids


def free_ports(ports, label):
    if os.name == "nt":
        for pid in sorted(windows_pids_listening(ports)):
            print(f"[demo] port guard: killing leftover pid={pid} holding {label}")
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", pid],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        time.sleep(1.0)
    else:
        subprocess.run(
            ["pkill", "-f", "MasterServer"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def kill_tree(process, label):
    if process is None or process.poll() is not None:
        return
    print(f"[demo] stopping {label} (pid={process.pid})")
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def wait_for_port(port, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(port):
            return True
        time.sleep(0.3)
    return False


def start_mock():
    print("[demo] starting mock web server on port 8000")
    process = subprocess.Popen([sys.executable, str(MOCK_SERVER)], cwd=str(ROOT))
    if not wait_for_port(8000):
        raise SystemExit("[demo] mock web server did not come up on port 8000")
    return process


def build_master_command(args, fresh):
    command = args.master_cmd.split()
    if args.mode == "mock":
        command += ["--pages", str(args.pages)]
    else:
        command += ["--urls", args.urls_file]
    command += ["--batch-size", str(args.batch_size)]
    if fresh:
        command += ["--fresh"]
    return command


def start_master(args, fresh):
    command = build_master_command(args, fresh)
    print(f"[demo] starting master: {' '.join(command)}")
    return subprocess.Popen(command, cwd=str(ROOT))


def start_workers(args):
    processes = []
    for index in range(1, args.workers + 1):
        command = [
            str(WORKER_EXE),
            "--master", "127.0.0.1:9000",
            "--id", f"w{index}",
            "--threads", str(args.threads),
        ]
        if args.rate_limit > 0:
            command += ["--rate-limit", str(args.rate_limit)]
        print(f"[demo] starting worker w{index}: {' '.join(command)}")
        processes.append(subprocess.Popen(command, cwd=str(ROOT / "worker-cpp")))
    return processes


def all_exited(processes):
    return all(process.poll() is not None for process in processes)


def wait_workers(processes, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if all_exited(processes):
            return True
        time.sleep(0.5)
    return False


def main():
    parser = argparse.ArgumentParser(description="Scripted fault-tolerance demo for the live presentation")
    parser.add_argument("--mode", choices=["mock", "urls"], default="mock")
    parser.add_argument("--pages", type=int, default=400)
    parser.add_argument("--urls-file", default="data/topic_urls.txt")
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--rate-limit", type=int, default=10)
    parser.add_argument("--kill-after", type=float, default=10.0)
    parser.add_argument("--restart-after", type=float, default=6.0)
    parser.add_argument("--watch", type=float, default=180.0)
    parser.add_argument("--no-mock", action="store_true")
    parser.add_argument("--master-cmd", default=DEFAULT_MASTER_CMD)
    args = parser.parse_args()

    if args.batch_size is None:
        args.batch_size = 50 if args.mode == "mock" else 5
    if not WORKER_EXE.exists():
        raise SystemExit("[demo] worker.exe not found, build it first (Phase 1 instructions)")
    if args.mode == "urls" and not (ROOT / args.urls_file).exists():
        raise SystemExit(f"[demo] urls file missing: {args.urls_file} (run scripts/build_seeds.py first)")
    if args.no_mock and not port_open(8000):
        raise SystemExit("[demo] --no-mock given but nothing is listening on port 8000")

    mock = None
    master = None
    workers = []
    try:
        free_ports(PORTS, "master/dashboard")
        if args.mode == "mock" and not args.no_mock:
            free_ports((8000,), "mock server")
            mock = start_mock()
        elif args.mode == "mock":
            print("[demo] using existing mock server on port 8000")

        banner(
            f"STEP 1 run: mode={args.mode} | workers={args.workers} x threads={args.threads} "
            f"| rate-limit={args.rate_limit} | batch={args.batch_size}"
        )
        print("[demo] open http://localhost:8080 in the browser NOW and keep it visible")

        master = start_master(args, True)
        if not wait_for_port(9000):
            raise SystemExit("[demo] master did not open port 9000, check its console output above")
        workers = start_workers(args)

        if args.kill_after <= 0:
            print("[demo] --kill-after 0: no crash scheduled, running to completion")
            if wait_workers(workers, args.watch):
                banner("DONE: clean run finished, no crash injected")
            else:
                print("[demo] workers did not finish within --watch seconds, stopping everything")
            return

        time.sleep(args.kill_after)

        if all_exited(workers):
            banner("run finished before the crash point; raise --pages or lower --rate-limit")
            return

        banner(f"STEP 2 crash: killing the master process tree NOW (t+{args.kill_after:.0f}s)")
        print("[demo] watch: workers print 'connection problem ... retry', browser shows 'master unreachable, retrying...'")
        kill_tree(master, "master")
        master = None

        print(f"[demo] master down for {args.restart_after:.0f}s ...")
        time.sleep(args.restart_after)

        banner("STEP 3 recovery: restarting master WITHOUT --fresh (checkpoint restore)")
        print("[demo] watch for: restored checkpoint: N completed ... in-flight urls requeued")
        master = start_master(args, False)
        if not wait_for_port(9000):
            raise SystemExit("[demo] restarted master did not open port 9000")

        print("[demo] workers should reconnect automatically within their retry window")
        if wait_workers(workers, args.watch):
            banner("DONE: cluster recovered from the crash and finished all pages via checkpoint resume")
        else:
            print("[demo] workers did not finish within --watch seconds, stopping everything")
    finally:
        for worker in workers:
            kill_tree(worker, "worker")
        if master is not None:
            kill_tree(master, "master")
        if mock is not None:
            kill_tree(mock, "mock server")
        free_ports(PORTS, "master/dashboard cleanup")
        if mock is not None:
            free_ports((8000,), "mock server cleanup")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[demo] interrupted, cleanup handled")