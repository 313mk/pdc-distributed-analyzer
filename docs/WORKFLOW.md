# Team workflow

## Ownership (2 members)

| Member | Folders | Contents |
|---|---|---|
| A (distributed + frontend) | master-java/, dashboard/ | Java master, live dashboard |
| B (parallel + benchmarking) | worker-cpp/, benchmark-tools/ | C++ worker, mock server, benchmark scripts |

Rule: you own your folders. Fixing a bug in someone else's folder is done through
their branch or after agreement. This makes git merges painless and lets a third
member join without stepping on anyone.

## Git flow

- main must always compile and run. Never commit directly to main; use feature branches.
- Branch naming: `feature/worker-queue`, `feature/master-heartbeat`, `feature/dashboard-live`.
- Commit message style: `area: short summary` (e.g. `worker: add bounded SafeQueue`).
- Pull before you start working. Push before you leave the lab.
- Conflicts live almost only in README.md since code folders are disjoint.

## Working remotely vs at university

- At home: each member develops their own module against the frozen contracts
  (docs/PROTOCOL.md, docs/DATA_FORMATS.md). No integration needed to make progress.
- Pair debugging remotely: VS Code Live Share session.
- At university (daily): integration session on the shared Windows laptop.
  Run the full pipeline locally: mock server + master + worker(s) on 127.0.0.1.
- Live 2-laptop test (Phase 4+): connect both laptops to a mobile hotspot
  (university Wi-Fi blocks device-to-device traffic). On the master laptop run
  `ipconfig`, note the IPv4 address; on the worker laptop point the worker to
  `<master-ip>:9000`. All demos use the mock web server so nothing depends on
  internet access or campus Wi-Fi.

## Adding a third member (prepared in advance)

1. Invite them to the private GitHub repo (Settings -> Collaborators).
2. Assign an unowned module. Ready-made options: dashboard/, benchmark-tools/
   (plots + Amdahl analysis), or the stretch modules (MPI comparison, CUDA kernel).
3. Onboarding = read README.md, docs/PROTOCOL.md, docs/DATA_FORMATS.md, then claim
   a folder in the ownership table above. The contracts mean they never need to
   modify existing core code.
4. They branch feature/<their-module>-* exactly like everyone else.

## Definition of done (every phase)

- Builds from a clean checkout with the documented commands on Windows and Linux.
- Runs end-to-end against the mock web server.
- Benchmark rows appended to benchmark_summary.csv (when the phase produces timings).
- Pushed to main via a merged feature branch.
