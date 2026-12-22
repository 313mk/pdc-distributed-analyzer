# PDC Distributed Web Scraping & Live Sentiment Analytics Cluster

A hybrid parallel + distributed system: worker nodes crawl web pages concurrently,
analyze text sentiment in parallel, tolerate node failures automatically, and stream
live cluster metrics to a monitoring dashboard.

## Status

| Phase | Deliverable | State |
|---|---|---|
| 1 | Mock web server (1000 deterministic pages, LAN-visible) | done, verified |
| 2 | C++ worker: SafeQueue pipeline + libcurl fetch + sentiment engine | done, verified |
| 3 | Java master: frontier, batches, heartbeats, reassignment, live dashboard | done, verified (incl. node-kill test) |
| 4 | Bloom filter frontier + per-domain rate limiting + frontier checkpointing | done, verified (see docs/PHASE4.md) |
| 5 | Benchmarks: 1/2/4 threads, multi-node, speedup, efficiency, Amdahl plots | done, verified (suite + sample; run on your machines for report numbers - docs/PHASE5.md) |
| 6 | Upgraded dashboard + polished fault-tolerance demo | planned |
| 7 | Report + slides + viva prep | planned |

## Quickstart (single laptop, local demo)

Terminal 1 — mock web server (binds 0.0.0.0, prints reachable LAN addresses):

```
cd /d D:\pdc-distributed-analyzer\benchmark-tools
python mock_web_server.py
```

Terminal 2 — Java master (compile once, then run):

```
cd /d D:\pdc-distributed-analyzer
javac -encoding UTF-8 master-java\*.java
java -cp master-java MasterServer --pages 1000 --batch-size 100
```

Terminal 3 — C++ worker (compile once, then run):

```
cd /d D:\pdc-distributed-analyzer\worker-cpp
mkdir build
g++ -std=c++17 -O2 -Wall -Iinclude src\main.cpp -o build\worker.exe -lcurl -lws2_32
build\worker.exe --master 127.0.0.1:9000 --id w1 --threads 4
```

Then open http://localhost:8080 — live dashboard. `run_master.bat` and
`run_worker_local.bat` (project root) automate terminals 1+2 and 3.

The 2-3 laptop hotspot demo and the zero-install worker package for friends:
see **docs/DEPLOY.md**.

## Benchmarks (Phase 5)

One command runs the full experiment matrix (thread scaling, worker scaling,
batch sweep) and one command turns the results into report charts:

```
scripts\run_benchmarks.bat        (Linux/macOS: bash scripts/run_benchmarks.sh)
python scripts\plot_benchmarks.py
```

Outputs: `results/benchmarks/summary.csv` + `results/benchmarks/charts/*.png`
(speedup, efficiency, Amdahl fit, worker scaling, batch sweep, stage profile).
Methodology, corpus design and report guidance: **docs/PHASE5.md**. Stop your
demo mock server first - the suite starts its own with a content-rich corpus.

## Modes and flags

Worker (one binary, two modes):

| Flag | Default | Meaning |
|---|---|---|
| --master HOST:PORT | (empty = standalone) | cluster mode: join the master |
| --id | w1 | worker id (reused on reconnect) |
| --base | http://127.0.0.1:8000 | standalone target web server |
| --pages | 100 | standalone: number of synthetic pages |
| --urls FILE | (empty) | standalone: fetch exactly the urls in this file instead |
| --threads | 4 | consumer threads analyzing sentiment |
| --batch-size | 100 | cluster mode: requested urls per batch |
| --lexicon-dir | lexicon | positive-words.txt / negative-words.txt |
| --csv | ../results/worker_run.csv (cluster: results/\<id\>_run.csv) | output csv, folders auto-created |
| --ca FILE | auto-detect curl-ca-bundle.crt | HTTPS certificate bundle |
| --queue-capacity | 256 | bounded queue between producer and consumers |
| --rate-limit | 0 (off) | max requests/sec per host (token bucket, burst 5); use for polite real-url crawls |

Master:

| Flag | Default | Meaning |
|---|---|---|
| --port | 9000 | TCP port for workers |
| --http-port | 8080 | dashboard + /api/state |
| --pages | 1000 | seed frontier with synthetic mock urls |
| --urls FILE | (empty) | seed frontier from a real url list instead |
| --mock-base | http://\<lan-ip\>:8000 | base url of the mock server |
| --batch-size | 100 | urls per ASSIGN |
| --heartbeat-timeout | 6000 | ms without heartbeat before reassignment |
| --fresh | (off) | ignore master_state/checkpoint.json and start a clean run |

## Folder map

```
benchmark-tools/   mock web server (deterministic corpus, --words knob for benchmarks)
worker-cpp/        C++17 worker: standalone + cluster modes, SafeQueue, fetcher, stripper, analyzer
master-java/       Java master: frontier, registry, protocol handlers, live dashboard page
dashboard/         Phase 6 upgrade slot (v1 dashboard is embedded in the master)
data/              real_urls.txt and future seed lists
docs/              PROTOCOL (frozen contract), DATA_FORMATS, WORKFLOW, DEPLOY, PHASE4/5 notes
scripts/           benchmark suite + plotter, copy_worker_dlls.sh, windows-templates/run_worker.bat
results/           CSV outputs (auto-created, gitignored); results/benchmarks = Phase 5 outputs
```

## Correctness demo hook

Mock pages hide sentiment words inside `<script>`/`<style>` blocks: if the HTML
stripper ever breaks, the sentiment distribution skews strongly negative and the
benchmark numbers expose it immediately.
