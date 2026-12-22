# Phase 4 design notes — intelligence layer

Three features landed in this phase, with no protocol changes (PROTOCOL.md is
unchanged): a bloom-filter frontier in the master, a per-host token-bucket rate
limiter in the worker, and master-side frontier checkpointing with restart
recovery. Each section below explains the design, the math to quote in the
report, and how it was verified.

## 1. Bloom-filter frontier (master, `BloomFilter.java` + `UrlFrontier.java`)

**Problem it solves.** The Phase 3 frontier kept a `HashSet<String>` of every
url ever seen. Dedup must survive the whole crawl, so memory grows linearly
with urls: at ~60 bytes per entry, 10M urls is roughly 1 GB before any page is
fetched. Real crawlers (Mercator, heritrix) use probabilistic membership
structures for exactly this reason.

**Design.** Classic bloom filter: a fixed bit array of m bits, k hash
functions, standard sizing formulas

```
m = -n * ln(p) / (ln2)^2          (bits for n expected items at false-positive rate p)
k = round((m / n) * ln2)          (hash functions)
```

m is rounded up to a power of two so the index computation is a bitmask
(`(h1 + i*h2) & (m-1)`) instead of a modulo, and k "hash functions" come from
double hashing over two FNV-1a 64-bit variants (h2 is bit-reversed to
decorrelate it), so k probes cost only two passes over the string.

Concrete numbers for our scale (n = 1000, p = 1%): m = 9585 -> 16384 bits
(2 KB), k = 7. Even n = 10M, p = 1% gives ~11 MB — versus ~1 GB for the HashSet.

**Semantics.**

- `addAll` (seeding): consults the filter; urls it reports as seen are dropped
  and counted (`bloom_dropped` in `/api/state`). A false positive silently
  skips a url — harmless for a crawler (we lose one page, not correctness).
- `requeueAll` (worker died): bypasses the filter — retried urls were already
  marked seen when they were assigned, so they must re-enter the queue.
- False negatives are impossible: a url added is never reported unseen, so no
  url is ever crawled twice *because of* the filter.

**Verified.** Seeded a master with a 7-line url list containing 4 unique urls
and 3 duplicates: log printed `frontier seeded with 4 urls ... | bloom dropped
3 duplicates`; state showed `bloom_dropped: 3`.

## 2. Per-host token-bucket rate limiter (worker, `RateLimiter.hpp`)

**Problem it solves.** Phase 3's real-url run fetched Wikipedia pages as fast
as libcurl allowed — impolite and a good way to get IP-banned. Politeness
requires per-domain throttling *at the fetcher*.

**Design.** One token bucket per host (host[:port], lowercased, userinfo
stripped — `RateLimiter::hostOf`): capacity = burst (5 tokens), refill rate =
`--rate-limit` tokens/sec. Buckets refill lazily on access (no timer thread).
`producerLoop` calls `acquire(url)` once per page before the fetch retries;
when the bucket is empty the producer sleeps for the computed refill time
`(1 - tokens) / rate` while consumers keep analyzing already-fetched pages —
the pipeline does not stall. Fetch retries reuse the same token (one token per
page, not per attempt).

Note the burst: `--rate-limit 2` with burst 5 still serves the first 5 pages
instantly; sustained rate settles at 2 pages/s. Measured: 12 pages at 2 req/s
took 3509 ms of which the limiter waited 3489 ms — theoretical minimum is
(12-5)/2 = 3500 ms.

**Verified.** Standalone worker, 12 mock pages, `--rate-limit 2`: wall time
3509 ms (7 throttled requests, 3489 ms total wait). Mock benchmarks run
without the flag (default off).

## 3. Frontier checkpointing + restart recovery (master, `MasterServer.java`)

**Problem it solves.** A master crash (kill -9, power loss) used to lose all
scheduling state: survivors resumed from scratch, re-crawling completed pages.

**Design.**

- The master tracks a `completedUrls` set (result rows + failed urls) and a
  `checkpointDirty` flag set on every state mutation (assign, submit,
  disconnect, timeout).
- Every 5th monitor tick (1 s ticks) with dirty state, it writes
  `master_state/checkpoint.json` atomically: JSON with `queue`, `inflight`
  (batch id, worker, urls) and `completed` arrays, written to a `.tmp` file
  then moved over the target (`ATOMIC_MOVE` with a plain-move fallback), so a
  crash mid-write can never corrupt the last good file. At most 5 s of
  progress is lost.
- On boot the master loads the checkpoint unless `--fresh` is passed. Restored
  in-flight urls go to the *queue* (not the registry): if the original worker
  survived and resubmits its old batch id, the submit is rejected as unknown
  ("late result ignored") instead of double-counted, and the urls are simply
  re-crawled once.
- `WorkerRegistry.completeBatch` additionally rejects submissions whose
  worker id does not own the batch — a stale worker can no longer steal the
  batch id a new master handed to someone else.

**Verified (kill -9 mid-run).** Master seeded 40 pages, batch 40; worker w1
(with `--rate-limit 2` to hold its batch open) was crawling when the master was
SIGKILLed at t = 7 s:

- checkpoint showed `queue: 0, inflight: [(batch 1, w1, 40 urls)], completed: 0`;
- restarted master logged `restored checkpoint: 0 completed, 40 urls queued,
  40 in-flight urls requeued`;
- fresh worker w2 drained the restored queue (40 pages, 0 failed);
- w1 hit the dead connection, logged `connection problem: send failed |
  retry 1/10 in 3s`, reconnected, was told DONE, exited cleanly;
- final totals: exactly 40 pages, 40 completed urls — no double counting.
- A second restart without `--fresh` restored again; with `--fresh` the
  master re-seeded and started a clean run.

**Operational notes.** `master_state/` is created relative to the master's
working directory (project root when started via `run_master.bat`). Delete the
folder or pass `--fresh` to start a new crawl on the same machine.

## 4. Bug found and fixed during this phase: SIGPIPE killed survivors

The first kill-9 test exposed a silent failure: the worker that survived the
master crash vanished with an empty log — no reconnect. Cause: the heartbeat
thread writes to the socket every 3 s; after the master died, that write
raised SIGPIPE, whose default action terminates the whole process (Windows has
no SIGPIPE, so demo laptops were never affected — but the reconnect design
was silently broken on Linux/macOS). Fix: `signal(SIGPIPE, SIG_IGN)` in
`TcpSocket::initialize` (POSIX only), so a dead peer surfaces as a `send`
error the reconnect loop already handles. Good report anecdote: a
fault-tolerance mechanism that had never been exercised against the exact
fault it was built for.

## 5. Regression evidence

Full 300-page cluster run after all Phase 4 changes: 300/300 pages, 0 failed,
word count 34052 (byte-identical to the pre-Phase-4 run — the corpus and
pipeline are deterministic), 3 batches of 100 split 100/200 between two
workers by demand, `bloom_dropped: 0`.

## 6. Report-ready talking points

- Why bloom filters (bounded memory) and what the false-positive rate means
  operationally (a skipped url, not a wrong result).
- Token-bucket math: burst vs sustained rate; where the limiter sits (producer)
  and why the pipeline does not stall while throttled.
- Crash recovery semantics: at-most-5 s loss, atomic file replacement,
  late-submit rejection, ownership checks — and the experiment that proved
  each (checkpoint JSON snapshots + final totals with no double counting).
- The SIGPIPE failure mode and why it only showed up under the real fault.
