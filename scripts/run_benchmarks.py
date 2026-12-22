#!/usr/bin/env python3
"""Phase 5 benchmark suite for the distributed scraping cluster.

Runs three experiment series against the deterministic mock corpus and appends
one row per run to results/benchmarks/summary.csv:

  E1  thread scaling   - standalone worker, threads 1/2/4/8   (Amdahl curve)
  E2  worker scaling   - cluster, 1/2/3 workers x 4 threads (distributed speedup)
  E3  batch-size sweep - cluster, 2 workers, batch 25/100/500 (scheduling overhead)

Every benchmark master/worker runs against http://127.0.0.1:8000 (localhost
mock) so numbers measure the system, not the LAN. Rate limiting is off.

Usage:
  python scripts/run_benchmarks.py                 # full suite (~5-10 min)
  python scripts/run_benchmarks.py --only e1      # one series
  python scripts/run_benchmarks.py --reps 1       # fewer repeats (faster, noisier)
  python scripts/run_benchmarks.py --reset        # delete summary.csv first
  python scripts/plot_benchmarks.py               # charts from summary.csv
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER_DIR = os.path.join(ROOT, "worker-cpp")
MOCK_DIR = os.path.join(ROOT, "benchmark-tools")
BENCH_DIR = os.path.join(ROOT, "results", "benchmarks")
LOG_DIR = os.path.join(BENCH_DIR, "logs")
CSV_DIR = os.path.join(BENCH_DIR, "csv")
SUMMARY = os.path.join(BENCH_DIR, "summary.csv")

MOCK_URL = "http://127.0.0.1:8000/health"
STATE_URL = "http://127.0.0.1:8080/api/state"

# Content-rich corpus: with the default ~140-word pages the analyze stage is
# ~0.05 ms/page and the single fetcher is ~98% of wall time (flat thread
# scaling). 12000-word pages make both stages measurable, so the thread
# curve has a real Amdahl shape. The demo default stays 140.
BENCH_WORDS = 12000

E1_THREADS = [1, 2, 4, 8]
E2_WORKERS = [1, 2, 3]
E3_BATCHES = [25, 100, 500]

HEADER = ["experiment", "config", "rep", "workers", "threads", "batch", "pages",
          "wall_ms", "throughput_pps", "avg_fetch_ms", "avg_analyze_ms"]

RE_FETCH = re.compile(r"avg fetch=([\d.]+) ms")
RE_ANALYZE = re.compile(r"avg analyze=([\d.]+) ms")
RE_STANDALONE_PAGES = re.compile(r"fetched=(\d+) failed=(\d+)")
RE_CLUSTER_PAGES = re.compile(r"all work complete, (\d+) pages analyzed")


def worker_binary():
    exe = "worker.exe" if os.name == "nt" else "worker"
    path = os.path.join(WORKER_DIR, "build", exe)
    if not os.path.exists(path):
        sys.exit(f"worker binary not found: {path}\n"
                 f"build it first: g++ -std=c++17 -O2 -Iinclude src/main.cpp -o build/{exe} -lcurl")
    return path


def http_ok(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except (urllib.error.URLError, OSError):
        return False


def mock_words():
    try:
        with urllib.request.urlopen(MOCK_URL, timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8")).get("words")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def ensure_mock():
    words = mock_words()
    if words is not None:
        if words != BENCH_WORDS:
            print(f"[bench] WARNING: a mock server is already running with ~{words}-word "
                  f"pages; the recommended benchmark corpus is ~{BENCH_WORDS} words. "
                  f"Stop it and rerun for the standard numbers.")
        else:
            print(f"[bench] mock server already running (~{words}-word pages)")
        return None
    print(f"[bench] starting mock server (~{BENCH_WORDS}-word pages, takes a few seconds) ...")
    proc = subprocess.Popen([sys.executable, os.path.join(MOCK_DIR, "mock_web_server.py"),
                             "--words", str(BENCH_WORDS)],
                            cwd=MOCK_DIR,
                            stdout=open(os.path.join(LOG_DIR, "mock_server.log"), "w"),
                            stderr=subprocess.STDOUT)
    deadline = time.time() + 60
    while time.time() < deadline:
        if mock_words() == BENCH_WORDS:
            print("[bench] mock server ready (left running after the suite)")
            return proc
        time.sleep(0.5)
    proc.terminate()
    sys.exit(f"mock server did not become healthy in 60s")


def parse_worker_log(path):
    """Returns (pages, avg_fetch_ms, avg_analyze_ms) from one worker log."""
    pages = 0
    fetch = analyze = 0.0
    text = open(path, encoding="utf-8", errors="replace").read()
    m = RE_CLUSTER_PAGES.findall(text)
    if m:
        pages = sum(int(x) for x in m)
    else:
        m = RE_STANDALONE_PAGES.findall(text)
        if m:
            pages = int(m[-1][0])
    f = RE_FETCH.findall(text)
    a = RE_ANALYZE.findall(text)
    if f:
        fetch = float(f[-1])
    if a:
        analyze = float(a[-1])
    return pages, fetch, analyze


def append_row(row):
    new = not os.path.exists(SUMMARY)
    with open(SUMMARY, "a", newline="") as fh:
        writer = csv.writer(fh)
        if new:
            writer.writerow(HEADER)
        writer.writerow(row)
    print(f"[bench] {row[0]:<18} config={row[1]:<8} rep={row[2]}  "
          f"wall={float(row[7]):7.0f} ms  throughput={float(row[8]):7.1f} pps  "
          f"fetch={float(row[9]):.2f} ms  analyze={float(row[10]):.2f} ms")


def run_standalone(threads, rep, pages, tag):
    log_path = os.path.join(LOG_DIR, f"{tag}.log")
    csv_path = os.path.join(CSV_DIR, f"{tag}.csv")
    cmd = [worker_binary(), "--base", "http://127.0.0.1:8000", "--pages", str(pages),
           "--threads", str(threads), "--csv", os.path.relpath(csv_path, WORKER_DIR)]
    with open(log_path, "w") as log:
        t0 = time.time()
        proc = subprocess.Popen(cmd, cwd=WORKER_DIR, stdout=log, stderr=subprocess.STDOUT)
        proc.wait(timeout=300)
        wall_ms = (time.time() - t0) * 1000.0
    pages_done, fetch, analyze = parse_worker_log(log_path)
    pps = pages_done / (wall_ms / 1000.0) if wall_ms > 0 else 0.0
    append_row(["E1_thread_scaling", f"t{threads}", rep, 1, threads, "", pages_done,
                f"{wall_ms:.0f}", f"{pps:.2f}", f"{fetch:.3f}", f"{analyze:.3f}"])


def run_cluster(exp_name, config, rep, workers_n, threads, batch, pages, tag):
    master_log = os.path.join(LOG_DIR, f"{tag}_master.log")
    java_cmd = ["java", "-cp", os.path.join(ROOT, "master-java"), "MasterServer",
                "--pages", str(pages), "--mock-base", "http://127.0.0.1:8000",
                "--batch-size", str(batch), "--fresh"]
    with open(master_log, "w") as mlog:
        master = subprocess.Popen(java_cmd, cwd=ROOT, stdout=mlog, stderr=subprocess.STDOUT)
        try:
            deadline = time.time() + 20
            while time.time() < deadline:
                if http_ok(STATE_URL):
                    break
                if master.poll() is not None:
                    sys.exit(f"master exited early (rc={master.returncode}), see {master_log}")
                time.sleep(0.4)
            else:
                sys.exit("master dashboard did not come up in 20s")

            procs = []
            logs = []
            handles = []
            t0 = time.time()
            for i in range(1, workers_n + 1):
                log_path = os.path.join(LOG_DIR, f"{tag}_w{i}.log")
                logs.append(log_path)
                cmd = [worker_binary(), "--master", "127.0.0.1:9000", "--id", f"w{i}",
                       "--threads", str(threads)]
                handle = open(log_path, "w")
                handles.append(handle)
                procs.append(subprocess.Popen(cmd, cwd=WORKER_DIR, stdout=handle,
                                              stderr=subprocess.STDOUT))
            try:
                for proc in procs:
                    proc.wait(timeout=600)
            except subprocess.TimeoutExpired:
                for proc in procs:
                    proc.kill()
                sys.exit(f"workers did not finish in 600s, see {LOG_DIR}")
            wall_ms = (time.time() - t0) * 1000.0
        finally:
            for handle in handles:
                handle.close()
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(master.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                master.terminate()
            try:
                master.wait(timeout=5)
            except subprocess.TimeoutExpired:
                master.kill()
        time.sleep(1.0)  # let the OS release ports before the next run

    pages_done = 0
    fetch_sum = analyze_sum = 0.0
    for log_path in logs:
        p, f, a = parse_worker_log(log_path)
        pages_done += p
        fetch_sum += f * p
        analyze_sum += a * p
    fetch = fetch_sum / pages_done if pages_done else 0.0
    analyze = analyze_sum / pages_done if pages_done else 0.0
    pps = pages_done / (wall_ms / 1000.0) if wall_ms > 0 else 0.0
    append_row([exp_name, config, rep, workers_n, threads, batch, pages_done,
                f"{wall_ms:.0f}", f"{pps:.2f}", f"{fetch:.3f}", f"{analyze:.3f}"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", choices=["e1", "e2", "e3"], help="run a single series")
    ap.add_argument("--reps", type=int, help="override repeat count for all series")
    ap.add_argument("--quick", action="store_true", help="smoke test (small corpus, 1 rep)")
    ap.add_argument("--reset", action="store_true", help="delete summary.csv first")
    args = ap.parse_args()

    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(CSV_DIR, exist_ok=True)
    if args.reset and os.path.exists(SUMMARY):
        os.remove(SUMMARY)

    e1_reps = e2_reps = e3_reps = args.reps
    e1_pages = e2_pages = e3_pages = 1000
    if args.quick:
        e1_reps = e2_reps = e3_reps = 1
        e1_pages = 100
        e2_pages = e3_pages = 200
    if e1_reps is None:
        e1_reps = 3
    if e2_reps is None:
        e2_reps = 3
    if e3_reps is None:
        e3_reps = 2

    ensure_mock()
    print(f"[bench] summary -> {SUMMARY}")

    if args.only in (None, "e1"):
        print(f"[bench] E1 thread scaling: standalone, threads={E1_THREADS}, "
              f"pages={e1_pages}, reps={e1_reps}")
        for threads in E1_THREADS:
            for rep in range(1, e1_reps + 1):
                run_standalone(threads, rep, e1_pages, f"e1_t{threads}_rep{rep}")

    if args.only in (None, "e2"):
        print(f"[bench] E2 worker scaling: cluster, workers={E2_WORKERS}, threads=4, "
              f"pages={e2_pages}, batch=100, reps={e2_reps}")
        for workers_n in E2_WORKERS:
            for rep in range(1, e2_reps + 1):
                run_cluster("E2_worker_scaling", f"w{workers_n}", rep, workers_n, 4, 100,
                            e2_pages, f"e2_w{workers_n}_rep{rep}")

    if args.only in (None, "e3"):
        print(f"[bench] E3 batch sweep: cluster, 2 workers x 4 threads, "
              f"pages={e3_pages}, batches={E3_BATCHES}, reps={e3_reps}")
        for batch in E3_BATCHES:
            for rep in range(1, e3_reps + 1):
                run_cluster("E3_batch_sweep", f"b{batch}", rep, 2, 4, batch,
                            e3_pages, f"e3_b{batch}_rep{rep}")

    print(f"[bench] done. Plot with: python scripts{os.sep}plot_benchmarks.py")


if __name__ == "__main__":
    main()
