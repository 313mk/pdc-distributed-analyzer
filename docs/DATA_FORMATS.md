# Data formats (fixed contracts)

These schemas are frozen now so every member can build against them without coordination.

## worker_run.csv (written by the C++ worker, Phase 2)

```
page_id,thread_id,url,words,positive_words,negative_words,score,label,fetch_ms,analyze_ms
```

One row per successfully processed page. `thread_id` shows which consumer thread handled
the page (used later for load-balancing analysis).

## benchmark_summary.csv (Phase 5, one row per timed run)

```
mode,implementation,threads,nodes,pages,run,elapsed_s,throughput_pages_s
```

- mode: single-node | cluster | mpi | cuda
- implementation: serial | pthreads | openmp | mpi | cuda
- run: repetition number (1..5); plots always use the median of runs

plot_speedup.py (Phase 5) reads benchmark_summary.csv and generates:
speedup.png, efficiency.png, amadahl.png in results/.
