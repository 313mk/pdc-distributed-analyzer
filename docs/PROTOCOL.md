# Master <-> Worker Protocol (contract for Phase 3)

Transport: TCP, newline-terminated ASCII lines, UTF-8, default port 9000.
All JSON payloads are single-line (no embedded newlines).

## Worker -> Master

```
REGISTER <worker_id> <cpu_cores>
HEARTBEAT <worker_id> <cpu_load>
REQUEST_WORK <worker_id> <batch_size>
SUBMIT_RESULT <worker_id> <batch_id> <json_payload>
```

## Master -> Worker

```
WELCOME <heartbeat_interval_seconds>
ASSIGN <worker_id> <batch_id> <count> <json_url_array>
ACK <batch_id>
REJECT <reason>
```

## Rules

- worker_id is alphanumeric and unique per worker process; a reconnecting worker reuses its id.
- Heartbeats are sent every 3 seconds. The master declares a node dead after 6 seconds of silence and requeues all batches assigned to it.
- Work is requested dynamically (pull model): a worker finishing its batch asks for the next one, which gives natural load balancing between fast and slow machines.
- json_payload schema for SUBMIT_RESULT:

```json
{"batch_id": 1, "results": [{"url": "...", "words": 123, "positive": 2, "negative": 1, "score": 1, "label": "positive"}], "failed": ["..."]}
```

# Dashboard HTTP API (contract for Phase 6, port 8080)

GET /api/state returns:

```json
{
  "uptime_s": 123.4,
  "throughput": 250.0,
  "totals": {"pages": 1000, "words": 150000, "failed": 3},
  "sentiment": {"positive": 312, "negative": 298, "neutral": 390},
  "nodes": [
    {"id": "w1", "cores": 4, "cpu_load": 0.42, "state": "active",
     "batches_done": 12, "last_heartbeat_age_s": 0.8}
  ]
}
```

The dashboard is a read-only consumer of /api/state. It never talks to workers directly.

# Phase 3 implementation notes (addendum)

- ASSIGN with count 0 and batch_id -1 means "no work right now, ask again in ~1 s".
- DONE means "all work complete": the worker writes its CSV and exits.
- The master assigns at most --batch-size urls per ASSIGN; the worker's REQUEST_WORK
  batch_size is clamped to it.
- Results arriving for a batch that was reassigned are ACKed but ignored
  (the master tracks in-flight batches by id).
- Reconnect: on any protocol error or lost connection the worker re-registers with
  the same id after 3 s. The master requeues the in-flight batches of a worker after
  6 s without heartbeat, or immediately when its socket EOFs.
- HEARTBEAT cpu_load currently reports busy-consumer-threads / total-threads (0..1),
  which is portable across Windows and Linux.
