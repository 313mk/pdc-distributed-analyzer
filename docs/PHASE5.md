# Phase 5 design notes — benchmark suite

Phase 5 adds the measurement layer: one command runs the whole experiment
matrix, one command turns the measurements into report-ready charts. No
protocol changes; the only code changes are two measurement-quality fixes
listed in section 6.

## 1. What was built

| Piece | File | Purpose |
|---|---|---|
| Experiment runner | `scripts/run_benchmarks.py` | cross-platform orchestrator (Windows/Linux/macOS), spawns mock server, masters, workers; measures wall time; appends to `summary.csv` |
| Launchers | `scripts/run_benchmarks.bat` / `.sh` | thin wrappers (`python scripts\run_benchmarks.py`) |
| Chart generator | `scripts/plot_benchmarks.py` | medians per config, 5 charts + printed markdown table + fitted Amdahl serial fraction |
| Corpus knob | `benchmark-tools/mock_web_server.py --words N` | page size control for benchmarks (default 140 unchanged); `/health` now returns `{"status","pages","words"}` |

Outputs land in `results/benchmarks/`: `summary.csv`, `logs/*.log` (raw worker
and master logs, kept as evidence), `csv/*.csv` (per-run row-level worker CSVs),
`charts/*.png`.

## 2. Methodology (what makes the numbers defensible)

- **Deterministic corpus.** The mock server generates pages from a seeded RNG
  (`Random(90000 + id)`): every run of the same corpus is byte-identical, so
  rep-to-rep variance measures only the system, not the data.
- **Content-rich benchmark corpus (`--words 12000`).** With the default ~140
  word pages the analyze stage costs ~0.05 ms/page and the single fetch thread
  is ~98% of the pipeline: thread scaling would be perfectly flat and tell us
  nothing about the consumer pool. At 12000 words the analyze stage costs
  ~2-6 ms/page, both stages are visible, and the thread curve shows a real
  Amdahl shape. The demo corpus (140) is untouched.
- **All traffic on 127.0.0.1.** The suite always targets the localhost mock,
  so numbers measure the crawler, not the Wi-Fi. (Exception: if you deliberately
  want LAN-inclusive numbers, see section 8.)
- **Medians, not means.** Each config runs 3 times (2 for the batch sweep);
  the plotter takes the median wall time / throughput. Delete outliers by
  deleting rows and re-running the plotter.
- **Fresh master per cluster run.** Every E2/E3 run boots its own master with
  `--fresh`, so checkpoint restore can never silently skip work between runs.
- **Process-level wall time.** The runner timestamps from "first worker
  launched" to "last worker exited", the same envelope a user would observe.

## 3. The experiments

**E1 — thread scaling (Amdahl).** Standalone worker (no master), pages=400,
threads ∈ {1, 2, 4, 8}, 3 reps each. One producer thread fetches; N consumer
threads analyze. Expected shape: speedup rises then saturates at the
fetch-bound ceiling. This is your Amdahl's-law evidence: the fitted serial
fraction f is printed by the plotter and drawn as a dashed curve.

**E2 — worker scaling (distributed speedup).** Cluster on pages=1000,
batch=100, every worker 4 threads, workers ∈ {1, 2, 3}, 3 reps. Each worker
brings its own fetcher, so this dimension scales where E1 saturates — the
report's key contrast.

**E3 — batch-size sweep.** Cluster, 2 workers × 4 threads, pages=1000,
batch ∈ {25, 100, 500}, 2 reps. Shows the scheduling trade-off: small batches
mean more ASSIGN/SUBMIT round trips (overhead) but finer-grained rebalancing;
huge batches risk imbalance at the tail (one worker holds the last 500 urls).

## 4. Running it (report numbers come from YOUR machines)

One-time: build the worker and master as usual (Quickstart). Then:

```
:: stop your demo mock server first (the suite starts its own, ~12000-word pages)
cd /d D:\pdc-distributed-analyzer
scripts\run_benchmarks.bat
python scripts\plot_benchmarks.py
```

Durations on a laptop: E1 ≈ 2 min, E2 ≈ 4 min, E3 ≈ 2 min. Partial runs are
fine: `scripts\run_benchmarks.bat --only e2` adds just E2 rows; the plotter
uses whatever is in `summary.csv` (`--reset` clears it). `--quick` smoke-tests
the pipeline in ~30 s with a small corpus — never quote quick numbers.

**For E2 report numbers, run workers on separate laptops** (master laptop runs
mock + master; worker laptops run `build\worker.exe --master <master-lan-ip>:9000 --id w1..w3 --threads 4`),
or accept that single-host E2 measures CPU contention, not distribution. The
suite automates the same-host case; the LAN case is the manual DEPLOY flow —
run it 3 times per worker count and paste the wall times into summary.csv by
hand if needed (the schema is one row per run, section 5).

## 5. summary.csv schema

```
experiment,config,rep,workers,threads,batch,pages,wall_ms,throughput_pps,avg_fetch_ms,avg_analyze_ms
E1_thread_scaling,t1,1,1,1,,400,...
E2_worker_scaling,w2,3,2,4,100,1000,...
E3_batch_sweep,b25,1,2,4,25,1000,...
```

`avg_fetch_ms` / `avg_analyze_ms` are page-weighted averages across that run's
workers, parsed from the workers' own `avg fetch=... ms | avg analyze=... ms`
summary lines (standalone and cluster both print them now).

## 6. Measurement-quality fixes made for this phase

1. **Interruptible heartbeat** (`ClusterWorker.hpp`): the heartbeat thread
   slept 3 s between ticks, and `join()` at shutdown waited out the current
   sleep — every cluster run carried a flat ~3 s tail that drowned real work
   (a 1-worker quick run measured 3.0 s regardless of load). Replaced with a
   `condition_variable::wait_for` + predicate; shutdown now returns in
   milliseconds. The first kill-9 test (Phase 4) had hidden this because the
   3 s tail mimicked reconnect delay.
2. **Cluster stage summary**: only the standalone mode printed
   `avg fetch/analyze`; cluster workers now print the same line so E2/E3 rows
   carry stage data.
3. **Corpus knob + health introspection** (`--words`, `/health` JSON): lets
   the suite guarantee the corpus it needs and warn if a foreign mock server
   is already running on port 8000.

## 7. Interpretation guide (for the report)

- **Amdahl fit.** speedup(N) = 1 / (f + (1−f)/N). The plotter grid-searches f.
  Quote f with the caveat that it bundles the single fetch thread, queue
  handoffs and startup: it is an *effective* serial fraction.
- **Why E1 saturates.** The pipeline is producer/consumer: one fetcher, N
  analyzers. When analyze ≪ fetch, N barely matters (throughput ≈ fetch rate).
  This is not a bug — it is the designed trade-off, and it motivates E2.
- **Why E2 scales.** Each worker node has its own fetcher + pool; the master
  only hands out url batches. Scaling is near-linear until a shared resource
  saturates: the mock server (Python `ThreadingHTTPServer` is GIL-bound —
  expect its ceiling to bend the curve at high worker counts; mention it).
- **Single-host caveat.** Running 3 workers on one 4-core laptop *loses*
  throughput (oversubscription). That sample curve belongs in the appendix,
  not the results section.
- **Efficiency chart.** efficiency = speedup / threads. Report the 4-thread
  number as the operating point (it is what the cluster default uses).

## 8. Sample run (sandbox, 2 cores, single host — toolchain validation)

A full suite was executed in this workspace to validate the toolchain
end-to-end; the numbers below are from a 2-core container and are **not**
report numbers (thread counts above 2 and multiple workers contend for the
same cores). Medians of the reps:

| Experiment | Config | wall (ms) | throughput | note |
|---|---|---|---|---|
| E1 threads | 1 | 2269 | 440 pps | baseline |
| E1 threads | 2 | 1691 | 591 pps | speedup 1.34x |
| E1 threads | 4 | 1717 | 583 pps | speedup 1.32x |
| E1 threads | 8 | 1782 | 561 pps | speedup 1.27x, fitted serial fraction f ≈ 0.70 |
| E2 workers | 1 | 1821 | 549 pps | baseline |
| E2 workers | 2 | 2757 | 363 pps | oversubscription: 8 threads on 2 cores |
| E2 workers | 3 | 2664 | 375 pps | 12 threads on 2 cores — contention, as predicted in section 7 |
| E3 batch | 25 | 3016 | 345 pps | more ASSIGN/SUBMIT round trips |
| E3 batch | 100 | 2728 | 369 pps | best median |
| E3 batch | 500 | 2791 | 362 pps | flat: scheduling overhead invisible at this scale |

The charts in `results/benchmarks/charts/` were generated from exactly these
rows; on a real machine the same commands regenerate every figure with your
hardware's numbers (E1's measured curve will climb further before saturating;
E2 on separate laptops will rise instead of falling).

## 9. Report checklist

- Figure: E1 speedup + Amdahl fit (from your laptop) — quote f.
- Figure: E1 efficiency bars — operating point at 4 threads.
- Figure: E2 worker scaling (from separate laptops) — contrast with E1.
- Figure: E1 stage profile — shows why E1 saturates (fetch flat, analyze spreads).
- Table: E3 batch sweep — scheduling trade-off discussion.
- Methodology paragraph: deterministic corpus, localhost traffic, medians of 3,
  fresh master per run, process-level wall time (cite section 2).
- Limitations paragraph: single-producer design, GIL-bound mock ceiling,
  single-host contention, no persistent-connection warmup measurement.
